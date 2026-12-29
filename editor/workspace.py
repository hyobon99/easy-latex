"""Local manuscript IO, TeX build snapshots and SyncTeX source mapping."""
from __future__ import annotations
from i18n import tr
from dataclasses import dataclass
from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime
import os, re, gzip, json, zipfile, io, time, tempfile, shutil, hashlib, difflib

from host import ROOT, ENGINE
APP = ROOT / "editor"
FLAGS = ["-X","compile","--only-cached","--untrusted","--synctex","-k","--keep-logs","main.tex"]
from project_io import PAPER_TYPES as ASSETS
from paper_files import bib_path,submission
def digest(b):
    return hashlib.sha256(b).hexdigest()
def atomic(path, data):
    path=Path(path)
    path.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False,prefix='.'+path.name+'.',suffix='.tmp') as f:
        tmp=Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)
def read_text(path):
    return path.read_text(encoding="utf-8-sig",errors="replace") if path.exists() else ""
def xmltext(line):
    return re.sub(r'(?<!\\)%.*$',"",line)
def read_aux(text):
    keys = dict(re.findall(r'\\bibcite\{([^{}]+)\}\{(\d+)\}',text))
    labs = dict(re.findall(r'\\newlabel\{([^{}]+)\}\{\{\{?([^{}]+)\}?\}',text))
    return keys,labs

