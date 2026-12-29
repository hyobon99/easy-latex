"""Portable source notes without machine paths or copied articles."""
from __future__ import annotations
from i18n import tr
from datetime import datetime
from pathlib import Path
from collections import defaultdict
import hashlib
import re
import unicodedata
import uuid

from changes import raw,update
import host
from localapps import zotero_db,zotero_path
from project_io import inside
from provenance import load,dump,store
from zlibrary import KEY


def local_paths(pr):
    digest=hashlib.sha256(str(pr.base.resolve()).encode('utf8')).hexdigest()
    return host.STATE/'attachments'/(digest+'.json')


def zotero_pdf(attachment,db=None):
    if not attachment or not KEY.fullmatch(attachment) or not zotero_path():
        return None
    base=Path(db) if db else zotero_db()
    if not base or not base.is_absolute() or str(base).startswith(('\\\\','//')) or not base.is_file():
        return None
    folder=inside(base.parent,'storage/'+attachment)
    if not folder.is_dir():return None
    existing=[p for p in folder.iterdir() if p.suffix.casefold()=='.pdf' and p.is_file() and not p.is_symlink()]
    return min(existing,key=lambda p:p.name.casefold(),default=None)


def remember(pr,key,path):
    file=local_paths(pr)
    data=load(file)
    if path is not None:
        p=Path(path)
        if not p.is_absolute() or not p.is_file() or p.suffix.casefold()!='.pdf':
            raise ValueError(tr('Choose a PDF file.'))
        data[key]=str(p.resolve())
    else:
        data.pop(key,None)
    store(file,data)


def lookup(pr,key):
    file=load(local_paths(pr)).get(key)
    if file:
        p=Path(file)
        if p.is_absolute() and p.suffix.casefold()=='.pdf' and p.is_file():return p
    return None


def clean(text):
    return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',text)).strip()


def digest(text):
    return hashlib.sha256(clean(text).encode('utf-8')).hexdigest()


def locate(doc,note):
    """Only relocate a saved sentence when it is still identifiable."""
    if not note.get('sentence'):return None
    rows=doc.locations.get(note.get('key'),[])
    found=[(f,n) for f,n,s in rows if f==note.get('file') and
           digest(s)==note.get('sentenceHash')]
    return found[0] if len(found)==1 else None


# These project identifiers must not depend on the current display language.
ASSESSMENTS=('검토 전','직접 지지','부분 지지','상반된 결과','관련 배경','추가 확인')
def assessment_label(status):
    labels=(tr('Not reviewed'),tr('Direct support'),tr('Partial support'),tr('Conflicting findings'),tr('Background'),tr('Needs checking'))
    return labels[ASSESSMENTS.index(status)] if status in ASSESSMENTS else status

def note_for(key,location,tags,page,excerpt,comment,status,uid=None,pdf_text=None):
    if not (comment.strip() or excerpt.strip() or tags.strip()):
        raise ValueError(tr('Enter an excerpt, note or tag.'))
    if len(excerpt)>4000 or len(comment)>16000 or len(tags)>450:
        raise ValueError(tr('The evidence note is too long. Select only the relevant portion.'))
    file,n,sentence=location or ('',0,'')
    return {'id':uid or uuid.uuid4().hex,'key':key,'file':file,'line':int(n),'sentence':sentence[:1500],
        'sentenceHash':digest(sentence),'page':int(page),'excerpt':excerpt.strip(),'comment':comment.strip(),
        'tags':list(dict.fromkeys(s.strip() for s in re.split(r'[,;]',tags) if s.strip())),
        'status':status,'matched':bool(excerpt.strip() and pdf_text and clean(excerpt) in clean(pdf_text)),
        'saved':datetime.now().astimezone().isoformat(timespec='seconds')}


class Notes:
    def __init__(self,pr):
        self.pr=pr
        self.path=inside(pr.base,'evidence.json')
        self.before=raw(self.path)
        self.obj=load(self.path)
        self.items=self.obj.get('notes',[])
        if not isinstance(self.items,list) or not all(isinstance(n,dict) and n.get('key') and n.get('id') for n in self.items):
            raise ValueError(tr('Check the notes field in evidence.json.'))

    def save(self,note,remove=False):
        entries=[i for i in self.items if i['id']!=note['id']]
        if not remove:entries.append(note)
        data=dump(dict(self.obj,version=1,notes=entries))
        update(self.pr,{self.path:data},{self.path:self.before},'evidence')
        self.before=data
        self.items=entries

    def by_ref(self,key):
        return [n for n in self.items if n['key']==key]

    def groups(self,doc):
        groups=defaultdict(dict)
        for key in list(dict.fromkeys([*doc.refs,*[n['key'] for n in self.items]])):
            notes=self.by_ref(key)
            tags=sorted({t for note in notes for t in note.get('tags',[])})
            for tag in tags or [tr('Uncategorized')]:
                groups[tag][key]=[n for n in notes if tag in n.get('tags',[]) or not n.get('tags')]
        return groups

    def markdown(self,doc):
        lines=[tr('# Literature map'),'']
        for tag,refs in sorted(self.groups(doc).items()):
            lines+=['## '+tag,'']
            for key,notes in refs.items():
                ref=doc.refs.get(key)
                lines+=['### '+key+'  ·  '+(ref.title if ref else tr('Key missing from manuscript')),'']
                if ref:
                    lines+=['  ·  '.join(x for x in (ref.year,ref.doi,tr('Citations: {0}',ref.count)) if x),'']
                for note in notes:
                    loc=locate(doc,note)
                    link=f'{loc[0]} L{loc[1]}' if loc else tr('Check location') if note.get('sentence') else tr('Reference note')
                    lines+=[f"- {assessment_label(note.get('status',ASSESSMENTS[0]))}  ·  p. {note.get('page') or '–'}  ·  "+link]
                    if note.get('sentence'):lines.append(tr('  - Manuscript  ')+clean(note['sentence']))
                    if note.get('excerpt'):lines.append(tr('  - Excerpt  ')+clean(note['excerpt']))
                    if note.get('comment'):lines.append(tr('  - Review  ')+clean(note['comment']))
                lines.append('')
        return '\n'.join(lines)
