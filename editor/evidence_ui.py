"""Page-level evidence, manuscript locations and a tag-based literature map."""
from __future__ import annotations
from evidence import ASSESSMENTS,assessment_label
from i18n import tr
from pathlib import Path
import queue
import threading
from PySide6.QtCore import Qt,QTimer
from PySide6.QtGui import QPixmap,QTextCursor
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QLabel,QComboBox,QTabWidget,QLineEdit,QPlainTextEdit,
    QScrollArea,QSplitter,QSpinBox,QFileDialog,QSizePolicy,QDialog)
import evidence
import pdf_engine
from localapps import zotero_path
from panels import Panel,plain_dialog,confirm,line,item,table,current,combo,warn,hint
from theme import button,lab
from workspace import read_text,atomic
from zlibrary import project_document,fetch

class Evidence(Panel):
    def __init__(self,studio,arg=None):
        super().__init__(studio,tr('Evidence and PDFs'),tr('Research ZIP includes saved notes and excerpts. PDFs and local file paths stay on this computer.'),(1340,826))
        self.studio=studio
        self.pr=studio.pr
        self.pick=None
        self.doc=project_document(self.pr)
        self.notes=evidence.Notes(self.pr)
        self.key=None
        self.currentNote=None
        self.dirty=False
        self.pageText=''
        self.docPdf=None
        self.loaded=None
        self.attachment={}
        self.database=read_text(self.pr.state/'zotero-path.txt').strip()
        first=arg
        if isinstance(arg,tuple):
            first,attachment,self.database=arg
            if attachment:self.attachment[first]=attachment
        self.channel=queue.Queue()
        self.timer=QTimer(self,interval=125)
        self.timer.timeout.connect(self.poll)
        self.findButton=button(tr('Find Zotero PDFs'),self.zotero,role='outline')
        self.findButton.setVisible(bool(zotero_path()))
        self.top.addWidget(self.findButton)
        self.top.addWidget(button(tr('Literature map'),self.previewMap,role='outline'))
        self.top.addWidget(button(tr('Save map'),self.export,role='outline'))
        split=QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        self.box.addWidget(split,1)
        def area(width):
            w=QWidget()
            w.setMinimumWidth(width)
            box=QVBoxLayout(w)
            box.setContentsMargins(4,0,4,0)
            box.setSpacing(9)
            split.addWidget(w)
            return box
        a=area(208)
        self.query=QLineEdit()
        self.query.setPlaceholderText(tr('Search titles, DOIs, keys and notes'))
        self.query.setClearButtonEnabled(True)
        self.tags=QComboBox()
        self.tags.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.refs=table([tr('References'),tr('Notes')])
        self.refs.setMinimumWidth(184)
        self.summary=hint('')
        a.addWidget(self.query)
        a.addWidget(self.tags)
        a.addWidget(self.refs,1)
        a.addWidget(self.summary)
        self.refs.currentCellChanged.connect(self.changed)
        self.query.textChanged.connect(self.reload)
        self.tags.currentIndexChanged.connect(self.reload)
        b=area(300)
        self.info=hint('')
        self.info.setMaximumHeight(64)
        b.addWidget(self.info)
        self.page=QSpinBox()
        self.page.setRange(1,100000)
        self.page.setKeyboardTracking(False)
        self.page.valueChanged.connect(self.render)
        self.sizeLabel=lab(tr('Page'),'tip')
        b.addLayout(line(button(tr('Link PDF'),self.browse,role='outline'),button(tr('Unlink'),self.unlink,role='inline'),
                         None,button('−',lambda:self.page.stepBy(-1)),self.page,self.sizeLabel,button('+',lambda:self.page.stepBy(1))))
        self.tabs=QTabWidget()
        self.area=QScrollArea()
        self.paper=QLabel()
        self.paper.setAlignment(Qt.AlignCenter)
        self.area.setWidget(self.paper)
        self.area.setAlignment(Qt.AlignHCenter|Qt.AlignTop)
        self.text=QPlainTextEdit()
        self.text.setReadOnly(True)
        self.tabs.addTab(self.area,tr('Pages'))
        self.tabs.addTab(self.text,tr('Full text'))
        b.addWidget(self.tabs,1)
        self.search=QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText(tr('Search linked PDF'))
        self.search.returnPressed.connect(self.find)
        b.addLayout(line(self.search,button(tr('Find'),self.find),button(tr('Use selection'),self.copyText,role='outline')))
        c=area(266)
        self.annotation=QComboBox()
        self.annotation.currentIndexChanged.connect(self.pickNote)
        self.location=QComboBox()
        for w in (self.location,self.annotation):
            w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumContentsLength(12)
        self.location.currentIndexChanged.connect(self.locChanged)
        self.sentence=QPlainTextEdit()
        self.sentence.setReadOnly(True)
        self.sentence.setMaximumHeight(107)
        self.status=combo([(s,assessment_label(s)) for s in ASSESSMENTS])
        self.status.currentIndexChanged.connect(self.mark)
        self.group=QLineEdit()
        self.group.setPlaceholderText(tr('Separate tags with commas'))
        self.group.textEdited.connect(self.mark)
        self.quote=QPlainTextEdit()
        self.quote.setPlaceholderText(tr('Select text in the Full text tab or type a passage.'))
        self.quote.textChanged.connect(self.mark)
        self.note=QPlainTextEdit()
        self.note.setPlaceholderText(tr('Claims supported, limitations and conditions'))
        self.note.textChanged.connect(self.mark)
        c.addLayout(line(tr('History'),self.annotation,button(tr('New note'),self.new,role='inline')))
        c.addLayout(line(tr('Go to text'),self.location,button(tr('Go to'),self.jump,role='inline')))
        c.addWidget(self.sentence)
        c.addLayout(line(tr('Assessment'),self.status))
        c.addWidget(self.group)
        c.addWidget(lab(tr('Source excerpt'),'strong'))
        c.addWidget(self.quote,1)
        c.addWidget(lab(tr('Review notes'),'strong'))
        c.addWidget(self.note,1)
        split.setSizes([256,586,374])
        self.action(tr('Delete note'),self.remove)
        self.action(tr('Save page and note'),self.save,True)
        self.resetTags()
        self.reload(first if isinstance(first,str) else None)

    def mark(self,*_):self.dirty=True
    def proceed(self):
        return not self.dirty or confirm(self,tr('Note in progress'),tr('Close without saving this note?'))

    def resetTags(self):
        old=self.tags.currentData()
        self.tags.blockSignals(True)
        self.tags.clear()
        self.tags.addItem(tr('All categories'),None)
        for name,group in sorted(self.notes.groups(self.doc).items()):
            self.tags.addItem(tr('{0}  ·  {1} references', name, len(group)),name)
        self.tags.setCurrentIndex(max(0,self.tags.findData(old)))
        self.tags.blockSignals(False)

    def reload(self,*args):
        preferred=args[0] if args and self.sender() is None and isinstance(args[0],str) else self.key
        if self.dirty:
            self.notice.setText(tr('Save your note or select New note to finish editing.'))
            return
        tag=self.tags.currentData()
        group=self.notes.groups(self.doc).get(tag,{}) if tag else None
        word=self.query.text().strip().casefold()
        self.refs.blockSignals(True)
        self.refs.setRowCount(0)
        target=0
        for k in dict.fromkeys([*self.doc.refs,*[n['key'] for n in self.notes.items]]):
            ref=self.doc.refs.get(k)
            notes=self.notes.by_ref(k)
            if group is not None and k not in group:continue
            if word and word not in ((ref.search if ref else k.casefold())+' '+str(notes).casefold()):continue
            title=(f'[{ref.number}] '+(ref.title or k)) if ref else k+tr(' (unlinked)')
            i=item(self.refs,title,len(notes),data=k)
            if preferred==k:target=i
        self.refs.selectRow(target)
        self.refs.blockSignals(False)
        self.summary.setText(tr('References: {0}  ·  Total notes: {1}', self.refs.rowCount(), len(self.notes.items)))
        self.changed()

    def changed(self,*_):
        k=current(self.refs)
        if self.key!=k and not self.proceed():
            self.refs.blockSignals(True)
            for i in range(self.refs.rowCount()):
                if self.refs.item(i,0).data(Qt.UserRole)==self.key:self.refs.selectRow(i)
            self.refs.blockSignals(False)
            return
        self.key=k
        r=self.doc.refs.get(k)
        self.info.setText(((r.title or k)+'   ·   '+(r.doi or r.year))[:204] if r else k or tr('No reference selected.'))
        self.location.blockSignals(True)
        self.location.clear()
        self.location.addItem(tr('Entire reference'),None)
        for file,n,s in self.doc.locations.get(k,[]):
            self.location.addItem(tr('{0}   Line {1}', file, n),(file,n,s))
        self.location.blockSignals(False)
        try:
            path=evidence.lookup(self.pr,k) if k else None
            if not path and k in self.attachment:
                path=evidence.zotero_pdf(self.attachment[k],self.database)
                if path:evidence.remember(self.pr,k,path)
            self.openPdf(path)
        except Exception as exc:
            self.openPdf(None)
            self.notice.setText(str(exc))
        self.fillNotes()

    def openPdf(self,path):
        if self.docPdf:
            self.docPdf.close()
            self.docPdf=None
        self.loaded=None
        self.page.blockSignals(True)
        self.page.setValue(1)
        self.page.setRange(1,100000)
        self.page.blockSignals(False)
        self.sizeLabel.setText(tr('Page'))
        self.pageText=''
        self.text.clear()
        self.paper.clear()
        self.paper.setText(tr('Link a PDF to this reference.'))
        self.paper.adjustSize()
        self.paper.setToolTip('')
        if not path:return
        doc=pdf_engine.Document(path)
        if not len(doc):
            doc.close()
            raise ValueError(tr('The PDF is empty.'))
        self.loaded=path
        self.docPdf=doc
        self.sizeLabel.setText('/ '+str(len(doc)))
        self.page.setMaximum(len(doc))
        self.paper.setToolTip(str(path))
        self.render()

    def render(self,*_):
        if not self.docPdf:return
        self.pageText=''
        self.text.clear()
        self.paper.clear()
        try:
            p=self.docPdf[self.page.value()-1]
            width=max(426,self.area.viewport().width()-22)
            scale=min(3.2,width/p.rect.width)
            image=p.image(scale*1.5)
            pix=QPixmap.fromImage(image)
            pix.setDevicePixelRatio(1.5)
            self.paper.setPixmap(pix)
            self.paper.adjustSize()
            self.area.verticalScrollBar().setValue(0)
            self.pageText=p.get_text()
            self.text.setPlainText(self.pageText)
            self.text.setPlaceholderText(tr('No selectable text. For scanned pages, type the passage manually.'))
        except Exception as exc:self.notice.setText(str(exc))

    def fillNotes(self,uid=None):
        self.annotation.blockSignals(True)
        self.annotation.clear()
        self.annotation.addItem(tr('New entry'),None)
        for note in self.notes.by_ref(self.key):
            desc=note.get('comment') or note.get('excerpt') or ', '.join(note.get('tags',[]))
            self.annotation.addItem('p. '+str(note.get('page') or '–')+'   '+desc[:31],note['id'])
        self.annotation.setCurrentIndex(max(0,self.annotation.findData(uid)) if uid else self.annotation.count()-1)
        self.annotation.blockSignals(False)
        self.dirty=False
        self.pickNote()

    def pickNote(self,*_):
        if not self.proceed():
            self.annotation.blockSignals(True)
            self.annotation.setCurrentIndex(max(0,self.annotation.findData((self.currentNote or {}).get('id'))))
            self.annotation.blockSignals(False)
            return
        uid=self.annotation.currentData()
        self.currentNote=next((n for n in self.notes.by_ref(self.key) if n['id']==uid),None)
        rec=self.currentNote or {}
        pos=evidence.locate(self.doc,rec)
        i=1 if not rec and self.location.count()>1 else 0
        if pos:
            i=next((j for j in range(1,self.location.count()) if tuple(self.location.itemData(j)[:2])==pos),0)
        self.location.setCurrentIndex(i)
        self.locChanged()
        self.group.setText(', '.join(rec.get('tags',[])))
        self.quote.setPlainText(rec.get('excerpt',''))
        self.note.setPlainText(rec.get('comment',''))
        self.status.setCurrentIndex(max(0,self.status.findData(rec.get('status',ASSESSMENTS[0]))))
        if rec.get('page'):self.page.setValue(rec['page'])
        if rec.get('sentence') and not pos:
            self.sentence.setPlainText(rec['sentence'])
            self.notice.setText(tr('The manuscript sentence changed. Select its current citation location again.'))
        elif rec.get('excerpt'):
            self.notice.setText(tr('The excerpt matched this PDF page when saved.') if rec.get('matched') else tr('This excerpt was typed or has not been checked against the PDF.'))
        else:self.notice.setText(tr('Page numbering starts at 1 on the first page of the PDF.'))
        self.dirty=False

    def locChanged(self,*_):
        loc=self.location.currentData()
        self.sentence.setPlainText(loc[2] if loc else '')
        self.mark()

    def jump(self):
        loc=self.location.currentData()
        if loc and loc[0]=='main.tex' and self.proceed():
            self.pick=('line',loc[1])
            self.accept()
        elif loc:self.notice.setText(tr('{0}   Line {1}  ·  Check Manuscript files in the navigation panel.', loc[0], loc[1]))

    def new(self):
        if not self.proceed():return
        self.dirty=False
        self.annotation.setCurrentIndex(0)
        self.pickNote()

    def browse(self):
        if not self.key:return
        file,_=QFileDialog.getOpenFileName(self,tr('Select a source PDF to link'),'','PDF (*.pdf)')
        if not file:return
        try:
            self.openPdf(Path(file))
            evidence.remember(self.pr,self.key,file)
            self.notice.setText(tr('PDF linked on this computer.'))
        except Exception as exc:warn(self,exc)

    def unlink(self):
        if self.key:
            evidence.remember(self.pr,self.key,None)
            self.attachment.pop(self.key,None)
            self.openPdf(None)
            self.notice.setText(tr('Path unlinked. The file and notes are intact.'))

    def zotero(self):
        self.findButton.setEnabled(False)
        db=self.database
        ch=self.channel
        def work():
            try:ch.put(fetch(db or None))
            except Exception as exc:ch.put(exc)
        threading.Thread(target=work,daemon=True).start()
        self.timer.start()
        self.notice.setText(tr('Checking the local Zotero library…'))

    def poll(self):
        if self.channel.empty():return
        self.timer.stop()
        self.findButton.setEnabled(True)
        lib=self.channel.get()
        try:
            if isinstance(lib,Exception):raise lib
            if not lib:raise ValueError(tr('Install Zotero to link your library.'))
            pairs=self.doc.bind(lib)
            self.attachment={k:e.pdf for k,e in pairs.items() if e.pdf and evidence.zotero_pdf(e.pdf,self.database)}
            if not self.dirty:self.changed()
            self.notice.setText(tr('Zotero links: {0}  ·  Local PDFs: {1}  ·  Link other files manually.', len(pairs), len(self.attachment)))
        except Exception as exc:warn(self,exc)

    def find(self):
        if not self.docPdf or not self.search.text().strip():return
        self.tabs.setCurrentIndex(1)
        word=self.search.text().strip()
        if self.text.find(word):return
        start=self.page.value()-1
        self._find=(word,start,1)
        QTimer.singleShot(0,self,self.nextPage)

    def nextPage(self):
        word,start,step=self._find
        if not self.docPdf or word!=self.search.text().strip():return
        n=len(self.docPdf)
        if step>n:
            self.notice.setText(tr('No matching text found.'))
            return
        i=(start+step)%n
        try:
            if word.casefold() in self.docPdf[i].get_text().casefold():
                self.page.setValue(i+1)
                self.text.moveCursor(QTextCursor.Start)
                self.text.find(word)
                return
        except Exception as exc:self.notice.setText(str(exc))
        self._find=(word,start,step+1)
        QTimer.singleShot(0,self,self.nextPage)

    def copyText(self):
        self.tabs.setCurrentIndex(1)
        part=self.text.textCursor().selectedText().replace('\u2029','\n').strip()
        if not part:self.notice.setText(tr('Drag over the passage in Full text.'));return
        if self.quote.toPlainText() and not confirm(self,tr('Replace excerpt'),tr('Replace the current excerpt with this selection?')):return
        self.quote.setPlainText(part)

    def save(self):
        if not self.key:return
        try:
            note=evidence.note_for(self.key,self.location.currentData(),self.group.text(),self.page.value(),
                    self.quote.toPlainText(),self.note.toPlainText(),self.status.currentData(),
                    (self.currentNote or {}).get('id'),self.pageText)
            if (self.currentNote or {}).get('sentence') and not note.get('sentence') and not confirm(
                self,tr('Unlink sentence'),tr('Remove the sentence link and save as a note for the entire reference?')):return
            self.notes.save(note)
            self.dirty=False
            self.resetTags()
            self.reload()
            self.fillNotes(note['id'])
        except Exception as exc:warn(self,exc)

    def remove(self):
        if self.currentNote and confirm(self,tr('Delete note'),tr('Delete only the selected entry?')):
            try:
                self.notes.save(self.currentNote,remove=True)
                self.dirty=False
                self.resetTags()
                self.reload()
            except Exception as exc:warn(self,exc)

    def previewMap(self):
        plain_dialog(self,tr('Literature map'),self.notes.markdown(self.doc))

    def export(self):
        file,_=QFileDialog.getSaveFileName(self,tr('Save literature map with notes and excerpts'),str(self.pr.base/'team/literature.md'),'Markdown (*.md)')
        if file:atomic(Path(file),self.notes.markdown(self.doc).encode('utf8'))

    def reject(self):
        if self.proceed():super().reject()

    def done(self,result):
        self.timer.stop()
        if self.docPdf:
            self.docPdf.close()
            self.docPdf=None
        super().done(result)
