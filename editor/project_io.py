"""Read old RS projects and regular LaTeX trees without moving the user's files."""
from __future__ import annotations
from i18n import tr
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import unicodedata
import zipfile

from host import safe_component

PAPER_TYPES = set(('.tex .bib .bibtex .cls .clo .sty .bst .bbl .bbx .cbx .lbx .pdf .png .jpg .jpeg .eps '
                   '.otf .ttf .csv .dat .tsv .txt .tikz .pgf .def .cfg .ldf .fd .bst .ist .gls .ins .svg '
                   '.mps .tikzstyles .ltx .tocstyle .clo .map .enc .tfm .pfb .dtx .btx .code .md .json .tif .tiff .webp').split())
PLOT_TYPES = set(('.py .m .mlx .fig .json .pdf .csv .tsv .txt .dat .npy .npz .mat .xlsx .xls .ods .md '
                  '.png .jpg .jpeg .h5 .hdf5 .parquet .bin .yaml .yml .tif .tiff .eps .svg .ipynb .feather .pkl .rds .sav .asc').split())
METADATA = {'links.json','rsstudio.json','README.md','results.json','evidence.json','reviews.json','lab.json',
            'journal.json','analysis.json','response.md','tracked-edits.json'}
DENY = set(('.exe .dll .sys .com .scr .vbs .bat .cmd .ps1 .sh .command .pyd .pyc .pyo .jar .lnk .url .desktop '
            '.hta .reg .so .dylib .app .dmg .key .pem .pfx .p12 .env .sqlite .sqlite3 .db .passwd .crt .cer').split())
LIMIT_FILES = 25000
LIMIT_BYTES = 8 * 1024**3


def safe_rel(name):
    if not isinstance(name,str) or not name or '\\' in name or name.startswith('/'):
        raise ValueError(tr('Invalid relative path.'))
    if any(not safe_component(t) for t in name.split('/')):
        raise ValueError(tr('This path cannot be processed safely. ')+name[:90])
    return PurePosixPath(name)


def inside(folder, rel, *, allow_missing=True):
    """Resolve a user-selected relative path, rejecting links through project components."""
    folder=Path(folder)
    if folder.is_symlink():
        raise ValueError(tr('Linked folders cannot be used.'))
    target=folder
    for part in safe_rel(str(rel)).parts:
        target=target/part
        if target.is_symlink() or getattr(target,'is_junction',lambda:False)():
            raise ValueError(tr('Path contains a symbolic link. ')+str(rel))
    if not target.resolve().is_relative_to(folder.resolve()):
        raise ValueError(tr('Path is outside the project.'))
    if not allow_missing and not target.is_file():
        raise FileNotFoundError(str(rel))
    return target


def _hidden(rel):
    return any(x.startswith('.') or x in ('__MACOSX','__pycache__','.session') for x in rel.parts)


def _allowed(rel):
    if _hidden(rel) or rel.suffix.lower() in DENY:
        return False
    if rel.as_posix() in METADATA:
        return True
    if len(rel.parts)<2:
        return False
    if rel.parts[0]=='paper':
        return rel.suffix.lower() in PAPER_TYPES and rel.as_posix()!='paper/main.pdf'
    if rel.parts[0]=='plots' and 'inbox' not in rel.parts:
        return rel.parts[1]=='data' or rel.suffix.lower() in PLOT_TYPES
    if rel.parts[0]=='team':
        return rel.suffix.lower() in ('.json','.md','.txt','.csv')
    return False


def on_disk_files(base):
    base=Path(base).resolve()
    for p in sorted(base.rglob('*')):
        rel=p.relative_to(base)
        if not p.is_file() or p.is_symlink() or _hidden(rel) or not p.resolve().is_relative_to(base):
            continue
        yield p,rel.as_posix()


def project_files(pr):
    for name in sorted(METADATA):
        p=pr.base/name
        if p.is_file() and not p.is_symlink():
            yield p,name
    for tag in ('paper','plots','team'):
        folder=pr.base/tag
        if folder.is_symlink() or not folder.resolve().is_relative_to(pr.base.resolve()):
            continue
        if not folder.is_dir():
            continue
        for p,name in on_disk_files(folder):
            rel=PurePosixPath(tag,name)
            if _allowed(rel):
                yield p,rel.as_posix()


