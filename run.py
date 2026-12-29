"""easy latex. This is the shared source and PyInstaller entry point."""
from __future__ import annotations
import argparse
import contextlib
import json
import multiprocessing
import os
from pathlib import Path
import runpy
import sys
import traceback

if not getattr(sys, 'frozen', False):
    sys.path.insert(0,str(Path(__file__).resolve().parent/'editor'))
import host
from i18n import tr


def plot_worker(filename):
    """Run only the script explicitly staged by Artwork. No new GUI or login."""
    file = Path(filename).resolve(strict=True)
    work = file.parent
    if (file.suffix != '.py' or work.parent.name != 'plot-preview'
            or work.parent.parent.name != '.session'
            or not os.environ.get('RS_FIG_OUTPUT')
            or Path(os.environ['RS_FIG_OUTPUT']).resolve() != work
            or Path(os.environ.get('RS_FIG_STYLE','')).resolve() != work/'style.json'):
        raise ValueError(tr('Invalid figure preview job.'))
    os.chdir(work)
    os.environ['MPLBACKEND']='Agg'
    sys.argv=[str(file)]
    sys.path.insert(0,str(work))
    # An OS GUI bundle may have no sys.stdout or stderr on startup.
    if sys.stdout is None or sys.stderr is None:
        stream=open(work/'worker.log','a',encoding='utf-8',buffering=1)
        sys.stdout=stream
        sys.stderr=stream
    from plot_design import capture
    with capture(work):
        runpy.run_path(str(file),run_name='__main__')
    return 0


def arguments():
    parser=argparse.ArgumentParser(prog='easy latex')
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument('--check',nargs='?',const='',metavar='PROJECT',
                       help='Compile a temporary copy and exercise the built-in sample plot.')
    modes.add_argument('--project',type=Path)
    modes.add_argument('--archive',type=Path)
    parser.add_argument('--report',type=Path,help='JSON report from --check.')
    parser.add_argument('path',nargs='?',type=Path,help='A project folder, main.tex or project ZIP.')
    args=parser.parse_args()
    if args.report and args.check is None:parser.error('--report needs --check')
    if args.path and (args.check is not None or args.project or args.archive):
        parser.error('pass one project argument')
    return args


def main():
    if sys.argv[1:2]==['--render-plot']:
        try:
            if len(sys.argv)!=3:raise ValueError('missing staged script')
            return plot_worker(sys.argv[2])
        except Exception:
            if sys.stderr:traceback.print_exc()
            return 1
    args=arguments()
    check=args.check is not None
    try:
        if check:
            from diagnostics import verify
            report=verify(Path(args.check).expanduser().resolve() if args.check else None)
            save_report(args.report,report)
            return 0
        from studio import run
        sys.argv=[sys.argv[0]]
        path=args.path or args.archive or args.project
        if path:
            mode='--archive' if args.archive or path.suffix.lower()=='.zip' else '--project'
            sys.argv.extend([mode,str(path.expanduser().resolve())])
        return run()
    except Exception as exc:
        details=traceback.format_exc()
        if sys.stderr:print(details,file=sys.stderr)
        if check:
            save_report(args.report,{'ok':False,'error':str(exc),'traceback':details})
        else:
            with contextlib.suppress(Exception):
                host.STATE.mkdir(parents=True,exist_ok=True)
                (host.STATE/'startup.log').write_text(details,encoding='utf-8')
            with contextlib.suppress(Exception):
                from PySide6.QtWidgets import QApplication,QMessageBox
                app=QApplication.instance() or QApplication([])
                QMessageBox.critical(None,'easy latex',str(exc)[:560])
        return 1


def save_report(target,result):
    raw=json.dumps(result,ensure_ascii=False,indent=2)
    if target:
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(raw+'\n',encoding='utf-8')
    if sys.stdout:
        # A pipe on Windows can be limited to the local ANSI code page.
        # Use valid JSON escapes there and keep the report file in UTF-8.
        try:
            print(raw,flush=True)
        except UnicodeEncodeError:
            print(json.dumps(result,ensure_ascii=True,indent=2),flush=True)


if __name__=='__main__':
    multiprocessing.freeze_support()
    sys.exit(main())
