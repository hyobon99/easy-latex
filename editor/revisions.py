"""Named archives and offline review threads. Restores always go to new folders."""
from __future__ import annotations
from i18n import tr
from datetime import datetime
from pathlib import Path
import difflib
import hashlib
import json
import re
import uuid
import zipfile

from changes import update,raw
from project_io import (write_archive,import_zip,project_files,inside,file_hash,safe_rel,
                        LIMIT_BYTES,LIMIT_FILES)
from provenance import dump,load
from workspace import read_text


def snapshot(pr,title,note=''):
    title=title.strip()
    if not 1<=len(title)<=120:raise ValueError(tr('Use 1–120 characters for the version name.'))
    part=re.sub(r'[^-\w]+','-',title,flags=re.UNICODE).strip('_-')[:36] or 'version'
    filename=datetime.now().strftime('%Y%m%d-%H%M%S-%f-')+part+'.zip'
    path=inside(pr.base,'.session/versions/'+filename)
    write_archive(pr,path,title=title,note=note[:5000])
    return path


def manifest(path,verify=False):
    with zipfile.ZipFile(path) as z:
        records=z.infolist()
        if len(records)>LIMIT_FILES or sum(i.file_size for i in records)>LIMIT_BYTES:
            raise ValueError(tr('Project file limit exceeded.'))
        if z.getinfo('rs-manifest.json').file_size>8*1024**2:raise ValueError(tr('Invalid file list.'))
        obj=json.loads(z.read('rs-manifest.json'))
        names=obj['files']
        if not isinstance(names,dict) or 'paper/main.tex' not in names:raise ValueError(tr('Version information missing.'))
        if len(records)!=len(names)+1 or set(z.namelist())!=set(names)|{'rs-manifest.json'}:
            raise ValueError(tr('File lists differ.'))
        for n,h in names.items():
            safe_rel(n)
            if not isinstance(h,str) or not re.fullmatch('[a-f0-9]{64}',h):raise ValueError(tr('Invalid hash format'))
            if verify:
                with z.open(n) as f:
                    if hashlib.file_digest(f,'sha256').hexdigest()!=h:
                        raise ValueError(n+tr(' has changed.'))
        return obj


def versions(pr):
    folder=inside(pr.base,'.session/versions')
    rows=[]
    for path in sorted(folder.glob('*.zip'),reverse=True):
        if path.is_symlink():continue
        try:
            rows.append((path,manifest(path)))
        except (ValueError,OSError,KeyError,zipfile.BadZipFile):
            rows.append((path,{'title':tr('Damaged record'),'files':{},'invalid':True}))
    return rows


def restore(path,parent):
    parent=Path(parent)
    if not parent.is_dir():raise ValueError(tr('Check the restore location.'))
    manifest(path)
    return import_zip(path,parent)


def compare(pr,a,b=None):
    left=manifest(a)['files']
    right=manifest(b)['files'] if b else {name:file_hash(p) for p,name in project_files(pr)}
    return {n:tr('Added') if n not in left else tr('Deleted') if n not in right else tr('Modified')
            for n in sorted(set(left)|set(right)) if left.get(n)!=right.get(n)}


def content(pr,path,name,cap=2_000_000):
    if path:
        with zipfile.ZipFile(path) as z:
            if name not in z.namelist():return b''
            if z.getinfo(name).file_size>cap:return None
            return z.read(name)
    p=inside(pr.base,name)
    if not p.is_file():return b''
    return p.read_bytes() if p.stat().st_size<=cap else None


def diff(pr,a,b,name):
    left,right=(content(pr,p,name) for p in (a,b))
    if left is None or right is None or Path(name).suffix.lower() not in (
            '.tex','.bib','.bbl','.sty','.cls','.bst','.txt','.md','.json','.py','.m','.csv','.tsv','.yaml','.yml'):
        return tr('Large or binary file  ·  SHA-256 hashes differ.')
    x=left.decode('utf-8-sig','replace').splitlines()
    y=right.decode('utf-8-sig','replace').splitlines()
    # Bound the cost for large repetitive datasets.
    if max(len(x),len(y))>5000:
        from itertools import zip_longest
        out=[tr('Left: {0} lines  ·  Right: {1} lines  ·  First 50 differences', format(len(x), ','), format(len(y), ','))]
        for i,(u,v) in enumerate(zip_longest(x,y),1):
            if u!=v:out.extend([f'@@ {i} @@','- '+(u or '')[:800],'+ '+(v or '')[:800]])
            if len(out)>150:break
        return '\n'.join(out)
    return '\n'.join(difflib.unified_diff(x,y,a.stem+'/'+name,(b.stem if b else tr('Current'))+'/'+name,n=3,lineterm=''))[:320000] or tr('Only line endings or encoding differ')


