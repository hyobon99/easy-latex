"""macOS application discovery. Looking up a bundle never launches it."""
from i18n import tr
from pathlib import Path
import os, plistlib, re

def bundle(path):
    path=Path(path).expanduser()
    return next((p for p in (path,*path.parents) if p.name.lower().endswith('.app')),None)

def metadata(app):
    try:
        with (app/'Contents/Info.plist').open('rb') as f:
            data=plistlib.load(f)
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError,plistlib.InvalidFileException):return {}

def valid(name,value):
    if not value or name not in ('MATLAB','Zotero'):return None
    try:
        p=Path(os.path.expandvars(str(value).strip().strip('"'))).expanduser()
        if not p.is_absolute():return None
        app=bundle(p)
        if not app and p.exists():app=bundle(p.resolve(strict=True))
        if not app or not app.is_dir():return None
        if name=='MATLAB':
            exe=app/'bin/matlab'
            if not (app/'toolbox/matlab').is_dir():return None
        else:
            info=metadata(app)
            label=info.get('CFBundleExecutable','')
            bid=info.get('CFBundleIdentifier','')
            if not isinstance(label,str) or label.lower()!='zotero':return None
            if not isinstance(bid,str) or not bid.lower().startswith('org.zotero.'):return None
            exe=app/'Contents/MacOS'/label
        return exe if exe.is_file() and os.access(exe,os.X_OK) else None
    except (OSError,ValueError,RuntimeError):return None

def candidates(name,roots=None):
    folders=roots if roots is not None else (Path('/Applications'),Path.home()/'Applications')
    if name=='MATLAB':
        options=set()
        for root in folders:
            for directory in (root,root/'MathWorks',root/'MATLAB'):
                try:options.update(directory.glob('MATLAB*.app'))
                except OSError:pass
        for item in sorted(options,key=lambda p:(p.name.casefold(),str(p)),reverse=True):
            yield item
        if roots is None:
            for directory in os.environ.get('PATH','').split(os.pathsep):
                if Path(directory).is_absolute():yield Path(directory)/'matlab'
    elif name=='Zotero':
        for root in folders:yield root/'Zotero.app'

def version(name,exe):
    app=bundle(exe)
    if app and name=='MATLAB':
        m=re.search(r'R20\d\d[ab]',app.name,re.I)
        if m:return m.group(0)
    raw=metadata(app).get('CFBundleShortVersionString','') if app else ''
    if isinstance(raw,str) and re.fullmatch(r'[\w .+-]{1,30}',raw):return raw
    return tr('Installed')

def zotero_launch(exe,url=''):
    app=bundle(exe)
    if not app:raise ValueError(tr('Select Zotero.app again.'))
    args=['-a',str(app),url] if url and url.startswith('zotero://') else [str(app)]
    return '/usr/bin/open',args,str(app.parent)

def profile_root(home=None):
    return Path(home or Path.home())/'Library/Application Support/Zotero'
