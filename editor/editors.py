from __future__ import annotations
from i18n import tr
import re,math,html
from PySide6.QtCore import Qt,Signal,QSize,QPoint,QRect,QRectF,QTimer,QUrl,QEvent,QMimeData
from PySide6.QtGui import (QPainter,QColor,QFont,QPen,QTextCharFormat,QTextFormat,QSyntaxHighlighter,QFontMetricsF,
                           QTextCursor,QTextImageFormat,QTextDocument,QTextOption,QTextBlockFormat,QImage,QKeySequence)
from PySide6.QtWidgets import (QPlainTextEdit,QTextEdit,QWidget,QScrollArea,QHBoxLayout,QVBoxLayout,QFrame,
                                QLabel,QPushButton,QSizePolicy,QToolButton,QInputDialog,QApplication)
from manuscript import *
from prose_edit import MARK, TEX, ProseEditing, units

TEAL='#097b73'
INK='#172e40'
MUTED='#5e7186'
def font(name='Segoe UI',px=14,bold=False):
    if __import__('sys').platform=='darwin':
        name={'Segoe UI':'Helvetica Neue','Malgun Gothic':'Apple SD Gothic Neo','Consolas':'Menlo'}.get(name,name)
    f=QFont(name)
    f.setPixelSize(px)
    if bold:f.setWeight(QFont.DemiBold)
    return f
def pick_word(c,s,word,k):
    if not word:return
    opts=list(re.finditer(r'(?<!\w)'+re.escape(word)+r'(?!\w)',s,re.I)) or list(re.finditer(re.escape(word),s,re.I))
    if opts:
        found=opts[min(k,len(opts)-1)]
        off=c.position()
        c.setPosition(off+units(s[:found.start()]))
        c.setPosition(off+units(s[:found.end()]),QTextCursor.KeepAnchor)

class LatexColors(QSyntaxHighlighter):
    def __init__(self,doc):
        super().__init__(doc)
        self.rules=[]
        for reg,col,bold in [
                (r'\\(?:[A-Za-z@]+\*?|.)','#0868a6',False),
                (r'(?<!\\)\$(?:\\.|[^\\$])*(?<!\\)\$','#794d93',False),
                (r'\\(?:sub)*section\*?\{[^{}]*\}|\\(?:begin|end)\{[^{}]+\}','#006c62',True),
                (r'\\(?:label|bibitem|cite|eqref|ref)\{[^{}]*\}','#a05221',False),
                (r'(?<!\\)%.*$','#778999',False)]:
            fmt=QTextCharFormat();fmt.setForeground(QColor(col))
            if bold:fmt.setFontWeight(QFont.DemiBold)
            self.rules.append((re.compile(reg),fmt))
    def highlightBlock(self,text):
        for pattern,fmt in self.rules:
            for m in pattern.finditer(text):
                self.setFormat(units(text[:m.start()]),units(m[0]),fmt)

class Gutter(QWidget):
    def __init__(self,editor):super().__init__(editor);self.editor=editor
    def sizeHint(self):return QSize(51,0)
    def paintEvent(self,event):
        ed=self.editor
        p=QPainter(self)
        p.fillRect(event.rect(),QColor('#f3f6f8'))
        p.setFont(font("Consolas",13))
        b=ed.firstVisibleBlock()
        active=ed.textCursor().blockNumber()
        while b.isValid():
            y=ed.blockBoundingGeometry(b).translated(ed.contentOffset()).top()
            if y>event.rect().bottom():break
            i=b.blockNumber()
            p.setPen(QColor(TEAL if active==i else '#748799'))
            if active==i:p.fillRect(0,int(y),3,ed.fontMetrics().height(),QColor(TEAL))
            p.drawText(0,int(y),self.width()-9,ed.fontMetrics().height(),Qt.AlignRight|Qt.AlignVCenter,str(i+1))
            b=b.next()
        p.end()

