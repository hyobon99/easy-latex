"""Interactive review for analytical changes. Nothing here executes plot recipes."""
from __future__ import annotations
from i18n import tr

from pathlib import Path
import re
import shutil

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget,QDialog,QFormLayout,QLineEdit,QSpinBox,QDoubleSpinBox,
        QComboBox,QFileDialog,QVBoxLayout,QTabWidget,QSplitter,QInputDialog,QMessageBox,QHeaderView)

from panels import Panel,table,item,line,hint,current,selected,warn,confirm,combo
from theme import lab,button
from workspace import read_text
from provenance import (data_files,figure_changes,set_inputs,remember_figure,input_names,
                        set_trust,is_trusted,load,store)
from project_io import inside, safe_rel
import metrics as m


def source_range(studio):
    s=studio.source.toPlainText()
    if studio.view=='source':
        cur=studio.source.textCursor()
        raw=s.encode('utf-16-le')
        return tuple(len(raw[:2*n].decode('utf-16-le')) for n in (cur.selectionStart(),cur.selectionEnd()))
    field=studio.prose.getField()
    if not field:
        return -1,-1
    base=sum(len(v)+1 for v in s.split('\n')[:field.b.line-1])+len(field.b.prefix)
    cur=field.textCursor()
    return tuple(base+len(field.representation(0,n)) for n in (cur.selectionStart(),cur.selectionEnd()))


def notify_manuscript(studio):
    content=read_text(studio.pr.main)
    if content!=studio.source.toPlainText():
        studio.replaceAll(content)
    studio.manual()
    if hasattr(studio,'updateResearch'):
        studio.updateResearch(True)


class MetricForm(Panel):
    def __init__(self,parent,pr,key=None,filename=None):
        super().__init__(parent,tr('Linked values'),tr('Values are calculated from the selected source column. Only approved results enter the manuscript.'),(565,526))
        self.pr=pr
        self.rule=m.metrics(pr).get(key,{})
        self.key=QLineEdit(key or '')
        self.key.setReadOnly(bool(key))
        self.key.setPlaceholderText(tr('e.g. MeanFPS'))
        self.files=combo((name,name) for name in data_files(pr) if Path(name).suffix.lower() in m.SUPPORTED)
        self.files.setMinimumContentsLength(20)
        self.files.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.files.setCurrentIndex(max(0,self.files.findData(self.rule.get('file',filename))))
        self.column=QComboBox()
        self.op=combo(m.OPS.items())
        self.op.setCurrentIndex(max(0,self.op.findData(self.rule.get('op'))))
        self.which=QSpinBox()
        self.which.setRange(1,m.MAX_ROWS)
        self.which.setValue(int(self.rule.get('row',1)))
        self.factor=QDoubleSpinBox()
        self.factor.setDecimals(8)
        self.factor.setRange(-1e9,1e9)
        self.factor.setValue(float(self.rule.get('factor',1)))
        self.precision=QSpinBox()
        self.precision.setRange(0,10)
        self.precision.setValue(int(self.rule.get('digits',2)))
        self.unit=QLineEdit(str(self.rule.get('unit','')))
        self.unit.setPlaceholderText(tr('e.g. fps  ·  Type the unit separately in the manuscript'))
        self.unit.setMaxLength(36)
        layout=QFormLayout()
        layout.setVerticalSpacing(9)
        for title,control in [(tr('Link key'),self.key),(tr('Data file'),self.files),(tr('Source column'),self.column),
                              (tr('Operation'),self.op),(tr('Data rows'),self.which),(tr('Multiplier'),self.factor),
                              (tr('Decimal places'),self.precision),(tr('Unit'),self.unit)]:
            layout.addRow(title,control)
        self.box.addLayout(layout)
        self.box.addWidget(hint(tr('Use column names in the first row of the CSV or first Excel sheet. Blank cells and NaN stop calculation and identify the affected row.')))
        self.box.addStretch()
        self.action(tr('Check calculation'),self.preview)
        self.action(tr('Save link') if not key else tr('Approve changes'),self.accept,True)
        self.files.currentIndexChanged.connect(self.loadCols)
        self.op.currentIndexChanged.connect(self.opChanged)
        self.opChanged()
        self.loadCols()

    def opChanged(self,*_):
        self.which.setEnabled(self.op.currentData()=='row')

    def loadCols(self,*_):
        self.column.clear()
        try:
            if self.files.currentIndex()==-1:
                raise ValueError(tr('Add a data file first.'))
            names=m.columns(inside(self.pr.base,'plots/data/'+self.files.currentData()))
            self.column.addItems(names)
            self.column.setCurrentIndex(max(0,self.column.findText(self.rule.get('column',''))))
            self.notice.clear()
        except Exception as ex:
            self.notice.setText(str(ex)[:130])

    def calculate(self):
        rule=dict(file=self.files.currentData(),column=self.column.currentText(),op=self.op.currentData(),
                  row=self.which.value(),digits=self.precision.value(),unit=self.unit.text().strip(),
                  factor=self.factor.value())
        if not rule['column']:
            raise ValueError(tr('Select a file and column.'))
        return rule|m.compute(self.pr,rule)

    def preview(self):
        try:
            r=self.calculate()
            self.notice.setText(f"{r['value']} {r['unit']}   ·   n = {r['n']:,}")
        except Exception as exc:
            warn(self,exc)

    def accept(self):
        try:
            self.name=self.key.text().strip()
            if not m.NAME.fullmatch(self.name):
                raise ValueError(tr('Start with a Latin letter and use up to 48 letters, digits, underscores or hyphens.'))
            if not self.key.isReadOnly() and self.name in m.metrics(self.pr):
                raise ValueError(tr('This key already exists. Select its current link.'))
            self.resultRule=self.calculate()
            old=self.rule.get('value','')
            msg=f"{self.name}   ·   {old+'  →  ' if old else ''}{self.resultRule['value']} {self.resultRule['unit']}\n"
            msg+=tr('Applies to every occurrence of this key. Source data is preserved.')
            if confirm(self,tr('Approve calculation'),msg):
                super().accept()
        except Exception as exc:
            warn(self,exc)