STATUS=('검토 전','작업 중','공저자 확인','완료','보류')


def review_label(status):
    # Legacy project files use the original status strings as stable keys.
    labels=(tr('Not reviewed'),tr('In progress'),tr('Coauthor review'),tr('Complete'),tr('On hold'))
    return labels[STATUS.index(status)] if status in STATUS else status

def make_review(text,reviewer,owner,line,question,response='',status='검토 전',uid=None):
    if not question.strip():raise ValueError(tr('Enter a reviewer comment or a task.'))
    rows=text.splitlines()
    if not 0<=line<=len(rows):raise ValueError(tr('Check the manuscript location.'))
    excerpt=rows[line-1].strip() if line else ''
    return dict(id=uid or uuid.uuid4().hex,reviewer=reviewer.strip() or 'Reviewer',owner=owner.strip(),
                line=line,excerpt=excerpt[:1000],question=question.strip(),response=response.strip(),
                status=status if status in STATUS else STATUS[0],
                updated=datetime.now().astimezone().isoformat(timespec='seconds'))


def line_for(text,rec):
    line=rec.get('line',0)
    if not line:return 0
    rows=[v.strip()[:1000] for v in text.splitlines()]
    target=rec.get('excerpt','')
    if 0<line<=len(rows) and rows[line-1]==target:return line
    return rows.index(target)+1 if target and rows.count(target)==1 else -1


class Reviews:
    def __init__(self,pr):
        self.pr=pr
        self.path=inside(pr.base,'reviews.json')
        self.before=raw(self.path)
        obj=load(self.path)
        self.items=obj.get('threads',[])
        self.validate(self.items)

    @staticmethod
    def validate(rows):
        if not isinstance(rows,list) or len(rows)>2000:raise ValueError(tr('Check the review history.'))
        ids=set()
        for row in rows:
            if not isinstance(row,dict) or not all(isinstance(row.get(k),str) for k in ('id','question','response','reviewer','status','owner','excerpt')):
                raise ValueError(tr('Invalid review entry.'))
            if not isinstance(row.get('line'),int) or row['line']<0 or row['id'] in ids:
                raise ValueError(tr('Check the review location or ID.'))
            ids.add(row['id'])

    def write(self,rows):
        self.validate(rows)
        data=dump({'version':1,'threads':rows})
        if len(data)>16*1024**2:raise ValueError(tr('Reduce the size of the review file.'))
        update(self.pr,{self.path:data},{self.path:self.before},'reviews')
        self.before=data
        self.items=rows

    def save(self,rec,remove=False):
        rows=self.items.copy()
        i=next((j for j,r in enumerate(rows) if r['id']==rec['id']),None)
        if i is None and not remove:rows.append(rec)
        elif remove and i is not None:rows.pop(i)
        elif i is not None:rows[i]=rec
        self.write(rows)

    def merge_preview(self,other):
        rows=load(Path(other)).get('threads')
        self.validate(rows)
        by_id={r['id']:r for r in self.items}
        new=[]
        conflicts=0
        visible={(r['question'],r['response'],r['reviewer'],r['status']) for r in self.items}
        for r in rows:
            if by_id.get(r['id'])==r or (r['question'],r['response'],r['reviewer'],r['status']) in visible:continue
            if r['id'] in by_id:
                conflicts+=1
                r={**r,'id':uuid.uuid4().hex,'alternateOf':r['id']}
            new.append(r)
        return new,conflicts

    def markdown(self,include_open=False):
        text=read_text(self.pr.main)
        lines=['# Response to reviewers','']
        for who in dict.fromkeys(t['reviewer'] for t in self.items):
            rows=[t for t in self.items if t['reviewer']==who and (include_open or t['status']=='완료')]
            if not rows:continue
            lines.extend(['## '+who,''])
            for i,row in enumerate(rows,1):
                n=line_for(text,row)
                lines.extend([f'### Comment {i}','','> '+row['question'].replace('\n','\n> '),'',
                              '**Response**','',row['response'] or '[Response pending]',''])
                if n:lines.extend([f'Location in the revised manuscript, line {n}.' if n>0 else '[Verify manuscript location.]',''])
        return '\n'.join(lines)