class Source(QPlainTextEdit):
    def __init__(self):
        super().__init__()
        self.setObjectName('source')
        self.setFont(font('Consolas',16))
        self.document().setDocumentMargin(12)
        self.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(' ')*2)
        self.setFrameShape(QFrame.NoFrame)
        self.setViewportMargins(50,0,0,0)
        self.gutter=Gutter(self)
        self.updateRequest.connect(lambda *a:self.gutter.update())
        self.cursorPositionChanged.connect(self.markLine)
        self.markLine()
        self.color=LatexColors(self.document())
    def resizeEvent(self,e):
        super().resizeEvent(e)
        self.gutter.setGeometry(0,0,50,self.height())
    def markLine(self):
        s=QTextEdit.ExtraSelection()
        s.cursor=self.textCursor()
        s.cursor.clearSelection()
        s.format.setBackground(QColor('#eef8f7'))
        s.format.setProperty(QTextFormat.FullWidthSelection,True)
        self.setExtraSelections([s])
        self.gutter.update()
    def jump(self,n,word='',occ=0,focus=True,offset=None):
        b=self.document().findBlockByNumber(max(0,min(self.blockCount()-1,n-1)))
        if not b.isValid():return
        cur=QTextCursor(b)
        if offset is not None:cur.setPosition(b.position()+min(b.length()-1,offset))
        else:pick_word(cur,b.text(),word,occ)
        self.setTextCursor(cur)
        self.centerCursor()
        if focus:self.setFocus()
    def editLine(self,n,value):
        b=self.document().findBlockByNumber(n-1)
        if not b.isValid() or '\n' in value or '\r' in value:raise ValueError(tr('Reload this manuscript line.'))
        if b.text()==value:return
        c=QTextCursor(b)
        c.movePosition(QTextCursor.EndOfBlock,QTextCursor.KeepAnchor)
        c.insertText(value)
    def currentLine(self):return self.textCursor().blockNumber()+1

