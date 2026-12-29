"""Local diagnostics for citations, cross-references, figures and research links."""
from __future__ import annotations
from i18n import tr
from dataclasses import dataclass,asdict,field
from pathlib import Path
from collections import Counter,defaultdict
import json
import re
import math

import pdf_engine
from paper_files import dependencies,CREDENTIALS,uncomment
from workspace import read_text
from provenance import figure_changes,load
import metrics
from zlibrary import project_document,title_id
from evidence import Notes,locate


@dataclass
class Finding:
    level:str
    group:str
    message:str
    file:str='main.tex'
    line:int=0
    def label(self):return self.file+('  L'+str(self.line) if self.line else '')


@dataclass
class FigureInfo:
    path:str
    kind:str
    width:float|None=None
    dpi:int|None=None
    font:float|None=None
    pixels:str=''
    mono:str=field(default_factory=lambda: tr('Unknown'))
    notes:str=''


def grayscale_warnings(pr,p):
    """Conservative check for adjacent lightness with the same marker/line style."""
    from design_ui import mapping
    meta=pr.base/'plots/maps'/(p.stem+'.json')
    if not meta.is_file() or meta.stat().st_size>16*1024*1024:return None
    obj=mapping(p.read_bytes(),meta.read_bytes())
    if not obj:return None
    pairs=[]
    total=0
    for i,ax in enumerate(obj['axes'],1):
        rows=[]
        for j,s in enumerate(ax.get('lines',[]),1):
            c=s.get('color','')
            if not re.fullmatch(r'#[\da-fA-F]{6}',c):continue
            rgb=[int(c[pos:pos+2],16) for pos in (1,3,5)]
            value=sum(k*v for k,v in zip(rgb,(.2126,.7152,.0722)))
            code=(s.get('style'),s.get('marker'))
            for number,v,style in rows:
                if abs(v-value)<28 and style==code:pairs.append(tr('Panel {0}, lines {1} and {2}', i, number, j))
            rows.append((j,value,code))
            total+=1
    return pairs if total else None


def figure_info(pr,name,width=0):
    from PIL import Image
    from project_io import inside
    path=inside(pr.paper,name,allow_missing=False)
    ext=path.suffix.lower()
    if ext=='.pdf':
        with pdf_engine.Document(path) as document:
            if len(document)<1:raise ValueError(tr('Empty PDF'))
            info=document[0].inspect()
            kind=tr('Mixed') if info['images'] and info['vectors'] else tr('Raster') if info['images'] else tr('Vector/text')
            ratio=info['width_mm']/width if width else 1
            font=round(info['font']/ratio,2) if info['font'] else None
            dpi=round(info['dpi']*ratio) if info['dpi'] else None
            result=FigureInfo(name,kind,width or info['width_mm'],dpi,font)
            if len(document)>1:result.notes=tr('First page only')
        pairs=grayscale_warnings(pr,path)
        result.mono=tr('Unknown') if pairs is None else tr('Low contrast') if pairs else tr('Lines checked')
        if pairs:result.notes+=', '.join(pairs[:5])
        return result
    if ext in ('.png','.jpg','.jpeg','.webp','.tif','.tiff'):
        with Image.open(path) as img:
            w,h=img.size
            report=img.info.get('dpi',(0,0))
            dpi=report[0] if isinstance(report,(tuple,list)) and report else 0
            if width:dpi=w*25.4/width
            return FigureInfo(name,tr('Raster'),width or (round(w*25.4/dpi,2) if dpi else None),
                            round(dpi) if dpi else None,None,f'{w} × {h}',notes='' if width else tr('Based on file DPI'))
    return FigureInfo(name,ext[1:].upper(),notes=tr('Check manually'))


def line_of(text,fragment):
    index=text.find(fragment)
    return text.count('\n',0,index)+1 if index>=0 else 0


