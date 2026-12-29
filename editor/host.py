"""Paths, compiler resources, and process launch for source and PyInstaller builds."""
from __future__ import annotations
import hashlib
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
import zipfile

MAC = sys.platform == 'darwin'
WINDOWS = sys.platform == 'win32'
FROZEN = bool(getattr(sys, 'frozen', False))
BINARY = Path(sys.executable).resolve()
CODE_ROOT = Path(__file__).resolve().parent.parent
BINARY_ROOT = Path(getattr(sys, '_MEIPASS', CODE_ROOT))
APP_BUNDLE = next((p for p in BINARY.parents if p.suffix.lower()=='.app'), None) if FROZEN and MAC else None
ROOT = APP_BUNDLE/'Contents/Resources' if APP_BUNDLE else BINARY_ROOT
LAUNCH_DIR = APP_BUNDLE.parent if APP_BUNDLE else BINARY.parent if FROZEN else CODE_ROOT
SOURCE_ENTRY = CODE_ROOT/'run.py'
STAGED_NAME = 'tectonic.exe' if WINDOWS else 'tectonic'
CREATE_FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def shortcut_label(text):
    if not MAC:
        return text
    return text.replace('Ctrl +', '⌘ +').replace('⌘ + Enter', '⌘ + Return')


def locations():
    home = Path.home()
    if MAC:
        support = home/'Library/Application Support/RS Studio Local'
        cache = home/'Library/Caches/RS Studio Local'
    elif WINDOWS:
        support = Path(os.getenv('LOCALAPPDATA') or home)/'RSStudioLocal3'
        cache = support/'Cache'
    else:
        support = Path(os.getenv('XDG_CONFIG_HOME') or home/'.config')/'rs-studio-local'
        cache = Path(os.getenv('XDG_CACHE_HOME') or home/'.cache')/'rs-studio-local'
    return (Path(os.getenv('RS_STUDIO_HOME') or support).expanduser(),
            Path(os.getenv('RS_STUDIO_CACHE') or cache).expanduser())

STATE, CACHE = locations()
from i18n import tr

def engine_path():
    custom = os.environ.get('RS_STUDIO_TECTONIC')
    if custom:
        return Path(custom).expanduser().absolute()
    candidates = [BINARY_ROOT/'engine'/STAGED_NAME, ROOT/'engine'/STAGED_NAME]
    if not FROZEN:
        candidates += [ROOT/'.build/bin'/STAGED_NAME, ROOT/'editor/engine'/STAGED_NAME]
        if MAC:
            candidates += [Path('/opt/homebrew/bin/tectonic'), Path('/usr/local/bin/tectonic')]
        system = shutil.which(STAGED_NAME)
        if system:
            candidates.append(Path(system))
    return next((p for p in candidates if p.is_file() and os.access(p, os.X_OK)), candidates[0])

ENGINE = engine_path()

def seed_location():
    custom = os.getenv('RS_STUDIO_SEED') if not FROZEN else None
    if custom:
        return Path(custom).expanduser().resolve()
    if FROZEN:
        return ROOT/'resources/tex-seed-v33.zip'
    return ROOT/'.build/tex-seed-v33.zip'


