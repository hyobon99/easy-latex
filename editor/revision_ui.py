"""Version comparisons and reviewer response editing on ordinary project files."""
from i18n import tr
from pathlib import Path
import os
import shutil
import tempfile
import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView,QCheckBox,QComboBox,QDialog,QFileDialog,QFormLayout,
    QLineEdit,QPlainTextEdit,QSpinBox,QSplitter,QTabWidget,QVBoxLayout,QWidget)
from PySide6.QtGui import QPixmap
from panels import Panel,combo,hint,item,line,table,selected,current,warn,confirm,plain_dialog,run_local
from theme import button,lab
from workspace import atomic,read_text
from revisions import (snapshot,versions,manifest,compare,restore,diff,Reviews,make_review,
                       line_for,STATUS,content,review_label)
import pdf_engine


class ReviewForm(Panel):
    def __init__(self,parent,row=None):
        super().__init__(parent,tr('Reviewer comment and response'),tr('Line 0 refers to the entire manuscript. Coauthor names and progress are omitted from the response letter.'),(845,676))
        self.saved=None
        self.row=row or {}
        self.studio=parent.studio
        self.text=self.studio.source.toPlainText()
        self.by=QLineEdit(self.row.get('reviewer','Reviewer 1'))
        self.owner=QLineEdit(self.row.get('owner',''))
        self.owner.setPlaceholderText(tr('Assignee'))
        self.status=combo([(s,review_label(s)) for s in STATUS])
        self.status.setCurrentIndex(max(0,self.status.findData(self.row.get('status',STATUS[0]))))
        self.loc=QSpinBox()
        self.loc.setRange(0,len(self.text.splitlines()))
        self.loc.setSpecialValueText(tr('Entire document'))
        prefix,suffix=tr('Line {0}').split('{0}')
        self.loc.setPrefix(prefix)
        self.loc.setSuffix(suffix)
        anchor=line_for(self.text,row) if row else self.studio.line
        self.loc.setValue(max(0,anchor))
        self.snippet=hint('')
        self.snippet.setMaximumHeight(52)
        self.snippet.setTextFormat(Qt.PlainText)
        self.loc.valueChanged.connect(self.excerpt)
        self.question=QPlainTextEdit(self.row.get('question',''))
        self.response=QPlainTextEdit(self.row.get('response',''))
        self.box.addLayout(line(tr('Reviewer'),self.by,tr('Assigned to'),self.owner,tr('Status'),self.status))
        self.box.addLayout(line(tr('Location'),self.loc,button(tr('Current manuscript line'),lambda:self.loc.setValue(self.studio.line),role='inline'),self.snippet))
        self.box.addWidget(lab(tr('Comment'),'strong'))
        self.box.addWidget(self.question,1)
        self.box.addLayout(line(lab(tr('Response and changes'),'strong'),None,button(tr('Review AI draft'),self.assist,role='outline')))
        self.box.addWidget(self.response,1)
        self.action(tr('Save entry'),self.accept,True)
        self.excerpt()
        if anchor<0:self.notice.setText(tr('Original sentence not found. Set its location again.'))

    def excerpt(self,*_):
        n=self.loc.value()
        text=self.text.splitlines()[n-1] if n else tr('Entire manuscript')
        self.snippet.setText(text[:145])
        self.snippet.setToolTip(text)

    def assist(self):
        from assist_ui import SelectionAssistant
        d=SelectionAssistant(self,self.response.toPlainText(),'response',self.question.toPlainText())
        if d.exec()==QDialog.Accepted:self.response.setPlainText(d.output)

    def accept(self):
        try:
            self.saved=make_review(self.text,self.by.text(),self.owner.text(),self.loc.value(),
                   self.question.toPlainText(),self.response.toPlainText(),self.status.currentData(),self.row.get('id'))
            if self.saved['status']=='완료' and not self.saved['response']:raise ValueError(tr('Write a response before marking it complete.'))
            super().accept()
        except Exception as exc:warn(self,exc)


