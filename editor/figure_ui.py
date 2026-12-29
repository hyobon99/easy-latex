"""Plot editing panel with deliberate, staged Python and MATLAB rendering."""
from i18n import tr
from pathlib import Path
import copy
from design_ui import Properties,mapping
from host import shortcut_label
from provenance import confirm_run,remember_figure,is_trusted
import re,sys,os,subprocess,shutil,time
from PySide6.QtCore import Qt,QSize,QTimer,QRectF,QUrl,Signal
from PySide6.QtGui import (QColor,QImage,QFont,QTextCharFormat,QFontMetrics,QPainter,QTextCursor,QKeySequence,
    QShortcut,QDesktopServices,QSyntaxHighlighter,QTextOption)
from PySide6.QtWidgets import (QLabel,QVBoxLayout,QHBoxLayout,QWidget,QFrame,QDialog,QMessageBox,QPushButton,QTabWidget,
    QMenu,QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox,QSplitter,QFileDialog,QPlainTextEdit,QSizePolicy,
    QScrollArea,QScrollBar,QCheckBox,QToolButton,QAbstractSpinBox,QApplication,QInputDialog)
from figtools import Artwork,DEFAULTS,catalog,matlab_path,file_bytes,stamp,checked
import pdf_engine
from editors import font,units,Gutter,Source
from theme import row,button,vbox,icon,lab,separator
from workspace import read_text,atomic

class ScriptColors(QSyntaxHighlighter):
    def __init__(self,doc):
        super().__init__(doc);self.lang='Python'
    def highlightBlock(self,s):
        rules=[(r'\b(import|from|for|as|in|if|else|range|def|return|class|with|assert|None|True|False|end|function|hold|on|off|nexttile|grid|figure)\b','#096578'),
               (r'\b\d+(\.\d+)?\b','#ad551e'),(r'\b\w+(?=\()','#125aaa'),
               (r'".*?"|' + r"'[^']*'",'#88457a')]
        for patt,clr in rules:
            for m in re.finditer(patt,s):self.setFormat(units(s[:m.start()]),units(m[0]),QColor(clr))
        if s.lstrip().startswith('#' if self.lang=='Python' else '%'):
            self.setFormat(0,units(s),QColor('#63846c'))

class ScriptEditor(QPlainTextEdit):
    def __init__(self):
        super().__init__()
        self.setViewportMargins(41,0,0,0)
        self.gutter=Gutter(self)
        self.updateRequest.connect(lambda *a:self.gutter.update())
        self.cursorPositionChanged.connect(self.markLine)
        self.markLine()
    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.gutter.setGeometry(0,0,41,self.height())
    def markLine(self):Source.markLine(self)

