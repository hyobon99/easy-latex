"""Native release entry point. Only the Python standard library is required to start."""
from __future__ import annotations
import argparse
import os
from pathlib import Path
import platform
import subprocess
import sys
import sysconfig
import tempfile
import venv
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'editor'))


def platform_key():
    arch=platform.machine().lower()
    if (sys.implementation.name!='cpython' or sys.version_info[:2] not in ((3,13),(3,14))
            or sysconfig.get_config_var('Py_GIL_DISABLED') or sys.maxsize<2**32):
        raise SystemExit('Use standard 64-bit CPython 3.13 or 3.14 (GIL enabled).')
    if sys.platform=='win32' and arch in ('x86_64','amd64'):
        return 'windows','x64'
    if sys.platform=='darwin' and arch in ('arm64','x86_64'):
        version=platform.mac_ver()[0].split('.')
        if not version[0] or int(version[0])<13:
            raise SystemExit('macOS 13 or newer is required.')
        return 'macos',arch
    raise SystemExit('Run natively on a Windows x64 or macOS arm64/x86_64 computer.')


def shell(command,environment,timeout=None):
    print('+',subprocess.list2cmdline(list(map(str,command))),flush=True)
    subprocess.run(list(map(str,command)),check=True,cwd=ROOT,env=environment,timeout=timeout)


def build(args):
    from prepare_tectonic import prepare
    from texbundle import prepare as seed, verify_bundle
    system,arch=platform_key()
    work=ROOT/'.build'
    work.mkdir(exist_ok=True)
    if work.is_symlink() or not work.resolve().is_relative_to(ROOT):
        raise SystemExit('Use a .build directory inside the source checkout.')
    version=f'cp{sys.version_info.major}{sys.version_info.minor}'
    envdir=work/f'{system}-{arch}-{version}'
    py=envdir/('Scripts/python.exe' if system=='windows' else 'bin/python')
    env=dict(os.environ, PYTHONUTF8='1',PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1',
             PIP_DISABLE_PIP_VERSION_CHECK='1',PIP_NO_INPUT='1')
    for k in ('PYTHONPATH','PYTHONHOME','QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH','QT_QPA_PLATFORM',
              'RS_STUDIO_HOME','RS_STUDIO_CACHE','RS_STUDIO_TECTONIC','RS_STUDIO_SEED','TECTONIC_CACHE_DIR',
              'VIRTUAL_ENV','PYTHONUSERBASE'):
        env.pop(k,None)
    if not py.exists():
        print('Creating isolated environment',envdir,flush=True)
        venv.EnvBuilder(with_pip=True,clear=False).create(envdir)
    install=[py,'-m','pip','install','--only-binary=:all:','--require-hashes','--no-deps',
             '--disable-pip-version-check','--retries','4','--timeout','90']
    if args.wheelhouse:install.extend(['--no-index','--find-links',args.wheelhouse.resolve()])
    shell([*install,'-r',ROOT/system/'requirements.lock'],env)
    shell([py,'-m','pip','check'],env)
    compiler=prepare()
    manifest=ROOT/'resources/tex-v33.json'
    archive=work/'tex-seed-v33.zip'
    try:
        verify_bundle(manifest,archive)
        import hashlib
        with archive.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
        if archive.with_suffix('.sha256').read_text('ascii').strip()!=sha:raise ValueError('ZIP hash')
    except (OSError,KeyError,ValueError,zipfile.BadZipFile):
        print('Preparing a verified TeX cache from the public bundle',flush=True)
        def report(i,n):
            if i%20==0 or i==n:print(f'TeX  {i}/{n}',flush=True)
        seed(manifest,archive,progress=report)
        verify_bundle(manifest,archive)
    print(f'Environment ready. Run {py} -B {ROOT/"run.py"}',flush=True)
    if args.prepare_only:return
    with tempfile.TemporaryDirectory(dir=work,prefix='qa-') as folder:
        qa=Path(folder)
        test_env=dict(env,QT_QPA_PLATFORM='offscreen',RS_STUDIO_NO_MATLAB='1',RS_STUDIO_NO_ZOTERO='1',
                      RS_STUDIO_HOME=str(qa/'home'),RS_STUDIO_CACHE=str(qa/'cache'),
                      MPLCONFIGDIR=str(qa/'mpl'),MPLBACKEND='Agg')
        shell([py,'-B','-m','unittest','discover','-s','tests','-v'],test_env,timeout=720)
    if args.test_only:return
    command=[py,'-B',ROOT/'tools/package_app.py','--engine',compiler,'--output',args.output.resolve()]
    if args.source_only:command.append('--source-only')
    if args.project:command.extend(['--project',args.project.expanduser().resolve()])
    shell(command,env)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--source-only',action='store_true',help='Prepare, test and check source without freezing.')
    mode.add_argument('--prepare-only',action='store_true',help='Install local build inputs without running tests.')
    mode.add_argument('--test-only',action='store_true',help='Prepare inputs and run the test suite.')
    parser.add_argument('--output',type=Path,default=ROOT/'dist')
    parser.add_argument('--wheelhouse',type=Path,help='Use only locally available pinned wheels.')
    parser.add_argument('--project',type=Path,help='Also compile an isolated copy of an existing project.')
    build(parser.parse_args())


if __name__=='__main__':
    main()
