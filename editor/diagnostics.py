"""Non-destructive end-to-end checks for source and frozen executables."""
from pathlib import Path
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time

import host


def fixture(source, sandbox):
    for name in ('plots','paper'):
        if not (source/name).is_dir():continue
        def ignore(folder, children):
            return [n for n in children if n.startswith('.') or n in ('inbox','__pycache__')
                    or (Path(folder)/n).is_symlink()]
        shutil.copytree(source/name,sandbox/name,ignore=ignore)
    from project_io import METADATA
    for name in METADATA:
        if (source/name).is_file() and not (source/name).is_symlink():
            shutil.copyfile(source/name,sandbox/name)


def verify(source=None):
    from PySide6.QtWidgets import QApplication
    import matplotlib, numpy, pdf_engine, PySide6
    from workspace import Project,Sync,FLAGS,read_text
    from home import Home,project_root
    from program_ui import Programs
    from preview import Preview
    from figtools import Artwork, catalog, checked
    from zlibrary import Document,project_document
    import localapps
    import studio,actions,library_ui,figure_ui
    start=time.monotonic()
    app=QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    from version import APP_NAME
    from verification import display_languages
    app.setApplicationName(APP_NAME)
    app.setStyle('Fusion')
    from i18n import language
    initial_language=language()
    languages=display_languages(app)
    if language()!=initial_language:
        raise RuntimeError('The language check changed the active language.')
    host.prepare_compiler()
    home=Home()
    prefs=Programs()
    prefs.reject()
    home.reject()
    with tempfile.TemporaryDirectory(prefix='easy latex check ') as temporary:
        base=Path(temporary)
        # Execute only the synthetic plot supplied with the app, never a research
        # project's Python or MATLAB code as part of this automatic check.
        fixture(host.ROOT/'starter',base/'sample')
        sample=Project(base/'sample')
        art=Artwork(sample,'Fig1')
        code=art.script('Python')
        options={'font':12,'scale':1,'grid':'keep','legend':'keep','design':{
            'width':155,'height':82,'panels':{'a1':{'lines':{'s1':{'color':'#D95319'}}}}}}
        folder,job=art.start('Python',code,options)
        try:
            status=job.wait(timeout=120)
        except subprocess.TimeoutExpired:
            job.kill()
            job.wait()
            raise
        if status:
            msg=read_text(folder/'render.log')+read_text(folder/'worker.log')
            raise RuntimeError('Python plot failed: '+msg[-1800:])
        updated=art.fetch(folder,'Python',code,options)
        checked(updated['pdf'])
        from design_ui import mapping
        coordinates=mapping(updated['pdf'],updated.get('map'))
        if not coordinates or coordinates['axes'][0]['lines'][0]['count']!=101:
            raise RuntimeError('No synthetic point map')
        from verification import features
        tested=features(sample,app)
        with pdf_engine.Document(updated['pdf']) as rendered:
            if 'Displacement' not in rendered[0].get_text():
                raise RuntimeError('The synthetic plot has no expected y-axis label.')
        art.replace(updated)
        project=sample
        if source:
            fixture(project_root(source),base/'project')
            project=Project(base/'project')
        mark=project.stage()
        result=subprocess.run([str(host.ENGINE),*FLAGS],cwd=project.build,capture_output=True,
                              env=host.clean_external_env() if host.MAC else None,
                              timeout=160,creationflags=host.CREATE_FLAGS)
        if result.returncode:
            raise RuntimeError('Tectonic: '+(result.stdout+result.stderr).decode('utf8','replace')[-2200:])
        if not project.commit(project.last,mark):raise RuntimeError('PDF was not committed')
        sync=Sync(read_text(project.main),(project.state/'preview.synctex.gz').read_bytes())
        view=Preview()
        view.load(project.pdf.read_bytes(),sync)
        pages=len(view.doc)
        if not pages or not sync.byline:raise RuntimeError('Missing PDF or SyncTeX locations')
        if not source and 'Displacement' not in ' '.join(p.get_text() for p in view.doc):
            raise RuntimeError('Python figure is absent from manuscript')
        view.doc.close()
        figures=catalog(project)
        for name in figures:
            a=Artwork(project,name)
            if a.paths['pdf'].exists():checked(a.paths['pdf'].read_bytes())
            if a.paths['Python'].exists():compile(a.script('Python'),a.paths['Python'].name,'exec')
        doc=project_document(project)
        report={
            'ok':True,'name':APP_NAME,'initial_language':initial_language,'languages':languages,'features':tested,'version':__import__('version').VERSION,'system':platform.system(),'architecture':platform.machine(),
            'python':platform.python_version(),'frozen':host.FROZEN,'qt':PySide6.__version__,
            'numpy':numpy.__version__,'matplotlib':matplotlib.__version__,
            'pdfium':pdf_engine.VERSION,'pages':pages,'synctex_lines':len(sync.byline),
            'figures':len(figures),'synthetic_plot_rendered':True,
            'references':len(doc.refs),'citation_count':len(doc.cited),'bibtex':len(doc.bitems),
            'reference_audit':doc.audit(),'elapsed_seconds':round(time.monotonic()-start,2),
        }
        for name in localapps.PROGRAMS:
            path=localapps.detect(name)
            report[name]=localapps.version(name,path) if path else None
        return report