def check(pr,dpi=300,font=7,width=0,anonymous=False):
    findings=[]
    images=[]
    def emit(level,group,message,file='main.tex',line=0):
        findings.append(Finding(level,group,message,file,line))
    files=dependencies(pr)
    for m in sorted(files.missing):
        name,key=m.split(' → ',1)
        emit(tr('Error'),tr('File'),tr('Not found  ')+key,name,line_of(files.sources.get(name,''),key))
    for text in sorted(files.dynamic):emit(tr('Review'),tr('File'),tr('Dynamic reference  ')+text)
    for f in sorted(files.personal):emit(tr('Review'),tr('Privacy'),tr('Possible personal path or credentials'),f)
    doc=project_document(pr)
    for k in doc.missing:
        path,line,_=doc.locations[k][0]
        emit(tr('Error'),tr('Citations'),tr('Missing reference  ')+k,path,line)
    for k in doc.duplicates:emit(tr('Error'),tr('Bibliography'),tr('Duplicate citation key  ')+k)
    if not doc.valid and doc.cited:emit(tr('Error'),tr('Bibliography'),tr('Check bibliography environment or .bib path'))
    if doc.unused and not doc.external:
        for k in doc.unused:emit(tr('Review'),tr('Citations'),tr('Uncited in the text  ')+k,line=doc.refs[k].line)
    if doc.reordered:emit(tr('Review'),tr('Citations'),tr('Manual list differs from first citation order'))
    for d in doc.dupdoi:
        emit(tr('Review'),'DOI',tr('Duplicate DOI  ')+d+'  ·  '+', '.join(k for k,r in doc.refs.items() if r.doi==d))
    for title in doc.duptitle:
        emit(tr('Review'),tr('Bibliography'),tr('Possible duplicate title  ')+', '.join(k for k,r in doc.refs.items() if title_id(r.title)==title))
    for k,r in doc.refs.items():
        if not r.doi and (r.count or not doc.external):emit(tr('Info'),'DOI',tr('Missing DOI  ')+k,line=r.line)
    if doc.biblatex:
        emit(tr('Info'),'BibLaTeX',tr('Bibliography keys checked. Verify Biber or a compatible .bbl and inspect the compiled output.'))
    refs=[]
    labels=defaultdict(list)
    defs={}
    macro=[]
    for file,src in files.sources.items():
        if Path(file).suffix.lower() not in ('.tex','.ltx'):continue
        for m in re.finditer(r'\\(label|ref|eqref|pageref|cref|Cref|autoref|nameref|vref)\*?\s*\{([^{}]*)\}',src):
            n=src.count('\n',0,m.start())+1
            for key in m[2].split(','):
                key=key.strip()
                if '\\' in key or '#' in key:continue
                if m[1]=='label':labels[key].append((file,n))
                else:refs.append((key,file,n))
        for m in re.finditer(r'\\begin\{((?:figure|table)\*?)\}([\s\S]*?)\\end\{\1\}',src):
            n=src.count('\n',0,m.start())+1
            if not re.search(r'\\(?:caption|subcaption)\*?(?:\[|\{)',m[2]):emit(tr('Review'),tr('Figures and tables'),m[1]+tr(' has no caption'),file,n)
            marks=re.findall(r'\\label\{([^{}]+)\}',m[2])
            if not marks:emit(tr('Review'),tr('Figures and tables'),m[1]+tr(' has no label'),file,n)
            for k in marks:defs[k]=(file,n)
        for m in re.finditer(r'(?m)^(?!\s*%).*(?:\bTODO\b|\bFIXME\b|\[Affiliation\]|\[Email\]|name@institution\.org|0000-0000-0000-0000|\[Journal name\]|\[Author\]|Figure pending)',src):
            if 'Figure pending' in m[0] and r'\IfFileExists' in m[0] and any(n in m[0] for n in files.graphic):continue
            emit(tr('Review'),tr('Manuscript'),tr('Check placeholders or to-do items'),file,src.count('\n',0,m.start())+1)
        for m in metrics.MARKER.finditer(src):
            macro.append((m[1],file,src.count('\n',0,m.start())+1))
        if anonymous:
            from journal import anonymize
            redacted=anonymize(src)
            for m in re.finditer(r'(?i)(?:\b[\w.-]+@[\w.-]+\.[a-z]{2,}|(?:orcid\.org/)?\d{4}-\d{4}-\d{4}-\d{3}[0-9x]|\\(?:institute|email|affil|thanks|address)\s*\{)',redacted):
                emit(tr('Review'),tr('Anonymous review'),tr('Possible identifying information remains after anonymization'),file,redacted.count('\n',0,m.start())+1)
    for k,locs in labels.items():
        if len(locs)>1:emit(tr('Error'),tr('Cross-references'),tr('Duplicate label  ')+k,*locs[1])
    for k,f,n in refs:
        if k not in labels:emit(tr('Error'),tr('Cross-references'),tr('Undefined reference  ')+k,f,n)
    used={k for k,f,n in refs}
    for k,fn in defs.items():
        if k not in used:emit(tr('Review'),tr('Figures and tables'),tr('Unreferenced in the text  ')+k,*fn)
    for file in sorted(files.graphic):
        try:
            info=figure_info(pr,file,width)
            images.append(info)
            if info.dpi is not None and info.dpi<dpi:emit(tr('Review'),tr('Resolution'),tr('{0} dpi  ·  Below {1} dpi', info.dpi, dpi),file)
            if info.font and info.font<font:emit(tr('Review'),tr('Figure text'),tr('{0} pt  ·  Below {1} pt', info.font, font),file)
            if info.mono==tr('Low contrast'):emit(tr('Review'),tr('Grayscale contrast'),info.notes,file)
        except Exception as exc:emit(tr('Review'),tr('Figures'),str(exc),file)
    for k,i in figure_changes(pr,True).items():
        if i['changes']:emit(tr('Review'),tr('Data'),k+tr(' inputs changed  ·  ')+', '.join(i['changes'][:4]),'plots')
        elif not i['verified']:emit(tr('Info'),tr('Data'),k+tr(' has unverified inputs'),'plots')
    values=metrics.evaluate(pr,True)
    for k,v in values.items():
        if v['error']:emit(tr('Error'),tr('Values'),k+'  ·  '+v['error'],'results.json')
        elif v['changed']:emit(tr('Review'),tr('Values'),k+tr(' needs a comparison with the approved value'),'results.json')
    for k,f,n in macro:
        if k not in values:emit(tr('Error'),tr('Values'),tr('Unregistered value  ')+k,f,n)
    if values:
        path=pr.paper/'rs-values.tex'
        expected=metrics.macro_source(metrics.metrics(pr)).decode('utf8').replace('\r\n','\n')
        if read_text(path) not in (expected,expected.replace(metrics.HEADER,metrics.LEGACY_HEADER,1)):emit(tr('Error'),tr('Values'),tr('Approved records and generated values differ'),'rs-values.tex')
    for rec in Notes(pr).items:
        if rec.get('sentence') and not locate(doc,rec):emit(tr('Review'),tr('Evidence'),tr('The sentence citing {0} changed.',rec['key']),'evidence.json')
    log=read_text(pr.build/'main.log')
    if log and (not pr.good.exists() or read_text(pr.good)==read_text(pr.main)):
        for match in re.finditer(r'Overfull \\[hv]box \((\d+(?:\.\d+)?)pt too (?:wide|high)\).*?at lines? (\d+)',log):
            if float(match[1])>=1:
                emit(tr('Review'),tr('Page layout'),tr('Overfull by {0} pt in the latest log', format(float(match[1]), '.1f')),line=int(match[2]))
        if re.search(r'undefined (?:citations|references)',log,re.I):
            emit(tr('Review'),tr('Compile'),tr('Unresolved citations or references in the latest log'))
    if anonymous:
        from journal import first,anonymize
        original=read_text(pr.main)
        names={n for n in re.findall(r'\b[A-Z][a-z]{2,}\b',first(original,'author')) if n not in ('Author','Anonymous','First','Second')}
        body=anonymize(original)
        for n in sorted(names):
            hit=re.search(r'\b'+re.escape(n)+r'\b',body)
            if hit:emit(tr('Review'),tr('Anonymous review'),tr('Possible author name  ·  ')+n,line=body.count('\n',0,hit.start())+1)
    if anonymous:emit(tr('Review'),tr('Anonymous review'),tr('Check filenames, PDF figure properties, self-citations, affiliations and acknowledgments manually.'))
    stats=dict(citations=len(doc.cited),references=len(doc.refs),figures=len(images),linked=len(values),sources=len(files.names))
    findings.sort(key=lambda i:({tr('Error'):0,tr('Review'):1,tr('Info'):2}[i.level],i.group,i.file,i.line))
    return findings,images,stats
