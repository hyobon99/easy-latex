"""Detect optional desktop applications without starting them or reading any account."""
from __future__ import annotations
from i18n import tr
from pathlib import Path
import os,re,json,configparser
import host,mac_desktop
if host.WINDOWS:
    import winreg
from workspace import atomic

STATE=host.STATE
CONFIG=STATE/'programs.json'
PROGRAMS=('MATLAB','Zotero')
LABELS={'MATLAB':'MATLAB_R20xx*.app','Zotero':'Zotero.app'} if host.MAC else {'MATLAB':'matlab.exe','Zotero':'zotero.exe'}

def preferences():
    try:
        info=json.loads(CONFIG.read_text('utf-8'))
        if not isinstance(info,dict):return {}
        return {k:info[k] for k in PROGRAMS if isinstance(info.get(k),str) and info[k]}
    except (OSError,ValueError):return {}

def save_settings(data):
    clean={}
    for name in PROGRAMS:
        val=data.get(name,'')
        if val=='off':clean[name]=val
        elif val:
            p=valid_program(name,val)
            if not p:raise ValueError(tr('Select {1} in the {0} installation folder.',name,LABELS[name]))
            clean[name]=str(p)
    atomic(CONFIG,(json.dumps(clean,ensure_ascii=False,indent=2)+'\n').encode('utf8'))

def valid_program(name,path):
    """Reject stale registrations and executables placed next to the manuscript."""
    if host.MAC:return mac_desktop.valid(name,path)
    if not host.WINDOWS or not path or name not in PROGRAMS:return None
    try:
        p=Path(os.path.expandvars(str(path).strip().strip('"')))
        if not p.is_absolute() or str(p).startswith('\\\\') or p.name.lower()!=LABELS[name] or not p.is_file():return None
        p=p.resolve(strict=True)
        if p.name.lower()!=LABELS[name]:return None
        if name=='MATLAB':
            if p.parent.name.lower()=='win64':
                p=p.parent.parent/'matlab.exe'
            base=p.parent.parent
            if p.parent.name.lower()!='bin' or not p.is_file():return None
            if not (base/'toolbox/matlab').is_dir() or not (base/'bin/win64/MATLAB.exe').is_file():return None
        else:
            if not any(x.is_file() for x in (p.parent/'app/application.ini',p.parent/'application.ini',p.parent/'zotero.jar')):return None
        return p
    except (OSError,ValueError,RuntimeError):return None

def regvalues(key,field='',children=False):
    for hive in [winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE]:
        for view in [winreg.KEY_WOW64_64KEY,winreg.KEY_WOW64_32KEY]:
            try:
                with winreg.OpenKey(hive,key,0,winreg.KEY_READ|view) as k:
                    if children:
                        names=[winreg.EnumKey(k,i) for i in range(winreg.QueryInfoKey(k)[0])]
                        for n in sorted(names,reverse=True):
                            try:
                                with winreg.OpenKey(k,n,0,winreg.KEY_READ|view) as sub:
                                    yield winreg.QueryValueEx(sub,field)[0]
                            except OSError:continue
                    else:yield winreg.QueryValueEx(k,field)[0]
            except OSError:pass

def candidates(name):
    if host.MAC:
        yield from mac_desktop.candidates(name)
        return
    if not host.WINDOWS:return
    exe=LABELS[name]
    yield from regvalues(r'Software\Microsoft\Windows\CurrentVersion\App Paths'+'\\'+exe)
    if name=='MATLAB':
        for s in regvalues(r'Software\MathWorks\MATLAB','MATLABROOT',True):
            if isinstance(s,str):yield Path(s)/'bin'/exe
    else:
        for s in regvalues(r'Software\Classes\zotero\shell\open\command'):
            if not isinstance(s,str):continue
            m=re.match(r'^\s*"?([^"]+?zotero\.exe)"?(?:\s|$)',s,re.I)
            if m:yield m[1]
    # Only absolute directories. Do not search the process working directory.
    for dirname in os.environ.get('PATH','').split(os.pathsep):
        p=Path(dirname.strip().strip('"'))
        if p.is_absolute() and not str(p).startswith('\\\\') and (name=='Zotero' or p.name.lower() in ('bin','win64')):
            yield p/exe
    common=[Path(os.environ.get(k) or default) for k,default in [
        ('ProgramFiles','C:/Program Files'),('ProgramFiles(x86)','C:/Program Files (x86)')]]
    common+=[STATE.parent/'Programs',Path('D:/'),Path('C:/')]
    for base in common:
        if name=='Zotero':
            yield base/name/exe
        else:
            try:
                for p in sorted((base/name).glob('R*/bin/matlab.exe'),reverse=True):yield p
            except OSError:pass

