"""Make an upload-ready source ZIP using a reviewed, explicit file list."""
from __future__ import annotations
import argparse
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import sys
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'editor'))
from version import VERSION

ROOTS={'editor','starter','resources','docs','licenses','tools','tests','macos','windows','.github'}
ROOT_FILES={'.gitignore','.gitattributes','README.md','LICENSE','SECURITY.md','CONTRIBUTING.md',
            'CHANGELOG.md','THIRD_PARTY.md','guide.md','run.py','requirements.txt'}
BINARY={'.pdf','.png','.ico'}
IGNORE={'.git','.build','dist','.session','__pycache__','.venv','node_modules'}
INDEX='tools/public-files.txt'


def file_list(root=ROOT):
    lines=(root/INDEX).read_text('utf-8').splitlines()
    names=[x for x in lines if x and not x.startswith('#')]
    keys=set()
    for name in names:
        rel=PurePosixPath(name)
        if (not re.fullmatch(r'[a-zA-Z0-9_./-]+',name) or rel.is_absolute() or '..' in rel.parts
                or rel.as_posix()!=name or set(rel.parts)&IGNORE or name.casefold() in keys):
            raise ValueError(f'Invalid source path: {name!r}')
        if name not in ROOT_FILES and (len(rel.parts)<2 or rel.parts[0] not in ROOTS):
            raise ValueError('File outside the public application tree: '+name)
        file=root/name
        if (not file.is_file() or file.is_symlink() or not file.resolve().is_relative_to(root.resolve())
                or any(p.is_symlink() or getattr(p,'is_junction',lambda:False)()
                       for p in file.parents if p!=root and p.is_relative_to(root))):
            raise ValueError('Missing file or unexpected link: '+name)
        keys.add(name.casefold())
    if not (ROOT_FILES|{INDEX,'macos/build.command','windows/build.cmd'}).issubset(names):
        raise ValueError('Required source files missing in '+INDEX)
    return sorted(names)


def contents(path):
    if path.suffix.lower() in BINARY:
        return path.read_bytes()
    text=path.read_text('utf-8-sig')
    if path.suffix.lower() in {'.ps1','.cmd'}:
        text=text.replace('\n','\r\n')
    return text.encode('utf8')


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def package(output,root=ROOT):
    names=file_list(root)
    output.mkdir(parents=True,exist_ok=True)
    target=output/f'easy-latex_{VERSION}_Source.zip'
    with tempfile.TemporaryDirectory(dir=output) as folder:
        tmp=Path(folder)/target.name
        with zipfile.ZipFile(tmp,'w') as z:
            for name in names:
                entry=zipfile.ZipInfo('easy-latex/'+name,(2000,1,1,0,0,0))
                entry.create_system=3
                entry.external_attr=(0o100755 if name=='macos/build.command' else 0o100644)<<16
                z.writestr(entry,contents(root/name),compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
        with zipfile.ZipFile(tmp) as z:
            if z.testzip() or z.namelist()!=['easy-latex/'+name for name in names]:
                raise ValueError('Archive verification failed')
            for name in names:
                if z.read('easy-latex/'+name)!=contents(root/name):
                    raise ValueError('File changed during packaging: '+name)
        digest=sha(tmp)
        if target.exists():
            if target.is_symlink() or sha(target)!=digest:
                raise FileExistsError('Another source archive exists. Choose a separate --output folder or increment VERSION.')
        else:
            os.replace(tmp,target)
    target.with_suffix('.zip.sha256').write_text(digest+'  '+target.name+'\n',encoding='ascii',newline='\n')
    print(f'{len(names)} source files, {target.stat().st_size:,} bytes')
    print(target)
    print('SHA-256',digest)
    return target


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'dist')
    package(parser.parse_args().output.resolve())
