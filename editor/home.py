"""Project-first portable launcher. Private manuscript files stay outside the application."""
from i18n import tr
from pathlib import Path,PurePosixPath
import os,re,sys,zipfile,shutil,json,tempfile
from PySide6.QtCore import Qt,QTimer,QUrl,QSize
from PySide6.QtGui import QDesktopServices,QPixmap,QIcon
from PySide6.QtWidgets import (QApplication,QWidget,QLabel,QDialog,QVBoxLayout,QFrame,QHBoxLayout,
 QLineEdit,QSizePolicy,QFileDialog,QMessageBox,QListWidget,QListWidgetItem)
from workspace import atomic,read_text,ASSETS
from theme import lab,button,row,vbox,icon,separator
from program_ui import settings,text
import localapps as apps
from host import ROOT as BASE, LAUNCH_DIR, MAC, safe_component
from version import VERSION
from language_ui import change_language,language_button
RECENT=apps.STATE/'projects.json'
def check_project(p):
    p=Path(p)
    return (p/'paper/main.tex').is_file()
def project_root(path):
    p=Path(path).resolve()
    if p.is_file() and p.name in ('main.tex','rsstudio.json'):p=p.parent
    if check_project(p):return p
    if p.name.lower() in ('paper','plots') and check_project(p.parent):return p.parent
    if not p.is_dir():raise ValueError(tr('Project not found. Check its location.'))
    raise ValueError(tr('Choose an easy latex project or a LaTeX manuscript.'))
def recents():
    try:
        paths=json.loads(read_text(RECENT))
        return [Path(s) for s in paths[:9] if isinstance(s,str) and Path(s).is_absolute()]
    except Exception:return []
def remember(p):
    try:
        files=[p]+[q for q in recents() if q!=p]
        atomic(RECENT,json.dumps([str(q) for q in files[:9]],ensure_ascii=False).encode('utf8'))
    except OSError:pass
def suggestions():
    choices=[]
    for p in recents():
        if not str(p).startswith('\\\\') and p not in choices and check_project(p):choices.append(p)
    return choices
def new_name(folder,label):
    name=folder/label
    i=1
    while name.exists():
        i+=1;name=folder/(label+'_'+str(i))
    return name
def new_project(target):
    target=Path(target).resolve()
    if target.exists():raise ValueError(tr('Choose a new name that is not in use.'))
    shutil.copytree(BASE/'starter',target)
    return target
from project_io import import_zip,import_latex

def resolve_project(parent,path):
    try:return project_root(path)
    except ValueError:
        p=Path(path)
        if not p.exists() or (p.is_file() and p.suffix.lower()!='.tex'):
            raise
        if p.is_dir() and not any(p.glob('*.tex')):
            raise ValueError(tr('No main .tex file in this folder. Select the manuscript file directly.'))
        note=tr('Where to copy the manuscript and directly referenced files') if p.is_file() else tr('Where to copy all supported files in this folder')
        dest=QFileDialog.getExistingDirectory(parent,note,str(p.parent))
        return import_latex(p,dest) if dest else None


