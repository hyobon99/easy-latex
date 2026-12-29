"""Search the manuscript and local Zotero library without mutating Zotero."""
from __future__ import annotations
from i18n import tr
from PySide6.QtWidgets import (QDialog,QHBoxLayout,QVBoxLayout,QLabel,QFrame,QLineEdit,QListWidget,QListWidgetItem,
    QComboBox,QPushButton,QAbstractItemView,QMenu,QMessageBox,QFileDialog,QStyledItemDelegate,QStyle,QSizePolicy,
    QWidget,QTextBrowser,QPlainTextEdit,QScrollArea,QApplication)
from PySide6.QtGui import QColor,QDesktopServices,QPainter,QFontMetrics,QFont,QPen,QAction,QKeySequence,QShortcut
from PySide6.QtCore import Qt,QTimer,QPoint,QSize,QUrl,QRectF,QRect,QEvent
from theme import row,button,lab,vbox,icon,separator
from editors import font
from zlibrary import Document,fetch,plain,tex_plain,Library
from workspace import atomic
from pathlib import Path
import threading,queue,html

class LibraryRow(QStyledItemDelegate):
    def sizeHint(self,opt,idx):return QSize(260,76)
    def paint(self,p,opt,index):
        row=index.data(Qt.UserRole)
        if not row:return
        title,people,badge,linked,unused=row
        p.save()
        r=opt.rect
        selected=bool(opt.state&QStyle.State_Selected)
        hover=bool(opt.state&QStyle.State_MouseOver)
        p.fillRect(r,QColor('#e9f6f3' if selected else '#f5f9fc' if hover else '#ffffff'))
        if selected:p.fillRect(r.left(),r.top(),3,r.height(),QColor('#147f74'))
        p.setPen(QPen(QColor('#e8edef'),1));p.drawLine(r.left()+12,r.bottom(),r.right()-10,r.bottom())
        p.setRenderHint(QPainter.Antialiasing)
        f=font('Segoe UI',12,True);p.setFont(f)
        metrics=QFontMetrics(f)
        bw=metrics.horizontalAdvance(badge)+14
        pill=QRectF(r.left()+14,r.top()+10,bw,20)
        bg,ink=('#ffeddb','#965601') if unused else ('#d6ebe7','#13685d') if linked else ('#eef1f7','#4a657b')
        p.setBrush(QColor(bg));p.setPen(Qt.NoPen);p.drawRoundedRect(pill,4,4)
        p.setPen(QColor(ink));p.drawText(pill,Qt.AlignCenter,badge)
        p.setFont(font('Segoe UI',13,True));p.setPen(QColor('#3d596e'))
        other=QRect(r.left()+bw+24,r.top()+8,max(40,r.width()-bw-40),23)
        p.drawText(other,Qt.AlignVCenter|Qt.AlignLeft,p.fontMetrics().elidedText(people,Qt.ElideRight,other.width()))
        p.setPen(QColor('#152f41'));p.setFont(font('Segoe UI',14))
        line=QRect(r.left()+14,r.top()+33,max(90,r.width()-30),37)
        title=p.fontMetrics().elidedText(title,Qt.ElideRight,max(1,line.width()*2-48))
        p.drawText(line,Qt.AlignLeft|Qt.AlignTop|Qt.TextWordWrap,title)
        p.restore()
def link(url):
    if url and url.startswith(('https://','http://','zotero://')):
        if not QDesktopServices.openUrl(QUrl(url)):
            QMessageBox.information(None,tr('Check link'),tr('No app can open this address.\n')+url)
def detail(text,role='detail'):
    label=lab(text,role)
    label.setWordWrap(True);label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return label

