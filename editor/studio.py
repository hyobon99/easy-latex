"""Local manuscript desktop editor with optional local desktop integrations."""
from __future__ import annotations
from i18n import tr
import sys,os,time,traceback,datetime as dt,re,json,zipfile,contextlib
from pathlib import Path
import host
ROOT=host.ROOT

os.environ.setdefault('QT_LOGGING_RULES','qt.qpa.fonts.warning=false')
from PySide6.QtCore import Qt,QTimer,QProcess,QProcessEnvironment,QLockFile,QUrl,Signal,QPoint,QSize,QEvent,QRegularExpression
from PySide6.QtGui import (QFont,QColor,QTextCursor,QKeySequence,QShortcut,QAction,QIcon,QDesktopServices,QTextDocument)
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QLabel,QFrame,QPushButton,QAbstractSpinBox,
  QHBoxLayout,QVBoxLayout,QLineEdit,QDialog,QListWidget,QListWidgetItem,QCheckBox,QStackedWidget,QMenu,QSpinBox,
  QMessageBox,QFileDialog,QSplitter,QSizePolicy,QToolButton,QTextEdit,QPlainTextEdit,QAbstractItemView)
from workspace import Project,Sync,Conflict,read_text,atomic,read_aux,diagnosis,ENGINE,FLAGS
from manuscript import parse,bibliography,clean,chip_label
from editors import Source,Visual,font,units
from prose_tools import ProseTools
from tracked import ReviewConflict,TrackedEdits
from preview import Preview
from theme import FittingLabel,button,row,vbox,icon,lab,separator

def timer(parent,ms,fun,once=True):
    t=QTimer(parent);t.setSingleShot(once);t.setInterval(ms);t.timeout.connect(fun)
    return t

class Choices(QDialog):
    def __init__(self,parent,title,items,verb,search=None,width=640,info=''):
        super().__init__(parent)
        self.setWindowTitle(title);self.resize(width,520);self.setMinimumSize(455,340)
        self.value=None
        self.all=items
        lay=QVBoxLayout(self);lay.setContentsMargins(18,15,18,15);lay.setSpacing(10)
        lay.addWidget(lab(title,'strong'))
        if info:
            bl=lab(info,'tip');bl.setWordWrap(True);lay.addWidget(bl)
        self.find=QLineEdit();self.find.setClearButtonEnabled(True);self.find.setPlaceholderText(search if search is not None else tr('Search'))
        self.find.textChanged.connect(self.populate)
        self.find.installEventFilter(self);lay.addWidget(self.find)
        self.list=QListWidget();self.list.setWordWrap(True);self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.itemDoubleClicked.connect(self.take)
        lay.addWidget(self.list,1)
        ft=QHBoxLayout()
        self.count=lab('','subtle');ft.addWidget(self.count);ft.addStretch()
        ft.addWidget(button(tr('Cancel'),self.reject))
        self.go=button(verb,self.take,role='primary')
        self.go.setDefault(True)
        ft.addWidget(self.go);lay.addLayout(ft)
        self.populate('')
        self.find.setFocus()
    def eventFilter(self,obj,event):
        if obj is self.find and event.type()==QEvent.KeyPress:
            k=event.key()
            if k in (Qt.Key_Down,Qt.Key_Up):
                self.list.setCurrentRow(max(0,min(self.list.count()-1,self.list.currentRow()+(1 if k==Qt.Key_Down else -1))))
                return True
        return super().eventFilter(obj,event)
    def populate(self,query):
        self.list.clear()
        words=query.lower().split()
        for i,(label,_,keywords) in enumerate(self.all):
            if not all(w in (label+' '+keywords).lower() for w in words):continue
            a=QListWidgetItem(label);a.setData(Qt.UserRole,i);a.setToolTip(label[:300]);self.list.addItem(a)
        self.list.setCurrentRow(0);self.go.setEnabled(self.list.count()>0)
        self.count.setText(f'{self.list.count()} / {len(self.all)}')
    def take(self,*args):
        if not self.list.currentItem():return
        self.value=self.all[self.list.currentItem().data(Qt.UserRole)][1]
        self.accept()

class PageInput(QLineEdit):
    valueChanged=Signal(int)
    def __init__(self):
        super().__init__('1')
        self.setAlignment(Qt.AlignCenter)
        self.setMaxLength(4)
        self.maximum=999
        self.current=1
        self.editingFinished.connect(self.acceptValue)
        self.setToolTip(tr('Enter a page number and press Enter'))
    def setMaximum(self,n):self.maximum=n
    def setValue(self,n):
        self.current=min(self.maximum,max(1,n))
        self.setText(str(self.current))
    def value(self):return self.current
    def acceptValue(self):
        n=int(self.text()) if self.text().isdecimal() else self.current
        self.setValue(n)
        self.valueChanged.emit(self.current)

