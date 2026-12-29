"""Freeze, check and archive easy latex. Called by tools/build.py."""
from __future__ import annotations
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import zipfile
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'editor'))
from version import APP_NAME as NAME,VERSION
if __package__:
    from .notices import collect
    from . import app_metadata
else:
    from notices import collect
    import app_metadata
MAC = sys.platform == 'darwin'
HIDDEN = [
    'pypdfium2','pypdfium2.raw','openpyxl','defusedxml','xml.etree.ElementTree',
    'matplotlib.pyplot', 'matplotlib.backends.backend_agg', 'matplotlib.backends.backend_pdf',
    'matplotlib.backends.backend_svg', 'numpy', 'PIL.Image',
    'PySide6.QtCore', 'PySide6.QtGui', 'PySide6.QtWidgets',
]


def run(cmd, **kwargs):
    args = [str(a) for a in cmd]
    print('+', subprocess.list2cmdline(args), flush=True)
    subprocess.run(args, check=True, cwd=ROOT, **kwargs)


def check(argv, target, frozen, compiler=None, project=None):
    """Exercise each build from an empty profile. Do not start optional desktop apps."""
    with tempfile.TemporaryDirectory(prefix='easy latex QA ') as work:
        base = Path(work)
        env = dict(os.environ, RS_STUDIO_HOME=str(base / 'profile'),
                   RS_STUDIO_CACHE=str(base / 'cache'), MPLCONFIGDIR=str(base / 'mpl'),
                   RS_STUDIO_NO_MATLAB='1', RS_STUDIO_NO_ZOTERO='1',
                   PYINSTALLER_RESET_ENVIRONMENT='1', PYTHONDONTWRITEBYTECODE='1')
        for var in ('RS_STUDIO_TECTONIC', 'RS_STUDIO_SEED','TECTONIC_CACHE_DIR', 'PYTHONPATH',
                    'QT_PLUGIN_PATH', 'QT_QPA_PLATFORM_PLUGIN_PATH', 'PYTHONHOME'):
            env.pop(var, None)
        if compiler and not frozen:
            env['RS_STUDIO_TECTONIC'] = str(compiler)
        env['QT_QPA_PLATFORM'] = 'offscreen'
        cmd = [*argv, '--check', *([project] if project else []), '--report', target]
        try:
            run(cmd, env=env, timeout=360)
        except subprocess.CalledProcessError:
            if target.is_file():
                print(target.read_text('utf-8'), file=sys.stderr)
            raise
    if not target.is_file():
        raise RuntimeError('No application report was produced')
    data = json.loads(target.read_text('utf-8'))
    if (not data.get('ok') or data.get('name') != NAME or data.get('version') != VERSION
            or data.get('initial_language') != 'en' or set(data.get('languages', {})) != {'en','ja','zh-CN','ko'}
            or 'zotero-projects-offline' not in data.get('features', ())
            or data['frozen'] != frozen or not data['synthetic_plot_rendered']
            or data['pages'] < 1 or data['synctex_lines'] < 1
            or data['architecture'] != platform.machine()
            or data['MATLAB'] is not None or data['Zotero'] is not None):
        raise RuntimeError('Build check failed. Read ' + str(target))
    print('Check passed', target.name, f"({data['pages']} pages)", flush=True)


def freeze_arguments(tmp, dest, engine, arch, mac):
    args = [sys.executable, '-B', '-m', 'PyInstaller', '--noconfirm', '--clean',
            '--windowed', '--onedir', '--name', NAME, '--paths', ROOT / 'editor',
            '--distpath', dest, '--workpath', tmp / 'work', '--specpath', tmp / 'spec',
            '--icon', ROOT / 'editor/editor.ico', '--log-level', 'WARN']
    if mac:
        args.extend(['--target-arch', arch, '--osx-bundle-identifier', app_metadata.IDENTIFIER])
    else:
        args.extend(['--version-file',tmp/'windows-version.txt'])
    files = [('editor/up.png', 'editor'), ('editor/down.png', 'editor'),
             ('guide.md', '.'), ('docs/guide-ko.md', 'docs'), ('docs/guide-ja.md', 'docs'),
             ('docs/guide-zh-CN.md', 'docs'), ('resources/i18n/ja.json', 'resources/i18n'),
             ('resources/i18n/zh-CN.json', 'resources/i18n'), ('resources/i18n/ko.json', 'resources/i18n'),
             ('starter', 'starter'), ('licenses', 'licenses'),
             ('LICENSE','.'),('THIRD_PARTY.md','.'),('resources/tex-v33.json','resources'),
             ('resources/rs_designer.m','resources'),('.build/tex-seed-v33.zip','resources'),
             ('.build/tex-seed-v33.sha256','resources')]
    args.extend(['--add-data', f'{tmp / "notices"}{os.pathsep}licenses/packages'])
    if not mac:
        files.append(('resources/windows-fonts.conf', 'resources'))
    for name, relative in files:
        args.extend(['--add-data', f'{ROOT / name}{os.pathsep}{relative}'])
    args.extend(['--add-binary', f'{engine}{os.pathsep}engine'])
    for name in HIDDEN:
        args.extend(['--hidden-import', name])
    for name in ('PyQt5', 'PyQt6', 'PySide2', 'tkinter', 'IPython', 'pytest'):
        args.extend(['--exclude-module', name])
    args.append(ROOT / 'run.py')
    return args


