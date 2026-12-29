"""Bundle upstream license notices without importing the target packages."""
from __future__ import annotations
import hashlib
from importlib import metadata
import json
from pathlib import Path
import re
import shutil
import sys
import platform
import sysconfig

ROOT=Path(__file__).resolve().parents[1]


def qt_notices(name,folder):
    # The macOS universal wheels may declare the license only in METADATA.
    # Always include the applicable texts from the matching upstream source.
    if name.casefold().replace('_','-') not in {'pyside6-essentials','shiboken6'}:
        return 0
    folder=folder/'qt-source-licenses'
    folder.mkdir(parents=True,exist_ok=True)
    files=['LGPLv3.txt','GPLv3.txt','Qt-GPL-exception-1.0.txt']
    for file in files:
        shutil.copyfile(ROOT/'licenses'/file,folder/file)
    return len(files)


def collect(dest):
    dest.mkdir(parents=True,exist_ok=True)
    lock=ROOT/('macos' if sys.platform=='darwin' else 'windows')/'requirements.lock'
    result={}
    packages=re.findall(r'(?m)^([\w.-]+)==(\S+)',lock.read_text('utf8'))
    for name,version in packages:
        d=metadata.distribution(name)
        if d.version!=version:raise ValueError(f'Unexpected {name} version')
        count=0
        folder=dest/name
        for record in d.files or ():
            rel=Path(str(record))
            if rel.is_absolute() or '..' in rel.parts:continue
            parts=[a.lower() for a in rel.parts]
            if not any(a in ('licenses','licences','license_files','copyright') or
                       a.startswith(('licence','license','copying','notice','copyright','authors.')) for a in parts):
                continue
            src=Path(d.locate_file(record))
            if not src.is_file() or src.suffix.lower() in ('.dll','.dylib','.pyc','.pyd','.so','.exe','.py','.h'):continue
            sub=Path(*rel.parts[1:]) if parts[0].endswith('.dist-info') else rel
            target=folder/sub
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(src,target)
            count+=1
        count+=qt_notices(name,folder)
        if count==0:raise RuntimeError('No upstream license file for '+name)
        result[name]=dict(version=d.version,license=d.metadata.get('License-Expression') or
                          (d.metadata.get('License') or 'See bundled notices').split('\n')[0][:200],
                          notices=count)
    python=Path(sys.base_prefix)/'LICENSE.txt'
    if not python.is_file():
        python=Path(sysconfig.get_path('stdlib'))/'LICENSE.txt'
    if not python.is_file():
        python=ROOT/'licenses'/('Python-3.'+str(sys.version_info.minor)+'.txt')
    if not python.is_file():raise RuntimeError('CPython LICENSE.txt was not found.')
    shutil.copyfile(python,dest/'CPython.txt')
    shutil.copyfile(lock,dest/'wheel-lock.txt')
    shutil.copyfile(ROOT/'tools/tectonic-0.17.0.json',dest/'native-engines.json')
    data={'python':platform.python_version(),'platform':platform.system(),'arch':platform.machine(),
          'packages':result,'tectonic':'0.17.0','tex_manifest_sha256':
          hashlib.sha256((ROOT/'resources/tex-v33.json').read_bytes()).hexdigest()}
    (dest/'COMPONENTS.json').write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n','utf-8')
    return data