# A compact rendering of commands. Each inline object has its original source string.
class Prose(ProseEditing,QTextEdit):
    updated=Signal(int,str)
    active=Signal(int)
    code=Signal(int,str)
    nextField=Signal(int,int)
    def __init__(self,block,refs,labels,tools=None):
        super().__init__()
        self.setObjectName('paragraph')
        self.b=block
        self.refs=refs
        self.labels=labels
        self.num=0
        self.typ=block.kind
        self.ready=False
        self.initTools(tools)
        self.setAccessibleName((block.tag or tr('Body'))+' '+str(block.line))
        self.setFrameShape(QFrame.NoFrame)
        self.setAcceptRichText(False)
        self.setAcceptDrops(False)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
        self.setTabChangesFocus(True)
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.setMinimumWidth(60)
        self.setCursorWidth(2)
        self.document().setDocumentMargin(0)
        size={'title':22,'heading':23,'subhead':19,'meta':15,'caption':16}.get(self.typ,18)
        face='Segoe UI' if self.typ in ('heading','subhead','title','meta') else 'Georgia'
        self.typeface=font(face,size,self.typ in ('heading','subhead','title'))
        self.setFont(self.typeface)
        self.document().setDefaultFont(self.typeface)
        self.setUndoRedoEnabled(False)
        cur=self.textCursor()
        bf=QTextBlockFormat()
        bf.setLineHeight(118 if self.typ in ('para','item','abstract','caption') else 110,1)
        cur.setBlockFormat(bf)
        saved=self.tracking.rows.get(block.line)
        if saved:self.putRuns(cur,saved['runs'])
        else:
            for iscmd,v in tokenize(block.text):
                if not iscmd:cur.insertText(v,QTextCharFormat())
                elif v==r'\\' and block.kind=='title':cur.insertText('\u2028',QTextCharFormat())
                else:self.addChip(cur,v)
        cur.setPosition(0)
        self.setTextCursor(cur)
        self.setUndoRedoEnabled(True)
        self.setPlaceholderText(tr('Type a sentence'))
        self.ready=True
        self.textChanged.connect(self.changed)
        self.document().documentLayout().documentSizeChanged.connect(self.fit)
        self.cursorPositionChanged.connect(self.caretMoved)
        self.selectionChanged.connect(self.selectionMoved)
        self.fit()
    def addChip(self,cur,tex,mark=""):
        text=chip_label(tex,self.refs,self.labels)
        cite=bool(citation_keys(tex)) or tex.startswith((r'\ref',r'\eqref'))
        italic=tex.startswith((r'\textit',r'\emph'))
        bold=tex.startswith(r'\textbf')
        face=font('Georgia' if italic or bold else 'Segoe UI',min(16,self.typeface.pixelSize()) if italic or bold else 14,cite or bold)
        face.setItalic(italic)
        face.setStrikeOut(mark.startswith('-'))
        accent=self.tracking.marks[mark[1:]]['color'] if mark else None
        fm=QFontMetricsF(face)
        text=fm.elidedText(text,Qt.ElideRight,230)
        w=math.ceil(fm.horizontalAdvance(text))+8;h=math.ceil(fm.height())+1
        image=QImage(w*3,h*3,QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)
        p=QPainter(image);p.scale(3,3)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen);p.setBrush(QColor('#f5f6f8' if mark else '#deeeff' if cite else '#e5f3ef'))
        p.drawRoundedRect(QRectF(0,0,w,h),4,4)
        p.setFont(face);p.setPen(QColor(accent or ('#175892' if cite else '#13685e')))
        p.drawText(QRectF(0,-1,w,h+1),Qt.AlignCenter,text);p.end()
        self.num+=1
        url=QUrl(f'piece:{self.b.line}-{self.num}')
        doc=self.document()
        doc.addResource(QTextDocument.ImageResource,url,image)
        fmt=QTextImageFormat();fmt.setName(url.toString());fmt.setWidth(w);fmt.setHeight(h)
        fmt.setProperty(TEX,tex)
        if mark:fmt.setProperty(MARK,mark)
        fmt.setVerticalAlignment(QTextCharFormat.AlignMiddle)
        fmt.setToolTip(tex+tr('\nDouble-click to edit'))
        cur.insertImage(fmt)
        cur.setCharFormat(QTextCharFormat())
    def updateLabels(self,cites,labels):
        if self.refs==cites and self.labels==labels:return
        changes=[(p,cmd,mark) for p,value,cmd,mark in self.formatted() if cmd and
                 chip_label(cmd,self.refs,self.labels)!=chip_label(cmd,cites,labels)]
        if changes and (self.document().isUndoAvailable() or self.document().isRedoAvailable()):return
        self.refs=cites;self.labels=labels
        if not changes:return
        c=self.textCursor()
        pos,anchor=c.position(),c.anchor()
        self.ready=False
        self.setUndoRedoEnabled(False)
        try:
            for p,cmd,mark in reversed(changes):
                c.setPosition(p);c.setPosition(p+1,QTextCursor.KeepAnchor)
                self.addChip(c,cmd,mark)
            c.setPosition(anchor);c.setPosition(pos,QTextCursor.KeepAnchor)
            self.setTextCursor(c)
        finally:
            self.setUndoRedoEnabled(True)
            self.ready=True
            self.fit()
    def representation(self,start=0,end=10**8,display=False):
        out=[]
        for i,s,tex in self.fragments():
            if i+units(s)<=start or i>=end:continue
            if i<start or i+units(s)>end:
                s=s.encode('utf-16-le')[max(0,2*(start-i)):max(0,2*(end-i))].decode('utf-16-le','ignore')
            if tex:
                val=chip_label(tex,self.refs,self.labels) if display else tex
                out.append(val*len(s))
            elif display:out.append(s.replace('\u2028','\n'))
            else:
                sep=r'\\' if self.typ=='title' else r'\par ' if self.typ in ('abstract','item','para') else ' '
                out.append(encode_plain(s).replace('\u2028',sep).replace('\n',sep).replace('\r',''))
        return ''.join(out)
    def fullLine(self):return self.b.prefix+self.representation()+self.b.suffix
    def createMimeDataFromSelection(self):
        c=self.textCursor()
        m=QMimeData()
        a,b=c.selectionStart(),c.selectionEnd()
        m.setText(self.representation(a,b,True))
        m.setData('application/x-rs-latex-text',self.representation(a,b).encode('utf8'))
        return m
    def insertFromMimeData(self,data):
        if data.hasFormat('application/x-rs-latex-text'):
            raw=bytes(data.data('application/x-rs-latex-text')).decode('utf8','replace')
            if '\n' not in raw and '\r' not in raw:
                self.replaceRuns(self.textCursor(),list(tokenize(raw)))
                return
        self.insertPlainText(data.text())
        self.maybeMath()
    def fit(self,*a):
        if not self.ready:return
        h=math.ceil(self.document().size().height())+4
        if abs(self.height()-h)>0:self.setFixedHeight(max(self.typeface.pixelSize()+5,h))
    def selectionMoved(self):
        if self.tools and self.tools.translator.field is self:self.tools.translator.dismiss()
    def caretMoved(self):
        if self.textCursor().position()!=self.literalPosition:self.literalPosition=None
        if self.hasFocus() and self.ready:self.active.emit(self.b.line)
    def changed(self):
        if not self.ready:return
        self.fit()
        if self.tracking.marks:
            if self.tracking.remember(self.b,list(self.runs())) and self.tools:
                self.tools.edited()
        if self.tools:self.tools.translator.dismiss()
        self.updated.emit(self.b.line,self.fullLine())
    def resizeEvent(self,e):
        super().resizeEvent(e)
        self.fit()
    def focusInEvent(self,e):
        super().focusInEvent(e)
        if self.ready:self.active.emit(self.b.line)
    def wheelEvent(self,e):e.ignore()
    def go(self,word='',occ=0):
        c=QTextCursor(self.document())
        pick_word(c,self.document().toRawText(),word,occ)
        if word and not c.hasSelection():
            for i,t,tex in self.fragments():
                if tex and word.casefold() in chip_label(tex,self.refs,self.labels).casefold():
                    c.setPosition(i);c.setPosition(i+1,QTextCursor.KeepAnchor);break
        self.setTextCursor(c);self.setFocus()