class Revisions(Panel):
    def __init__(self,studio):
        super().__init__(studio,tr('Project versions and reviewer responses'),size=(1150,775))
        self.pr=studio.pr
        self.studio=studio
        self.pick=None
        self.threads=Reviews(self.pr)
        self.a=None
        self.b=None
        self.tabs=QTabWidget()
        self.box.addWidget(self.tabs,1)
        self.archiveTab()
        self.reviewTab()
        self.reload()
        self.reloadReviews()
        self.tabs.currentChanged.connect(self.tabChanged)
        self.tabChanged()

    def addTab(self,name):
        w=QWidget()
        self.tabs.addTab(w,name)
        box=QVBoxLayout(w)
        box.setContentsMargins(12,12,12,12)
        box.setSpacing(9)
        return box

    def archiveTab(self):
        box=self.addTab(tr('Project versions'))
        box.addWidget(hint(tr('Stores the manuscript, references, figures, raw data, code and team notes in .session/versions. Restore always creates a new folder.')))
        self.title=QLineEdit()
        self.title.setPlaceholderText(tr('Version name, e.g. First submission'))
        self.title.setMaxLength(120)
        self.note=QLineEdit()
        self.note.setPlaceholderText(tr('Reason or review notes'))
        box.addLayout(line(self.title,self.note,button(tr('Save current version'),self.add,role='primary')))
        self.history=table([tr('Version'),tr('Saved at'),tr('File'),tr('File size'),tr('Notes')],4)
        self.history.setMinimumHeight(119)
        self.history.setMaximumHeight(198)
        self.history.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.history.itemSelectionChanged.connect(self.choose)
        box.addWidget(self.history,1)
        box.addLayout(line(button(tr('Compare selection'),self.compare,role='outline'),button(tr('Verify integrity'),self.verify),
                            button(tr('Save ZIP copy'),self.export),button(tr('Restore to new folder'),self.restore,role='outline'),
                            None,button(tr('Compare another ZIP'),self.other)))
        split=QSplitter(Qt.Horizontal)
        self.files=table([tr('Modified files'),tr('Details')])
        self.files.currentCellChanged.connect(self.showDiff)
        split.addWidget(self.files)
        self.detail=QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText(tr('Select one version to compare with the current project or two to compare with each other.'))
        split.addWidget(self.detail)
        split.setSizes([346,705])
        box.addWidget(split,2)

    def reviewTab(self):
        box=self.addTab(tr('Reviewer comments and coauthor review'))
        box.addWidget(hint(tr('Exchange reviews.json with coauthors to merge reviews. Different responses to the same comment are both preserved.')))
        self.filter=combo([('',tr('All statuses'))]+[(s,review_label(s)) for s in STATUS])
        self.filter.currentIndexChanged.connect(self.reloadReviews)
        self.search=QLineEdit()
        self.search.setPlaceholderText(tr('Search reviewers, assignees or comments'))
        self.search.textChanged.connect(self.reloadReviews)
        box.addLayout(line(self.filter,self.search,button(tr('Add comment'),self.newReview,role='primary'),
                     button(tr('Edit'),self.edit),button(tr('Remove'),self.remove),button(tr('Jump to text'),self.jump)))
        self.reviews=table([tr('Reviewer'),tr('Status'),tr('Assigned to'),tr('Location'),tr('Comment')],4)
        self.reviews.currentCellChanged.connect(self.describe)
        self.reviews.cellDoubleClicked.connect(self.edit)
        box.addWidget(self.reviews,2)
        self.answer=QPlainTextEdit()
        self.answer.setReadOnly(True)
        box.addWidget(self.answer,1)
        self.include=QCheckBox(tr('Include open comments'))
        box.addLayout(line(button(tr('Import reviews'),self.merge),button(tr('Save review file'),self.exportReviews),None,
                           self.include,button(tr('Review and save response letter'),self.writeResponse,role='outline')))

    def tabChanged(self,*_):
        if self.tabs.currentIndex()==0:self.choose()
        else:self.reloadReviews()

    def reload(self):
        self.history.setRowCount(0)
        self.entries=versions(self.pr)
        for i,(path,rec) in enumerate(self.entries):
            created=rec.get('created',path.stem[:15]).replace('T',' ')[:19]
            item(self.history,rec['title'],created,len(rec['files']),f'{path.stat().st_size/1048576:,.1f} MiB',
                 rec.get('note',''),data=i)
        if self.history.rowCount():self.history.selectRow(0)

    def choose(self):
        rows=self.history.selectionModel().selectedRows()
        self.notice.setText(tr('Saved versions: {0}  ·  Selected: {1}', len(self.entries), len(rows)) if rows else tr('Enter a name for this version.'))

    def chosen(self,n=1):
        rows=sorted((index.row() for index in self.history.selectionModel().selectedRows()),reverse=True)
        if not rows or len(rows)>n:
            raise ValueError(tr('Choose one version.') if n==1 else tr('Select one or two versions to compare.'))
        return [self.entries[i][0] for i in rows]

    def add(self):
        title,note=self.title.text(),self.note.text()
        try:
            if not self.studio.save():return
            run_local(self,tr('Saving manuscript and research files…'),lambda:snapshot(self.pr,title,note))
            self.title.clear()
            self.note.clear()
            self.reload()
            self.notice.setText(tr('Saved successfully  ·  ')+title[:60])
        except Exception as exc:warn(self,exc)

    def compare(self,*_):
        try:
            paths=self.chosen(2)
            self.openComparison(paths[0],paths[1] if len(paths)==2 else None)
        except Exception as exc:warn(self,exc)

    def other(self):
        file,_=QFileDialog.getOpenFileName(self,tr('Compare a research ZIP with the current project'),'','ZIP (*.zip)')
        if not file:return
        try:
            run_local(self,tr('Checking file list and hashes…'),lambda:manifest(Path(file),True))
            self.openComparison(Path(file),None)
        except Exception as exc:warn(self,exc)

    def openComparison(self,a,b):
        self.a,self.b=a,b
        rows=run_local(self,tr('Comparing files…'),lambda:compare(self.pr,a,b))
        self.files.setRowCount(0)
        self.detail.clear()
        keys=sorted(rows,key=lambda key:(key!='paper/main.tex',key))
        for key in keys:item(self.files,key,rows[key],data=key)
        if keys:self.files.selectRow(0)
        else:self.detail.setPlainText(tr('All file contents match.'))
        self.notice.setText(tr('Differences: {0}  ·  ', len(rows))+a.stem[:35]+' → '+(b.stem[:35] if b else tr('Current')))

    def showDiff(self,*_):
        n=current(self.files)
        if not n:return
        try:self.detail.setPlainText(diff(self.pr,self.a,self.b,n))
        except Exception as exc:self.detail.setPlainText(str(exc))

    def verify(self):
        try:
            path=self.chosen()[0]
            rec=run_local(self,tr('Verifying ZIP integrity…'),lambda:manifest(path,True))
            self.notice.setText(tr('Verified  ·  {0} matching files', len(rec["files"])))
            self.detail.setPlainText(json.dumps({k:v for k,v in rec.items() if k!='files'},ensure_ascii=False,indent=2))
        except Exception as exc:warn(self,exc)

    def export(self):
        try:
            path=self.chosen()[0]
            file,_=QFileDialog.getSaveFileName(self,tr('Save research ZIP'),str(self.pr.base.parent/path.name),'ZIP (*.zip)')
            if not file:return
            if not confirm(self,tr('Research ZIP'),tr('Includes raw data, notes and manually entered quotations. Have you checked what may be shared?')):return
            def copy():
                with tempfile.TemporaryDirectory(dir=Path(file).parent) as tmp:
                    name=Path(tmp)/'version.zip'
                    shutil.copyfile(path,name)
                    manifest(name,True)
                    os.replace(name,file)
            run_local(self,tr('Copying and checking ZIP…'),copy)
            self.notice.setText(tr('ZIP verified and saved'))
        except Exception as exc:warn(self,exc)

    def restore(self):
        try:
            path=self.chosen()[0]
            folder=QFileDialog.getExistingDirectory(self,tr('Location for new folder'),str(self.pr.base.parent))
            if not folder:return
            if Path(folder).resolve().is_relative_to(self.pr.base):
                raise ValueError(tr('Choose a location outside the current project.'))
            dest=run_local(self,tr('Restoring to a new project…'),lambda:restore(path,folder))
            self.notice.setText(tr('Restored  ·  ')+dest.name)
            if confirm(self,tr('Open new copy'),str(dest)+tr('\nOpen the restored project?')):
                self.pick=('project',dest)
                self.accept()
        except Exception as exc:warn(self,exc)

    def reloadReviews(self,*_):
        self.reviews.setRowCount(0)
        text=self.studio.source.toPlainText()
        term=self.search.text().strip().casefold()
        status=self.filter.currentData()
        total=len(self.threads.items)
        done=sum(t['status']=='완료' for t in self.threads.items)
        for n,t in enumerate(self.threads.items):
            if term and term not in str(t).casefold():continue
            if status and t['status']!=status:continue
            row=line_for(text,t)
            item(self.reviews,t['reviewer'],review_label(t['status']),t['owner'],tr('Recheck') if row<0 else str(row) if row else tr('Entire document'),
                 (tr('[Alternate response] ') if t.get('alternateOf') else '')+t['question'],data=n)
        if self.reviews.rowCount():self.reviews.selectRow(0)
        self.describe()
        self.notice.setText(tr('Complete: {0}/{1}  ·  Showing: {2}', done, total, self.reviews.rowCount()))

    def review(self):
        index=current(self.reviews)
        return self.threads.items[index] if index is not None else None

    def describe(self,*_):
        t=self.review()
        self.answer.setPlainText(t['question']+'\n\n'+t['response']+'\n\n'+t['excerpt'] if t else '')

    def newReview(self):
        self.form(None)

    def edit(self,*_):
        row=self.review()
        if row:self.form(row)

    def form(self,row):
        d=ReviewForm(self,row)
        if d.exec()!=QDialog.Accepted:return
        try:
            self.threads.save(d.saved)
            self.reloadReviews()
        except Exception as exc:warn(self,exc)

    def remove(self):
        rec=self.review()
        if rec and confirm(self,tr('Review history'),tr('Remove the selected comment and response from the review list?')):
            try:
                self.threads.save(rec,remove=True)
                self.reloadReviews()
            except Exception as exc:warn(self,exc)

    def jump(self):
        r=self.review()
        if not r:return
        n=line_for(self.studio.source.toPlainText(),r)
        if n>0:
            self.pick=('line',n)
            self.accept()
        else:self.notice.setText(tr('Original location unknown. Select the sentence again in Edit.') if n<0 else tr('This comment applies to the entire manuscript.'))

    def merge(self):
        file,_=QFileDialog.getOpenFileName(self,tr('Merge review files'),'','JSON (*.json)')
        if not file:return
        try:
            records,conflicts=self.threads.merge_preview(Path(file))
            if not records:
                self.notice.setText(tr('This entry is already included.'))
                return
            if confirm(self,tr('Review new comments'),tr('Add {0} entries? The {1} conflicting responses will be saved separately.', len(records), conflicts)):
                self.threads.write(self.threads.items+records)
                self.reloadReviews()
        except Exception as exc:warn(self,exc)

    def exportReviews(self):
        file,_=QFileDialog.getSaveFileName(self,tr('Save review file'),str(self.pr.base.parent/'reviews.json'),'JSON (*.json)')
        if file:
            from provenance import store
            store(Path(file),{'version':1,'threads':self.threads.items})

    def writeResponse(self):
        if not self.include.isChecked() and not any(r['status']=='완료' for r in self.threads.items):
            self.notice.setText(tr('No completed responses. You can include open comments.'))
            return
        text=plain_dialog(self,tr('Review response letter'),self.threads.markdown(self.include.isChecked()),True)
        if text is None:return
        file,_=QFileDialog.getSaveFileName(self,tr('Save response letter'),str(self.pr.base/'response.md'),'Markdown (*.md)')
        if file:atomic(Path(file),text.encode('utf8'))
