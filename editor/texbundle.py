"""Generate the TeX support package from verified upstream byte ranges.

No manuscript, settings or data are read or uploaded. Files are pinned in the
source repository by offset, byte count and SHA-256.
"""
from __future__ import annotations
from i18n import tr
import concurrent.futures
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import time
import urllib.request
import zipfile

URL = 'https://relay.fullyjustified.net/default_bundle_v33.tar'
MIRROR = 'https://data1b.fullyjustified.net/tlextras-2022.0r0.tar'
KEY = 'bundles/hashes/https,58,,47,,47,relay.fullyjustified.net,47,default_bundle_v33.tar'


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def _fetch(resource, start=None, size=None):
    req = urllib.request.Request(resource,headers={'User-Agent':'easy-latex/3.0','Accept-Encoding':'identity'})
    if start is not None:
        req.add_header('Range',f'bytes={start}-{start+size-1}')
    with urllib.request.urlopen(req, timeout=55) as src:
        if start is not None:
            if src.status != 206 or not src.headers.get('Content-Range','').startswith(f'bytes {start}-'):
                raise ValueError(tr('The TeX server did not return the requested range.'))
            return src.read(size)
        return src.read(3_000_000)


def _chunks(manifest):
    block=[]
    for name,(pos,size,sha) in sorted(manifest['files'].items(),key=lambda v:v[1][0]):
        if Path(name).name!=name or '/' in name or '\\' in name or '..' in name:
            raise ValueError('Invalid TeX resource name')
        if block and (pos-(block[-1][1]+block[-1][2])>49152 or pos-block[0][1]>1048576):
            yield block
            block=[]
        block.append((name,pos,size,sha))
    if block:
        yield block


def _obtain(block, directory):
    if not block:
        return
    missing=[]
    for item in block:
        name,pos,size,sha=item
        dest=directory/name
        if not dest.is_file() or dest.stat().st_size!=size or checksum(dest.read_bytes())!=sha:
            missing.append(item)
    if not missing:
        return
    start=missing[0][1]
    end=missing[-1][1]+missing[-1][2]
    for attempt in range(4):
        try:
            data=_fetch((MIRROR,URL)[attempt%2],start,end-start)
            for name,pos,size,sha in missing:
                raw=data[pos-start:pos-start+size]
                if len(raw)!=size or checksum(raw)!=sha:
                    raise ValueError(tr('TeX hash mismatch ')+name)
                (directory/name).write_bytes(raw)
            return
        except (ValueError,OSError) as exc:
            if attempt==3:
                raise RuntimeError(tr('Download failed for {0} · {1}', missing[0][0], exc)) from exc
            time.sleep(0.4*(2**attempt))


def prepare(manifest_file: Path, archive: Path, progress=None):
    manifest=json.loads(manifest_file.read_text('utf-8'))
    work=archive.parent/'tex-downloads'/manifest['bundle']
    work.mkdir(parents=True,exist_ok=True)
    index=work.parent/(manifest['bundle']+'.index')
    if not index.exists() or checksum(index.read_bytes())!=manifest['index']:
        for address in (MIRROR, URL):
            try:
                with gzip.GzipFile(fileobj=io.BytesIO(_fetch(address+'.index.gz'))) as gf:
                    raw=gf.read(8_000_000)
                if checksum(raw)!=manifest['index']:
                    raise ValueError('Unexpected TeX index')
                index.write_bytes(raw)
                break
            except (OSError,EOFError,ValueError):
                if address==URL:
                    raise
    groups=list(_chunks(manifest))
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        tasks=[pool.submit(_obtain, g, work) for g in groups]
        for i,task in enumerate(concurrent.futures.as_completed(tasks),1):
            task.result()
            if progress:
                progress(i,len(tasks))
    prefix='bundles/data/'+manifest['bundle']
    with tempfile.TemporaryDirectory(dir=archive.parent) as folder:
        temp=Path(folder)/'resources.zip'
        with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            def store(name,contents):
                entry=zipfile.ZipInfo(name,(2000,1,1,0,0,0))
                entry.create_system=3
                entry.external_attr=0o100644<<16
                z.writestr(entry,contents,compress_type=zipfile.ZIP_DEFLATED,compresslevel=6)
            for name in sorted(manifest['files']):
                store(prefix+'/'+name,(work/name).read_bytes())
            store(prefix+'.index',index.read_bytes())
            store(KEY,manifest['bundle']+'\n')
        with temp.open('rb') as file:
            sha=hashlib.file_digest(file,'sha256').hexdigest()
        os.replace(temp,archive)
        archive.with_suffix('.sha256').write_text(sha+'\n','ascii')
    return archive


def verify_bundle(manifest_file: Path, archive: Path):
    manifest=json.loads(manifest_file.read_text('utf-8'))
    base='bundles/data/'+manifest['bundle']
    with zipfile.ZipFile(archive) as z:
        if len(z.infolist())!=len(manifest['files'])+2:
            raise ValueError('Unexpected files in TeX cache')
        if checksum(z.read(base+'.index'))!=manifest['index'] or z.read(KEY).decode().strip()!=manifest['bundle']:
            raise ValueError('Unexpected TeX bundle index')
        for name,(_,size,sha) in manifest['files'].items():
            path=base+'/'+name
            if z.getinfo(path).file_size!=size or checksum(z.read(path))!=sha:
                raise ValueError('Unexpected content in TeX package '+name)