def detect(name,selected=None):
    if os.getenv('RS_STUDIO_NO_'+name.upper())=='1':return None
    if selected is None:selected=preferences().get(name,'')
    if selected=='off':return None
    if selected:return valid_program(name,selected)
    seen=set()
    for raw in candidates(name):
        if not isinstance(raw,(str,Path)) or not raw:continue
        key=str(raw).casefold()
        if key in seen:continue
        seen.add(key)
        p=valid_program(name,raw)
        if p:return p
    return None

def matlab_path():return detect('MATLAB')
def zotero_path():return detect('Zotero')

def ini(path):
    doc=configparser.ConfigParser(interpolation=None,strict=False)
    try:doc.read(str(path),encoding='utf-8-sig')
    except (OSError,ValueError,configparser.Error):return configparser.ConfigParser()
    return doc

def version(name,program):
    if not program:return ''
    if host.MAC:return mac_desktop.version(name,program)
    if name=='MATLAB':
        base=program.parent.parent
        if re.fullmatch(r'R\d{4}[ab]',base.name,re.I):return base.name
        try:
            s=(base/'VersionInfo.xml').read_text('utf8',errors='ignore')[:5000]
            v=re.search(r'\bR20\d\d[ab]\b',s)
            if v:return v[0]
        except OSError:pass
    else:
        for conf in [program.parent/'app/application.ini',program.parent/'application.ini']:
            v=ini(conf).get('App','Version',fallback='')
            if re.fullmatch(r'[0-9][\w.-]{0,18}',v):return v
    return tr('Installed')

def active_profile(root=None):
    if root is None:root=mac_desktop.profile_root() if host.MAC else Path(os.environ.get('APPDATA') or Path.home()/'AppData/Roaming')/'Zotero/Zotero'
    config=ini(root/'profiles.ini')
    names=[k for k in config.sections() if k.startswith('Profile')]
    for name in sorted(names,key=lambda k:config[k].get('Default')!='1'):
        item=config[name]
        path=item.get('Path','')
        if not path:continue
        p=(root/path if item.get('IsRelative','1')=='1' else Path(path))
        if p.is_absolute() and not str(p).startswith('\\\\') and (p/'prefs.js').is_file():return p
    return None

def zotero_db(profile_root=None):
    """Read only the two data-location preferences, never execute profile scripts."""
    default=Path.home()/'Zotero'/'zotero.sqlite'
    prof=active_profile(profile_root)
    if prof:
        settings={}
        try:
            with (prof/'prefs.js').open('r',encoding='utf8',errors='replace') as prefs:
                for line in prefs:
                    m=re.fullmatch(r'\s*user_pref\("extensions\.zotero\.(useDataDir|dataDir)"\s*,\s*(.+)\);\s*',line)
                    if m:
                        try:settings[m[1]]=json.loads(m[2])
                        except ValueError:pass
        except OSError:pass
        where=settings.get('dataDir')
        if settings.get('useDataDir') and isinstance(where,str) and where:
            d=Path(where)
            if d.is_absolute() and not str(d).startswith('\\\\'):return d/'zotero.sqlite'
        legacy=prof/'zotero'/'zotero.sqlite'
        if not default.is_file() and legacy.is_file():return legacy
    return default