class Conflict(Exception): pass
class Project:
    def __init__(self,root):
        self.base=Path(root).resolve()
        self.paper=self.base/"paper"
        self.state=self.base/".session"
        self.build=self.state/"build"
        self.history=self.state/"history"
        self.main=self.paper/"main.tex"
        from project_io import inside
        for path in ('paper','paper/main.tex','paper/library.bib','.session','plots','links.json','rsstudio.json'):
            inside(self.base,path)
        self.bib=bib_path(self.paper,read_text(self.main))
        self.links=self.base/"links.json"
        self.pdf=self.paper/"main.pdf"
        self.initial=self.state/"initial.tex"
        self.good=self.state/"last-good.tex"
        self.preview=self.state/"preview.pdf"
        for p in (self.history,self.build):p.mkdir(exist_ok=True,parents=True)
        self.last_snap=0
        self.load()
        if not self.initial.exists():
            atomic(self.initial,self.last)
            self.remember(self.initial)
    def sidecars(self):
        return (self.bib.read_bytes() if self.bib.is_file() else b'', self.links.read_bytes() if self.links.is_file() else b'{}')
    def remember(self,target,pair=None):
        for ext,raw in zip(('.bib','.json'),pair or self.sidecars()):
            atomic(target.with_suffix(ext),raw)
    def pairAt(self,target):
        a,b=target.with_suffix('.bib'),target.with_suffix('.json')
        if a.exists() and b.exists():return a.read_bytes(),b.read_bytes()
        return self.sidecars()
    def saveBundle(self,text,pair,expected,note='library'):
        if self.main.read_bytes()!=self.last or expected!=self.sidecars():
            raise Conflict(tr('The manuscript or bibliography changed during review. Reopen to check the latest version.'))
        raw=self.encode(text)
        if raw==self.last and pair==expected:return False
        self.snapshot(note=note,force=True)
        updates=[(p,b) for p,b,old in zip((self.bib,self.links,self.main),(*pair,raw),(*expected,self.last)) if b!=old]
        originals=[]
        try:
            for p,b in updates:
                originals.append((p,p.read_bytes() if p.is_file() else None))
                atomic(p,b)
        except Exception:
            for p,b in reversed(originals):
                if b is None:p.unlink(missing_ok=True)
                else:atomic(p,b)
            raise
        self.last=raw
        self.bib=bib_path(self.paper,raw.decode("utf-8-sig",errors="replace"))
        return True
    def load(self):
        self.last=self.main.read_bytes()
        self.bib=bib_path(self.paper,self.last.decode("utf-8-sig",errors="replace"))
        self.bom=self.last.startswith(b'\xef\xbb\xbf')
        self.eol='\r\n' if b'\r\n' in self.last else '\n'
        return self.last.decode('utf-8-sig').replace('\r\n','\n')
    def encode(self,text):
        return text.replace('\r\n','\n').replace('\n',self.eol).encode('utf-8-sig' if self.bom else 'utf-8')
    def assets(self):
        result=[]
        for p in sorted(self.paper.rglob('*')):
            rel=p.relative_to(self.paper)
            if p==self.pdf or not p.is_file() or p.suffix.lower() not in ASSETS:continue
            if any(x.startswith('.') for x in rel.parts) or p.is_symlink() or not p.resolve().is_relative_to(self.paper.resolve()):continue
            result.append((p,rel))
        return result
    def other_stamp(self):
        return [(a.as_posix(),p.stat().st_size,p.stat().st_mtime_ns) for p,a in self.assets() if p!=self.main]
    def snapshot(self,raw=None,note="auto",force=False):
        raw=self.last if raw is None else raw
        if not force and time.monotonic()-self.last_snap < 80:return None
        stamp=datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        name=self.history/(stamp+'-'+note+'.tex')
        history=sorted(self.history.glob('*.tex'),reverse=True)
        if history and history[0].read_bytes()==raw and self.pairAt(history[0])==self.sidecars():
            self.last_snap=time.monotonic()
            return history[0]
        atomic(name,raw)
        self.remember(name)
        self.last_snap=time.monotonic()
        autos=[p for p in history if p.name.endswith(('-auto.tex','-session.tex'))]
        for p in autos[149:]:
            try:
                for ext in ('.tex','.bib','.json'):p.with_suffix(ext).unlink(missing_ok=True)
            except OSError:pass
        return name
    def save(self,text):
        raw=self.encode(text)
        if not self.main.exists() or self.main.read_bytes()!=self.last:
            atomic(self.state/'pending-edit.tex',raw)
            raise Conflict(tr('Another app changed main.tex.'))
        if raw==self.last:return False
        self.snapshot(note='session' if not self.last_snap else 'auto')
        atomic(self.main,raw)
        self.last=raw
        self.bib=bib_path(self.paper,raw.decode("utf-8-sig",errors="replace"))
        return True
    def stage(self):
        names=set()
        h=hashlib.sha256()
        for path,rel in self.assets():
            raw=path.read_bytes()
            if path==self.main and raw!=self.last:raise Conflict(tr('External change to main.tex'))
            out=self.build/rel
            if not out.is_file() or out.read_bytes()!=raw:atomic(out,raw)
            names.add(rel.as_posix())
            h.update(rel.as_posix().encode("utf8")+b'\0'+hashlib.sha256(raw).digest())
        if 'main.tex' not in names:raise Conflict(tr('Cannot find main.tex.'))
        old=set(read_text(self.state/'build-files.txt').splitlines())
        for name in old-names:
            p=(self.build/name).resolve()
            if p.is_relative_to(self.build.resolve()) and p.is_file() and p.suffix.lower() in ASSETS:p.unlink()
        atomic(self.state/'build-files.txt',('\n'.join(sorted(names))).encode('utf8'))
        return h.hexdigest()
    def commit(self,raw,stamp):
        pdf=(self.build/'main.pdf').read_bytes()
        if not pdf.startswith(b'%PDF-') or b'%%EOF' not in pdf[-2048:]:raise ValueError(tr('The PDF is incomplete.'))
        sync=(self.build/'main.synctex.gz').read_bytes()
        gzip.decompress(sync)
        atomic(self.preview,pdf)
        atomic(self.good,raw)
        self.remember(self.good)
        atomic(self.state/'preview.synctex.gz',sync)
        atomic(self.state/'preview.aux',(self.build/'main.aux').read_bytes() if (self.build/'main.aux').exists() else b'')
        atomic(self.state/'preview.sha',stamp.encode('ascii'))
        try:
            if not self.pdf.exists() or self.pdf.read_bytes()!=pdf:atomic(self.pdf,pdf)
        except OSError:
            return False
        return True
    def source_zip(self,names=None,replacement=None):
        return submission(self,names,replacement)

@dataclass
class Origin:
    page:int
    y:float
    bottom:float
    line:int
    x:float=0