class ArtworkPreview(QWidget):
    picked=Signal(str,int)
    sampled=Signal(int,int,object)
    moved=Signal(int,float,float)
    def __init__(self):
        super().__init__();self.image=None
        self.drawn=QRectF();self.labels=[];self.over=-1
        self.map={}
        self.drag=None
        self.moving=None
        self.setMouseTracking(True)
        self.setMinimumSize(230,155);self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
    def setPdf(self,raw):
        self.labels=[];self.over=-1
        self.map={};self.drag=self.moving=None
        if raw is None:self.image=None;self.update();return
        size=checked(raw)
        with pdf_engine.Document(raw) as doc:
            seen={}
            for x0,y0,x1,y1,text in doc[0].lines():
                if not re.search(r'[a-zA-Z가-힣]{2}',text):continue
                self.labels.append((text,seen.get(text,0),(x0/size[0],y0/size[1],(x1-x0)/size[0],(y1-y0)/size[1])))
                seen[text]=seen.get(text,0)+1
            self.image=doc[0].image(min(3.3,2600/max(size)))
        self.update()
    def box(self,i):
        r=self.drawn
        x,y,w,h=self.labels[i][2]
        return QRectF(r.x()+x*r.width(),r.y()+y*r.height(),w*r.width(),h*r.height()).adjusted(-1,-1,1,1)
    def hit(self,pos):
        if self.drawn.isNull():return -1
        return next((i for i in range(len(self.labels)) if self.box(i).contains(pos)),-1)
    def legendAt(self,pos):
        r=self.drawn
        for i,ax in enumerate(self.map.get('axes',[])):
            legend=ax.get('legend')
            if legend:
                x,y,w,h=legend
                box=QRectF(r.x()+x*r.width(),r.y()+y*r.height(),w*r.width(),h*r.height())
                if box.contains(pos):
                    return i,box
        return None
    def nearest(self,pos):
        r=self.drawn
        if not r.contains(pos):return None
        best,distance=None,12**2
        x,y=pos.x()-r.x(),pos.y()-r.y()
        for a,ax in enumerate(self.map.get('axes',[])):
            for b,series in enumerate(ax.get('lines',[])):
                for p in series.get('points',[]):
                    d=(x-p[0]*r.width())**2+(y-p[1]*r.height())**2
                    if d<distance:best,distance=(a,b,p),d
        return best
    def mousePressEvent(self,e):
        found=self.legendAt(e.position())
        if found and e.button()==Qt.LeftButton:
            self.drag=(*found,e.position());self.moving=None
            self.setCursor(Qt.ClosedHandCursor);self.update();e.accept();return
        super().mousePressEvent(e)
    def mouseMoveEvent(self,e):
        pos=e.position()
        if self.drag:
            _,box,start=self.drag
            if (pos-start).manhattanLength()>3 or self.moving:
                frame=box.translated(pos-start)
                frame.moveLeft(max(self.drawn.left(),min(frame.left(),self.drawn.right()-box.width())))
                frame.moveTop(max(self.drawn.top(),min(frame.top(),self.drawn.bottom()-box.height())))
                self.moving=frame
                self.update()
            e.accept();return
        i=self.hit(pos)
        if i!=self.over:
            self.over=i;self.update()
        self.setCursor(Qt.OpenHandCursor if self.legendAt(pos) else Qt.PointingHandCursor if i>=0 else Qt.ArrowCursor)
    def leaveEvent(self,e):
        self.over=-1;self.unsetCursor();self.update()
    def mouseReleaseEvent(self,e):
        if e.button()==Qt.LeftButton and self.drag:
            a=self.drag[0]
            frame=self.moving
            self.drag=self.moving=None
            self.unsetCursor();self.update()
            if frame:
                self.moved.emit(a,(frame.x()-self.drawn.x())/self.drawn.width(),(frame.y()-self.drawn.y())/self.drawn.height())
                e.accept();return
        i=self.hit(e.position())
        if i>=0 and e.button()==Qt.LeftButton:self.picked.emit(*self.labels[i][:2]);e.accept();return
        if e.button()==Qt.LeftButton:
            sample=self.nearest(e.position())
            if sample:
                self.sampled.emit(*sample);e.accept();return
        super().mouseReleaseEvent(e)
    def paintEvent(self,e):
        p=QPainter(self);p.fillRect(self.rect(),QColor('#e9eef1'))
        if self.image is not None:
            canvas=self.rect().adjusted(12,12,-12,-12)
            size=self.image.size().scaled(canvas.size(),Qt.KeepAspectRatio)
            rect=QRectF((self.width()-size.width())/2,(self.height()-size.height())/2,size.width(),size.height())
            p.fillRect(rect.adjusted(-1,-1,1,2),QColor('#c8d4dc'))
            p.setRenderHint(QPainter.SmoothPixmapTransform);p.drawImage(rect,self.image)
            self.drawn=rect
            if 0<=self.over<len(self.labels):
                r=self.box(self.over)
                p.fillRect(r,QColor(12,150,133,34));p.setPen(QColor('#158676'));p.drawRect(r)
        if self.moving is not None:
            p.fillRect(self.moving,QColor(8,130,115,45))
            p.setPen(QColor('#057568'))
            p.drawRect(self.moving)
        p.end()

