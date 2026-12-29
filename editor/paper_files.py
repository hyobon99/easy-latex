"""Conservative file discovery and journal submission export."""
from __future__ import annotations
from i18n import tr
from pathlib import Path,PurePosixPath
from dataclasses import dataclass,field
import io,json,posixpath,re,zipfile

from project_io import inside,safe_rel

SOURCE = {'.tex','.ltx','.cls','.sty','.clo','.def','.cfg','.tikz','.pgf','.bib','.bbx','.cbx'}
GFX = ['','.pdf','.png','.jpg','.jpeg','.eps','.svg','.tif','.tiff']
REFERENCE=re.compile(r'\\(?P<cmd>documentclass|LoadClass(?:WithOptions)?|usepackage|RequirePackage(?:WithOptions)?|input|include|subfile|includegraphics|includepdf|bibliography|bibliographystyle|addbibresource|lstinputlisting|verbatiminput|InputIfFileExists|IfFileExists|pgfplotstableread|inputminted|externaldocument)\*?\s*(?:\[[^\]]*\]\s*)?(?:\{[^{}]*\}\s*(?=\{)(?<=\}))?\{(?P<name>[^{}]+)\}',re.S)
PATHS=re.compile(r'\\graphicspath\s*\{((?:\s*\{[^{}]+\}\s*)+)\}')
EXTENSIONS={'documentclass':['','.cls'],'LoadClass':['','.cls'],'LoadClassWithOptions':['','.cls'],
            'usepackage':['','.sty'],'RequirePackage':['','.sty'],'RequirePackageWithOptions':['','.sty'],
            'input':['','.tex','.ltx'],'include':['','.tex'],'subfile':['','.tex'],
            'includegraphics':GFX,'includepdf':['','.pdf'],'bibliography':['','.bib'],
            'addbibresource':['','.bib'],'bibliographystyle':['','.bst']}
CORE={'input','include','subfile','includegraphics','includepdf','addbibresource','bibliography','lstinputlisting','verbatiminput','inputminted'}
CREDENTIALS=re.compile(r'(?i)(?:[A-Z]:[\\/](?:users|projects)[\\/]|/(?:Users|home)/[^/]+/|(?:api[_ -]?key|password|access[_ -]?token)\s*[:=]\s*\S{6,})')


def uncomment(text):
    return '\n'.join(re.split(r'(?<!\\)%',line,maxsplit=1)[0] for line in text.splitlines())


def bib_path(folder,text):
    found=[]
    for m in re.finditer(r'\\(?:bibliography|addbibresource)\s*(?:\[[^\]]*\]\s*)?\{([^{}]+)\}',uncomment(text)):
        for v in m[1].split(','):
            name=v.strip().removeprefix('./')
            if not name.endswith('.bib'):
                name+='.bib'
            try:
                found.append(inside(folder,name))
            except ValueError:
                pass
    return next((p for p in found if p.is_file()),found[0] if found else folder/'library.bib')


@dataclass
class Files:
    names:set=field(default_factory=set)
    missing:set=field(default_factory=set)
    dynamic:set=field(default_factory=set)
    excluded:set=field(default_factory=set)
    personal:set=field(default_factory=set)
    graphic:set=field(default_factory=set)
    sources:dict=field(default_factory=dict)


def dependencies(pr, replacement=None):
    allowed={rel.as_posix():p for p,rel in pr.assets()}
    return _dependencies(allowed,replacement)


def template_assets(template):
    """Resolve literal references starting from the template, without scanning sibling files."""
    from project_io import PAPER_TYPES
    template=Path(template)
    if template.is_symlink() or template.suffix.lower()!='.tex' or not template.is_file():
        raise ValueError(tr('Check the .tex template.'))
    class Sources(dict):
        def __contains__(self,name):
            if super().__contains__(name):
                return True
            if name=='main.pdf' or Path(name).suffix.lower() not in PAPER_TYPES:
                return False
            try:
                file=inside(template.parent,name,allow_missing=False)
            except (ValueError, OSError):
                return False
            if file==template:
                return False
            self[name]=file
            return True
    allowed=Sources({'main.tex':template})
    used=_dependencies(allowed,None)
    return [(allowed[name],name) for name in sorted(used.names-{'main.tex'})]


def _dependencies(allowed,replacement):
    out=Files()
    pending=['main.tex']
    folders=['']
    while pending:
        name=pending.pop(0)
        if name in out.names or name not in allowed:
            continue
        out.names.add(name)
        p=allowed[name]
        if p.suffix.lower() not in SOURCE:
            continue
        raw=replacement if name=='main.tex' and replacement is not None else p.read_text('utf-8-sig',errors='replace')
        if CREDENTIALS.search(raw):
            out.personal.add(name)
        text=uncomment(raw)
        out.sources[name]=text
        parent=posixpath.dirname(name)
        for group in PATHS.findall(text):
            for item in re.findall(r'\{([^{}]+)\}',group):
                if item not in folders:
                    folders.append(item)
        requests=[(m['cmd'],m['name']) for m in REFERENCE.finditer(text)]
        requests.extend(('input',s) for s in re.findall(r'\\input[ \t]+([-.A-Za-z0-9_/]+)',text))
        requests.extend(('input',a+b) for a,b in re.findall(r'\\(?:sub)?import\{([^{}]+)\}\{([^{}]+)\}',text))
        requests.extend(('input',s) for s in re.findall(r'\btable\s*(?:\[[^\]]*\])?\s*\{([^{}]+\.(?:csv|dat|tsv))\}',text))
        for cmd,rawfile in requests:
            for file in rawfile.split(',') if cmd in ('usepackage','RequirePackage','bibliography') else [rawfile]:
                file=file.strip().strip('"')
                if not file or any(c in file for c in ('\\','#','$','{','}')):
                    if cmd in CORE:
                        out.dynamic.add(name+' → '+file)
                    continue
                bases=folders+([parent] if parent else []) if cmd=='includegraphics' else ['',parent]
                found=''
                for base in bases:
                    for ext in EXTENSIONS.get(cmd,['']):
                        candidate=posixpath.normpath(posixpath.join(base,file+ext))
                        if candidate in allowed:
                            found=candidate
                            break
                    if found:
                        break
                if found:
                    if cmd in ('includegraphics','includepdf') and Path(name).suffix.lower() not in ('.cls','.sty','.clo'):
                        out.graphic.add(found)
                    if found not in out.names:
                        pending.append(found)
                elif cmd in CORE:
                    out.missing.add(name+' → '+file)
    out.excluded=set(allowed)-out.names
    return out


def submission(pr, names=None, replacement=None):
    chosen=dependencies(pr,replacement).names if names is None else set(names)
    allowed={rel.as_posix():p for p,rel in pr.assets()}
    if not chosen.issubset(allowed) or 'main.tex' not in chosen:
        raise ValueError(tr('Could not find the manuscript or selected file.'))
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for name in sorted(chosen):
            safe_rel(name)
            if name=='main.tex' and replacement is not None:
                z.writestr(name,pr.encode(replacement))
            else:
                z.write(allowed[name],name)
    return stream.getvalue()