class Sync:
    """Use TeX glue/glyph locations first. Paragraph boundary hboxes often point one line ahead."""
    def __init__(self,source='',compressed=None):
        self.byline={}
        self.pages=defaultdict(list)
        self.figures=defaultdict(list)
        self.source=source
        self.lines=source.split('\n')
        if not compressed:return
        s=gzip.decompress(compressed).decode('utf8','replace')
        idm=re.search(r'(?mi)^Input:(\d+):(?:.*[/\\])?main\.tex\s*$',s)
        tag=idm.group(1) if idm else '1'
        scale=72.0/72.27/65536
        unit=re.search(r'(?m)^Unit:(\d+)',s)
        mag=re.search(r'(?m)^Magnification:(\d+)',s)
        if unit:scale*=float(unit.group(1))
        if mag:scale*=float(mag.group(1))/1000
        fields=re.compile(r'^([gkxrhv(])'+tag+r',(\d+)(?:,-?\d+)?:([-0-9]+),([-0-9]+)(?::(-?\d+)(?:,(-?\d+),(-?\d+))?)?',re.M)
        rows=defaultdict(list)
        for k,b in enumerate(re.split(r'(?m)^\{\d+[ \r]*\n',s)[1:]):
            baselines=defaultdict(Counter)
            xmin={}
            for m in fields.finditer(b):
                kind,l,x,y,width,height,depth=m.groups()
                x=int(x)*scale
                l=int(l)
                y=int(y)*scale
                if not (1<=l<=len(self.lines)) or y<43 or y>795 or x<15 or x>640:continue
                line=self.lines[l-1].strip()
                if not line or line.startswith('%'):continue
                if kind=='(' and width and height and int(width)*scale>55 and int(height)*scale>35:
                    if r'\includegraphics' in line:
                        self.figures[k].append((y-int(height)*scale,y+int(depth)*scale,l))
                weight={'g':6,'x':5,'k':1,'r':2,'h':1,'v':1,'(':1}[kind]
                if re.match(r'\\(end|begin|centering|reviewbreak|label|midrule|bottomrule|toprule)\b',line) and 'abstract' not in line and 'thebibliography' not in line:
                    weight*=0.05
                r=round(y*2)/2
                baselines[r][l]+=weight
                xmin[(r,l)]=min(x,xmin.get((r,l),x))
            for y,counts in sorted(baselines.items()):
                l=counts.most_common(1)[0][0]
                self.pages[k].append(Origin(k,y-9,y+3,l,xmin[(y,l)]))
                rows[l].append((k,y))
        for l,points in rows.items():
            p=points[0][0]
            ys=[y for k,y in points if k==p]
            self.byline[l]=Origin(p,min(ys)-9,max(ys)+3,l)
        for page,boxes in self.figures.items():
            unique={}
            for top,bot,l in boxes:
                if l not in unique or bot-top < unique[l][1]-unique[l][0]:
                    unique[l]=(top,bot,l)
            self.figures[page]=list(unique.values())
            for top,bot,l in self.figures[page]:
                self.byline[l]=Origin(page,top,bot,l)
    def at(self,page,x,y):
        for t,b,l in sorted(self.figures.get(page,[]),key=lambda v:v[1]-v[0]):
            if t<=y<=b:return l
        points=self.pages[page]
        if not points:return None
        p=min(points,key=lambda p:abs((p.y+p.bottom)*.5-y)+min(3, max(0,p.x-x)/55))
        return p.line if p.y-35<y<p.bottom+35 else None
    def find(self,line):
        if not self.byline:return None
        l=line if line in self.byline else min(self.byline,key=lambda n:(abs(n-line),n<line))
        return self.byline[l]
    def mapped(self,line,target,reverse=False):
        if self.source==target:return line
        other=target.split('\n')
        a,b=(other,self.lines) if reverse else (self.lines,other)
        if 0<line<=min(len(a),len(b)) and a[line-1]==b[line-1]:return line
        for op,i,j,k,m in difflib.SequenceMatcher(a=a,b=b,autojunk=False).get_opcodes():
            if i<=line-1<j:return max(1,min(len(b),k+min(line-i,max(m-k,1))))
        return max(1,min(line,len(b)))

def diagnosis(log,output,failed):
    flags=[]
    if failed:
        if re.search(r'(?is)\bbiber\b.{0,180}(?:not found|no such file|cannot find|failed|could not|os error 2)|(?:unable to|failed to|cannot|not allowed).{0,100}\bbiber\b',output+'\n'+log):
            return 0,tr('Biber failed. Check the installation, executable path and log, or switch to a supported BibTeX backend.')
        err=re.search(r'(?im)^error:\s*(?:[^\n]*?main\.tex:(\d+):\s*)?(.+)',output)
        ln=re.search(r'(?m)^l\.(\d+)\b',log)
        desc=re.search(r'(?m)^!\s*(.+)',log)
        line=int(err.group(1)) if err and err.group(1) else int(ln.group(1)) if ln else 0
        msg=desc.group(1) if desc else err.group(2).strip() if err else output.strip()[-250:]
        return line,msg or tr('LaTeX compilation failed.')
    for pat in [r'^LaTeX Warning: (?:Citation|Reference) .+?undefined.*',r'^Missing character:.+',r'^Overfull \\[hv]box.+',r'^LaTeX Warning: (?:Label|There were|.*multiply defined).+']:
        flags+=re.findall(pat,log,re.M)
    if flags:
        m=re.search(r'(?:lines?|input line) (\d+)',flags[0])
        return (int(m.group(1)) if m else 0),flags[0].strip()
    return 0,""