class FigureDialog(QDialog):
    def __init__(self,parent,key):
        super().__init__(parent)
        self.pr=parent.pr;self.catalog=catalog(self.pr)
        self.setWindowTitle(tr('Edit figures  ·  easy latex'))
        self.setMinimumSize(944,620);self.resize(1370,850)
        self.resultKey=None;self.changed=set();self.art=None
        self.candidate=None;self.loading=False;self.lang='Python';self.backend='Python'
        self.work=None;self.job=None;self.matlab=matlab_path()
        self.monitor=QTimer(self,interval=450);self.monitor.timeout.connect(self.poll)
        self.monitor.start();self.lastInbox=None;self.lastScript=None
        self.liveTimer=QTimer(self,interval=700,singleShot=True)
        self.liveTimer.timeout.connect(self.liveRender)
        self.createUI()
        self.choosePlot(key)
        self.keyrun=QShortcut(QKeySequence('Ctrl+Return'),self);self.keyrun.activated.connect(self.render)
        self.saveKey=QShortcut(QKeySequence('Ctrl+S'),self);self.saveKey.activated.connect(self.saveCode)
    def createUI(self):
        root=vbox(self)
        head,h=row('top',16,10,57)
        h.addWidget(lab(tr('Edit figures'),'brand'));h.addWidget(separator())
        self.pick=QComboBox();self.pick.setMinimumWidth(246)
        for k,(title,_) in self.catalog.items():
            self.pick.addItem(k.replace('Fig','Fig. ')+'    '+title if k!=title else k,k)
        self.pick.currentIndexChanged.connect(self.plotChanged)
        h.addWidget(self.pick);h.addStretch()
        self.matBtn=button(tr('Open FIG in MATLAB'),self.openFigure,role='outline',tip=tr('Edit graphics objects directly in MATLAB.'))
        self.matBtn.setVisible(bool(self.matlab))
        self.folder=button(tr('File'),self.showFolder,'folder',tip=tr('Figures, code and data folder'))
        self.more=button(tr('Load  ▾'),role='outline')
        menu=QMenu(self)
        menu.addAction(tr('Suggest plot code with AI…'),self.assist)
        menu.addAction(tr('Import PDF…'),self.importPdf)
        menu.addAction(tr('Open external edit'),self.inbox)
        menu.addAction(tr('Reload code from file'),self.reloadCode)
        menu.addSeparator();menu.addAction(tr('Restore from history…'),self.history)
        menu.addAction(tr('Load original figure and code'),self.original)
        self.more.setMenu(menu)
        h.addWidget(self.matBtn);h.addWidget(self.folder);h.addWidget(self.more);root.addWidget(head)
        settings,s=row('strip',16,8,52)
        self.engine=QComboBox()
        self.engine.setToolTip(tr('Choose the code for this figure. Python is built in. Running .m files uses your MATLAB installation.'))
        self.engine.setMinimumWidth(132);self.engine.currentIndexChanged.connect(self.engineChanged)
        s.addWidget(lab(tr('Code'),'strong'));s.addWidget(self.engine)
        s.addSpacing(4);s.addWidget(separator());s.addSpacing(4)
        self.fs=QSpinBox();self.fs.setRange(7,20);self.fs.setSuffix(' pt');self.fs.setFixedWidth(84)
        self.widthScale=QDoubleSpinBox();self.widthScale.setRange(.35,3);self.widthScale.setSingleStep(.1)
        self.widthScale.setDecimals(2);self.widthScale.setSuffix(' ×');self.widthScale.setFixedWidth(88)
        self.legend=QComboBox()
        for value,name in [('keep',tr('From code')),('northwest',tr('Top left')),('northeast',tr('Top right')),('southwest',tr('Bottom left')),('southeast',tr('Bottom right')),('best',tr('Auto'))]:self.legend.addItem(name,value)
        self.grid=QComboBox()
        for value,name in [('keep',tr('From code')),('on',tr('Show')),('off',tr('Hide'))]:self.grid.addItem(name,value)
        for t,c in [(tr('Text'),self.fs),(tr('Line width'),self.widthScale),(tr('Legend'),self.legend),(tr('Grid'),self.grid)]:
            s.addWidget(lab(t,'tip'));s.addWidget(c)
            if isinstance(c,QComboBox):c.currentIndexChanged.connect(self.invalidate)
            else:c.valueChanged.connect(self.invalidate)
            s.addSpacing(3)
        s.addStretch();self.reset=button(tr('Reset settings'),self.resetOptions,role='inline')
        s.addWidget(self.reset)
        root.addWidget(settings)
        splitter=QSplitter(Qt.Horizontal);splitter.setHandleWidth(3);splitter.setChildrenCollapsible(False)
        codePane=QWidget();codePane.setMinimumWidth(330)
        left=vbox(codePane)
        bar,b=row('strip',12,6,43)
        self.fname=lab('','strong');b.addWidget(self.fname)
        b.addStretch()
        self.findBox=QLineEdit();self.findBox.setPlaceholderText(tr('Find in code  ↵'));self.findBox.setClearButtonEnabled(True)
        self.findBox.setFixedWidth(135);self.findBox.returnPressed.connect(self.find)
        b.addWidget(self.findBox)
        self.save=button(tr('Save code'),self.saveCode,role='inline',tip=tr('Save code and settings only. The PDF stays unchanged.'))
        b.addWidget(self.save)
        left.addWidget(bar)
        self.code=ScriptEditor();self.code.setObjectName('script')
        self.code.setLineWrapMode(QPlainTextEdit.WidgetWidth);self.code.setFont(font('Consolas',14))
        self.code.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.code.setTabStopDistance(4*self.code.fontMetrics().horizontalAdvance(' '))
        self.code.document().setDocumentMargin(13)
        self.code.setFrameShape(QFrame.NoFrame)
        self.colors=ScriptColors(self.code.document())
        self.code.textChanged.connect(self.invalidate)
        left.addWidget(self.code,1)
        bottom,c=row('foot',12,7,38)
        self.lineNo=lab('','subtle');c.addWidget(self.lineNo)
        self.code.cursorPositionChanged.connect(lambda:self.lineNo.setText(tr('Line {0}',self.code.textCursor().blockNumber()+1)))
        c.addStretch();c.addWidget(lab(tr('Run only code you wrote or trust.'),'subtle'))
        c.addWidget(button(tr('AI suggestions'),self.assist,role='inline'))
        left.addWidget(bottom)
        self.tabs=QTabWidget()
        self.props=Properties(self)
        self.tabs.addTab(self.props,tr('Figure properties'))
        self.tabs.addTab(codePane,tr('Code'))
        splitter.addWidget(self.tabs)
        preview=QWidget();preview.setMinimumWidth(386);v=vbox(preview)
        bar,a=row('strip',11,6,43)
        self.originBtn=button(tr('Current figure'),lambda:self.showPreview(False),role='mode')
        self.draftBtn=button(tr('Proposed'),lambda:self.showPreview(True),role='mode')
        self.originBtn.setCheckable(True);self.draftBtn.setCheckable(True)
        a.addWidget(self.originBtn);a.addWidget(self.draftBtn);a.addStretch()
        self.clickHint=lab(tr('Select a line  ·  Drag the legend  ·  Click an axis label to find code'),'subtle')
        self.clickHint.setMinimumWidth(0);self.clickHint.setSizePolicy(QSizePolicy.Preferred,QSizePolicy.Preferred)
        a.addWidget(self.clickHint)
        a.addWidget(button(tr('Enlarge'),self.big,role='inline'))
        self.preview=ArtworkPreview()
        self.preview.picked.connect(self.locateLabel)
        self.preview.sampled.connect(self.props.inspectPoint)
        self.preview.moved.connect(self.props.dropLegend)
        self.preview.setToolTip(tr('Run a preview, click a line to inspect points or drag the legend. Click an axis label to find the code.'))
        v.addWidget(bar);v.addWidget(self.preview,1)
        bottom,c=row('foot',11,3,39)
        self.inputs=lab('','subtle');self.inputs.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        c.addWidget(self.inputs,1)
        self.openData=button(tr('Data folder'),self.dataFolder,role='inline')
        c.addWidget(self.openData);v.addWidget(bottom)
        splitter.addWidget(preview)
        splitter.setSizes([568,785]);root.addWidget(splitter,1)
        self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setMaximumHeight(122);self.log.setFont(font('Consolas',13));self.log.hide()
        root.addWidget(self.log)
        footer,b=row('foot',15,7,62)
        self.status=lab('','tip');self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.status.setWordWrap(True);b.addWidget(self.status,1)
        self.logBtn=button(tr('Log'),self.toggleLog,role='inline');self.logBtn.setVisible(False);b.addWidget(self.logBtn)
        self.cancelBtn=button(tr('Close'),self.reject);b.addWidget(self.cancelBtn)
        self.runBtn=button(tr('Run preview'),self.render,'compile','outline',shortcut_label('Ctrl + Enter'))
        self.applyBtn=button(tr('Apply to manuscript'),self.apply,'check','primary')
        self.autoPreview=QCheckBox(tr('Auto-preview properties'))
        self.autoPreview.setToolTip(tr('Rerun saved Python code only for a trusted project. Editing the code stops automatic runs.'))
        self.autoPreview.toggled.connect(self.liveToggle)
        b.addWidget(self.autoPreview)
        b.addWidget(self.runBtn);b.addWidget(self.applyBtn);root.addWidget(footer)
        self.findkey=QShortcut(QKeySequence('Ctrl+F'),self);self.findkey.activated.connect(self.findBox.setFocus)
    def say(self,text,alert=False):
        self.status.setText(text);self.status.setToolTip(text)
        self.status.setStyleSheet('color:#a8401d;' if alert else 'color:#2c5861;')
    def updateButtons(self):
        busy=self.job is not None
        for w in (self.pick,self.engine,self.grid,self.legend,self.fs,self.widthScale,self.reset,self.save,self.more):
            w.setEnabled(not busy)
        self.code.setReadOnly(busy)
        self.props.setEnabled(not busy)
        self.autoPreview.setVisible(self.backend=='Python')
        self.autoPreview.setEnabled(not busy)
        matok=bool(self.matlab and self.art and self.art.paths['fig'].is_file() and (self.art.folder/'MATLAB/rs_open.m').is_file())
        self.matBtn.setEnabled(not busy and matok)
        self.matBtn.setToolTip(tr('Edit graphics objects in MATLAB.') if matok else tr('This figure requires a .fig file and rs_open.m.'))
        runnable=self.backend=='Python' or bool(self.matlab)
        self.runBtn.setEnabled(not busy and runnable)
        self.runBtn.setToolTip(shortcut_label(tr('Preview the selected code  ·  Ctrl + Enter')) if runnable else tr("MATLAB is required to run this figure's .m code."))
        self.applyBtn.setEnabled(bool(self.candidate) and not busy)
        self.draftBtn.setEnabled(bool(self.candidate))
    def options(self):
        result=dict(font=self.fs.value(),scale=self.widthScale.value(),legend=self.legend.currentData(),grid=self.grid.currentData())
        if self.props.design:result['design']=copy.deepcopy(self.props.design)
        return result
    def setOptions(self,state):
        self.props.setDesign(state.get("design",{}))
        self.fs.setValue(int(state.get('font',12)));self.widthScale.setValue(float(state.get('scale',1)))
        for c,k in [(self.grid,'grid'),(self.legend,'legend')]:
            c.setCurrentIndex(max(0,c.findData(state.get(k,'keep'))))
    def resetOptions(self):
        if not self.job:
            self.setOptions(DEFAULTS)
            self.invalidate()
    def liveToggle(self,on):
        self.liveTimer.stop()
        if on and self.art:
            if self.code.toPlainText()!=self.art.script(self.lang):
                self.autoPreview.setChecked(False)
                self.say(tr('Code edited. Run the preview manually.'),True)
                return
            if not is_trusted(self.pr):
                from panels import confirm
                from provenance import set_trust
                if not confirm(self,tr('Auto-preview properties'),tr("Trust this project's current Python and MATLAB code? Changing properties will run the selected Python code automatically. Editing code stops automatic runs.")):
                    self.autoPreview.setChecked(False)
                    return
                set_trust(self.pr,True)
            self.liveTimer.start()

    def liveRender(self):
        if self.loading or self.job or self.props.error or not self.autoPreview.isChecked():return
        if self.backend!='Python' or self.code.toPlainText()!=self.art.script(self.lang) or not is_trusted(self.pr):
            self.autoPreview.setChecked(False)
            self.say(tr('Automatic runs stopped because saved code or permissions changed.'),True)
            return
        self.render()

    def invalidate(self,*_):
        if self.loading or not self.art:return
        if self.sender() is self.code:
            self.autoPreview.setChecked(False)
        if self.candidate:
            self.candidate=None
            self.draftBtn.setText(tr('Previous preview'))
        if self.autoPreview.isChecked():self.liveTimer.start()
        self.updateButtons()
        self.say(tr('Edits in progress. Preview the result before applying it to your manuscript.'))
    def choosePlot(self,key,lang=None):
        self.loading=True
        self.autoPreview.setChecked(False)
        self.art=Artwork(self.pr,key)
        self.pick.setCurrentIndex(self.pick.findData(key))
        opts=self.art.settings
        self.matlab=matlab_path()
        self.matBtn.setVisible(bool(self.matlab))
        pyok=self.art.paths['Python'].is_file()
        mok=self.art.paths['MATLAB'].is_file()
        if not (pyok or mok):
            self.loading=False
            raise FileNotFoundError(tr('No figure code found. Check the project folder.'))
        requested=lang or opts.get('engine')
        # A previous .m editor preference still means the .m source on a MATLAB PC.
        self.backend='MATLAB' if mok and (not pyok or (self.matlab and requested!='Python')) else 'Python'
        self.lang=self.backend
        self.engine.clear()
        if pyok:self.engine.addItem('Python  ·  .py','Python')
        if self.matlab and mok:self.engine.addItem('MATLAB  ·  .m','MATLAB')
        if not pyok and not self.matlab:self.engine.addItem(tr('.m   ·   Edit only'),'MATLAB')
        self.engine.setCurrentIndex(self.engine.findData(self.backend))
        self.setOptions(opts)
        self.colors.lang=self.lang
        self.code.setPlainText(self.art.script(self.lang))
        self.code.moveCursor(QTextCursor.Start)
        self.code.document().setModified(False)
        self.fname.setText(self.art.paths[self.lang].name)
        self.fname.setToolTip(str(self.art.paths[self.lang]))
        QTimer.singleShot(0,self,self.locatePlot)
        self.savedOptions=self.options()
        self.inputs.setText(self.catalog[key][1]);self.inputs.setToolTip(self.catalog[key][1])
        self.candidate=None
        self.checkpoint=self.art.state()
        self.lastInbox=stamp(self.art.inbox/(key+'.pdf'))
        self.lastScript=stamp(self.art.paths[self.lang])
        self.showPreview(False);self.loading=False;self.updateButtons()
        self.log.hide();self.logBtn.hide()
        if self.backend=='MATLAB' and not self.matlab:
            self.say(tr('Only .m code is available. You can save code or import a PDF. Running the code requires MATLAB.'))
        elif not self.matlab and requested and requested!='Python':
            self.say(tr('MATLAB is unavailable. Separate Python code is open. Check the preview before applying.'))
        elif self.lastInbox[1] and self.lastInbox[0]>stamp(self.art.paths['pdf'])[0]:
            self.say(tr('An external figure is ready. Choose Load > Open external edit.'))
        else:self.say(tr('Edit the code or settings and run a preview. Your manuscript stays unchanged until you apply.'))
    def dirty(self):
        return self.code.document().isModified() or self.options()!=self.savedOptions
    def canSwitch(self):
        if self.job:return False
        if not self.dirty() and not self.candidate:return True
        return QMessageBox.question(self,tr('Figure in progress'),tr('You have unsaved changes. Close this draft?'),
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes
    def plotChanged(self,index):
        if self.loading or not self.art:return
        if self.canSwitch():self.choosePlot(self.pick.itemData(index),self.backend)
        else:
            self.loading=True;self.pick.setCurrentIndex(self.pick.findData(self.art.key));self.loading=False
    def engineChanged(self,index):
        if self.loading or not self.art:return
        backend=self.engine.itemData(index)
        if backend not in ('Python','MATLAB') or self.backend==backend:return
        if self.canSwitch():self.choosePlot(self.art.key,backend)
        else:self.loading=True;self.engine.setCurrentIndex(self.engine.findData(self.backend));self.loading=False
    def showPreview(self,draft):
        self.draftBtn.setText(tr('Proposed'))
        draft=bool(draft and self.candidate)
        self.originBtn.setChecked(not draft);self.draftBtn.setChecked(draft)
        try:
            raw=self.candidate['pdf'] if draft else file_bytes(self.art.paths['pdf'])
            meta=self.candidate.get('map') if draft else file_bytes(self.art.paths['map'])
            self.preview.setPdf(raw)
            self.preview.map=mapping(raw,meta)
            self.props.metadata(self.preview.map)
        except Exception as e:self.say(str(e),True)
        self.updateButtons()
    def big(self):
        if not self.preview.image:return
        d=QDialog(self);d.resize(1100,806);d.setWindowTitle(self.art.key+tr('  ·  Enlarged figure'))
        lay=vbox(d);v=ArtworkPreview();v.image=self.preview.image;lay.addWidget(v);d.exec()
    def locatePlot(self):
        if self.code.document().isModified():return
        text=self.code.toPlainText()
        # Open at the drawing statements so axes and legends are immediately accessible.
        pattern=(r'(?m)^(?:labels=\[|(?:\w+,)?\w+\s*=\s*fig\.subplots|[a-z]\.plot\(|for .*\.iterrows\(|g=fig\.add_gridspec|fig\.add_subplot)' if self.lang=='Python' else r'(?m)^(?:nexttile|plot\()')
        m=re.search(pattern,text)
        if not m:return
        c=self.code.textCursor();c.setPosition(units(text[:m.start()]));self.code.setTextCursor(c)
        self.code.centerCursor()
        self.code.verticalScrollBar().setValue(max(0,self.code.verticalScrollBar().value()+self.code.viewport().height()//max(1,self.code.fontMetrics().height())//2-7))
    def locateLabel(self,value,occurrence):
        self.tabs.setCurrentIndex(1)
        text=self.code.toPlainText()
        value=value.replace('−','-').replace('ﬁ','fi')
        matches=list(re.finditer(re.escape(value),text,re.I))
        quoted=False
        if not matches:
            tokens=[m for m in re.finditer(r"""(["'])([^\n"']{6,})\1""",text) if m.group(2).strip().casefold() in value.casefold()]
            if tokens:
                best=max(tokens,key=lambda m:len(m.group(2)))
                matches=[m for m in tokens if m.group(2)==best.group(2)]
                quoted=True
        if not matches:
            self.findBox.setText(value);self.findBox.setFocus();self.findBox.selectAll()
            self.say(tr('Text not found in the code. Shorten the query or open the FIG in MATLAB.'));return
        m=matches[min(occurrence,len(matches)-1)]
        a,b=m.span(2 if quoted else 0)
        cur=self.code.textCursor()
        cur.setPosition(units(text[:a]));cur.setPosition(units(text[:b]),QTextCursor.KeepAnchor)
        self.code.setTextCursor(cur);self.code.centerCursor();self.code.setFocus()
        self.say(tr('Matching code selected. Run a preview after editing.'))
    def find(self):
        if not self.findBox.text():return
        if not self.code.find(self.findBox.text()):
            self.code.moveCursor(QTextCursor.Start)
            self.code.find(self.findBox.text())
    def toggleLog(self):self.log.setVisible(not self.log.isVisible())
    def reloadCode(self):
        if self.canSwitch():self.choosePlot(self.art.key,self.backend)
    def showFolder(self):QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.art.folder)))
    def dataFolder(self):QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.art.data)))
    def assist(self):
        if self.job:return
        from assist_ui import SelectionAssistant
        before=self.code.toPlainText()
        panel=SelectionAssistant(self,before,self.backend)
        if panel.exec()==QDialog.Accepted and panel.output is not None:
            if self.code.toPlainText()!=before:
                self.say(tr('Another window changed the code. The suggestion was not applied.'),True)
                return
            self.tabs.setCurrentIndex(1)
            cur=self.code.textCursor()
            cur.select(QTextCursor.Document)
            cur.insertText(panel.output)
            self.code.setTextCursor(cur)
            self.say(tr('Applied to the Code tab only. Review the code and run the preview manually.'))
    def saveCode(self):
        if self.job:return
        if self.props.error:return self.say(self.props.error,True)
        try:
            self.art.replace({self.lang:self.code.toPlainText().encode('utf8'),'style':self.art.style_data(self.options(),self.backend)},self.checkpoint)
            self.code.document().setModified(False);self.savedOptions=self.options()
            self.checkpoint=self.art.state();self.lastScript=stamp(self.art.paths[self.lang])
            self.say(tr('Code and settings saved. Apply to update the manuscript figure.'))
        except Exception as e:self.say(str(e),True)
    def render(self):
        self.liveTimer.stop()
        if self.job:return
        if self.props.error:return self.say(self.props.error,True)
        if self.backend=='MATLAB' and not matlab_path():
            self.matlab=None;self.matBtn.hide();self.updateButtons()
            self.say(tr('MATLAB not found on this computer. Check the path in External apps.'),True)
            return
        try:
            if self.art.state()!=self.checkpoint:raise RuntimeError(tr('The figure or code changed externally. Reload the code from the Load menu.'))
            if not confirm_run(self,self.pr,self.art.key+' · '+self.backend,self.code.toPlainText()!=self.art.script(self.backend)):return
            self.log.hide();self.logBtn.hide()
            self.candidate=None;self.showPreview(False)
            self.work,self.job=self.art.start(self.backend,self.code.toPlainText(),self.options())
            self.began=time.monotonic()
            self.updateButtons()
            self.say(self.backend+tr(' running…'))
        except Exception as e:self.say(str(e),True)
    def poll(self):
        if self.job:
            result=self.job.poll()
            elapsed=time.monotonic()-self.began
            if result is None:
                self.say(tr('Running {0}  ·  {1} s', self.backend, format(elapsed, '.0f'))+(tr('    MATLAB may take a moment to start.') if self.backend=='MATLAB' else ''))
                return
            self.job=None
            path=self.work
            out=(path/'render.log').read_bytes()[-15000:]
            if (path/'worker.log').is_file():
                out=(out+(path/'worker.log').read_bytes()[-15000:])[-15000:]
            try:log=out.decode('utf8')
            except UnicodeDecodeError:log=out.decode('cp949','replace')
            self.log.setPlainText(log)
            self.logBtn.setVisible(bool(log.strip()))
            try:
                if result!=0:raise RuntimeError(tr('MATLAB failed. Check the log for installation, license or code errors.') if self.backend=='MATLAB' else tr('Could not run the figure code. Check the log.'))
                if self.art.state()!=self.checkpoint:raise RuntimeError(tr('Data or code changed during rendering. Reopen the figure.'))
                self.candidate=self.art.fetch(path,self.backend,self.code.toPlainText(),self.options())
                self.originKind=self.backend
                self.showPreview(True)
                self.say(tr('{0} preview ready  ·  {1} s. Review and apply the changes.', self.backend, format(elapsed, '.1f')))
            except Exception as e:
                self.candidate=None
                if log.strip():self.log.show();self.log.moveCursor(QTextCursor.End)
                self.say(str(e),True)
            finally:
                self.updateButtons()
                if path.is_dir() and path.resolve().parent==self.art.tmp.resolve():
                    try:shutil.rmtree(path)
                    except OSError:pass
            return
        if self.loading or not self.art:return
        inbox=self.art.inbox/(self.art.key+'.pdf')
        new=stamp(inbox)
        if new[1] and new!=self.lastInbox:
            self.lastInbox=new
            if self.dirty() or self.candidate:self.say(tr('External edit received  ·  Choose Load > Open external edit.'))
            else:self.inbox()
        changed=stamp(self.art.paths[self.lang])
        if changed and changed!=self.lastScript:
            self.lastScript=changed
            if not self.dirty() and not self.candidate:
                self.choosePlot(self.art.key,self.backend);self.say(tr('External code reloaded. Run it to check the result.'))
            else:self.say(tr('External code changes found. Check the Load menu.'),True)
    def setCandidate(self,changed,text):
        checked(changed['pdf']);self.candidate=changed;self.originKind='external'
        self.showPreview(True);self.say(text)
    def original(self):
        if not self.canSwitch():return
        try:self.setCandidate(self.art.factory(),tr('Original figure and code in both languages. Apply to restore them.'))
        except Exception as e:self.say(str(e),True)
    def history(self):
        if not self.canSwitch():return
        from studio import Choices
        records=[]
        for path in self.art.latest():
            n=path.stem
            records.append((tr('{0}-{1}-{2}    {3}:{4}:{5}     ·     {6}', n[:4], n[4:6], n[6:8], n[9:11], n[11:13], n[13:15], self.art.key),path,n))
        if not records:
            self.say(tr('No changes recorded. The original figure is in the Load menu.'));return
        d=Choices(self,tr('Figure history'),records,tr('Preview'),tr('Search by date or time'),520,tr('PDF and code saved before applying changes. Preview before restoring.'))
        if d.exec()==QDialog.Accepted:
            try:self.setCandidate(self.art.backup_items(d.value),tr('Selected figure and its code at that time. Apply to restore.'))
            except Exception as e:self.say(str(e),True)
    def importPdf(self):
        if not self.canSwitch():return
        path,_=QFileDialog.getOpenFileName(self,tr('Single-page figure PDF'),str(self.art.inbox),'PDF (*.pdf)')
        if path:
            try:self.setCandidate({'pdf':Path(path).read_bytes()},tr('Imported figure. Applying it preserves the existing code.'))
            except Exception as e:self.say(str(e),True)
    def inbox(self):
        if not self.canSwitch():return
        pdf=self.art.inbox/(self.art.key+'.pdf')
        fig=pdf.with_suffix('.fig')
        if not pdf.exists():self.say(tr('No external PDF received yet.'),True);return
        try:
            changed={'pdf':pdf.read_bytes()}
            if fig.is_file() and abs(stamp(pdf)[0]-stamp(fig)[0])<45e9:
                changed['fig']=fig.read_bytes()
            self.setCandidate(changed,tr('External edit. Apply to replace the current figure.'))
        except Exception as e:self.say(str(e),True)
    def openFigure(self):
        if self.job:return
        try:
            if not confirm_run(self,self.pr,self.art.key+' · MATLAB FIG'):return
            self.art.open_fig()
            self.say(tr('In MATLAB, choose easy latex > Send preview to easy latex after editing. Keep this window open to see the result.'))
        except Exception as e:self.say(str(e),True)
    def apply(self):
        if not self.candidate or self.job:return
        try:
            if self.art.replace(self.candidate,self.checkpoint):
                self.changed.add(self.art.key)
                self.resultKey=self.art.key
            remember_figure(self.pr,self.art.key,getattr(self,'originKind','external'))
            self.candidate=None
            self.code.document().setModified(False)
            self.savedOptions=self.options()
            self.accept()
        except Exception as e:self.say(str(e),True)
    def reject(self):
        if self.job:
            if QMessageBox.question(self,tr('Generating figure'),tr('Close without applying? MATLAB will finish in a separate preview folder.'),
                                   QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
            if self.backend=='Python' and self.job.poll() is None:self.job.terminate()
            self.job=None
        elif not self.canSwitch():return
        self.monitor.stop();super().reject()
    def done(self,r):
        self.liveTimer.stop();self.monitor.stop();super().done(r)
