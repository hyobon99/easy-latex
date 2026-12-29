"""Portable integration check. Runs only against the app's disposable sample project."""
from pathlib import Path
import io
import tempfile
import zipfile


def require(condition,message):
    if not condition:raise RuntimeError(message)


def display_languages(app):
    """Check shipped resources without changing a user's language preference."""
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QTextDocument
    from home import Home
    from i18n import LANGUAGES, catalogue, guide_path, language, set_language
    from language_ui import configure_qt
    from notation import TITLES
    from version import APP_NAME
    before=language()
    checks={}
    expected={'en':'Open folder','ja':'フォルダーを開く','zh-CN':'打开文件夹','ko':'폴더 열기'}
    try:
        for code,name in LANGUAGES.items():
            set_language(code,persist=False)
            configure_qt(app)
            home=Home()
            try:
                require(home.windowTitle().startswith(APP_NAME),'Incorrect window title')
                require(home.folderBtn.text()==expected[code],'Incorrect start screen for '+code)
                choices=home.languageButton.menu().actions()
                require([a.text() for a in choices]==list(LANGUAGES.values()),'Language choices missing')
                require([a.data() for a in choices if a.isChecked()]==[code],'Incorrect selection')
                path=guide_path()
                require(path.name==('guide.md' if code=='en' else 'guide-'+code+'.md'),'Missing help for '+code)
                doc=QTextDocument()
                doc.setMarkdown(path.read_text('utf-8'))
                require(name in doc.toPlainText() and 'easy latex' in doc.toPlainText(),'Invalid help for '+code)
                require(TITLES['times']==catalogue(code).get('Multiply','Multiply'),'Stale math picker')
                cancel=QCoreApplication.translate('QPlatformTheme','Cancel')
                require(code=='en' or cancel!='Cancel','Qt translations missing for '+code)
                checks[code]={'guide':path.name,'open':home.folderBtn.text(),'cancel':cancel}
            finally:
                home.reject()
                home.deleteLater()
    finally:
        set_language(before,persist=False)
        configure_qt(app)
    return checks


def features(pr,app):
    from PySide6.QtWidgets import QMainWindow,QPlainTextEdit
    from research_ui import DataReview
    from journal_ui import Submission,NewPaper,Packages
    from design_ui import Batch,NewPlot
    from figure_ui import FigureDialog
    from assist_ui import Assistant,SelectionAssistant
    from evidence_ui import Evidence
    from revision_ui import Revisions
    from structures import Structured,rows,DEFAULT_TABLE
    from assistance import changes,checked_endpoint
    from workspace import read_text
    from revisions import snapshot,manifest,compare,restore
    from metrics import compute
    import openpyxl
    import host

    w=QMainWindow()
    w.pr=pr
    w.line=10
    w.view='source'
    w.source=QPlainTextEdit(read_text(pr.main))
    result=[]
    # Offline smoke check for the same four paths included in release binaries.
    from PySide6.QtCore import QTimer
    from prose_tools import ProseTools,ChangeList
    from translation_ui import TranslationSettings
    from editors import Prose
    from manuscript import Block
    from notation import inline,citation_keys
    w.saveTimer=QTimer(w)
    w.saveTimer.setInterval(20000)
    tools=ProseTools(w)
    field=Prose(Block(2,2,'para','Original'),{}, {},tools)
    tools.track.active=True
    tools.track.reason='Review'
    field.selectAll()
    field.replaceRuns(field.textCursor(),[(False,'2 '),(True,inline('times')),(False,' 3')])
    require(field.representation(display=True)=='2 × 3' and field.reasonAt(1)=='Review','Prose update failed')
    require(field.fullLine()==r'2 $\times$ 3' and field.formatAt(0).fontStrikeOut(),'Invalid clean LaTeX')
    require(citation_keys(r'\citep[p. 3]{a,b}')==['a','b'],'Citation navigation failed')
    review=ChangeList(tools)
    require(review.grid.rowCount()==1,'Missing track record')
    review.reject()
    settings=TranslationSettings(w,tools.translator)
    require(not tools.translator.enabled and not settings.token.text(),'Translation must default to off')
    settings.reject()
    field.changeHistory(set(tools.track.groups()), False)
    require(field.fullLine()=='Original','Reject did not restore the sentence')
    w.saveTimer.stop()
    tools.shutdown()
    for item in (field,settings,review,tools):item.deleteLater()
    result.extend(['inline-math','citation-links','tracked-edits','translation-opt-in'])
    for cls,args in ((NewPaper,()),(DataReview,()),(NewPlot,()),(Batch,()),(FigureDialog,('Fig1',)),
                     (Structured,('math',)),(Structured,('table',)),(Evidence,()),(Revisions,()),
                     (Assistant,()),(SelectionAssistant,('An example.',)),(Submission,()),(Packages,())):
        d=cls(w,*args)
        if cls==Submission:
            require(d.stats.get('figures')==1,'Unexpected synthetic graphic count')
            with zipfile.ZipFile(io.BytesIO(d.archive())) as z:
                require('Fig1.pdf' in z.namelist() and 'main.tex' in z.namelist(),'Incomplete submission')
        d.reject()
        d.deleteLater()
        app.processEvents()
        result.append(cls.__name__+(':'+args[0] if cls==Structured else ''))
    w.close()
    xlsx=pr.base/'plots/data/temporary.xlsx'
    book=openpyxl.Workbook()
    book.active.append(['x'])
    book.active.append([4])
    book.active.append([6])
    book.save(xlsx)
    book.close()
    value=compute(pr,dict(op='mean',file=xlsx.name,column='x',digits=1))
    require(value['value']=='5.0','Excel calculation failed')
    xlsx.unlink()
    require(len(rows(DEFAULT_TABLE))==2,'Table parser failed')
    require(changes('10 Hz','20 Hz'),'Number change was missed')
    require(checked_endpoint('http://127.0.0.1:11434/api/generate')[1],'Local endpoint failed')
    saved=snapshot(pr,'Sample')
    require(bool(manifest(saved,True)['files']),'No archive content')
    require(not compare(pr,saved),'Unexpected project differences')
    with tempfile.TemporaryDirectory() as root:
        cloned=restore(saved,root)
        require((cloned/'paper/main.tex').read_bytes()==pr.last,'Restore failed')
    require((host.ROOT/'resources/rs_designer.m').is_file(),'Missing MATLAB design adapter')
    if host.FROZEN:
        for rel in ['LICENSE','THIRD_PARTY.md','guide.md','licenses/packages/COMPONENTS.json']:
            require((host.ROOT/rel).is_file(),'Missing resource '+rel)
    return result+['Excel','version-hashes','restore','point-selection-data']