import localapps as apps
from paper_reader import launch_zotero
from program_ui import settings
class References(QDialog):
    def __init__(self,parent,doc,only=False,file=None,initial=''):
        super().__init__(parent)
        self.collectionFile=parent.pr.state/'preferred-collection.txt' if hasattr(parent,'pr') else None
        self.doc=doc;self.only=only;self.file=file;self.initial=initial;self.positionMissing=False
        self.lib=None;self.mapping={}
        self.mode='paper' if only else 'group'
        self.rows=[];self.selected=None;self.action=None
        self.setWindowTitle(tr('Manage references  ·  easy latex'))
        self.setMinimumSize(900,590);self.resize(1130,746)
        self.busy=False;self.channel=queue.Queue()
        self.timer=QTimer(self);self.timer.setInterval(60);self.timer.timeout.connect(self.receive)
        main=vbox(self)
        top,t=row('top',20,10,57)
        t.addWidget(lab(tr('Manage references'),'brand'));t.addSpacing(4)
        self.state=lab('','subtle');self.state.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        t.addWidget(self.state,1)
        self.zotero=apps.zotero_path()
        self.openApp=button(tr('Open Zotero'),lambda:self.startApp(),role='outline')
        self.openApp.setVisible(bool(self.zotero));t.addWidget(self.openApp)
        self.refresh=button(tr('Refresh'),lambda:self.load(True),'compile',tip=tr('Reload the latest Zotero data. F5'))
        t.addWidget(self.refresh)
        more=button(tr('Reference tools  ▾'),role='outline')
        self.menu=QMenu(self)
        self.menu.addAction(tr('Check missing and duplicate citations'),self.inspect)
        self.menu.addAction(tr('Sort by first citation'),lambda:self.end('sort')).setEnabled(not (doc.external or doc.subfiles or doc.all_refs))
        self.menu.addSeparator()
        self.clearLink=self.menu.addAction(tr('Remove saved link…'),self.unlink)
        self.clearLink.setEnabled(False)
        self.miss=self.menu.addAction(tr('Export unlinked references (.bib)…'),self.missing)
        self.miss.setEnabled(False)
        self.dbAction=self.menu.addAction(tr('Choose Zotero data file…'),self.browseDb)
        self.resetAction=self.menu.addAction(tr('Use default library'),self.resetDb)
        self.setup=self.menu.addAction(tr('External apps…'),self.configure)
        more.setMenu(self.menu);t.addWidget(more);main.addWidget(top)
        body=QHBoxLayout();body.setContentsMargins(18,14,18,8);body.setSpacing(18)
        left=QWidget();l=vbox(left);l.setSpacing(10)
        tabs=QHBoxLayout();tabs.setSpacing(5)
        self.tabs={}
        for k,title in [('paper',tr('Manuscript  {0}', len(self.doc.refs))),('group',tr('Collections')),('all',tr('My Library'))]:
            b=button(title,lambda _,mode=k:self.switch(mode),role='mode')
            b.setCheckable(True);self.tabs[k]=b
            tabs.addWidget(b)
        l.addLayout(tabs)
        self.box=QComboBox();self.box.setFixedHeight(33);self.box.currentIndexChanged.connect(self.filter)
        self.box.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed);l.addWidget(self.box)
        self.query=QLineEdit();self.query.setPlaceholderText(tr('Search title, author, year, DOI or citation key'))
        self.query.setClearButtonEnabled(True);self.query.setMinimumHeight(24)
        self.query.textChanged.connect(self.filter);self.query.installEventFilter(self)
        self.query.addAction(icon('search'),QLineEdit.LeadingPosition)
        l.addWidget(self.query)
        self.list=QListWidget();self.list.setObjectName('catalog');self.list.setItemDelegate(LibraryRow(self.list))
        self.list.setSpacing(0);self.list.setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.list.currentRowChanged.connect(self.choose);self.list.itemDoubleClicked.connect(self.commit)
        self.query.returnPressed.connect(self.commit)
        l.addWidget(self.list,1)
        self.info=lab('','subtle');l.addWidget(self.info)
        body.addWidget(left,57)
        right=QWidget();v=vbox(right);v.setSpacing(9)
        self.kicker=lab('','eyebrow');self.kicker.setWordWrap(True);v.addWidget(self.kicker)
        self.description=QTextBrowser();self.description.setOpenLinks(False)
        self.description.setFrameShape(QFrame.NoFrame);self.description.setObjectName('details')
        self.description.document().setDocumentMargin(0)
        self.description.anchorClicked.connect(lambda x:link(x.toString()))
        v.addWidget(self.description,1)
        a=QHBoxLayout();a.setSpacing(6)
        self.openZ=button(tr('Edit in Zotero'),self.launch,role='outline',tip=tr('After editing in Zotero, refresh this window.'))
        self.openP=button(tr('Attached PDF'),self.openAttachment,'pdf','outline')
        self.proof=button(tr('Evidence and notes'),lambda:self.end('evidence'),role='outline')
        a.addWidget(self.openZ);a.addWidget(self.openP);a.addWidget(self.proof);a.addStretch()
        v.addLayout(a)
        a=QHBoxLayout();a.setSpacing(5)
        self.jump=button(tr('Go to text'),lambda:self.end('jump'))
        self.updateBtn=button(tr('Update references'),self.updateItem)
        self.removeBtn=button(tr('Remove from list'),self.remove)
        self.pairBtn=button(tr('Link manually…'),self.pairItem,role='outline')
        a.addWidget(self.jump);a.addWidget(self.updateBtn);a.addWidget(self.removeBtn);a.addWidget(self.pairBtn);a.addStretch();v.addLayout(a)
        self.note=detail(tr('Linked references keep their citation keys. Citing a new source adds it to the manuscript and library.bib.'),'tip')
        self.note.setStyleSheet('background:#f0f6f7; color:#476675; padding:10px; border-radius:6px;')
        v.addWidget(self.note)
        body.addWidget(right,43);main.addLayout(body,1)
        foot,h=row('foot',16,10,59)
        self.count=lab('','tip');self.count.setMinimumWidth(40);self.count.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        h.addWidget(self.count,1);h.addWidget(button(tr('Close'),self.reject))
        self.use=button(tr('Insert citation'),self.commit,'cite','primary');h.addWidget(self.use)
        main.addWidget(foot)
        self.f5=QShortcut(QKeySequence('F5'),self);self.f5.activated.connect(lambda:self.load(True))
        self.switch(self.mode);self.load()
    def eventFilter(self,obj,e):
        if obj is self.query and e.type()==QEvent.KeyPress and e.key() in (Qt.Key_Down,Qt.Key_Up):
            self.list.setCurrentRow(max(0,min(self.list.count()-1,self.list.currentRow()+(1 if e.key()==Qt.Key_Down else -1))))
            return True
        return super().eventFilter(obj,e)
    def startApp(self,url=''):
        exe=apps.zotero_path()
        if not exe:
            self.load(True);return
        ok=launch_zotero(exe,url)
        if not ok:QMessageBox.information(self,'Zotero',tr('Check the executable path in External apps.'))
    def configure(self):
        if not self.busy and settings(self):self.load(True)
    def availability(self):
        self.openApp.setVisible(bool(self.zotero))
        self.dbAction.setVisible(bool(self.zotero));self.resetAction.setVisible(bool(self.zotero))
        for tab in ('all','group'):
            self.tabs[tab].setVisible(bool(self.lib))
            self.tabs[tab].setEnabled(bool(self.lib) and (tab=='all' or bool(self.lib.collections)))
        self.openZ.setVisible(bool(self.lib));self.openP.setVisible(bool(self.lib))
        self.miss.setVisible(bool(self.lib))
    def fallback(self,problem=None):
        self.lib=None;self.mapping={};self.miss.setEnabled(False)
        self.availability()
        if problem is not None:
            self.state.setText(tr('Using manuscript references  ·  Check your Zotero library.'))
            self.state.setStyleSheet('color:#ab4814;')
            self.state.setToolTip(str(problem))
        else:
            self.state.setText(tr('Using the references saved in the manuscript.'))
            self.state.setStyleSheet('');self.state.setToolTip(tr('Connect an installed copy of Zotero in External apps.'))
        self.switch('paper')
        if self.initial:self.query.setText(self.initial);self.initial=''
    def load(self,refresh=False):
        if self.busy:return
        self.zotero=apps.zotero_path()
        if not self.zotero:
            self.fallback();return
        if self.file and not self.file.is_file():self.file=None
        self.wantGroup=not self.only and not self.lib
        self.availability()
        self.busy=True;self.state.setText(tr('Loading your Zotero library…'))
        for w in (self.refresh,self.setup,self.dbAction,self.resetAction):w.setEnabled(False)
        self.timer.start()
        file=self.file;target=self.channel
        def worker():
            try:target.put(fetch(file))
            except Exception as e:target.put(e)
        threading.Thread(target=worker,daemon=True).start()
    def receive(self):
        if self.channel.empty():return
        self.timer.stop();result=self.channel.get()
        self.busy=False
        for w in (self.refresh,self.setup,self.dbAction,self.resetAction):w.setEnabled(True)
        if not result or isinstance(result,Exception):
            self.fallback(result);return
        self.lib=result;self.availability();self.state.setStyleSheet('')
        if self.wantGroup:self.mode='group'
        self.mapping=self.doc.bind(result)
        self.miss.setEnabled(True)
        self.state.setText(result.mode+'   ·   '+tr('Linked to manuscript: {0} / {1}',len(self.mapping),len(self.doc.refs)))
        self.state.setToolTip(result.detail or result.mode)
        active=self.box.currentData() if self.mode=='group' else None
        self.box.blockSignals(True);self.box.clear()
        for k,t in sorted(result.collections.items(),key=lambda c:c[1].casefold()):self.box.addItem(tr('{0}    ·    {1} items', t, len(result.group(k))),k)
        preferred=self.collectionFile.read_text('utf8').strip() if self.collectionFile and self.collectionFile.is_file() and not self.collectionFile.is_symlink() else ''
        self.box.setCurrentIndex(max(0,self.box.findData(active or preferred or result.selected)))
        self.box.blockSignals(False)
        self.tabs['all'].setText(tr('My Library  {0}', len(result.items)))
        self.tabs['group'].setEnabled(bool(result.collections))
        if self.mode=='group' and (not result.collections or (not result.selected and not active)):self.mode='all'
        self.switch(self.mode)
        if self.initial:
            self.query.setText(self.initial);self.initial=''
    def done(self,r):
        if self.collectionFile and self.box.currentData():
            from workspace import atomic
            try:atomic(self.collectionFile,str(self.box.currentData()).encode('utf8'))
            except OSError:pass
        self.timer.stop();super().done(r)
    def browseDb(self):
        if self.busy:return
        path,_=QFileDialog.getOpenFileName(self,tr('Zotero data file'),str(apps.zotero_db().parent),'Zotero (zotero.sqlite);;SQLite (*.sqlite)')
        if path:self.file=Path(path);self.load()
    def resetDb(self):
        if not self.busy:self.file=None;self.load()
    def switch(self,mode):
        if not self.lib:mode='paper'
        self.mode=mode
        for k,b in self.tabs.items():b.setChecked(k==mode)
        self.box.setVisible(mode=='group')
        self.filter();self.query.setFocus()
    def filter(self,*args):
        words=self.query.text().lower().split()
        active=self.selected
        keep=''
        if active:
            r,e=active
            keep=e.zk if e else r.key if r else ''
        if self.mode=='paper':
            rows=[(r,self.mapping.get(r.key)) for r in self.doc.refs.values()]
        elif self.lib:
            items=self.lib.group(self.box.currentData()) if self.mode=='group' else self.lib.items
            rows=[(self.doc.match(e),e) for e in sorted(items,key=lambda e:(-(int(e.year) if e.year else 0),e.author.casefold(),e.title))]
        else:rows=[]
        self.rows=[];self.list.blockSignals(True);self.list.clear()
        selected=0
        for r,e in rows:
            if words:
                query=' '.join([v.search for v in (r,e) if v])
                if not all(w in query for w in words):continue
            if (e.zk if e else r.key)==keep:selected=len(self.rows)
            self.rows.append((r,e))
            title=r.title if self.mode=='paper' else e.title
            who=(f'{e.author}   ·   {e.year}   ·   {e.venue}' if e else r.authors)
            tag=f'[{r.number}]  {r.key}' if r else tr('New reference')
            if r and not r.count:tag+=tr('   Uncited')
            item=QListWidgetItem();item.setData(Qt.UserRole,(title,who,tag,bool(r),bool(r and not r.count)))
            item.setToolTip(title);self.list.addItem(item)
        self.list.blockSignals(False)
        self.info.setText(tr('Matches: {0} / {1}', len(self.rows), len(rows)))
        self.count.setText(tr('References {0}    ·    Citations {1}    ·    Uncited {2}    ·    Missing {3}', len(self.doc.refs), len(self.doc.cited), len(self.doc.unused), len(self.doc.missing)))
        self.list.setCurrentRow(selected if self.rows else -1)
        self.choose(selected if self.rows else -1)
    def choose(self,k):
        sel=self.rows[k] if 0<=k<len(self.rows) else None
        self.selected=sel
        r,e=sel or (None,None)
        self.jump.setEnabled(bool(r));self.updateBtn.setEnabled(bool(e and r))
        self.proof.setEnabled(bool(r))
        self.removeBtn.setVisible(bool(r and not r.count and not (self.doc.external or self.doc.all_refs)));self.openZ.setEnabled(bool(e))
        self.openP.setEnabled(bool(e and e.pdf))
        self.pairBtn.setVisible(bool(self.lib and sel and (not r or not e)))
        self.clearLink.setEnabled(bool(r and r.key in self.doc.links))
        self.jump.setVisible(bool(r));self.updateBtn.setVisible(bool(r and e))
        self.use.setEnabled(bool(sel) and (not self.only or bool(r)))
        self.use.setText(tr('Go to text') if self.only else tr('Insert citation') if r else tr('Add and cite'))
        if self.positionMissing:
            self.use.setEnabled(False);self.use.setText(tr('Choose an insertion point'))
        if not sel:
            self.description.setPlainText(tr('Loading library…') if self.busy else tr('No results.'))
            self.kicker.setText(tr('Reference details'));return
        self.kicker.setText(tr('[{0}]    {1}    ·    Citations in text: {2}', r.number, r.key, r.count) if r else tr('New citation key   ')+e.key_for(set(self.doc.refs)|set(self.doc.bitems)))
        esc=html.escape
        title=e.title if e else r.title
        title=f'<div style="font-family:Helvetica Neue,Segoe UI,sans-serif;font-size:19px;color:#153449;font-weight:600;">{esc(title)}</div>'
        author=', '.join((' '.join([given,family])).strip() for family,given in e.authors) if e else r.authors
        descr=f'<p style="font-size:14px;color:#436075">{esc(author)}</p>'
        if e:
            venue=' · '.join(v for v in (e.year,e.venue,e.volume+((' ('+e.number+')') if e.number else ''),e.pages) if v)
            descr+=f'<p style="font-size:14px;color:#223b50">{esc(venue)}</p>'
        doi=(e.doi if e else '') or (r.doi if r else '')
        if doi:
            descr+='<p><a style="color:#067167" href="https://doi.org/'+esc(doi)+'">'+esc(doi)+'</a></p>'
        if e:
            folders=', '.join(self.lib.collections[f] for f in e.folders if f in self.lib.collections)
            descr+='<p style="font-size:12px;color:#637f90">Zotero  ·  '+esc(e.zk)+'<br>'+esc(folders)+'</p>'
        if r:
            descr+=tr('<p style="color:#135d61;font-weight:bold">Manuscript reference  ·  Line {0}</p>', r.line)
            descr+='<p style="font-size:13px;color:#465e70">'+esc(r.title)+'</p>'
        self.description.setHtml(title+descr)
        if not self.lib:
            self.note.setText(tr('Sync Zotero and refresh. If the data is elsewhere, select it in Reference tools.') if self.zotero else tr('These references are in your manuscript. Choose one and click Insert citation.'))
            return
        self.note.setText(tr('Edit in Zotero, refresh and choose Update references. You can review the changes before applying.') if r and e else
          tr('This reference is unlinked. Link it manually or export BibTeX from Reference tools for import into Zotero.') if r else
          tr('Updates in-text citations and linked references together. External bibliography files keep their output style.'))
    def launch(self):
        if self.selected and self.selected[1]:self.startApp(self.selected[1].browse)
    def openAttachment(self):
        if self.selected and self.selected[1]:self.startApp(self.selected[1].pdfurl)
    def end(self,verb):
        r,e=self.selected or (None,None)
        self.action=(verb,r,e);self.accept()
    def commit(self,*args):
        if self.use.isEnabled():self.end('jump' if self.only else 'cite')
    def pairItem(self):
        if not self.selected or not self.lib:return
        from studio import Choices
        r,e=self.selected
        if r and e:return
        if r:
            options=[(f'{t.author}   ·   {t.year}    {t.doi}\n{t.title}',t,t.search) for t in self.lib.items if not self.doc.match(t)]
            title=tr('Choose the Zotero item to link')
            note=f'{r.key}    {r.title}'
        else:
            options=[(f'[{q.number}]   {q.key}   ·   {q.year}     {q.doi}\n{q.title}',q,q.search) for q in self.doc.refs.values() if q.key not in self.mapping]
            title=tr('Choose the manuscript reference to link')
            note=e.title
        if not options:
            QMessageBox.information(self,tr('Link manually'),tr('All candidates are already linked.'));return
        dlg=Choices(self,title,options,tr('Compare entries'),tr('Author, year, DOI or title'),790,info=note)
        if dlg.exec()!=QDialog.Accepted:return
        if r:e=dlg.value
        else:r=dlg.value
        diff=bool(e.doi and r.doi and r.doi!=e.doi)
        txt=tr('Manuscript  [{0}]  {1}\n{2}\n{3}\n\nZotero  {4}\n{5}\n{6}\n\n', r.number, r.key, r.title, r.doi, e.zk, e.title, e.doi)
        if diff:txt+=tr('The DOIs differ. Check whether the entries refer to the same edition.\n')
        txt+=tr('Link as the same reference? The manuscript text and Zotero data will stay unchanged.')
        if QMessageBox.question(self,tr('Confirm reference link'),txt,QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            self.action=('pair',r,e);self.accept()
    def unlink(self):
        if not self.selected:return
        r,e=self.selected
        if not r or r.key not in self.doc.links:return
        msg=tr('Remove the manual link for {0}? Matching DOIs or titles can reconnect it automatically.',r.key)
        if QMessageBox.question(self,tr('Remove saved link'),msg,QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            self.end('unpair')
    def updateItem(self):
        if not self.selected:return
        r,e=self.selected
        if not r or not e:return
        before=r.bib if self.doc.external else r.raw+'\n\n'+r.bib
        after=e.bibtex(r.key) if self.doc.external else e.bibitem(r.key)+'\n\n'+e.bibtex(r.key)
        if before==after:
            QMessageBox.information(self,tr('Update bibliography'),tr('Reference details already match.'));return
        d=QDialog(self);d.setWindowTitle(tr('Review reference details'));d.resize(845,665)
        a=QVBoxLayout(d)
        a.addWidget(detail(tr('Replace the selected entry with Zotero data. Check journal abbreviations and any wording you edited manually.'),'tip'))
        for title,s in [(tr('Current manuscript'),before),(tr('Import from Zotero'),after)]:
            a.addWidget(lab(title,'eyebrow'));edit=QPlainTextEdit(s);edit.setReadOnly(True)
            edit.setFont(font('Consolas',14));a.addWidget(edit,1)
        h=QHBoxLayout();h.addStretch();h.addWidget(button(tr('Cancel'),d.reject));h.addWidget(button(tr('Apply reviewed changes'),d.accept,role='primary'))
        a.addLayout(h)
        if d.exec()==QDialog.Accepted:self.end('update')
    def remove(self):
        if self.selected and self.selected[0]:
            k=self.selected[0].key
            if QMessageBox.question(self,tr('Exclude uncited references'),tr('Remove {0} from the manuscript and library.bib?\nThe original Zotero item will be preserved.', k),QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:self.end('remove')
    def inspect(self):QMessageBox.information(self,tr('Check citations'),self.doc.audit())
    def missing(self):
        raw=self.doc.gap_bib(self.lib)
        if not raw.strip():
            QMessageBox.information(self,tr('BibTeX for import'),tr('No entries to export.'));return
        file,_=QFileDialog.getSaveFileName(self,tr('Save references for Zotero'),str(self.parent().pr.base/'Zotero_candidates.bib'),'BibTeX (*.bib)')
        if file:
            if Path(file).resolve().is_relative_to(self.parent().pr.paper.resolve()):
                QMessageBox.warning(self,tr('Export'),tr('Save with a different name outside the manuscript folder.'));return
            try:
                atomic(Path(file),raw.encode('utf8'))
                QMessageBox.information(self,tr('Export complete'),tr('In Zotero, choose File > Import and select the saved BibTeX file. Check for duplicate editions.'))
            except OSError as e:QMessageBox.warning(self,tr('Save file'),str(e))
