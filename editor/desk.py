"""Navigation and the integration points between the manuscript and research tools."""
from __future__ import annotations
from i18n import tr
from pathlib import Path
import re
from PySide6.QtCore import Qt,QTimer
from PySide6.QtWidgets import (QMenu,QTreeWidget,QTreeWidgetItem,QHBoxLayout,QWidget,
                               QDialog,QFileDialog,QMessageBox,QInputDialog,QLineEdit)
from theme import lab,button
from panels import warn,plain_dialog,confirm
from provenance import figure_changes,tree_stamp,data_files,is_trusted,set_trust
from metrics import evaluate
from workspace import atomic,read_text
from project_io import inside,write_archive,import_latex
from figtools import catalog
from zlibrary import project_document
from version import VERSION
from manuscript import parse,clean


class ResearchTools:
    def researchMenu(self,layout):
        self.navBtn=self.ui.button('Navigate',self.toggleNav,'outline','plain','Show or hide the navigation panel')
        self.navBtn.setCheckable(True)
        layout.addWidget(self.navBtn)
        self.researchBtn=self.ui.button('Research tools  ▾',None,role='outline')
        menu=QMenu(self)
        def add(label,fn):
            self.ui.action(menu,label,lambda checked=False:fn())
        add('Review data and figure changes…',lambda:self.research('data'))
        add('Link values in text and tables…',lambda:self.research('metrics'))
        add('Apply styles to multiple figures…',lambda:self.research('batch'))
        add('Create a figure…',lambda:self.research('newplot'))
        add('Table editor…',lambda:self.research('table'))
        add('Equation editor…',lambda:self.research('math'))
        menu.addSeparator()
        add('Evidence and PDFs…',lambda:self.research('evidence'))
        add('Manuscript checks and AI assistant…',lambda:self.research('assistant'))
        add('Project versions and reviewer responses…',lambda:self.research('versions'))
        add('Journal settings and submission checks…',lambda:self.research('journal'))
        menu.addSeparator()
        add('Manage TeX packages…',lambda:self.research('packages'))
        add('Code execution permissions…',self.manageTrust)
        add('Help',self.help)
        add('About easy latex and licenses',self.about)
        self.researchBtn.setMenu(menu)
        layout.addWidget(self.researchBtn)

    def navPanel(self,layout):
        container=QWidget()
        body=QHBoxLayout(container)
        body.setContentsMargins(0,0,0,0)
        body.setSpacing(0)
        self.nav=QTreeWidget()
        self.nav.setObjectName('nav')
        self.nav.setHeaderHidden(True)
        self.nav.setIndentation(15)
        self.nav.setFixedWidth(208)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav.setTextElideMode(Qt.ElideRight)
        self.nav.setUniformRowHeights(True)
        self.nav.itemActivated.connect(self.navigate)
        self.nav.itemClicked.connect(self.navClick)
        body.addWidget(self.nav)
        body.addWidget(self.split,1)
        layout.addWidget(container,1)
        self.nav.setVisible(self.screen().availableGeometry().width()>=1420)
        self.navBtn.setChecked(not self.nav.isHidden())
        self.inputStamp=None
        self.inputChanges={}
        self.dataBtn=button(tr('Data review'),lambda:self.research('data'),role='inline',tip=tr('Review input files and linked values'))
        self.navPending=QTimer(self,interval=500,singleShot=True)
        self.navPending.timeout.connect(self.refreshNav)

    def toggleNav(self):
        self.nav.setVisible(self.navBtn.isChecked())
        if self.navBtn.isChecked():
            self.refreshNav()

    def navClick(self,node,col):
        info=node.data(0,Qt.UserRole)
        if info and info[0]=='line':
            self.navigate(node,col)
        elif not info:
            node.setExpanded(not node.isExpanded())

    def refreshNav(self):
        if not hasattr(self,'nav') or self.nav.isHidden():
            return
        expanded={self.nav.topLevelItem(i).data(0,Qt.UserRole+1) for i in range(self.nav.topLevelItemCount())
                  if self.nav.topLevelItem(i).isExpanded()} if self.nav.topLevelItemCount() else {'outline','figures','tables'}
        scroll=self.nav.verticalScrollBar().value()
        self.nav.clear()
        def group(key,title,rows):
            target=QTreeWidgetItem(self.nav,[f'{title}   {len(rows)}'])
            target.setData(0,Qt.UserRole+1,key)
            font=target.font(0)
            font.setBold(True)
            target.setFont(0,font)
            for name,kind,value in rows:
                node=QTreeWidgetItem(target,[str(name)])
                node.setData(0,Qt.UserRole,(kind,value))
                node.setToolTip(0,str(name)+'\n'+(tr('Click to jump') if kind=='line' else tr('Double-click to open')))
            target.setExpanded(key in expanded)
        text=self.source.toPlainText()
        group('outline',tr('Outline'),[(clean(r.text,self.cites,self.labels) or r.tag,'line',r.line) for r in parse(text)
                     if r.kind in ('title','heading','subhead','lead')])
        mapped=catalog(self.pr)
        entries=[(('● ' if self.inputChanges.get(k,{}).get('changes') else '')+
                  (k+'   '+desc if desc!=k else k),'plot',k) for k,(desc,_) in mapped.items()]
        for i,s in enumerate(text.splitlines(),1):
            for name in re.findall(r'\\includegraphics\*?(?:\[[^\]]*\])?\s*\{([^{}]+)\}',s):
                if Path(name).stem not in mapped:
                    entries.append((name,'line',i))
        group('figures',tr('Figures'),entries)
        groups=[]
        for match in re.finditer(r'\\begin\{table\*?\}([\s\S]*?)\\end\{table\*?\}',text):
            caption=re.search(r'\\caption(?:\[[^\]]*\])?\{([^}]+)',match[1])
            groups.append(((caption[1] if caption else tr('Table {0}',len(groups)+1)),'line',text.count('\n',0,match.start())+1))
        group('tables',tr('Tables'),groups)
        try:
            doc=project_document(self.pr,text)
            group('references',tr('References'),[(f'[{r.number}] '+(r.title or r.key),'cite',r.key) for r in doc.refs.values()])
            group('data',tr('Data'),[(k,'file',k) for k in data_files(self.pr)])
        except (OSError,ValueError):
            pass
        group('manuscript files',tr('Manuscript files'),[(r.as_posix(),'paper',r.as_posix()) for p,r in self.pr.assets() if p.suffix.lower() in ('.tex','.bib','.cls','.sty','.bbl','.bst')])
        self.nav.verticalScrollBar().setValue(scroll)

    def navigate(self,node,col=0):
        data=node.data(0,Qt.UserRole)
        if not data:
            return
        kind,value=data
        if kind=='line':
            self.setView('source',int(value))
            self.follow(True)
        elif kind=='plot':
            self.openPlots(value)
        elif kind=='cite':
            self.cite(True,value)
        elif kind=='file':
            self.research('files',value)
        elif kind=='paper':
            if value=='main.tex':
                self.setView('source')
                return
            if value=='rs-values.tex':
                self.research('metrics')
                return
            try:
                path=inside(self.pr.paper,value,allow_missing=False)
                raw=path.read_bytes()
                original=raw.decode('utf-8-sig')
                updated=plain_dialog(self,tr('Manuscript files  ·  ')+value,original,True)
                if updated is not None and updated!=original.replace('\r\n','\n'):
                    if path.read_bytes()!=raw:
                        raise RuntimeError(tr('Another window changed this file while you were editing it.'))
                    from actions import as_bytes
                    from datetime import datetime
                    atomic(self.pr.state/'included-history'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')/value,raw)
                    atomic(path,as_bytes(updated,raw))
                    self.manual()
            except Exception as exc:
                warn(self,exc)

    def updateResearch(self,force=False):
        try:
            stamp=tree_stamp(self.pr)
            if stamp==self.inputStamp and not force:
                return
            self.inputStamp=stamp
            self.inputChanges=figure_changes(self.pr)
            updated=[k for k,r in self.inputChanges.items() if r['changes']]
            values=[k for k,r in evaluate(self.pr).items() if r['changed']]
            n=len(updated)+len(values)
            unknown=sum(1 for v in self.inputChanges.values() if not v['verified'] and not v['changes'])
            self.dataBtn.setText(tr('Review results  ')+str(n) if n else (tr('Baseline unknown  ')+str(unknown) if unknown else tr('Data review')))
            self.dataBtn.setStyleSheet('color:#ad4e11;font-weight:600;' if n else '')
            self.dataBtn.setToolTip(tr('Changed figures and values   ')+', '.join(updated+values) if n else tr('Check figure inputs and linked values.'))
            self.refreshNav()
        except Exception as exc:
            self.dataBtn.setText(tr('Check data'))
            self.dataBtn.setToolTip(str(exc))

    def manageTrust(self):
        if is_trusted(self.pr):
            if confirm(self,tr('Code execution permissions'),tr('Revoke the permission to run code in this project?')):
                set_trust(self.pr,False)
        else:
            if confirm(self,tr('Code execution permissions'),tr("Trust this project's current Python and MATLAB code without asking each time?\nCode runs with your user permissions. You will be asked again if the code changes.")):
                set_trust(self.pr,True)

    def about(self):
        import host
        text='easy latex '+VERSION+'\n\n'+read_text(host.ROOT/'LICENSE')+'\n\n'+read_text(host.ROOT/'THIRD_PARTY.md')
        plain_dialog(self,tr('About easy latex and licenses'),text)

    def research(self,name,arg=None):
        if not self.save():
            return
        try:
            if name in ('data','metrics','files'):
                from research_ui import DataReview
                d=DataReview(self,{'data':0,'metrics':1,'files':2}[name])
                if name=='files' and arg:
                    for i in range(d.data.rowCount()):
                        if d.data.item(i,0).text()==arg:
                            d.data.selectRow(i)
                            break
            elif name=='batch':
                from design_ui import Batch
                d=Batch(self)
            elif name=='newplot':
                from design_ui import NewPlot
                d=NewPlot(self)
            elif name=='versions':
                from revision_ui import Revisions
                d=Revisions(self)
            elif name in ('journal','export'):
                from journal_ui import Submission
                d=Submission(self)
            elif name=='evidence':
                from evidence_ui import Evidence
                d=Evidence(self,arg)
            elif name=='assistant':
                from assist_ui import Assistant
                d=Assistant(self,arg)
            elif name=='packages':
                from journal_ui import Packages
                d=Packages(self)
            elif name in ('math','table'):
                from structures import Structured
                d=Structured(self,name)
            else:
                return
            self.fitDialog(d)
            d.exec()
            follow=getattr(d,'pick',None)
            d.deleteLater()
            self.updateResearch(True)
            if follow:
                kind,value=follow
                if kind=='figure':
                    self.openPlots(value)
                elif kind=='line':
                    self.setView('source',value)
                    self.follow(True)
                elif kind=='project':
                    self.launchProject(value)
                elif kind=='tool':
                    self.research(value)
        except Exception as exc:
            warn(self,exc)
