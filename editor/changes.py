"""Guarded edits used by panels that update several project files at once."""
from __future__ import annotations
from i18n import tr
from datetime import datetime
from pathlib import Path
import json
import io
import zipfile

from project_io import inside
from workspace import Conflict,atomic


def raw(path):
    return path.read_bytes() if path.is_file() else None


def encode(s,previous):
    if not previous:
        return s.encode('utf8')
    if previous.decode('utf-8-sig').replace('\r\n','\n')==s:
        return previous
    return s.replace('\n','\r\n' if b'\r\n' in previous else '\n').encode(
        'utf-8-sig' if previous.startswith(b'\xef\xbb\xbf') else 'utf8')


def update(pr,files,expected=None,name='edit'):
    """Back up old contents, reject external changes and roll back partial commits."""
    names={p:Path(p).relative_to(pr.base).as_posix() for p in files}
    for p,n in names.items():
        inside(pr.base,n)
        if p.is_dir():
            raise ValueError(n+tr(' is a folder.'))
    before={p:raw(p) for p in names}
    for p,v in (expected or {}).items():
        if (before[p] if p in before else raw(p))!=v:
            raise Conflict(p.name+tr(' was changed externally. Reopen this window.'))
    changed=[p for p in files if before[p]!=files[p]]
    if not changed:
        return None
    mem=io.BytesIO()
    with zipfile.ZipFile(mem,'w',zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        z.writestr('created.json',json.dumps([names[p] for p in changed if before[p] is None]))
        for p in changed:
            if before[p] is not None:
                z.writestr('before/'+names[p],before[p])
    history=inside(pr.base,'.session/edits/'+datetime.now().strftime('%Y%m%d-%H%M%S-%f-')+name+'.zip')
    atomic(history,mem.getvalue())
    written=[]
    try:
        for p in changed:
            if raw(p)!=before[p]:
                raise Conflict(names[p]+tr(' changed externally. Action cancelled.'))
            if files[p] is None:
                p.unlink(missing_ok=True)
            else:
                atomic(p,files[p])
            written.append(p)
    except Exception:
        for p in reversed(written):
            if before[p] is None:
                p.unlink(missing_ok=True)
            else:
                atomic(p,before[p])
        raise
    return history


def insert_before_end(text,block):
    from paper_files import uncomment
    import re
    m=re.search(r'(?m)^\s*\\(?:begin\{thebibliography\}|bibliography\{|printbibliography|end\{document\})',uncomment(text))
    if not m:
        raise ValueError(tr('Could not find the end of the body. Check main.tex.'))
    row=uncomment(text).count('\n',0,m.start())
    lines=text.splitlines(keepends=True)
    return ''.join(lines[:row]).rstrip()+'\n\n'+block.strip()+'\n\n'+''.join(lines[row:]).lstrip('\n')