def title_label(text,role='eyebrow'):
    w=QLabel(text);w.setTextFormat(Qt.PlainText);w.setObjectName(role)
    return w

class Visual(QScrollArea):
    changed=Signal(int,str)
    activated=Signal(int)
    openCode=Signal(int,str)
    def __init__(self):
        super().__init__()
        self.setObjectName('visual')
        self.setFrameShape(QFrame.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.tools=None
        self.fields={}
        self.rows={}
        self.parts={}
        self.selected=0
        self.container=None
        self._loading=False
        self.isStale=True
        self.verticalScrollBar().setSingleStep(47)
    def load(self,text,cites,labels):
        self._loading=True
        self.setUpdatesEnabled(False)
        old=self.takeWidget()
        if old:
            old.hide();old.deleteLater()
        self.fields={};self.rows={};self.parts={}
        self.selected=0
        self.container=QWidget()
        self.container.setObjectName('paper')
        self.lay=QVBoxLayout(self.container)
        self.lay.setContentsMargins(24,17,19,45)
        self.lay.setSpacing(3)
        self.lay.setAlignment(Qt.AlignTop)
        self.lay.setSizeConstraint(QVBoxLayout.SetMinAndMaxSize)
        parts=parse(text)
        if self.tools:
            self.tools.dismiss()
            parts=self.tools.track.attach(parts,text)
            self.tools.refresh()
        for part in parts:
            if part.kind=='raw' and part.text.startswith(r'\articletype'):continue
            n=part.line
            row=QFrame()
            row.setObjectName('proseRow')
            row.setMinimumWidth(120)
            row.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Minimum)
            line=QHBoxLayout(row)
            line.setContentsMargins(9,4,6,4);line.setSpacing(7)
            if part.source:
                if part.kind in ('lead','heading'):
                    self.lay.addSpacing(9)
                    title=title_label(part.text,'section')
                    line.addWidget(title,1)
                    if part.kind=='heading':
                        b=QPushButton('LaTeX  ›');b.setObjectName('inline')
                        b.clicked.connect(lambda _,m=n:self.openCode.emit(m,''))
                        line.addWidget(b)
                else:
                    button=QPushButton()
                    button.setObjectName('fragment')
                    button.setCursor(Qt.PointingHandCursor)
                    button.setMinimumWidth(100)
                    button.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
                    button.setFixedHeight(42 if part.kind=='ref' else 38)
                    bl=QHBoxLayout(button);bl.setContentsMargins(12,2,10,2);bl.setSpacing(11)
                    tag=title_label(part.tag,'sourceTag');tag.setAttribute(Qt.WA_TransparentForMouseEvents)
                    lab=title_label(part.text if part.kind!='formula' else tr('Edit equation'),'rawText')
                    lab.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
                    lab.setAttribute(Qt.WA_TransparentForMouseEvents)
                    chevron=title_label(tr('Edit figure  ›') if part.kind=='figure' else tr('Manage references  ›') if part.kind=='ref' else 'LaTeX  ›','sourceLink')
                    chevron.setAttribute(Qt.WA_TransparentForMouseEvents)
                    for w,weight in [(tag,0),(lab,1),(chevron,0)]:bl.addWidget(w,weight)
                    button.setToolTip(tr('{0}  ·  Line {1}\n{2}', part.tag, part.line, part.text))
                    button.setAccessibleName(part.tag+' '+part.text)
                    button.clicked.connect(lambda _,m=n:self.openCode.emit(m,''))
                    line.addWidget(button)
            else:
                if part.kind in ('heading','subhead','item'):
                    if part.kind=='heading':self.lay.addSpacing(10)
                    if part.tag:
                        tag=title_label(part.tag,'sectionNo' if part.kind!='item' else 'bullet')
                        tag.setMinimumWidth(22 if part.kind=='item' else 29)
                        tag.setAlignment(Qt.AlignLeft|Qt.AlignTop)
                        line.addWidget(tag,0,Qt.AlignTop)
                field=Prose(part,cites,labels,self.tools)
                field.setObjectName('field'+part.kind)
                if part.tag and part.kind not in ('heading','subhead','item','title'):
                    if part.kind=='meta':
                        tag=title_label(part.tag,'metaTag')
                        tag.setFixedWidth(max(62,tag.sizeHint().width()+4))
                        line.addWidget(tag,0,Qt.AlignTop)
                        line.addWidget(field,1)
                    else:
                        box=QVBoxLayout();box.setSpacing(5)
                        box.addWidget(title_label(part.tag));box.addWidget(field)
                        line.addLayout(box,1)
                else:line.addWidget(field,1)
                field.updated.connect(self.changed)
                field.active.connect(self.focused)
                field.nextField.connect(self.nextField)
                field.code.connect(self.openCode)
                self.fields[n]=field
            self.rows[n]=row
            self.parts[n]=part
            self.lay.addWidget(row)
        self.lay.addStretch(1)
        self.setWidget(self.container)
        self.isStale=False
        self._loading=False
        self.setUpdatesEnabled(True)
    def refreshLanguage(self,text):
        # Relabel surrounding controls without touching the editable QTextDocuments.
        if self.isStale:return
        def label(row,name,value):
            control=row.findChild(QLabel,name)
            if control:
                control.setText(value)
                if name=='metaTag':control.setFixedWidth(max(62,control.sizeHint().width()+4))
        for part in parse(text):
            n=part.line
            if n not in self.rows or self.parts[n].kind!=part.kind:continue
            row=self.rows[n]
            self.parts[n].tag=part.tag
            if n in self.fields:
                field=self.fields[n]
                field.setAccessibleName((part.tag or tr('Body'))+' '+str(n))
                field.setPlaceholderText(tr('Type a sentence'))
                if part.kind=='meta':label(row,'metaTag',part.tag)
                elif part.kind not in ('heading','subhead','item','title'):label(row,'eyebrow',part.tag)
            elif part.kind in ('lead','heading'):
                label(row,'section',part.text)
            else:
                label(row,'sourceTag',part.tag)
                label(row,'rawText',tr('Edit equation') if part.kind=='formula' else part.text)
                label(row,'sourceLink',tr('Edit figure  ›') if part.kind=='figure' else tr('Manage references  ›') if part.kind=='ref' else 'LaTeX  ›')
                control=row.findChild(QPushButton,'fragment')
                if control:
                    control.setToolTip(tr('{0}  ·  Line {1}\n{2}',part.tag,n,part.text))
                    control.setAccessibleName(part.tag+' '+part.text)
    def focused(self,n):
        if self._loading or n not in self.fields:return
        if n!=self.selected:
            self.selected=n
            self.activated.emit(n)
        self.reveal(n)
    def reveal(self,n,force=False):
        if not self.container:return
        if n in self.fields:
            field=self.fields[n]
            offset=field.cursorRect().center().y()
            y=field.mapTo(self.container,QPoint(0,offset)).y()
        elif n in self.rows:y=self.rows[n].y()+15
        else:return
        bar=self.verticalScrollBar()
        if force or not bar.value()+12<=y<=bar.value()+self.viewport().height()-23:
            bar.setValue(max(0,y-min(130,self.viewport().height()//4)))
    def nearest(self,n):
        if n in self.parts:return self.parts[n]
        for p in self.parts.values():
            if p.line<=n<=p.end:return p
        return min(self.parts.values(),key=lambda p:abs(p.line-n),default=None)
    def go(self,n,word='',occ=0,force=True):
        p=self.nearest(n)
        if not p:return
        if p.kind=='lead' and (p.line+1) in self.fields:p=self.parts[p.line+1]
        n=p.line
        if n in self.fields:
            self.fields[n].go(word,occ)
            self.focused(n)
        else:self.selected=n
        self.reveal(n,force)
        if force:QTimer.singleShot(25,self,lambda k=n:self.reveal(k,True) if k==self.selected and self.isVisible() else None)
    def nextField(self,n,d):
        for m in sorted(self.fields.keys(),reverse=d<0):
            if (m-n)*d>0:
                self.go(m,force=False)
                if d<0:self.fields[m].moveCursor(QTextCursor.End)
                return
    def getField(self):return self.fields.get(self.selected)
