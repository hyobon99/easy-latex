"""Content-based links between raw inputs, recipes, figures and approved values."""
from __future__ import annotations
from i18n import tr
import hashlib
import json
import os
from pathlib import Path
import re
import time

from project_io import file_hash, inside, on_disk_files, safe_rel
from workspace import atomic, read_text, Conflict

DATA_SUFFIXES = ('.csv','.tsv','.txt','.dat','.npy','.npz','.mat','.xlsx','.h5','.hdf5','.png','.jpg','.jpeg','.tif','.bin')
_DIGEST_CACHE={}


def load(path, default=None):
    if not path.exists():
        return {} if default is None else default
    if path.is_symlink() or path.stat().st_size>16*1024**2:
        raise ValueError(tr('Check the settings file. ')+path.name)
    try:
        data=json.loads(path.read_text('utf-8-sig'))
    except (OSError,ValueError) as exc:
        raise ValueError(path.name+tr(' could not be read.')) from exc
    if not isinstance(data,dict):
        raise ValueError(path.name+tr(' has an invalid format.'))
    return data


def dump(data):
    return (json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode('utf-8')


def store(path,data):
    if path.is_symlink():
        raise ValueError(tr('The settings file is a link.'))
    atomic(path,dump(data))


def signature(path, refresh=False):
    if not path.is_file() or path.is_symlink():
        return None
    s=path.stat()
    ident=(s.st_mtime_ns,s.st_ctime_ns,s.st_size,getattr(s,'st_ino',0))
    if not refresh and path in _DIGEST_CACHE and _DIGEST_CACHE[path][0]==ident:
        return _DIGEST_CACHE[path][1]
    value=file_hash(path)
    if len(_DIGEST_CACHE)>6000:
        _DIGEST_CACHE.clear()
    _DIGEST_CACHE[path]=(ident,value)
    return value


def data_files(pr):
    folder=inside(pr.base,'plots/data')
    return {name:p for p,name in on_disk_files(folder)} if folder.is_dir() else {}


def input_names(pr,key, meta=None, files=None):
    meta=meta if meta is not None else load(pr.base/'analysis.json')
    manual=meta.get('inputs',{}).get(key)
    if isinstance(manual,list):
        return sorted(set(safe_rel(i).as_posix() for i in manual))
    info=load(pr.base/'rsstudio.json').get('figures',{}).get(key,[])
    data=files if files is not None else data_files(pr)
    desc=json.dumps(info,ensure_ascii=False)
    text='\n'.join(read_text(inside(pr.base,'plots/'+lang+'/'+key+ext)) for lang,ext in
                   [('Python','.py'),('MATLAB','.m')])
    likely={name for name in data if name in desc or Path(name).name in text or
            Path(name).stem.casefold()==key.casefold() or Path(name).stem.casefold().startswith(key.casefold()+'_')}
    # Existing 2.x descriptions are useful hints even when a data file was removed.
    for name in re.findall(r'[\w.-]+\.(?:csv|tsv|xlsx|mat|npz|npy|dat|png|jpg)\b',desc,re.I):
        if not any(Path(f).name==name for f in likely):
            likely.add(name)
    if not likely and re.search(r'\b(?:readtable|readmatrix|loadtxt|genfromtxt|read_csv|read_excel)\s*\(',text):
        likely=set(data)
    return sorted(likely)


def inputs(pr,key,refresh=False,meta=None,files=None):
    return {name:signature(inside(pr.base,'plots/data/'+name),refresh)
            for name in input_names(pr,key,meta,files)}


def set_inputs(pr,key,names):
    target=pr.base/'analysis.json'
    meta=load(target)
    if names is None:
        meta.setdefault('inputs',{}).pop(key,None)
    else:
        meta.setdefault('inputs',{})[key]=sorted({safe_rel(s).as_posix() for s in names})
    store(target,meta)


def figure_record(pr,key,refresh=False,meta=None,files=None):
    entries={'data/'+n:h for n,h in inputs(pr,key,refresh,meta,files).items()}
    for rel in ['plots/Python/'+key+'.py','plots/MATLAB/'+key+'.m',
                'plots/settings/'+key+'.json','paper/'+key+'.pdf','plots/MATLAB/'+key+'.fig']:
        p=inside(pr.base,rel)
        if p.is_file():
            entries[rel]=signature(p,refresh)
    return entries


def remember_figure(pr,key,engine='manual'):
    path=pr.base/'analysis.json'
    meta=load(path)
    meta.setdefault('figures',{})[key]={
        'files':figure_record(pr,key,True,meta),'engine':engine,
        'recorded':time.strftime('%Y-%m-%dT%H:%M:%S%z')}
    store(path,meta)


def figure_changes(pr,refresh=False):
    from figtools import catalog
    meta=load(pr.base/'analysis.json')
    session=pr.state/'initial-figures.json'
    baseline=load(session)
    data=data_files(pr)
    result={}
    changed=False
    figures=catalog(pr)
    for key in list(dict.fromkeys([*figures,*meta.get('figures',{}),*baseline])):
        if not re.fullmatch(r'[a-zA-Z0-9][\w.-]{0,95}',key):
            continue
        current=figure_record(pr,key,refresh,meta,data)
        stored=meta.get('figures',{}).get(key,{})
        if key not in baseline:
            baseline[key]=current
            changed=True
        previous=stored.get('files',baseline[key])
        delta=sorted(n for n in set(current)|set(previous) if n not in current or
                     current.get(n) is None or current.get(n)!=previous.get(n))
        if 'paper/'+key+'.pdf' not in current:
            delta.append('paper/'+key+'.pdf')
        result[key]=dict(changes=sorted(set(delta)),verified=bool(stored) and not delta,
                         source=stored.get('engine',''),files=current,
                         recorded=stored.get('recorded',''))
    if changed:
        store(session,baseline)
    return result


def tree_stamp(pr):
    folders=['plots/data','plots/Python','plots/MATLAB','plots/settings']
    values=[]
    for sub in folders:
        root=inside(pr.base,sub)
        if root.exists():
            for p,name in on_disk_files(root):
                stat=p.stat()
                values.append((sub+'/'+name,stat.st_size,stat.st_mtime_ns))
    for p in sorted(pr.paper.glob('*.pdf')):
        if p!=pr.pdf and p.is_file() and not p.is_symlink():
            stat=p.stat()
            values.append(('paper/'+p.name,stat.st_size,stat.st_mtime_ns))
    for sub in ('results.json','analysis.json','rsstudio.json','paper/rs-values.tex'):
        p=inside(pr.base,sub)
        if p.is_file():
            stat=p.stat()
            values.append((sub,stat.st_size,stat.st_mtime_ns))
    return tuple(values)


def trust_file(pr):
    import host
    return host.STATE/'trust'/ (hashlib.sha256(str(pr.base.resolve()).encode('utf8')).hexdigest()+'.json')


def recipe_hashes(pr):
    parts={}
    for sub in ('plots/Python','plots/MATLAB'):
        root=inside(pr.base,sub)
        if not root.is_dir():
            continue
        for p,name in on_disk_files(root):
            if p.suffix.casefold() in ('.py','.m','.fig','.mlx','.pyd','.dll','.so','.dylib','.mexw64','.mexmaca64'):
                parts[sub+'/'+name]=signature(p)
    return parts


def is_trusted(pr):
    try:
        return load(trust_file(pr)).get('scripts')==recipe_hashes(pr)
    except (ValueError,OSError):
        return False


def set_trust(pr,allowed):
    location=trust_file(pr)
    if allowed:
        store(location,{'scripts':recipe_hashes(pr)})
    else:
        location.unlink(missing_ok=True)


def confirm_run(parent,pr,what,unsaved=False):
    if not unsaved and is_trusted(pr):
        return True
    from PySide6.QtWidgets import QMessageBox
    dialog=QMessageBox(parent)
    dialog.setWindowTitle(tr('Confirm figure code execution'))
    dialog.setIcon(QMessageBox.Warning)
    dialog.setText(tr('Run code from this project?'))
    dialog.setInformativeText(str(what)+'\n'+str(pr.base)+tr('\n\nCode can access files and the network with your user permissions. Check its author and contents.'))
    once=dialog.addButton(tr('Run once'),QMessageBox.AcceptRole)
    always=dialog.addButton(tr('Trust current code'),QMessageBox.ActionRole)
    if unsaved:always.hide()
    no=dialog.addButton(tr('Cancel'),QMessageBox.RejectRole)
    dialog.setDefaultButton(no)
    dialog.exec()
    if dialog.clickedButton()==always:
        set_trust(pr,True)
        return True
    return dialog.clickedButton()==once