def file_hash(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def _write(z, path, name):
    info=zipfile.ZipInfo(name)
    info.compress_type=zipfile.ZIP_STORED if path.suffix.lower() in ('.npz','.xlsx','.jpg','.png','.zip','.pdf') else zipfile.ZIP_DEFLATED
    h=hashlib.sha256()
    with path.open('rb') as src,z.open(info,'w',force_zip64=path.stat().st_size>=2**31-1) as dst:
        while block:=src.read(1024*1024):
            dst.write(block)
            h.update(block)
    return h.hexdigest()


def archive(pr, target=None, title='', note='', exclude=()):
    """Write a portable archive. Stream large experiments directly to disk."""
    sink=io.BytesIO() if target is None else target
    from version import VERSION
    from datetime import datetime
    import platform
    manifest={'version':3,'title':title,'note':note,'files':{},
              'created':datetime.now().astimezone().isoformat(timespec='seconds'),
              'runtime':{'application':VERSION,'python':platform.python_version(),
                         'platform':platform.system(),'architecture':platform.machine()}}
    try:
        import numpy,matplotlib
        manifest['runtime'].update(numpy=numpy.__version__,matplotlib=matplotlib.__version__)
    except ImportError:
        pass
    with zipfile.ZipFile(sink,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        count=0
        size=0
        for path,name in project_files(pr):
            if name in exclude:
                continue
            count+=1
            size+=path.stat().st_size
            if count>=LIMIT_FILES or size>LIMIT_BYTES-8*1024**2:
                raise ValueError(tr('Copy to a folder. ZIP limits are 8 GiB and 25,000 files.'))
            safe_rel(name)
            before=path.stat()
            manifest['files'][name]=_write(z,path,name)
            after=path.stat()
            if (before.st_mtime_ns,before.st_size)!=(after.st_mtime_ns,after.st_size):
                raise ValueError(name+tr(' changed during copying. Retry after other apps finish saving.'))
        if 'paper/main.tex' not in manifest['files']:
            raise ValueError(tr('A project needs a manuscript to be saved.'))
        z.writestr('rs-manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2))
    return sink.getvalue() if target is None else manifest


def write_archive(pr, target, **kwargs):
    target=Path(target)
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent,prefix='.rs-write-') as tmp:
        candidate=Path(tmp)/'project.zip'
        manifest=archive(pr,candidate,**kwargs)
        os.replace(candidate,target)
    return manifest


def unique_name(folder,label):
    proposed=folder/label
    i=1
    while proposed.exists() or proposed.is_symlink():
        i+=1
        proposed=folder/f'{label}_{i}'
    return proposed


def _master(items, explicit=None):
    """Choose one main document without flattening included chapters or images."""
    if explicit and explicit in items:
        return explicit
    tex=[n for n in items if n.lower().endswith('.tex')]
    main=[n for n in tex if PurePosixPath(n).name.lower()=='main.tex']
    if main:
        depth=min(n.count('/') for n in main)
        shallow=[n for n in main if n.count('/')==depth]
        if len(shallow)==1:
            return shallow[0]
    if len(tex)==1:
        return tex[0]
    candidates=[n for n in tex if re.search(rb'(?m)^[ \t]*\\documentclass\b',items[n]('peek'))]
    if len(candidates)==1:
        return candidates[0]
    raise ValueError(tr('Cannot determine the main manuscript. Choose the main .tex file directly.'))


def _copy(items, folder, label, explicit=None):
    folder=Path(folder).resolve()
    if not safe_component(label):
        label='Manuscript'
    target=unique_name(folder,label)
    native=[n for n in items if n=='paper/main.tex' or n.endswith('/paper/main.tex')]
    if 'paper/main.tex' in native and 'rs-manifest.json' in items:
        native=['paper/main.tex']
    if len(native)==1 and (not explicit or explicit==native[0]):
        prefix=native[0][:-len('paper/main.tex')]
        master=native[0]
        rs=True
    else:
        master=_master(items,explicit)
        prefix=master[:-len(PurePosixPath(master).name)]
        rs=False
    has_recipes=any(n.startswith((prefix+'plots/Python/',prefix+'plots/MATLAB/')) for n in items)
    with tempfile.TemporaryDirectory(dir=folder,prefix='.rs-import-') as temp:
        root=Path(temp)/'project'
        root.mkdir()
        written=set()
        for name,read in items.items():
            if not name.startswith(prefix):
                continue
            short=name[len(prefix):]
            if not short or short=='rs-manifest.json':
                continue
            if not rs:
                if name==master:
                    short='paper/main.tex'
                elif (has_recipes and short.startswith('plots/')) or short in METADATA:
                    pass
                else:
                    short='paper/'+short
            rel=safe_rel(short)
            if not _allowed(rel):
                continue
            key=unicodedata.normalize('NFC',short).casefold()
            if key in written:
                raise ValueError(tr('Possible filename conflict on another operating system. ')+short)
            written.add(key)
            dst=root.joinpath(*rel.parts)
            dst.parent.mkdir(exist_ok=True,parents=True)
            with read('open') as source,dst.open('xb') as stream:
                shutil.copyfileobj(source,stream)
        if not (root/'paper/main.tex').is_file():
            raise ValueError(tr('Cannot read the manuscript.'))
        if rs and prefix+'rs-manifest.json' in items:
            with items[prefix+'rs-manifest.json']('open') as src:
                meta=json.loads(src.read(8*1024**2))
            expected=meta['files']
            actual={n:file_hash(p) for p,n in on_disk_files(root)}
            # Some macOS volumes return decomposed Unicode names.
            def normalized(files):
                return {unicodedata.normalize('NFC',k):v for k,v in files.items()}
            if (not isinstance(expected,dict) or len(actual)!=len(expected)
                    or normalized(actual)!=normalized(expected)):
                raise ValueError(tr('Project ZIP file list or hashes do not match. Check the original archive.'))
        if not rs and not (root/'rsstudio.json').exists():
            (root/'rsstudio.json').write_text(json.dumps({'version':3,'original_main':PurePosixPath(master).name}),'utf-8')
        root.rename(target)
    return target


def import_zip(archive_path, folder):
    archive_path=Path(archive_path)
    with zipfile.ZipFile(archive_path) as z:
        records=[m for m in z.infolist() if not m.is_dir()]
        if len(records)>LIMIT_FILES or sum(m.file_size for m in records)>LIMIT_BYTES:
            raise ValueError(tr('Open large projects as folders.'))
        items={}
        for item in records:
            name=item.filename
            rel=safe_rel(name)
            if stat.S_ISLNK(item.external_attr>>16):
                raise ValueError(tr('The project ZIP contains a symbolic link.'))
            if _hidden(rel):
                continue
            if name in items:
                raise ValueError(tr('Duplicate filename. ')+name)
            def get(mode, entry=item):
                if mode=='open':
                    return z.open(entry)
                with z.open(entry) as stream:
                    return stream.read(65536)
            items[name]=get
        return _copy(items,folder,archive_path.stem)


def import_latex(path,folder):
    path=Path(path).resolve()
    base=path.parent if path.is_file() else path
    items={}
    if path.is_file():
        # A single .tex file often lives beside unrelated PDFs in a downloads folder.
        # Resolve its dependencies without walking that entire folder.
        from paper_files import template_assets
        sources=[(path,path.name),*template_assets(path)]
    else:
        sources=on_disk_files(base)
    for file,name in sources:
        rel=safe_rel(name)
        if _hidden(rel) or (file.suffix.lower() not in PAPER_TYPES and not _allowed(rel)):
            continue
        def get(mode, f=file):
            if mode=='open':
                return f.open('rb')
            with f.open('rb') as stream:
                return stream.read(65536)
        items[name]=get
    return _copy(items,folder,(path.stem if path.is_file() else base.name)+'_RS',path.name if path.is_file() else None)