class Home(QDialog):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setWindowIcon(icon('brand',d=48))
        self.resize(935,591);self.setMinimumSize(814,510)
        self.setAcceptDrops(True);self.target=None
        self.outer=vbox(self)
        self.build()
    def switchLanguage(self,code):
        if self.parentWidget() and hasattr(self.parentWidget(),'switchLanguage'):
            editor=self.parentWidget()
            self.reject()
            QTimer.singleShot(0,editor,lambda:editor.switchLanguage(code))
            return
        if not change_language(self,code):return
        previous=self.list.currentRow()
        panel=self.outer.takeAt(0).widget()
        panel.hide()
        panel.deleteLater()
        self.build()
        if 0<=previous<self.list.count():self.list.setCurrentRow(previous)
        self.languageButton.setFocus()
    def build(self):
        self.setWindowTitle(tr('easy latex   ·   Open project'))
        content=QWidget()
        self.outer.addWidget(content)
        main=vbox(content)
        bar,b=row('top',24,10,66)
        logo=lab('');logo.setPixmap(icon('brand',d=33).pixmap(33,33));b.addWidget(logo)
        b.addWidget(lab('easy latex','brand'));b.addSpacing(5);b.addWidget(separator())
        b.addWidget(lab(VERSION+('   ·   Mac' if MAC else ''),'subtle'));b.addStretch()
        self.status=lab('','status');b.addWidget(self.status)
        self.languageButton=language_button(content,self.switchLanguage)
        b.addWidget(separator());b.addWidget(self.languageButton)
        self.connectBtn=button(tr('External apps'),self.configure,role='outline')
        b.addWidget(self.connectBtn);main.addWidget(bar)
        body=QHBoxLayout();body.setSpacing(24);body.setContentsMargins(27,24,27,21)
        panel=QWidget();left=vbox(panel);left.setSpacing(12)
        heading=lab(tr('Open a manuscript'),'brand');heading.setStyleSheet('font-size:21px;font-weight:700;color:#163449;');left.addWidget(heading)
        left.addWidget(text(tr('Drop a project folder, .tex file or Overleaf ZIP here.')))
        h=QHBoxLayout();h.setSpacing(8)
        self.folderBtn=button(tr('Open folder'),self.browse,'folder','primary')
        self.texBtn=button(tr('Import TeX'),self.latex,role='outline')
        self.zipBtn=button(tr('Open ZIP'),self.archive,'export','outline')
        self.newBtn=button(tr('New project'),self.create,role='outline')
        for w in [self.folderBtn,self.texBtn,self.zipBtn,self.newBtn]:w.setMinimumHeight(26);h.addWidget(w)
        h.addStretch();left.addLayout(h);left.addSpacing(6)
        a=QHBoxLayout();a.addWidget(lab(tr('Recent projects'),'strong'));a.addStretch()
        a.addWidget(button(tr('Clear history'),self.clearHistory,role='inline'));left.addLayout(a)
        self.list=QListWidget();self.list.setTextElideMode(Qt.ElideMiddle)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.itemDoubleClicked.connect(lambda *_:self.take())
        self.list.itemActivated.connect(lambda *_:self.take())
        left.addWidget(self.list,1)
        self.empty=text(tr('No recent projects.\nOpen a folder or create a project to get started.'))
        self.empty.setAlignment(Qt.AlignCenter);self.empty.setStyleSheet('background:#f6f9fa;padding:22px;border-radius:6px;')
        left.addWidget(self.empty,1)
        self.go=button(tr('Open selected project'),self.take,role='primary')
        self.go.setMinimumHeight(24);left.addWidget(self.go)
        tutorial=QHBoxLayout()
        tutorial.addWidget(button(tr('Try tutorial'),self.tutorial,role='outline'))
        tutorial.addWidget(text(tr('Practice updating a figure and its values with sample data.'),'tip'),1)
        left.addLayout(tutorial)
        body.addWidget(panel,6)
        side=QFrame();side.setObjectName('services')
        side.setStyleSheet('QFrame#services{background:#f2f7f8;border:1px solid #e0e9ec;border-radius:10px;}')
        side.setMinimumWidth(244)
        right=QVBoxLayout(side);right.setContentsMargins(20,20,18,18);right.setSpacing(10)
        right.addWidget(lab(tr('Your tools'),'strong'));right.addSpacing(5)
        self.applabel={};self.apphint={}
        for name,info in [('LaTeX  ·  Tectonic',tr('Automatic compilation and PDF preview')),
                          ('Python  ·  Matplotlib',tr('Edit .py figures with built-in Python')),
                          ('MATLAB',''),('Zotero','')]:
            t=lab(name,'eyebrow');q=text(info,'tip')
            right.addWidget(t);right.addWidget(q)
            self.applabel[name]=t;self.apphint[name]=q
            right.addSpacing(3)
        self.zoteroProjects=button(tr('Open from Zotero'),self.openZotero,'cloud','outline')
        right.addWidget(self.zoteroProjects)
        right.addStretch()
        self.hint=text('');right.addWidget(self.hint)
        body.addWidget(side,4)
        main.addLayout(body,1)
        f,h=row('foot',22,8,46)
        h.addWidget(lab(tr('Files stay in your selected folder. Run code only from trusted projects.'),'subtle'),1)
        h.addWidget(button(tr('Help'),self.guide,role='inline'));h.addWidget(button(tr('Close'),self.reject))
        main.addWidget(f);self.state();self.refresh()
    def state(self):
        self.mat=apps.matlab_path()
        self.zot=apps.zotero_path()
        prefs=apps.preferences()
        for name,path in [('MATLAB',self.mat),('Zotero',self.zot)]:
            badge=apps.version(name,path) if path else tr('Disabled') if prefs.get(name)=='off' else tr('Check path') if prefs.get(name) else tr('Not installed')
            title=self.applabel[name];title.setText(name+'  ·  '+badge)
            title.setStyleSheet('color:#057260;' if path else 'color:#718090;')
            title.setToolTip(str(path) if path else tr('If installed elsewhere, set the path in External apps.'))
        self.apphint['MATLAB'].setText(tr('Run .m files and edit .fig objects') if self.mat else tr('Edit figures using linked Python code'))
        self.apphint['Zotero'].setText(tr('Search your library and insert citations') if self.zot else tr('Search and cite references in the manuscript'))
        self.status.setText(tr('Local workspace'))
        self.hint.setText(tr('Check sync status in the Zotero desktop app.') if self.zot else tr('After installing an app, use External apps to detect it again.'))
    def guide(self):
        from help_ui import show_guide
        show_guide(self)
    def configure(self):
        settings(self);self.state()
    def refresh(self):
        self.list.clear();self.paths=suggestions()
        for path in self.paths:
            item=QListWidgetItem(path.name+'\n'+str(path))
            item.setIcon(icon('folder',d=23));item.setToolTip(str(path))
            try:
                import pdf_engine
                pdf=path/'paper/main.pdf'
                if pdf.is_file() and not pdf.is_symlink() and pdf.stat().st_size<80_000_000:
                    with pdf_engine.Document(pdf) as doc:
                        page=doc[0]
                        item.setIcon(QIcon(QPixmap.fromImage(page.image(100/page.rect.width))))
            except Exception:
                pass
            item.setSizeHint(QSize(100,75));self.list.addItem(item)
        self.list.setIconSize(QSize(48,62));self.list.setCurrentRow(0);self.go.setVisible(bool(self.paths))
        self.list.setVisible(bool(self.paths));self.empty.setVisible(not bool(self.paths))
    def clearHistory(self):
        RECENT.unlink(missing_ok=True);self.refresh()
    def choose(self,path,*,from_zotero=False):
        try:
            self.target=resolve_project(self,path)
            if self.target and not from_zotero:
                from zotero_ui import check_local
                self.target=check_local(self,self.target)
            if self.target:self.accept()
        except Exception as e:QMessageBox.warning(self,tr('Check project'),str(e))
    def take(self):
        i=self.list.currentRow()
        if 0<=i<len(self.paths):self.choose(self.paths[i])
    def latex(self):
        name,_=QFileDialog.getOpenFileName(self,tr('Select the main LaTeX file'),str(Path.home()),'LaTeX (*.tex)')
        if name:self.choose(name)
    def browse(self):
        name=QFileDialog.getExistingDirectory(self,tr('Choose a project folder'),str(LAUNCH_DIR))
        if name:self.choose(name)
    def archive(self,source=None):
        if not source or isinstance(source,bool):
            source,_=QFileDialog.getOpenFileName(self,tr('Choose a project ZIP'),str(LAUNCH_DIR),'easy latex / LaTeX (*.zip)')
        if not source:return
        folder=QFileDialog.getExistingDirectory(self,tr('Where to extract the project into a new folder'),str(Path(source).parent))
        if not folder:return
        try:self.choose(import_zip(source,folder))
        except Exception as e:QMessageBox.warning(self,tr('Open ZIP'),str(e))
    def openZotero(self):
        from zotero_ui import choose_project
        target=choose_project(self)
        if target:self.choose(target,from_zotero=True)
    def tutorial(self):
        from demo import create_demo
        folder=QFileDialog.getExistingDirectory(self,tr('Where to create a new tutorial folder'),str(Path.home()))
        if not folder:return
        try:
            target=create_demo(new_name(Path(folder),'easy latex tutorial'))
            QMessageBox.information(self,tr('Try tutorial'),
                tr('In this working copy, the simulated amplitude has changed from 1.00 mm to 0.80 mm.\n\n1. Click Review results at the bottom.\n2. Open Fig1, run a Python preview and apply the new figure.\n3. In Linked values, select and approve Peak. Check the abstract and table for updates.\n\nYou can restore the 1.00 mm copy in Project versions.'))
            self.choose(target)
        except Exception as exc:QMessageBox.warning(self,tr('Try tutorial'),str(exc))

    def create(self):
        from journal_ui import NewPaper
        options=NewPaper(self)
        if options.exec()!=QDialog.Accepted:return
        folder,_=QFileDialog.getSaveFileName(self,tr('New project folder name'),str(new_name(Path.home()/'Documents' if (Path.home()/'Documents').is_dir() else LAUNCH_DIR,'Manuscript')),tr('Project folder (*)'))
        if not folder:return
        try:self.choose(options.make(folder))
        except Exception as e:QMessageBox.warning(self,tr('New project'),str(e))
    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls() and event.mimeData().urls()[0].isLocalFile():event.acceptProposedAction()
    def dropEvent(self,event):
        p=Path(event.mimeData().urls()[0].toLocalFile())
        if p.suffix.lower()=='.zip':self.archive(p)
        else:self.choose(p)