from language_ui import EditorLabels, change_language, configure_qt, language_button, refresh_language_controls
from actions import Integration,DEFAULT
from desk import ResearchTools
class Studio(ResearchTools,Integration,QMainWindow):
    def __init__(self,root=DEFAULT):
        super().__init__()
        host.prepare_compiler()
        self.pr=Project(root)
        self.lock=QLockFile(str(self.pr.state/'editor.lock'))
        self.lock.setStaleLockTime(0)
        if not self.lock.tryLock(40):raise RuntimeError(tr('This manuscript is already open. Use the existing editor window.'))
        self.setWindowTitle('easy latex   ·   '+self.pr.base.name+'   /   main.tex')
        self.setWindowIcon(icon('brand',d=48))
        self.resize(1540,948)
        self.setMinimumSize(940,610)
        self.view='visual'
        self.line=min(67,max(1,len(read_text(self.pr.main).splitlines())))
        self.busy=False;self.pending=False;self.dirty=False;self.suppress=False
        self.runningStamp='';self.runningRaw=b'';self.conflict=False
        self.lastLine=0;self.errLine=0;self.warnText='';self.stopping=False;self.lastGood=False
        self.cites={};self.labels={}
        self.prevStatus='';self.currentWarnings='';self.withAssets=False
        self.projectStamp=self.pr.other_stamp()
        self.prog=QProcess(self)
        self.prog.setProcessChannelMode(QProcess.MergedChannels)
        self.prog.setProgram(str(ENGINE))
        if host.MAC:
            child=QProcessEnvironment()
            for k,v in host.clean_external_env().items():child.insert(k,v)
            self.prog.setProcessEnvironment(child)
        self.prog.setArguments(FLAGS)
        self.prog.setWorkingDirectory(str(self.pr.build))
        self.prog.finished.connect(self.finished)
        self.prog.errorOccurred.connect(self.engineError)
        self.saveTimer=timer(self,345,self.save)
        self.buildTimer=timer(self,720,self.startBuild)
        self.jumptimer=timer(self,180,self.follow)
        self.watch=timer(self,1650,self.watchFiles,False)
        self.timeout=timer(self,120000,self.cancelCompile)
        self.exitTimer=timer(self,100,self.finishClosing,False)
        self.closing=False
        self.ui=EditorLabels()
        self.makeUi()
        if host.MAC:
            for child in self.findChildren(QWidget):
                if child.toolTip():child.setToolTip(host.shortcut_label(child.toolTip()))
        self.shortcuts()
        self.setup()
        self.updateResearch(True)
    def makeUi(self):
        root=QWidget();self.setCentralWidget(root)
        lay=vbox(root)
        top,h=row('top',17,9,59)
        brand=lab('');brand.setPixmap(icon('brand',d=31).pixmap(31,31))
        h.addWidget(brand);h.addWidget(lab('easy latex','brand'))
        h.addSpacing(6);h.addWidget(separator());h.addSpacing(3)
        self.installProjectMenu(h)
        self.status=FittingLabel(tr('Getting ready'),'status')
        self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.status.setMinimumWidth(60);h.addSpacing(6);h.addWidget(self.status,1)
        self.researchMenu(h)
        self.zoteroButton=self.ui.button('Zotero',None,'cloud',tip='Save a version or continue work from Zotero')
        self.zoteroMenu=QMenu(self)
        self.ui.action(self.zoteroMenu,'Save to Zotero…',self.saveZotero)
        self.ui.action(self.zoteroMenu,'Open from Zotero…',self.openZotero)
        self.zoteroButton.setMenu(self.zoteroMenu)
        h.addWidget(self.zoteroButton)
        self.historyButton=self.ui.button('History',self.history,'history',tip='View or restore an earlier manuscript.')
        h.addWidget(self.historyButton)
        h.addWidget(self.ui.button('',self.folder,'folder',tip='Folder containing the manuscript and PDF'))
        self.runBtn=self.ui.button('Compile',self.manual,'compile','outline','Compile now  ·  Ctrl + Enter')
        h.addWidget(self.runBtn)
        self.exportBtn=self.ui.button('Export',None,'export','primary')
        self.exMenu=QMenu(self)
        self.exPdf=self.ui.action(self.exMenu,'Save current PDF…',self.exportPdf)
        self.ui.action(self.exMenu,'Submission checks and ZIP…',lambda:self.research('journal'))
        self.ui.action(self.exMenu,'Save LaTeX ZIP with referenced files…',self.exportZip)
        self.ui.action(self.exMenu,'Save research ZIP with code, data and revisions…',self.exportResearch)
        self.ui.action(self.exMenu,'Save to Zotero…',self.saveZotero)
        self.ui.action(self.exMenu,'Save a copy of main.tex…',self.exportTex)
        self.exMenu.addSeparator()
        self.ui.action(self.exMenu,'View compile log',self.showLog)
        self.ui.action(self.exMenu,'User guide',self.help)
        self.exportBtn.setMenu(self.exMenu);h.addWidget(self.exportBtn);lay.addWidget(top)
        self.errbar,x=row('error',15,8,43)
        self.err=lab('','err');self.err.setMinimumWidth(60);self.err.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        x.addWidget(self.err,1)
        self.errBtn=self.ui.button('Go to error',self.openError,role='inline');x.addWidget(self.errBtn)
        self.logBtn=self.ui.button('Log',self.showLog,role='inline');x.addWidget(self.logBtn)
        x.addWidget(self.ui.button('',self.closeNotice,'cross','plain','Dismiss notice'))
        lay.addWidget(self.errbar);self.errbar.hide()
        self.split=QSplitter(Qt.Horizontal);self.split.setHandleWidth(3)
        self.split.setChildrenCollapsible(False)
        left=QWidget();left.setMinimumWidth(392);ll=vbox(left)
        bar,a=row('strip',11,4,49)
        tabs,t=row('tabs',3,1,35)
        self.pBtn=self.ui.button('Visual',lambda:self.setView('visual'),role='switch')
        self.sBtn=button('LaTeX',lambda:self.setView('source'),role='switch')
        for b in (self.pBtn,self.sBtn):b.setCheckable(True);t.addWidget(b)
        self.pBtn.setChecked(True)
        a.addWidget(tabs)
        a.addStretch()
        a.addWidget(self.ui.button('Outline',self.outline,'outline',tip='Jump to sections, figures, tables or references  ·  Ctrl + G'))
        a.addWidget(self.ui.button('Figures',lambda:self.openPlots(),'graph',tip='Edit plots in Python or an installed copy of MATLAB  ·  Ctrl + Shift + F'))
        a.addWidget(self.ui.button('Cite',lambda:self.cite(),'cite',tip='Manage and cite references  ·  Ctrl + Shift + C'))
        a.addWidget(self.ui.button('',self.search,'search','plain','Find in manuscript  ·  Ctrl + F'))
        ll.addWidget(bar)
        self.bodyTools=ProseTools(self)
        ll.addWidget(self.bodyTools)
        self.searchbar,f=row('findbar',10,4,44)
        self.query=QLineEdit();self.query.setPlaceholderText(tr('Search LaTeX source'));self.query.setClearButtonEnabled(True)
        self.query.returnPressed.connect(self.findNext)
        f.addWidget(self.query,1)
        self.findCount=lab('','subtle');f.addWidget(self.findCount)
        f.addWidget(self.ui.button('',lambda:self.findNext(True),'prev',tip='Previous match'))
        f.addWidget(self.ui.button('',lambda:self.findNext(False),'next',tip='Next match'))
        f.addWidget(self.ui.button('',self.endSearch,'cross',tip='Close search'))
        ll.addWidget(self.searchbar);self.searchbar.hide()
        self.stack=QStackedWidget()
        self.prose=Visual();self.source=Source()
        self.prose.tools=self.bodyTools
        self.prose.verticalScrollBar().valueChanged.connect(self.bodyTools.dismiss)
        self.stack.addWidget(self.prose);self.stack.addWidget(self.source)
        ll.addWidget(self.stack,1)
        self.split.addWidget(left)
        right=QWidget();right.setMinimumWidth(445);rl=vbox(right)
        toolbar,u=row('strip',10,3,49)
        self.pdfLabel=lab(tr('PDF preview'),'strong')
        u.addWidget(self.pdfLabel);u.addStretch()
        u.addWidget(self.ui.button('',lambda:self.preview.go(self.preview.current-1),'prev',tip='Previous page'))
        self.page=PageInput();self.page.setFixedWidth(44)
        self.page.valueChanged.connect(lambda n:self.preview.go(n-1))
        u.addWidget(self.page);self.total=lab('/ –','counter');u.addWidget(self.total)
        u.addWidget(self.ui.button('',lambda:self.preview.go(self.preview.current+1),'next',tip='Next page'))
        u.addSpacing(3);u.addWidget(separator());u.addSpacing(3)
        u.addWidget(self.ui.button('',lambda:self.zoomBy(-1),'minus',tip='Zoom out'))
        self.zoomButton=button(tr('Page width ▾'),role='inline')
        self.zoomButton.setMinimumWidth(74)
        self.zmenu=QMenu(self)
        self.zopts={'width':tr('Page width'),'text':tr('Text width'),'page':tr('Full page')}
        self.zopts.update({k:str(k)+'%' for k in (60,75,90,100,110,125,150,175,200,250)})
        for k,label in self.zopts.items():
            self.zmenu.addAction(label,lambda checked=False,s=k:self.setZoom(s))
        self.zoomButton.setMenu(self.zmenu)
        u.addWidget(self.zoomButton)
        u.addWidget(self.ui.button('',lambda:self.zoomBy(1),'plus',tip='Zoom in'))
        u.addStretch()
        self.link=QCheckBox(tr('Sync'));self.link.setChecked(True)
        self.link.setToolTip(tr('Follow the editing position in the PDF.'))
        self.link.toggled.connect(lambda b:self.follow(True) if b else None)
        u.addWidget(self.link)
        self.preview=Preview()
        self.preview.zoomRequested.connect(self.zoomBy)
        self.preview.pageChanged.connect(self.updatePage)
        self.preview.picked.connect(self.fromPdf)
        rl.addWidget(toolbar);rl.addWidget(self.preview,1)
        self.split.addWidget(right);self.split.setSizes([700,840])
        self.split.setStretchFactor(0,1);self.split.setStretchFactor(1,1)
        self.split.splitterMoved.connect(self.condense)
        self.navPanel(lay)
        foot,z=row('foot',14,10,35)
        self.pos=lab('main.tex','subtle')
        z.addWidget(self.pos)
        z.addWidget(separator())
        self.hint=FittingLabel(tr('Double-click text or a figure in the PDF to edit it.'),'tip')
        self.hint.setMinimumWidth(100);self.hint.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        z.addWidget(self.hint,1)
        z.addWidget(self.dataBtn)
        self.languageButton=language_button(self,self.switchLanguage)
        z.addWidget(self.languageButton)
        self.timing=lab(tr('Local editing'),'subtle');z.addWidget(self.timing)
        z.addWidget(self.ui.button('',self.help,'help',tip='User guide  ·  F1'))
        lay.addWidget(foot)
        self.prose.changed.connect(self.visualChanged);self.prose.activated.connect(self.located)
        self.prose.openCode.connect(self.handleCode)
        self.source.textChanged.connect(self.changed)
        self.source.cursorPositionChanged.connect(self.sourcePos)
    def switchLanguage(self,code):
        self.bodyTools.dismiss()
        if not change_language(self,code):return
        self.ui.refresh()
        self.bodyTools.ui.refresh()
        refresh_language_controls(self.languageButton,[self.languageMenu,self.languageButton.menu()])
        self.query.setPlaceholderText(tr('Search LaTeX source'))
        self.page.setToolTip(tr('Enter a page number and press Enter'))
        self.link.setText(tr('Sync'))
        self.link.setToolTip(tr('Follow the editing position in the PDF.'))
        self.preview.viewport().setToolTip(host.shortcut_label(tr('Double-click a sentence to edit it on the left. Use Ctrl + wheel to zoom.')))
        self.zopts.update(width=tr('Page width'), text=tr('Text width'), page=tr('Full page'))
        for action,label in zip(self.zmenu.actions(),self.zopts.values()):action.setText(label)
        self.zoomButton.setText(self.zopts.get(self.preview.zoom,self.zopts['width'])+' ▾')
        self.prose.refreshLanguage(self.source.toPlainText())
        self.bodyTools.math.hint.setText(tr('↑ ↓  Navigate     Enter / Tab  Insert     Esc  Close'))
        self.bodyTools.refresh()
        self.bodyTools.refreshTranslation()
        if self.bodyTools.track.error:self.bodyTools.trackButton.setToolTip(self.bodyTools.track.error)
        self.hint.setText(host.shortcut_label(tr('Ctrl + E  Visual editor     ·     Ctrl + F  Find     ·     Ctrl + Enter  Compile') if self.view=='source' else tr('Double-click text or a figure in the PDF to edit it.')))
        self.timing.setText(tr('Tectonic   ·   {0} s', self.lastDuration) if hasattr(self,'lastDuration') else tr('Local editing'))
        self.statusText(*self.statusSource)
        if self.errbar.isVisible():
            self.errBtn.setText(tr('Review update') if self.conflict else tr('Go to line'))
            self.err.setText((tr('Line {0}',self.errLine)+'  ·  ' if self.errLine else '')+self.warnText[:170])
        if self.searchbar.isVisible() and self.query.text():
            self.findCount.setText(tr('Line {0}',self.source.currentLine()) if self.source.textCursor().hasSelection() else tr('No matches'))
        self.located(self.line,False)
        self.condense()
        self.updateResearch(True)
    def shortcuts(self):
        self.keys=[]
        self.insertShortcut=QShortcut(QKeySequence(Qt.Key_Insert),self)
        self.insertShortcut.setAutoRepeat(False)
        self.insertShortcut.activated.connect(self.bodyTools.toggle)
        def bind(key,fn):
            sc=QShortcut(QKeySequence(key),self);sc.activated.connect(fn);self.keys.append(sc)
        for seq,fn in [('Ctrl+S',self.manual),('Ctrl+Return',self.manual),('Ctrl+Enter',self.manual),
                       ('Ctrl+G',self.outline),('Ctrl+Shift+F',self.openPlots),('Ctrl+Shift+C',self.cite),('Ctrl+F',self.search),
                       ('F3',self.findNext),('Shift+F3',lambda:self.findNext(True)),('F1',self.help),
                       ('Ctrl+Shift+S',self.exportZip),('Ctrl+E',self.toggleView),
                       ('Ctrl+Shift+E',self.bodyTools.toggle),
                       ('Esc',self.endSearch),('Ctrl+Shift+L',lambda:self.follow(True))]:bind(seq,fn)
    def setup(self):
        p=self.pr
        self.suppress=True
        self.source.setPlainText(read_text(p.main))
        self.readLabels()
        self.prose.load(self.source.toPlainText(),self.cites,self.labels)
        self.source.jump(self.line,focus=False)
        if not self.prose.fields:
            self.view='source';self.stack.setCurrentWidget(self.source)
            self.bodyTools.hide()
            self.insertShortcut.setEnabled(False)
            self.sBtn.setChecked(True);self.pBtn.setChecked(False)
        prefs={}
        try:prefs=json.loads(read_text(p.state/'layout.json'))
        except Exception:pass
        self.link.setChecked(bool(prefs.get('link',True)))
        self.suppress=False
        try:
            if p.preview.is_file():
                self.loadPreview()
                self.lastGood=(p.last==p.good.read_bytes())
            elif p.pdf.exists():self.preview.load(p.pdf.read_bytes(),Sync())
        except Exception:
            self.lastGood=False
        self.line=int(prefs.get('line',67 if len(self.prose.fields)>20 else next(iter(self.prose.fields),1)))
        self.located(self.line,False)
        self.statusText('Ready' if self.lastGood else 'Preparing PDF')
        self.exPdf.setEnabled(self.lastGood)
        def syncUi():
            if self.stopping:return
            self.condense()
            if prefs.get('zoom') in self.zopts:self.setZoom(prefs['zoom'])
            if prefs.get('view')=='source':self.setView('source',self.line)
            elif prefs and self.view=='visual':self.prose.go(self.line)
            if prefs.get('page'):self.preview.go(int(prefs['page'])-1)
            if 'scroll' in prefs:self.preview.verticalScrollBar().setValue(int(prefs['scroll']))
            if not prefs:
                self.preview.setFocus()
                self.prose.verticalScrollBar().setValue(0)
                self.preview.go(0)
            try:
                if p.stage()!=read_text(p.state/'preview.sha') or not self.lastGood or not p.pdf.exists():self.startBuild()
                elif p.pdf.read_bytes()!=p.preview.read_bytes():
                    self.lastGood=False
                    self.startBuild()
                else:self.statusText('Saved  ·  PDF up to date')
            except (OSError,Conflict) as e:self.issue(str(e))
            self.watch.start()
            if self.bodyTools.track.error:self.issue(self.bodyTools.track.error,kind='warn')
        QTimer.singleShot(100,self,syncUi)
    def loadPreview(self):
        p=self.pr
        sync=Sync(read_text(p.good),(p.state/'preview.synctex.gz').read_bytes())
        self.preview.load(p.preview.read_bytes(),sync)
    def readLabels(self):
        self.cites,self.labels=read_aux(read_text(self.pr.state/'preview.aux'))
        try:
            from metrics import metrics
            self.labels.update({'RSvalue:'+k:str(r['value']) for k,r in metrics(self.pr).items()})
        except (KeyError,ValueError,OSError):pass
        self.cites.update({entry[2]:str(i) for i,entry in enumerate(bibliography(self.source.toPlainText()),1)})
    def condense(self,*_):
        # Keep the primary actions reachable on smaller laptop screens.
        compact=self.width()<1220
        self.zoteroButton.setText('' if compact else 'Zotero')
        self.zoteroButton.setAccessibleName('Zotero')
        for control,source in ((self.navBtn,'Navigate'),(self.historyButton,'History')):
            label=tr(source)
            control.setAccessibleName(label)
            control.setText('' if compact else label)
        self.pdfLabel.setText(tr('PDF preview') if self.preview.width()>=535 else "PDF")
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'preview'):self.condense()
    def updatePage(self,k,total):
        self.page.blockSignals(True);self.page.setMaximum(total);self.page.setValue(k);self.page.blockSignals(False)
        self.total.setText('/ '+str(total))
    def setZoom(self,value):
        self.preview.zoomTo(value)
        self.zoomButton.setText(self.zopts[value]+' ▾')
    def zoomBy(self,dir):
        a=self.preview.scale*.75*100
        steps=[k for k in self.zopts if isinstance(k,int)]
        if dir>0:self.setZoom(next((n for n in steps if n>a+1),steps[-1]))
        else:self.setZoom(next((n for n in reversed(steps) if n<a-1),steps[0]))
    def toggleView(self):
        self.setView('source' if self.view=='visual' else 'visual')
    def setView(self,v,n=None,word='',occ=0,fromPdf=False):
        if n is None:n=self.line
        n=max(1,min(n,self.source.blockCount()))
        self.jumptimer.stop()
        self.suppress=True
        self.view=v
        self.bodyTools.dismiss()
        self.bodyTools.setVisible(v=='visual')
        self.insertShortcut.setEnabled(v=='visual')
        self.pBtn.setChecked(v=='visual');self.sBtn.setChecked(v=='source')
        if v=='source':
            self.stack.setCurrentWidget(self.source)
            self.source.jump(n,word,occ)
            self.hint.setText(host.shortcut_label(tr('Ctrl + E  Visual editor     ·     Ctrl + F  Find     ·     Ctrl + Enter  Compile')))
        else:
            self.searchbar.hide()
            if self.prose.isStale:
                self.readLabels()
                self.prose.load(self.source.toPlainText(),self.cites,self.labels)
            self.stack.setCurrentWidget(self.prose)
            self.prose.go(n,word,occ)
            n=self.prose.selected or n
            self.hint.setText(tr('Double-click text or a figure in the PDF to edit it.'))
        self.suppress=False
        self.located(n,False)
        if not fromPdf and self.link.isChecked():self.follow()
    def located(self,n,sync=True):
        if self.suppress:return
        self.line=n
        self.pos.setText('main.tex  ·  '+tr('Line {0}',n))
        if self.lastLine!=n:
            for k in [self.lastLine,n]:
                if k in self.prose.rows:
                    row=self.prose.rows[k]
                    row.setProperty('editing',k==n and self.view=='visual' and self.prose.selected==n)
                    row.style().unpolish(row);row.style().polish(row);row.update()
            self.lastLine=n
        if self.link.isChecked() and sync:self.jumptimer.start()
    def sourcePos(self):
        if self.view=='source' and not self.suppress:self.located(self.source.currentLine())
    def fromPdf(self,line,word,occ):
        n=self.preview.sync.mapped(line,self.source.toPlainText())
        if self.graphAt(n):self.openPlots(self.graphAt(n));return
        part=self.prose.nearest(n) if self.view=='visual' else None
        mode='source' if self.view=='source' or (part and part.source and part.kind!='lead') else 'visual'
        self.setView(mode,n,word,occ,True)
        self.hint.setText(host.shortcut_label(tr('PDF selection  ·  Line {0}     |     Ctrl + E  Switch editor',n)))
    def follow(self,force=False):
        if self.suppress or self.stopping or (not self.link.isChecked() and not force):return
        n=self.preview.sync.mapped(self.line,self.source.toPlainText(),True)
        self.preview.follow(n,force)
    def visualChanged(self,n,val):
        if self.suppress or self.view!='visual':return
        self.located(n,False)
        self.source.editLine(n,val)
        self.prose.parts[n].text=val[len(self.prose.parts[n].prefix):len(val)-len(self.prose.parts[n].suffix)]
        QTimer.singleShot(0,self,lambda:self.prose.reveal(n) if self.line==n else None)
    def changed(self):
        if self.suppress:return
        if self.view=='source':self.prose.isStale=True
        self.navPending.start()
        self.dirty=True;self.lastGood=False
        self.exPdf.setEnabled(False)
        self.statusText('Editing','wait')
        self.saveTimer.start()
        self.buildTimer.start(720)
    def statusText(self,value,kind='ok'):
        self.statusSource=(value,kind)
        value=tr(value)
        color={'ok':'#086f61','wait':'#8d5d18','bad':'#ab3e2c'}[kind]
        self.status.setStyleSheet(f'color:{color};')
        self.status.setText('●  '+value);self.status.setToolTip(value)
    def issue(self,msg,line=0,kind='error'):
        self.errLine=line
        self.warnText=msg
        self.err.setToolTip(msg)
        self.err.setText((tr('Line {0}',line)+'  ·  ' if line else '')+msg[:170])
        self.errBtn.setVisible(bool(line or self.conflict))
        self.errBtn.setText(tr('Review update') if self.conflict else tr('Go to line'))
        self.logBtn.setVisible(not self.conflict)
        self.errbar.show()
        if kind=='error':self.statusText('Showing last successful PDF','bad')
        elif kind=='warn':self.statusText('Compile warning','wait')
    def closeNotice(self):
        if self.conflict:self.resolveConflict()
        else:self.errbar.hide()
    def openError(self):
        if self.conflict:self.resolveConflict()
        elif self.errLine:self.setView('source',self.errLine)
    def save(self):
        if self.stopping:return False
        self.saveTimer.stop()
        s=self.source.toPlainText()
        if self.conflict:
            atomic(self.pr.state/'pending-edit.tex',self.pr.encode(s));return False
        try:
            if self.dirty:
                if not self.undoSidecars(s):self.pr.save(s)
                self.dirty=False
                self.statusText('Saved  ·  PDF pending','wait')
            self.bodyTools.track.flush(s)
            return True
        except ReviewConflict as e:
            return self.resolveReviewConflict(str(e))
        except Conflict as e:
            self.conflict=True;self.issue(str(e));self.statusText('Save conflict','bad');return False
        except OSError as e:
            self.issue(tr('Could not save file  ')+str(e));self.statusText('Save failed','bad');return False
    def resolveReviewConflict(self,message):
        d=QMessageBox(self)
        d.setWindowTitle(tr('Choose revision history'))
        d.setText(tr('Another app changed the revision history. Which copy do you want to keep?'))
        d.setInformativeText(message+tr(' The manuscript text will stay unchanged.'))
        local=d.addButton(tr("This window's history"),QMessageBox.AcceptRole)
        external=d.addButton(tr('History on disk'),QMessageBox.ActionRole)
        cancel=d.addButton(tr('Cancel'),QMessageBox.RejectRole)
        d.setDefaultButton(cancel)
        d.exec()
        choice=d.clickedButton()
        d.deleteLater()
        try:
            if choice==local:
                self.bodyTools.track.preserve_external()
                self.bodyTools.track.flush(self.source.toPlainText())
                self.hint.setText(tr("Kept this window's history. The external history is in .session."))
            elif choice==external:
                replacement=TrackedEdits(self.pr)
                if replacement.error:raise OSError(replacement.error)
                self.bodyTools.track=replacement
                self.bodyTools.reason.clear()
                self.bodyTools.paintColor()
                self.prose.isStale=True
                if self.view=='visual':self.setView('visual',self.line)
                self.hint.setText(tr('Kept the history on disk. The previous window history is in .session.'))
            else:
                self.statusText('Check revision history','wait')
                return False
            return True
        except (OSError,ValueError) as e:
            self.issue(str(e))
            return False
    def manual(self):
        if not self.save():return
        self.buildTimer.stop()
        self.startBuild()
    def startBuild(self):
        if self.stopping:return
        self.buildTimer.stop()
        if not self.save():return
        if self.busy:self.pending=True;return
        self.pending=False
        try:
            self.runningStamp=self.pr.stage()
            self.runningRaw=self.pr.last
            self.projectStamp=self.pr.other_stamp()
            self.busy=True;self.timedOut=False
            self.statusText('Saved  ·  Compiling','wait')
            self.runBtn.setEnabled(False)
            self.started=time.monotonic()
            self.prog.start()
            self.timeout.start()
        except Conflict:
            self.checkConflict()
        except Exception as e:
            self.busy=False;self.issue(str(e))
    def cancelCompile(self):
        if self.busy:self.timedOut=True;self.prog.kill()
    def engineError(self,e):
        if self.stopping:return
        if e==QProcess.FailedToStart:
            self.busy=False;self.timeout.stop();self.runBtn.setEnabled(True)
            self.issue(tr('Could not start Tectonic. ')+self.prog.errorString())
    def finished(self,code,status):
        if self.stopping:return
        self.busy=False;self.timeout.stop()
        p=self.pr
        self.runBtn.setEnabled(True)
        out=bytes(self.prog.readAllStandardOutput()).decode('utf8','replace')
        log=read_text(p.build/'main.log')
        try:atomic(p.state/'compile.txt',(out+'\n'+log).encode('utf-8'))
        except OSError:pass
        if self.conflict:return
        if self.dirty or self.runningRaw!=p.last or self.pending:
            if not self.buildTimer.isActive():self.buildTimer.start(95)
            return
        try:
            if p.main.read_bytes()!=p.last:
                self.checkConflict();return
            if p.other_stamp()!=self.projectStamp:
                self.buildTimer.start(240);return
            secs=time.monotonic()-self.started
            self.lastDuration=format(secs, '.1f')
            self.timing.setText(tr('Tectonic   ·   {0} s', self.lastDuration))
            fail=code!=0 or self.timedOut or not (p.build/'main.pdf').is_file()
            ln,msg=diagnosis(log,out,fail)
            if fail:
                self.lastGood=False;self.exPdf.setEnabled(False)
                self.issue(tr('Compilation timed out.') if self.timedOut else msg,ln)
                return
            written=p.commit(self.runningRaw,self.runningStamp)
            self.loadPreview();self.readLabels()
            if self.view=='visual' and not self.prose.isStale:
                for field in self.prose.fields.values():field.updateLabels(self.cites,self.labels)
            self.lastGood=True
            self.exPdf.setEnabled(True)
            self.statusText('Saved  ·  PDF up to date')
            self.errbar.hide()
            if not written:
                self.issue(tr('Another app is using main.pdf. Close the file and recompile, or export the PDF.'),kind='warn')
            elif msg:self.issue(msg,ln,'warn')
            if self.link.isChecked() and self.focusWidget() not in (self.preview,self.page):
                self.preview.follow(self.line,flash=False)
        except Exception as e:
            self.issue(str(e))
    def watchFiles(self):
        if not self.stopping:self.updateResearch()
        if self.stopping or self.conflict or self.busy or self.dirty:return
        try:
            if not self.pr.main.exists() or self.pr.main.read_bytes()!=self.pr.last:
                self.checkConflict()
            elif self.pr.other_stamp()!=self.projectStamp:
                self.buildTimer.start(350)
        except OSError:pass
    def checkConflict(self):
        if self.conflict:return
        self.conflict=True
        self.lastGood=False
        self.exPdf.setEnabled(False)
        atomic(self.pr.state/'pending-edit.tex',self.pr.encode(self.source.toPlainText()))
        self.issue(tr('Another app changed the manuscript. Both versions are saved and autosave is paused.'))
        self.statusText('Check external changes','bad')
    def resolveConflict(self):
        if not self.conflict:return
        d=QMessageBox(self);d.setWindowTitle(tr('Choose manuscript'))
        d.setText(tr('Another editor changed main.tex. Which version will you continue with?'))
        d.setInformativeText(tr('Both versions will be kept in History.'))
        mine=d.addButton(tr('Manuscript in this window'),QMessageBox.AcceptRole)
        disk=d.addButton(tr('Manuscript on disk'),QMessageBox.ActionRole)
        disk.setEnabled(self.pr.main.exists())
        d.addButton(tr('Cancel'),QMessageBox.RejectRole);d.exec()
        if d.clickedButton() not in (mine,disk):return
        try:
            local=self.pr.encode(self.source.toPlainText())
            self.pr.snapshot(local,'local',True)
            if self.pr.main.exists():
                text=self.pr.load()
                self.pr.snapshot(self.pr.last,'external',True)
            else:
                atomic(self.pr.main,local)
                text=self.pr.load()
            self.conflict=False;self.errbar.hide()
            if d.clickedButton()==disk:self.replaceAll(text)
            else:self.dirty=True
            self.manual()
        except Exception as e:self.issue(str(e))
    def replaceAll(self,text):
        keep=self.view
        n=self.line
        self.suppress=True
        cur=QTextCursor(self.source.document());cur.select(QTextCursor.Document)
        cur.insertText(text)
        self.prose.isStale=True
        self.suppress=False
        self.setView(keep,n)
        self.changed()
    def history(self):
        if not self.save():return
        p=self.pr
        items=[]
        def add(q,label):
            if not q.exists():return
            src=read_text(q)
            title=re.search(r'\\title\{(.*)\}',src)
            seg=title[1].replace('\\\\',' ') if title else ''
            stamp=dt.datetime.fromtimestamp(q.stat().st_mtime).strftime('%Y-%m-%d   %H:%M:%S')
            items.append((tr('{0}    ·    {1}    ·    {2} lines\n{3}', label, stamp, len(src.splitlines()), seg[:90]),q,str(q.name)))
        add(p.initial,tr('Initial review copy'))
        add(p.good,tr('Last successful build'))
        for file in sorted(p.history.glob('*.tex'),reverse=True):
            suffix=file.stem.split('-')[-1]
            add(file,{'session':tr('Before editing'),'local':tr('Window copy'),'external':tr('External copy'),'restore':tr('Before restore'),'library':tr('Before bibliography changes'),'import':tr('Before importing another manuscript')}.get(suffix,tr('Automatic backup')))
        chooser=Choices(self,tr('Manuscript history'),items,tr('Inspect contents'),tr('Search date or title'),
                        info=tr('Copies saved before and during editing. The current version is also backed up before a restore.'))
        if chooser.exec()!=QDialog.Accepted:return
        src=read_text(chooser.value)
        current=self.source.toPlainText()
        expected=self.pr.sidecars()
        pair=self.pr.pairAt(chooser.value)
        diff=self.compareSource(current,src,expected,pair,tr('Selected manuscript'))
        if not diff:
            QMessageBox.information(self,tr('Saved versions'),tr('Identical to the current manuscript.'));return
        if self.textDialog(tr('Compare saved versions'),diff,True):
            try:self.commitText(src,pair,expected,'restore',current)
            except Exception as e:QMessageBox.warning(self,tr('Saved versions'),str(e))
    def textDialog(self,title,text,restore=False):
        d=QDialog(self);d.setWindowTitle(title);d.resize(830,610)
        lay=QVBoxLayout(d)
        v=QPlainTextEdit();v.setReadOnly(True);v.setFont(font('Consolas',14))
        v.setPlainText(text);v.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        lay.addWidget(v)
        foot=QHBoxLayout();foot.addStretch();foot.addWidget(button(tr('Close'),d.reject))
        if restore:foot.addWidget(button(tr('Import previous manuscript') if title==tr('Import manuscript  ·  Review changes') else tr('Restore this version'),d.accept,role='primary'))
        lay.addLayout(foot)
        return d.exec()==QDialog.Accepted
    def showLog(self):
        self.textDialog(tr('Compile log'),read_text(self.pr.state/'compile.txt') or read_text(self.pr.build/'main.log') or tr('The compile log will appear after an edit.'))
    def folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.pr.paper)))
    def help(self):
        from help_ui import show_guide
        show_guide(self)
    def exportData(self,name,pattern,b):
        p=self.pr
        dest,_=QFileDialog.getSaveFileName(self,tr('Export'),str(p.base/name),pattern)
        if not dest:return
        out=Path(dest).resolve()
        if out.is_relative_to(p.state.resolve()) or out.is_relative_to((ROOT/'editor').resolve()) or out.is_relative_to((ROOT/'runtime').resolve()) or out.is_relative_to((p.base/'plots').resolve()) or out==p.links.resolve() or (out.is_relative_to(p.paper.resolve()) and out.exists() and out not in (p.main,p.pdf)):
            QMessageBox.warning(self,tr('Export'),tr('Cannot overwrite manuscript files. Choose a different location.'));return
        try:
            if out==p.main:
                self.save();return
            if out==p.pdf and not b.startswith(b'%PDF'):raise ValueError(tr('Choose a different filename.'))
            atomic(out,b)
            self.hint.setText(tr('File saved   ·   ')+str(out));self.hint.setToolTip(str(out))
        except Exception as e:QMessageBox.warning(self,tr('Export'),str(e))
    def exportTex(self):
        self.exportData('main.tex','LaTeX (*.tex)',self.pr.encode(self.source.toPlainText()))
    def exportPdf(self):
        if self.lastGood and self.preview.raw:
            self.exportData('RS_manuscript.pdf','PDF (*.pdf)',self.preview.raw)
        else:self.issue(tr('Save once the PDF reflects your latest edits.'),kind='warn')
    def exportZip(self):
        if self.save():self.exportData('RS_LaTeX.zip','ZIP (*.zip)',self.pr.source_zip())
    def outline(self):
        opts=[]
        entries=parse(self.source.toPlainText())
        for r in entries:
            if r.kind not in ('lead','title','heading','subhead','figure') and not (r.kind=='caption' and r.prefix.startswith(r'\caption') and r.tag.startswith('Table')):continue
            name=clean(r.text,self.cites,self.labels)
            if r.kind=='subhead':name='      '+(r.tag+'   ' if r.tag else '')+name
            elif r.kind=='title':name=tr('Title and authors')
            elif r.kind=='lead':name='Abstract'
            elif r.kind=='heading' and r.tag and not r.source:name=r.tag+'   '+name
            elif r.kind in ('figure','caption'):name='      '+r.tag.split('  ·')[0]+'    '+name[:68]
            if self.preview.sync.byline:
                point=self.preview.sync.find(self.preview.sync.mapped(r.line,self.source.toPlainText(),True))
                name=tr('p. {0}     ', format(point.page+1, '>2'))+name
            opts.append((name,r.line,r.text+' '+r.tag))
        opts.append((tr('Search individual references'),-1,'references'))
        pick=Choices(self,tr('Outline'),opts,tr('Go to'),tr('Search by heading, figure number or table number'))
        if pick.exec()==QDialog.Accepted:
            if pick.value==-1:self.cite(True);return
            self.setView(self.view,pick.value)
            self.follow(True)
    def search(self):
        grab=self.source if self.view=='source' else self.prose.getField()
        selected=grab.textCursor().selectedText() if grab else ''
        if self.view!='source':self.setView('source',self.line)
        self.searchbar.show()
        self.query.setFocus()
        if selected and len(selected)<=160 and '\ufffc' not in selected:self.query.setText(selected)
        self.query.selectAll()
    def findNext(self,back=False):
        if self.searchbar.isHidden():self.search();return
        what=self.query.text()
        if not what:return
        opt=QTextDocument.FindBackward if back else QTextDocument.FindFlags()
        c=self.source.textCursor()
        found=self.source.document().find(what,c,opt)
        if found.isNull():
            c.movePosition(QTextCursor.End if back else QTextCursor.Start)
            found=self.source.document().find(what,c,opt)
        if found.isNull():
            self.findCount.setText(tr('No matches'));return
        self.findCount.setText(tr('Line {0}',found.blockNumber()+1))
        self.source.setTextCursor(found);self.source.centerCursor();self.located(found.blockNumber()+1)
    def endSearch(self):
        if self.searchbar.isVisible():
            self.searchbar.hide();self.source.setFocus()
    def finishClosing(self):
        if self.busy or self.buildTimer.isActive():return
        self.exitTimer.stop()
        self.centralWidget().setEnabled(True)
        self.closing=False
        if self.conflict or self.dirty:return
        self.close()
    def closeEvent(self,event):
        if self.closing:
            event.ignore();return
        if self.conflict:
            self.resolveConflict()
            if self.conflict:event.ignore();return
        flush=self.dirty or self.buildTimer.isActive()
        if not self.save():event.ignore();return
        if self.busy or flush:
            self.buildTimer.stop()
            if not self.busy:self.startBuild()
            elif self.runningRaw!=self.pr.last:self.pending=True
            if self.busy:
                event.ignore()
                self.closing=True
                self.centralWidget().setEnabled(False)
                self.statusText('Saving and closing','wait')
                self.exitTimer.start()
                return
        from zotero_ui import allow_close
        if not allow_close(self):
            event.ignore();return
        self.stopping=True
        self.bodyTools.shutdown()
        for t in (self.jumptimer,self.saveTimer,self.buildTimer,self.timeout,self.watch):t.stop()
        if self.busy:
            self.prog.kill();self.prog.waitForFinished(2500)
        try:
            if not self.lastGood:self.pr.snapshot(self.pr.last,'auto',True)
            atomic(self.pr.state/'layout.json',json.dumps(dict(view=self.view,line=self.line,zoom=self.preview.zoom,link=self.link.isChecked(),page=self.page.value(),scroll=self.preview.verticalScrollBar().value())).encode('utf8'))
        except OSError:pass
        self.lock.unlock()
        event.accept()

