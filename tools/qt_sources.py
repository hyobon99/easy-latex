"""Optionally stage the upstream Qt source archives alongside locally distributed binaries."""
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import time
from urllib.request import Request,urlopen

ROOT=Path(__file__).resolve().parents[1]
MANIFEST=ROOT/'tools/qt-sources.json'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def download(target,desc):
    url=desc['url']
    name=url.rsplit('/',1)[-1]
    if not url.startswith('https://download.qt.io/') or not re.fullmatch(r'[a-z-]+-everywhere-src-[0-9.]+\.tar\.xz',name):
        raise ValueError('Unexpected archive '+name)
    path=target/name
    expected=desc['sha256']
    if path.exists():
        if path.is_symlink() or digest(path)!=expected:
            raise ValueError(f'An existing file does not match the upstream hash. Check {path}.')
        return path
    with tempfile.TemporaryDirectory(dir=target) as work:
        tmp=Path(work)/'download'
        for i in range(3):
            try:
                with urlopen(Request(url,headers={'User-Agent':'easy-latex-source-kit/3.0'}),timeout=90) as source:
                    with tmp.open('wb') as stream:
                        shutil.copyfileobj(source,stream,1024**2)
                if digest(tmp)!=expected:
                    raise ValueError('File checksum mismatch')
                if path.exists():raise FileExistsError(str(path))
                tmp.rename(path)
                break
            except (OSError,ValueError) as exc:
                if i==2:raise RuntimeError(f'Failed to retrieve {url}. Expected SHA-256 {expected}') from exc
                time.sleep(2**i)
    print('Verified',name,flush=True)
    return path


def stage(target):
    target.mkdir(parents=True,exist_ok=True)
    manifest=json.loads(MANIFEST.read_text('utf8'))
    with ThreadPoolExecutor(max_workers=3) as pool:
        files=list(pool.map(lambda desc:download(target,desc),manifest.values()))
    (target/'SHA256SUMS').write_text(''.join(f'{digest(path)}  {path.name}\n' for path in files),encoding='ascii',newline='\n')
    for src in [MANIFEST,ROOT/'THIRD_PARTY.md',ROOT/'licenses/LGPLv3.txt',ROOT/'licenses/GPLv3.txt']:
        if (target/src.name).resolve()!=src.resolve():
            shutil.copyfile(src,target/src.name)
    print('Qt source archives',target)
    print('Review the actual modules in each build. This kit covers the listed upstream Qt components only.')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,default=ROOT/'dist/qt-sources-6.11.3')
    stage(p.parse_args().output.resolve())