class DataReview(Panel):
    def __init__(self,studio,tab=0):
        super().__init__(studio,tr('Data and manuscript'),tr('Regenerate and review figures with changed data. Approve only the values you select.'),(995,693))
        self.editor=studio
        self.pr=studio.pr
        self.span=source_range(studio)
        self.original=studio.source.toPlainText()
        self.pick=None
        self.tabs=QTabWidget()
        self.box.addWidget(self.tabs)
        self.multi=button(tr('Link matching values'),self.linkMatches,role='outline')
        self.unlink=button(tr('Unlink value'),self.unlinkKey,role='inline')
        self.top.addWidget(self.multi)
        self.top.addWidget(self.unlink)
        self.tabs.currentChanged.connect(self.actionsForTab)
        self.top.addWidget(button(tr('Refresh'),self.refresh,'compile','outline'))
        self.fig=table([tr('Figures'),tr('Status'),tr('Input data'),tr('Changed files')],2)
        self.val=table([tr('Link key'),tr('Data · column'),tr('Calculation'),tr('Approved'),tr('Current value'),tr('Location'),tr('Status')],1)
        self.data=table([tr('File'),tr('Size'),tr('Linked figures')],0)
        self.cells=table([tr('Data preview')])
        self.cells.setMinimumHeight(145)
        self.fig.itemDoubleClicked.connect(lambda *_:self.figure())
        self.val.itemDoubleClicked.connect(lambda *_:self.openLocation())
        self.data.itemSelectionChanged.connect(self.previewFile)
        for label,grid,buttons in (
           (tr('Figures'),self.fig,[(tr('Set input files'),self.assign),(tr('Record baseline'),self.baseline),(tr('Open figure'),self.figure)]),
           (tr('Linked values'),self.val,[(tr('New link'),self.add),(tr('Settings'),self.edit),(tr('Insert at selection'),self.insert),
                 (tr('Show locations'),self.openLocation),(tr('Restore history'),self.restore),(tr('Approve selected values'),self.apply)]),
           (tr('Data file'),self.data,[(tr('Import file'),self.importFile),(tr('Link values from file'),self.add)]) ):
            panel=QWidget()
            lay=QVBoxLayout(panel)
            lay.setContentsMargins(12,12,12,12)
            if grid is self.val:
                a,b=self.span
                selection=studio.source.toPlainText()[a:b] if 0<=a<b else ''
                lay.addWidget(hint(tr('Value selected in the manuscript  ')+selection[:60] if selection else
                                   tr('Check the boxes beside values to update. To insert one, first select a number or position in LaTeX.')))
            if grid is self.fig:
                lay.addWidget(hint(tr('Existing figures have no verified creation time. Their initial import records a baseline only.')))
            if grid is self.data:
                split=QSplitter(Qt.Vertical)
                split.addWidget(grid)
                split.addWidget(self.cells)
                lay.addWidget(split,1)
            else:
                lay.addWidget(grid,1)
            lay.addLayout(line(None,*[button(title,fn,role='primary' if i==len(buttons)-1 else 'outline') for i,(title,fn) in enumerate(buttons)]))
            self.tabs.addTab(panel,label)
        self.tabs.setCurrentIndex(tab)
        self.actionsForTab(tab)
        self.refresh()

    def actionsForTab(self,tab):
        self.multi.setVisible(tab==1)
        self.unlink.setVisible(tab==1)

    def linkMatches(self):
        key=current(self.val)
        if not key:return
        try:
            records=m.metrics(self.pr)
            value=records[key]['value']
            src=read_text(self.pr.main)
            hits=m.matches(src,value)
            if not hits:
                self.notice.setText(tr('No matches for {0} in the abstract, body or tables.',value))
                return
            d=Panel(self,tr('Link matching values'),key+'  ·  '+value+tr('  ·  Equal numbers can describe different measurements. Check sources, conditions and units before selecting locations.'),(910,575))
            t=table([tr('Location'),tr('Category'),tr('Context')],2)
            for a,b,n,section,part in hits:
                item(t,tr('Line {0}',n),section,part,data=(a,b),checked=False)
            d.box.addWidget(t)
            d.notice.setText(tr('Matches: {0}  ·  Nothing selected automatically', len(hits)))
            d.action(tr('Link selected locations'),d.accept,True)
            if d.exec()!=QDialog.Accepted:return
            chosen=[tuple(x) for x in selected(t)]
            if not chosen:return
            if read_text(self.pr.main)!=src or m.metrics(self.pr)!=records:
                raise ValueError(tr('The manuscript or value changed during review.'))
            m.save_metrics(self.pr,records,m.link_many(src,key,value,chosen))
            notify_manuscript(self.editor)
            self.refresh()
            self.notice.setText(tr('{0}  ·  Linked at {1} locations', key, len(chosen)))
        except Exception as exc:warn(self,exc)

    def unlinkKey(self):
        key=current(self.val)
        if not key:return
        try:
            recs=m.metrics(self.pr)
            rule=recs[key]
            src=read_text(self.pr.main)
            others=[rel.as_posix() for p,rel in self.pr.assets() if p!=self.pr.main and p.suffix.lower() in ('.tex','.ltx')
                    and m.locations(read_text(p),key)]
            if others:raise ValueError(tr('This key is used in other manuscript files. Resolve those links first. ')+', '.join(others))
            if not confirm(self,tr('Unlink value'),tr('Remove {0} and keep the last approved value {1} at every occurrence?',key,rule['value'])):return
            recs.pop(key)
            m.save_metrics(self.pr,recs,m.unlink(src,key,rule['value']))
            notify_manuscript(self.editor)
            self.refresh()
        except Exception as exc:warn(self,exc)

    def refresh(self):
        try:
            self.fig.setRowCount(0)
            self.val.setRowCount(0)
            self.data.setRowCount(0)
            self.changes=figure_changes(self.pr,True)
            lookup={}
            fig_count=0
            for name,record in self.changes.items():
                changes=record['changes']
                status=tr('Change detected') if changes else (tr('Regenerated') if record['verified'] and record['source'] in ('MATLAB','Python') else
                        tr('Manual baseline') if record['verified'] else tr('Unverified baseline'))
                fig_count+=bool(changes)
                data=[s[5:] for s in record['files'] if s.startswith('data/')]
                for file in data:
                    lookup.setdefault(file,[]).append(name)
                item(self.fig,name,status,', '.join(data) or tr('Not set'),', '.join(changes) or '—',data=name)
            self.review=m.evaluate(self.pr,True)
            n=0
            for key,entry in self.review.items():
                rule=entry['rule']
                value=entry.get('proposal',{}).get('value','—')
                error=entry['error']
                if entry['changed']:
                    n+=1
                status=tr('Error') if error else tr('Needs review') if entry['changed'] else tr('Linked') if entry['lines'] else tr('Not inserted')
                if not error and entry['changed'] and value==entry['old']:
                    status=tr('Same displayed value') if entry['proposal'].get('exact')!=rule.get('exact') else tr('Inputs only')
                r=item(self.val,key,rule['file']+' · '+rule['column'],m.OPS.get(rule['op'],'?'),
                       entry['old'],value+' '+str(rule.get('unit','')),tr('Locations: {0}',len(entry['lines'])),status,
                       data=key,checked=False if entry['changed'] and not error else None)
                if not error and entry['changed']:
                    self.val.item(r,6).setToolTip(tr('Inputs changed and values were recalculated. Approval updates the baseline even if the number is unchanged.'))
                    self.val.item(r,3).setToolTip(str(rule.get('exact',entry['old'])))
                    self.val.item(r,4).setToolTip(str(entry['proposal'].get('exact',value)))
                if error:
                    self.val.item(r,6).setToolTip(error)
                    self.val.item(r,1).setText(error)
            for name,p in data_files(self.pr).items():
                item(self.data,name,f'{p.stat().st_size:,} B',', '.join(lookup.get(name,[])) or '—',data=name)
            for t in (self.fig,self.val,self.data):
                if t.rowCount():
                    t.selectRow(0)
            self.notice.setText(tr('Changed figures: {0}   ·   Values to review: {1}', fig_count, n))
        except Exception as exc:
            self.notice.setText(str(exc))

    def previewFile(self):
        name=current(self.data)
        self.cells.clear()
        self.cells.setRowCount(0)
        if not name:
            return
        try:
            rows=m.dataset(inside(self.pr.base,'plots/data/'+name),limit=40)
            titles=next(rows)[:40]
            self.cells.setColumnCount(len(titles))
            self.cells.setHorizontalHeaderLabels(titles)
            self.cells.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
            for row in rows:
                item(self.cells,*[str(v)[:160] for v in row[:len(titles)]])
        except Exception as exc:
            self.cells.setColumnCount(1)
            self.cells.setHorizontalHeaderLabels([tr('Preview')])
            self.cells.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch)
            item(self.cells,tr('Original preserved   ·   ')+str(exc))

    def importFile(self):
        paths,_=QFileDialog.getOpenFileNames(self,tr('Copy data'),str(Path.home()),tr('Data (*.csv *.tsv *.txt *.xlsx *.mat *.npy *.npz *.h5 *.hdf5 *.dat *.png *.jpg)'))
        try:
            for name in paths:
                src=Path(name)
                dst=inside(self.pr.base,'plots/data/'+src.name)
                if dst.exists():
                    raise FileExistsError(tr('Existing file left unchanged. ')+src.name)
                dst.parent.mkdir(exist_ok=True,parents=True)
                with src.open('rb') as reader,dst.open('xb') as writer:
                    shutil.copyfileobj(reader,writer)
        except Exception as exc:
            warn(self,exc)
        self.refresh()

    def figure(self):
        key=current(self.fig)
        if key:
            self.pick=('figure',key)
            self.accept()

    def assign(self):
        key=current(self.fig)
        if not key:
            return
        dlg=Panel(self,key+tr(' input files'),tr('Select the files used to generate this figure.'),(675,510))
        t=table([tr('Data file')])
        inputs=input_names(self.pr,key)
        for name in data_files(self.pr):
            item(t,name,data=name,checked=name in inputs)
        dlg.box.addWidget(t)
        dlg.auto=False
        def auto():
            dlg.auto=True
            dlg.accept()
        dlg.action(tr('Auto-detect inputs'),auto)
        dlg.action(tr('Save link'),dlg.accept,True)
        if dlg.exec()==QDialog.Accepted:
            set_inputs(self.pr,key,None if dlg.auto else selected(t))
            self.refresh()

    def baseline(self):
        key=current(self.fig)
        if key and confirm(self,tr('Record baseline'),tr('Use the current files as the baseline without rerunning the figure. Have you verified that they match?')):
            remember_figure(self.pr,key)
            self.refresh()

    def editRule(self,key=None):
        try:
            dlg=MetricForm(self,self.pr,key,current(self.data) if self.tabs.currentIndex()==2 else None)
            if dlg.exec()!=QDialog.Accepted:
                return
            records=m.metrics(self.pr)
            records[dlg.name]=dlg.resultRule
            m.save_metrics(self.pr,records,read_text(self.pr.main))
            notify_manuscript(self.editor)
            self.tabs.setCurrentIndex(1)
            self.refresh()
            self.val.selectRow(list(self.review).index(dlg.name))
        except Exception as exc:
            warn(self,exc)

    def add(self):
        self.editRule()

    def edit(self):
        if current(self.val):
            self.editRule(current(self.val))

    def insert(self):
        try:
            key=current(self.val)
            if not key:
                raise ValueError(tr('Create a link first.'))
            a,b=self.span
            text=read_text(self.pr.main)
            if self.original is not None:
                original=self.original
                if text==m.with_input(original) and original!=text:
                    diff=len(text)-len(original)
                    a+=diff;b+=diff
                elif text!=original:
                    raise ValueError(tr('Manuscript changed. Select the link location again.'))
            updated=m.link(text,key,a,b)
            m.save_metrics(self.pr,m.metrics(self.pr),updated)
            self.pick=('line',updated.count('\n',0,a)+1)
            notify_manuscript(self.editor)
            self.accept()
        except Exception as exc:
            warn(self,exc)

    def openLocation(self):
        key=current(self.val)
        if not key:
            return
        hits=self.review[key]['lines']
        lines=read_text(self.pr.main).splitlines()
        if not hits:
            self.notice.setText(tr('Select a number or position in the manuscript, then insert the link key.'))
            return
        choices=[tr('Line {0}  ·  ', n)+lines[n-1][:95] for n in hits]
        text,ok=QInputDialog.getItem(self,tr('Linked numbers'),key,choices,0,False)
        if ok:
            self.pick=('line',hits[choices.index(text)])
            self.accept()

    def apply(self):
        try:
            keys=selected(self.val)
            if not keys:
                raise ValueError(tr('Check the boxes beside the rows to update.'))
            if confirm(self,tr('Apply values'),tr('All occurrences of the selected keys will be updated.\n\n')+'\n'.join(
                    k+'   '+self.review[k]['old']+' → '+self.review[k]['proposal']['value'] for k in keys)):
                m.approve(self.pr,self.review,keys)
                notify_manuscript(self.editor)
                self.refresh()
        except Exception as exc:
            warn(self,exc)

    def restore(self):
        files=sorted((self.pr.state/'metric-history').glob('*.zip'),reverse=True)
        if not files:
            self.notice.setText(tr('No value history available to restore.'))
            return
        name,ok=QInputDialog.getItem(self,tr('Value history'),tr('Choose a time to restore manuscript and links together'),[p.stem for p in files],0,False)
        if ok and confirm(self,tr('Restore manuscript'),tr('Restore the entire manuscript and links from that point. The current state will also be saved.')):
            try:
                m.restore_metrics(self.pr,next(p for p in files if p.stem==name))
                notify_manuscript(self.editor)
                self.accept()
            except Exception as exc:
                warn(self,exc)