def run():
    app=QApplication.instance() or QApplication(sys.argv)
    from version import APP_NAME, VERSION
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    app.setStyle('Fusion')
    configure_qt(app)
    def exception(kind,err,tb):
        report=''.join(traceback.format_exception(kind,err,tb))
        try:atomic(STATE/'error.log',report.encode('utf-8'))
        except Exception:pass
        QMessageBox.critical(None,'easy latex',str(err)[:550])
    sys.excepthook=exception
    from home import Home,remember,project_root,resolve_project
    from localapps import STATE
    app.setQuitOnLastWindowClosed(False)
    target=None
    if len(sys.argv)==3 and sys.argv[1]=='--project':
        try:target=resolve_project(None,Path(sys.argv[2]))
        except (ValueError,OSError) as e:QMessageBox.warning(None,tr('Open project'),str(e))
    while True:
        if not target:
            home=Home()
            if len(sys.argv)==3 and sys.argv[1]=='--archive':
                path=sys.argv[2]
                sys.argv=sys.argv[:1]
                QTimer.singleShot(0,home,lambda:home.archive(path))
            result=home.exec()
            if result!=QDialog.Accepted:return 0
            target=home.target;home.deleteLater()
        try:
            window=Studio(target);remember(target)
            break
        except (ValueError,OSError,RuntimeError) as e:
            QMessageBox.information(None,'easy latex',str(e))
            target=None
    app.setQuitOnLastWindowClosed(True)
    size=app.primaryScreen().availableGeometry()
    if size.width()<1620 or size.height()<970:window.showMaximized()
    else:
        window.resize(min(1820,round(size.width()*.9)),min(1180,round(size.height()*.91)))
        window.move(size.center()-window.rect().center())
        window.show()
    return app.exec()
if __name__=='__main__':sys.exit(run())