def seed_cache():
    """Deploy TeX inputs atomically to a writable location. Generate local format files there."""
    seed = seed_location()
    if not seed.is_file():
        raise FileNotFoundError(tr('Missing TeX resources. Run the build script for this system first.'))
    expected = seed.with_suffix('.sha256').read_text('ascii').strip()
    if len(expected) != 64 or any(c not in '0123456789abcdef' for c in expected):
        raise ValueError(tr('Could not verify the TeX resource checksum.'))
    dest = CACHE/('tex-v33-'+expected[:16])
    def ready():
        seal = dest/'.ready'
        return seal.is_file() and seal.read_text('ascii').strip()==expected and (dest/'bundles/data').is_dir()
    if ready():
        return dest
    CACHE.mkdir(parents=True,exist_ok=True)
    with seed.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest()!=expected:
            raise ValueError(tr('Bundled TeX resources are damaged. Check the build inputs.'))
    from texbundle import verify_bundle
    verify_bundle(ROOT/'resources/tex-v33.json',seed)
    with tempfile.TemporaryDirectory(prefix='.tex-',dir=CACHE) as tmp:
        staging=Path(tmp)/'new'
        staging.mkdir()
        with zipfile.ZipFile(seed) as archive:
            for entry in archive.infolist():
                rel=PurePosixPath(entry.filename)
                if (rel.is_absolute() or '..' in rel.parts or '\\' in entry.filename or
                    ':' in entry.filename or rel.parts[:1]!=('bundles',) or entry.is_dir()):
                    raise ValueError(tr('Invalid TeX resource path.'))
                destfile=staging.joinpath(*rel.parts)
                destfile.parent.mkdir(parents=True,exist_ok=True)
                with archive.open(entry) as src,destfile.open('xb') as dst:
                    shutil.copyfileobj(src,dst)
        (staging/'.ready').write_text(expected,encoding='ascii')
        try:
            staging.rename(dest)
        except OSError as exc:
            if not ready():
                raise RuntimeError(tr('Check the TeX cache folder. ')+str(dest)) from exc
    return dest

def prepare_compiler():
    if not ENGINE.is_file() or not os.access(ENGINE,os.X_OK):
        raise FileNotFoundError(tr('Tectonic executable not found. ')+str(ENGINE)+
                                tr('\nRun the Windows or macOS build command first.'))
    os.environ['TECTONIC_CACHE_DIR']=str(seed_cache())
    if WINDOWS:
        conf=ROOT/'resources/windows-fonts.conf'
        if conf.is_file():os.environ['FONTCONFIG_FILE']=str(conf)
    return ENGINE

def clean_external_env(environ=None):
    env=dict(os.environ if environ is None else environ)
    for key in ('PYTHONHOME','PYTHONPATH','QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH',
                'QT_QPA_FONTDIR','QT_QPA_PLATFORM','QML2_IMPORT_PATH','FONTCONFIG_FILE','DYLD_INSERT_LIBRARIES'):
        env.pop(key,None)
    if MAC and FROZEN:
        for key in ('DYLD_LIBRARY_PATH','DYLD_FRAMEWORK_PATH'):
            if key in env:
                keep=[p for p in env[key].split(os.pathsep) if p and not p.startswith(str(BINARY_ROOT))]
                if keep:env[key]=os.pathsep.join(keep)
                else:env.pop(key,None)
    return env

def executable():
    # Keep the venv path on macOS. Resolving a symlink here loses installed packages.
    return str(sys.executable)

def studio_command(*args):
    return [executable(),*map(str,args)] if FROZEN else [executable(),'-B','-X','utf8',str(SOURCE_ENTRY),*map(str,args)]

def reentry_env():
    env=clean_external_env()
    if FROZEN:env['PYINSTALLER_RESET_ENVIRONMENT']='1'
    return env

def plot_command(script):
    # A frozen executable is an application, not a general Python interpreter.
    return studio_command('--render-plot',script)

def matlab_command(exe,work,filename,windows=None):
    on_windows=WINDOWS if windows is None else windows
    # MATLAB's launcher on macOS waits for -batch without the Windows -wait flag.
    statement="set(groot,'DefaultFigureVisible','off'); run('"+filename.replace("'","''")+"'); close all force;"
    return [str(exe),*(['-wait'] if on_windows else []),'-noFigureWindows','-nosplash',
            '-sd',str(work),'-batch',statement]

def safe_component(name):
    # os.path.isreserved exists only on newer Windows Python versions.
    if not name or name in ('.','..') or name.rstrip(' .')!=name:return False
    if any(c in '<>:"/\\|?*' or ord(c)<32 for c in name):return False
    stem=name.split('.',1)[0].strip().upper()
    if stem in {'CON','PRN','AUX','NUL','CONIN$','CONOUT$'}:return False
    if len(stem)==4 and stem[:3] in ('COM','LPT') and stem[3] in '123456789¹²³':return False
    return not getattr(os.path,'isreserved',lambda _:False)(name)