def build(compiler: Path, output: Path, project=None, source_only=False):
    arch = platform.machine()
    if not compiler.is_file():
        raise SystemExit('Tectonic not found at ' + str(compiler))
    if MAC and compiler.name != 'tectonic':
        raise SystemExit('Expected .build/bin/tectonic')
    if project and not project.is_dir():
        raise SystemExit('Specify an existing project folder with paper/main.tex')
    # Never overwrite a previous app, archive or report.
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    out = output / f'{arch}-{stamp}'
    out.mkdir(parents=True, exist_ok=False)
    print('Build directory', out, flush=True)
    check([sys.executable, '-B', ROOT/'run.py'], out/'source-check.json', False, compiler)
    if source_only:
        if project:
            check([sys.executable, '-B', ROOT/'run.py'], out/'source-project.json',
                  False, compiler, project)
        print('Source ready. Run', sys.executable, ROOT/'run.py')
        return out
    # Keep the redundant PyInstaller onedir output out of the final distribution.
    build_root = ROOT/'.build'
    build_root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=build_root, prefix='pyi-') as prep:
        tmp = Path(prep)
        collect(tmp/'notices')
        if not MAC:app_metadata.windows_version(tmp/'windows-version.txt')
        dest = tmp/'dist'
        env = dict(os.environ, PYINSTALLER_CONFIG_DIR=str(tmp / 'pyi-cache'),
                   MPLBACKEND='Agg', MPLCONFIGDIR=str(tmp / 'mpl'))
        env.pop('PYTHONPATH', None)
        args=freeze_arguments(tmp, dest, compiler, arch, MAC)
        run(args,env=env,timeout=1200)
        if MAC:
            app = out/(NAME + '.app')
            shutil.move(str(dest/app.name),str(app))
            binary = app/'Contents/MacOS'/NAME
            app_metadata.update_macos(app)
            # PyInstaller already signed the nested code. Re-seal the changed Info.plist locally.
            run(['/usr/bin/codesign','--force','--sign','-','--timestamp=none',app])
            run(['/usr/bin/codesign', '--verify', '--deep', '--strict', '--verbose=2', app])
        else:
            shutil.move(str(dest/NAME),str(out/NAME))
            binary = out/NAME/(NAME+'.exe')
    check([binary], out/'app-check.json', True)
    if project:
        check([binary], out/'project-check.json', True, project=project)
    if MAC:
        archive = out/f'easy-latex_{VERSION}_macOS_{arch}.zip'
        run(['/usr/bin/ditto', '-c', '-k', '--sequesterRsrc', '--keepParent', app, archive])
    else:
        app=out/NAME
        archive=out/f'easy-latex_{VERSION}_Windows_x64.zip'
        with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=5) as z:
            for path in sorted(app.rglob('*')):
                if path.is_file():
                    z.write(path,path.relative_to(out).as_posix())
        with zipfile.ZipFile(archive) as z:
            if z.testzip() is not None:raise ValueError('Archive integrity check failed.')
    with archive.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    archive.with_suffix('.zip.sha256').write_text(digest + '  ' + archive.name + '\n', 'utf-8')
    print('Application', app)
    print('Archive', archive)
    print('Checks passed. Output at', out, flush=True)
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--engine', type=Path, default=ROOT/'.build/bin'/('tectonic' if MAC else 'tectonic.exe'))
    parser.add_argument('--output', type=Path, default=ROOT/'dist')
    parser.add_argument('--project', type=Path)
    parser.add_argument('--source-only', action='store_true')
    opts = parser.parse_args()
    if not MAC and sys.platform!='win32':
        parser.error('Use a native Windows or macOS computer.')
    build(opts.engine.resolve(), opts.output.resolve(),
          opts.project.expanduser().resolve() if opts.project else None, opts.source_only)


if __name__ == '__main__':
    main()
