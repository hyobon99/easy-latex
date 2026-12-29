"""Submission review, document styles and optional TeX package acquisition."""
from __future__ import annotations
from i18n import tr
from dataclasses import asdict
from datetime import date
from pathlib import Path
import difflib
import io
import json
import os
import re
import shutil
import tempfile
import zipfile
from PySide6.QtCore import Qt,QUrl,QTimer,QProcess,QProcessEnvironment
from PySide6.QtGui import QDesktopServices,QImage,QPixmap
from PySide6.QtWidgets import (QCheckBox,QComboBox,QDialog,QDoubleSpinBox,QFileDialog,QFormLayout,
    QLabel,QLineEdit,QPlainTextEdit,QScrollArea,QSpinBox,QSplitter,QTabWidget,QVBoxLayout,QWidget)

from panels import Panel,hint,combo,confirm,table,item,current,selected,line,warn,plain_dialog
from theme import button,lab
import host
from changes import update,raw
from journal import (PROFILES,STYLES,profile_of,class_name,available,converted,clone_with,anonymize,starter,
                     cover_letter,submission_bytes)
from paper_files import dependencies,CREDENTIALS
from project_io import inside
from provenance import load,store,dump
from workspace import atomic,read_text,FLAGS
from preflight import check
import pdf_engine


def numbers(least,most,default,suffix=''):
    c=QSpinBox()
    c.setRange(least,most)
    c.setValue(int(default))
    c.setSuffix(suffix)
    return c


def text_diff(a,b):
    return '\n'.join(difflib.unified_diff(a.splitlines(),b.splitlines(),'main.tex','new/main.tex',n=3,lineterm=''))


class NewPaper(Panel):
    def __init__(self,parent):
        super().__init__(parent,tr('New project'),tr('Choose a writing layout. To use an official template, open its ZIP or import its .tex file from the start screen.'),(690,450))
        self.profile=combo([(k,p.name) for k,p in PROFILES.items()])
        self.title=QLineEdit('A new manuscript')
        self.examples=QCheckBox(tr('Start with a sine wave example'))
        self.examples.setChecked(True)
        self.form=QFormLayout()
        self.form.addRow(tr('Target'),self.profile)
        self.form.addRow(tr('Title'),self.title)
        self.form.addRow(self.examples)
        self.box.addLayout(self.form)
        self.desc=hint('')
        self.box.addWidget(self.desc)
        self.profile.currentIndexChanged.connect(self.changed)
        self.changed()
        self.box.addStretch()
        self.action(tr('Official guide'),lambda:QDesktopServices.openUrl(QUrl(PROFILES[self.profile.currentData()].url)))
        self.action(tr('Choose location'),self.accept,True)

    def changed(self,*_):
        k=self.profile.currentData()
        self.desc.setText((tr('Bundled class  ·  ')+PROFILES[k].cls+'.cls' if available(k) else
            tr('Draft article layout  ·  For publisher formatting, use the official template with ')+PROFILES[k].cls+tr('.cls.'))+
            tr("\nPublisher presets are starting points. Check the journal's current requirements before submitting."))

    def make(self,path):
        from home import new_project
        from zlibrary import tex
        profile=self.profile.currentData()
        source=starter(profile,title=tex(self.title.text().strip() or 'A new manuscript'))
        if not self.examples.isChecked():
            source=source[:source.index('Figure~')]+ 'Report the results of the study.\n\n'+source[source.index(r'\section{Discussion}'):]
        folder=Path(path).resolve()
        if folder.exists():raise ValueError(tr('Choose a new name that is not in use.'))
        with tempfile.TemporaryDirectory(dir=folder.parent,prefix='.rs-new-') as tmp:
            root=Path(tmp)/'project'
            if self.examples.isChecked():
                new_project(root)
            else:
                root.mkdir()
                store(root/'rsstudio.json',{'version':3,'figures':{}})
            atomic(root/'paper/main.tex',source.encode('utf8'))
            store(root/'journal.json',{'profile':profile})
            root.rename(folder)
        return folder


class Submission(Panel):
    def __init__(self,studio):
        super().__init__(studio,tr('Journal settings and submission checks'),size=(1136,760))
        self.studio=studio
        self.pr=studio.pr
        self.pick=None
        self.src=read_text(self.pr.main)
        self.before=raw(self.pr.base/'journal.json')
        self.settings=load(self.pr.base/'journal.json')
        self.top.addWidget(button(tr('Official guide'),self.guide,role='outline'))
        self.top.addWidget(button(tr('Export report'),self.report,role='outline'))
        self.profile=combo([(k,p.name) for k,p in PROFILES.items()])
        k=self.settings.get('profile') or profile_of(self.src)
        self.profile.setCurrentIndex(max(0,self.profile.findData(k)))
        self.journal=QLineEdit(str(self.settings.get('name','')))
        self.journal.setPlaceholderText(tr('Target journal name'))
        self.anon=QCheckBox(tr('Anonymous review draft'))
        self.box.addLayout(line(tr('Target'),self.profile,self.journal,None,self.anon,button(tr('Check again'),self.refresh,role='outline')))
        self.tabs=QTabWidget()
        self.box.addWidget(self.tabs,1)
        self.template=None
        self.files=dependencies(self.pr)
        self.results=[]
        self.images=[]
        self.stats={}
        self.diagnostic()
        self.graphics()
        self.exports()
        self.layouts()
        self.letterPage()
        self.action(tr('Save settings'),self.save)
        self.action(tr('Save submission ZIP'),self.export,True)
        self.profile.currentIndexChanged.connect(self.describe)
        self.anon.toggled.connect(self.changedAnon)
        self.describe()
        self.refresh()

    def addPage(self,title):
        panel=QWidget()
        lay=QVBoxLayout(panel)
        lay.setContentsMargins(12,12,12,12)
        lay.setSpacing(10)
        self.tabs.addTab(panel,title)
        return lay

    def diagnostic(self):
        box=self.addPage(tr('Manuscript checks'))
        self.summary=lab('','strong')
        self.filter=combo([('',tr('All')),(tr('Error'),tr('Error')),(tr('Review'),tr('Review')),(tr('Info'),tr('Info'))])
        self.filter.currentIndexChanged.connect(self.populate)
        box.addLayout(line(self.summary,None,self.filter,button(tr('Go to manuscript'),self.jump,role='inline')))
        self.issues=table([tr('Status'),tr('Item'),tr('Details'),tr('Location')],2)
        self.issues.cellDoubleClicked.connect(self.jump)
        box.addWidget(self.issues,1)
        box.addWidget(hint(tr('Checks citation keys, duplicate DOIs and titles, figure and table references, linked values and changes to source data. Verify macros and generated content in the PDF.')))

    def graphics(self):
        box=self.addPage(tr('Figure quality'))
        self.dpi=numbers(50,2400,self.settings.get('dpi',300),' dpi')
        self.minFont=numbers(3,24,self.settings.get('font',7),' pt')
        self.printWidth=numbers(0,480,self.settings.get('width',0),' mm')
        self.printWidth.setSpecialValueText(tr('Original size'))
        box.addLayout(line(tr('Min. resolution'),self.dpi,tr('Min. font size'),self.minFont,tr('Print width'),self.printWidth,
                         button(tr('Recalculate'),self.refresh,role='outline'),None,button(tr('Batch edit'),self.plots,role='outline')))
        self.graph=table([tr('File'),tr('Type'),tr('Width (mm)'),'dpi','pt',tr('Grayscale')],0)
        self.graph.currentCellChanged.connect(self.showImage)
        split=QSplitter(Qt.Horizontal)
        split.addWidget(self.graph)
        self.img=QLabel()
        self.img.setAlignment(Qt.AlignCenter)
        self.img.setMinimumSize(216,139)
        self.img.setStyleSheet('background:white;')
        split.addWidget(self.img)
        split.setSizes([643,414])
        box.addWidget(split,1)
        self.graphNote=hint('')
        box.addWidget(self.graphNote)
        box.addWidget(hint(tr('Estimates use the first page of each source figure. Grayscale checks compare line style and brightness in saved plots. Vector graphics have no dpi. Your thresholds may differ from journal requirements.')))

    def exports(self):
        box=self.addPage(tr('Submission files'))
        self.clean=QCheckBox(tr('Remove extra BibTeX fields such as paths and notes'))
        self.clean.setChecked(True)
        self.count=lab('','tip')
        box.addLayout(line(self.clean,None,self.count,button(tr('Reset selection'),self.resetFiles,role='inline'),
                           button(tr('Check final source'),self.preview,role='outline')))
        self.assets=table([tr('Files to include'),tr('Evidence'),tr('Size')],0)
        self.assets.itemChanged.connect(self.fileCount)
        box.addWidget(self.assets,1)
        box.addWidget(hint(tr('Only referenced inputs are selected by default. Submission ZIP excludes raw data, Zotero PDF paths, team notes, revision history and reasons. Review embedded figures and supplements.')))
        self.resetFiles()

    def layouts(self):
        box=self.addPage(tr('Change journal format'))
        self.details=hint('')
        box.addWidget(self.details)
        self.layoutChoice=combo([('keep',tr('Keep class and front matter')),('native',tr('Selected journal class')),
             ('single',tr('Single column · article')),('double',tr('Two columns · article')),('template',tr('Custom .tex template'))])
        self.bst=combo(list(STYLES.items()))
        for path,rel in self.pr.assets():
            if rel.suffix.lower()=='.bst':
                key=rel.with_suffix('').as_posix()
                if self.bst.findData(key)<0:self.bst.addItem(key,key)
        self.useTemplate=button(tr('Choose template'),self.loadTemplate,role='outline')
        box.addLayout(line(tr('Layout type'),self.layoutChoice,tr('Bibliography'),self.bst,self.useTemplate,None,button(tr('Compare changes'),self.diff,role='outline')))
        self.change=QPlainTextEdit()
        self.change.setReadOnly(True)
        self.change.setPlaceholderText(tr('Choose a format, then compare changes. Your original project will stay intact.'))
        box.addWidget(self.change,1)
        box.addLayout(line(hint(tr('Conversion moves the text from the first section onward. Check authors, affiliations, abstract, journal commands and references.')),
                           button(tr('Create copy'),self.clone,role='outline')))
        self.layoutChoice.currentIndexChanged.connect(self.change.clear)
        self.bst.currentIndexChanged.connect(self.change.clear)

    def letterPage(self):
        box=self.addPage(tr('Cover letter'))
        self.letter=QPlainTextEdit()
        self.letter.setPlainText(cover_letter(self.src,self.journal.text()))
        box.addWidget(self.letter,1)
        box.addLayout(line(hint(tr('Check bracketed fields and actual submission requirements. The letter is saved separately.')),
                           button(tr('New draft'),self.resetLetter),button(tr('Save letter'),self.letterSave,role='outline')))

    def values(self):
        return {**self.settings,'profile':self.profile.currentData(),'name':self.journal.text().strip(),
                'dpi':self.dpi.value(),'font':self.minFont.value(),'width':self.printWidth.value()}

    def save(self):
        try:
            path=self.pr.base/'journal.json'
            payload=dump(self.values())
            update(self.pr,{path:payload},{path:self.before},'journal')
            self.before=payload
            self.notice.setText(tr('Journal and check settings saved.'))
        except Exception as exc:warn(self,exc)

    def changedAnon(self,*_):
        self.tabs.setCurrentIndex(2)
        self.refresh()

    def refresh(self,*_):
        try:
            self.results,self.images,self.stats=check(self.pr,self.dpi.value(),self.minFont.value(),self.printWidth.value(),self.anon.isChecked())
            self.populate()
            self.graph.setRowCount(0)
            for info in self.images:
                item(self.graph,info.path,info.kind,info.width or '–',info.dpi or '–',info.font or '–',info.mono,data=info.path)
            if self.images:self.graph.selectRow(0)
            errors=sum(v.level==tr('Error') for v in self.results)
            warnings=sum(v.level==tr('Review') for v in self.results)
            self.summary.setText(tr('References {references}   ·   Citations {citations}   ·   Figures {figures}   ·   Values {linked}').format(**self.stats))
            self.notice.setText(tr('Errors: {0}  ·  To review: {1}  ·  ', errors, warnings)+(tr('Anonymous review draft') if self.anon.isChecked() else tr('Standard submission')))
        except Exception as exc:self.notice.setText(tr('Some checks failed  ·  ')+str(exc))

    def populate(self,*_):
        self.issues.setRowCount(0)
        for i,v in enumerate(self.results):
            if self.filter.currentData() and v.level!=self.filter.currentData():continue
            n=item(self.issues,v.level,v.group,v.message,v.label(),data=i)
            from PySide6.QtGui import QColor
            self.issues.item(n,0).setForeground(QColor({tr('Error'):'#ad3918',tr('Review'):'#95590c',tr('Info'):'#217268'}[v.level]))
        if self.issues.rowCount():self.issues.selectRow(0)

    def jump(self,*_):
        i=current(self.issues)
        if i is None:return
        finding=self.results[i]
        if finding.file=='main.tex' and finding.line:
            self.pick=('line',finding.line)
        elif finding.group in (tr('Data'),tr('Values')):self.pick=('tool','data')
        elif finding.group in (tr('Evidence'),tr('Bibliography'),'DOI',tr('Citations')):self.pick=('tool','evidence')
        elif finding.file in self.files.graphic:
            self.tabs.setCurrentIndex(1)
            for n,info in enumerate(self.images):
                if info.path==finding.file:self.graph.selectRow(n)
            return
        else:
            self.notice.setText(finding.label()+'  ·  '+finding.message)
            return
        self.accept()

    def plots(self):
        self.pick=('tool','batch')
        self.accept()

    def showImage(self,*_):
        key=current(self.graph)
        self.img.clear()
        if not key:return
        try:
            obj=next(i for i in self.images if i.path==key)
            self.graphNote.setText(tr('Grayscale preview   ·   ')+key+'   '+obj.pixels+'  '+obj.notes)
            file=inside(self.pr.paper,key)
            if file.suffix.lower()=='.pdf':
                with pdf_engine.Document(file) as doc:image=doc[0].image(1.4)
            else:image=QImage(str(file))
            if not image.isNull():
                pix=image.convertToFormat(QImage.Format_Grayscale8)
                self.img.setPixmap(QPixmap.fromImage(pix).scaled(357,292,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        except Exception as exc:self.graphNote.setText(str(exc))

    def resetFiles(self):
        self.assets.blockSignals(True)
        self.assets.setRowCount(0)
        self.files=dependencies(self.pr)
        for path,rel in self.pr.assets():
            name=rel.as_posix()
            checked=name in self.files.names
            item(self.assets,name,tr('Referenced') if checked else tr('Manual'),f'{path.stat().st_size/1024:,.1f} KiB',data=name,checked=checked)
        self.assets.blockSignals(False)
        self.fileCount()

    def fileCount(self,*_):
        self.count.setText(tr('Selected: {0}',len(selected(self.assets))))

    def archive(self):
        return submission_bytes(self.pr,selected(self.assets),self.anon.isChecked(),self.clean.isChecked())

    def preview(self):
        try:
            with zipfile.ZipFile(io.BytesIO(self.archive())) as z:
                name=current(self.assets)
                if name not in z.namelist() or Path(name).suffix.lower() not in ('.tex','.bib','.bbl','.ltx'):
                    name='main.tex'
                plain_dialog(self,tr('Check submission files  ·  ')+name,z.read(name).decode('utf-8-sig','replace'))
        except Exception as exc:warn(self,exc)

    def export(self):
        try:
            if read_text(self.pr.main)!=self.src:raise ValueError(tr('The manuscript changed. Reopen the checks panel.'))
            self.refresh()
            data=self.archive()
            missing=self.files.names-set(selected(self.assets))
            warnings=[]
            if missing:warnings.append(tr('Referenced files left out  ')+', '.join(sorted(missing)[:8]))
            if self.anon.isChecked():warnings.append(tr('Anonymous review draft. Check filenames, text, self-citations, PDF properties and figures for identifying information.'))
            if any(v.level==tr('Error') for v in self.results):warnings.append(tr('Checks found errors.'))
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                paths=[name for name in z.namelist() if Path(name).suffix.lower() in ('.tex','.bib','.cls','.sty','.json','.md','.csv','.txt')
                      and CREDENTIALS.search(z.read(name).decode('utf8','ignore'))]
            if paths:warnings.append(tr('Possible personal paths or sensitive text  ')+', '.join(paths[:10]))
            if warnings and not confirm(self,tr('Check submission files'),'\n\n'.join(warnings)+tr('\n\nSave a ZIP for review?')):return
            tag='review-draft' if self.anon.isChecked() else 'submission'
            file,_=QFileDialog.getSaveFileName(self,tr('Save submission files'),str(self.pr.base.parent/(self.pr.base.name+'-'+tag+'-'+str(date.today())+'.zip')),'ZIP (*.zip)')
            if file:
                atomic(Path(file),data)
                self.notice.setText(tr('Saved   ·   ')+Path(file).name)
        except Exception as exc:warn(self,exc)

    def describe(self,*_):
        key=self.profile.currentData()
        p=PROFILES[key]
        status=tr('Available') if available(key,self.pr.paper) else tr('Official class file needed')
        self.details.setText(tr('Current ')+(class_name(self.src) or tr('Unknown'))+'  ·  '+p.name+'   '+p.cls+'.cls ('+status+tr(')  ·  Example bibliography style ')+p.bst+
           tr('\nSee the official journal guide. Draft layouts and converted copies may need further editing.'))
        self.change.clear()

    def loadTemplate(self):
        file,_=QFileDialog.getOpenFileName(self,tr('Template for the manuscript body'),'','TeX (*.tex)')
        if file:
            self.template=Path(file)
            self.layoutChoice.setCurrentIndex(self.layoutChoice.findData('template'))
            self.change.setPlainText(tr('Only assets referenced by filename in the template are copied. Check filenames generated by macros in the copy.\nUse % RS_STUDIO_BODY for the body, RSSTUDIOTITLE for the optional title and RSSTUDIOABSTRACT for the optional abstract.\n\n')+file)

    def converted(self):
        if self.layoutChoice.currentData()=='template' and not self.template:raise ValueError(tr('Choose a template.'))
        if read_text(self.pr.main)!=self.src:raise ValueError(tr('The manuscript changed. Check again.'))
        return converted(self.pr,self.profile.currentData(),self.layoutChoice.currentData(),self.bst.currentData(),self.template)

    def diff(self):
        try:self.change.setPlainText(text_diff(self.src,self.converted()) or tr('No source changes'))
        except Exception as exc:self.change.setPlainText(str(exc))

    def clone(self):
        try:
            text=self.converted()
            diff=text_diff(self.src,text) or tr('No source changes')
            if self.change.toPlainText()!=diff:
                self.change.setPlainText(diff)
                self.notice.setText(tr('Review the changes, then click Create copy again.'))
                return
            folder=QFileDialog.getExistingDirectory(self,tr('Parent folder for the new project'),str(self.pr.base.parent))
            if not folder:return
            template=self.template if self.layoutChoice.currentData()=='template' else None
            if template:
                from paper_files import template_assets
                names=[n for p,n in template_assets(template)]
                if names and not confirm(self,tr('Template assets'),
                        tr("Include these files in the copy's paper folder?\n\n")+'\n'.join(names)):
                    return
            dest=clone_with(self.pr,folder,self.profile.currentData(),text,self.values(),template)
            self.notice.setText(tr('Copy created  ·  ')+dest.name)
            if confirm(self,tr('Journal copy'),tr('Check compilation in the copy?\n')+str(dest)):
                self.pick=('project',dest)
                self.accept()
        except Exception as exc:warn(self,exc)

    def resetLetter(self):
        if self.letter.document().isModified() and not confirm(self,tr('New letter'),tr('Replace the current letter with a new draft?')):return
        self.letter.setPlainText(cover_letter(self.src,self.journal.text()))

    def letterSave(self):
        file,_=QFileDialog.getSaveFileName(self,tr('Save letter'),str(self.pr.base/'cover-letter.txt'),'Text (*.txt)')
        if file:atomic(Path(file),self.letter.toPlainText().encode('utf8'))

    def guide(self):
        QDesktopServices.openUrl(QUrl(PROFILES[self.profile.currentData()].url))

    def report(self):
        self.refresh()
        file,_=QFileDialog.getSaveFileName(self,tr('Check results'),str(self.pr.base/'preflight.json'),'JSON (*.json)')
        if file:
            store(Path(file),{'date':str(date.today()),'options':self.values(),'anonymous':self.anon.isChecked(),
                'stats':self.stats,'findings':[asdict(v) for v in self.results],
                'graphics':[asdict(v) for v in self.images],'files':selected(self.assets)})


def bibtex_backend(source):
    """Return an explicit BibLaTeX backend change, never used without a reviewed edit."""
    m=re.search(r'(?m)^[ \t]*\\usepackage\s*(?:\[([^\]]*)\]\s*)?\{biblatex\}',source)
    if not m:raise ValueError(tr('Could not find usepackage{biblatex} in main.tex.'))
    opts=[part.strip() for part in (m[1] or '').split(',') if part.strip() and not re.match(r'\s*backend\s*=',part)]
    package=r'\usepackage['+','.join(['backend=bibtex',*opts])+']{biblatex}'
    return source[:m.start()]+package+source[m.end():]


class Packages(Panel):
    def __init__(self,studio):
        super().__init__(studio,tr('Manage TeX packages'),tr('Compilation normally uses the local cache. Only fetching new packages compiles a temporary copy online.'),(900,640))
        self.studio=studio
        self.pr=studio.pr
        self.cache=host.seed_cache()
        self.meta=load(host.ROOT/'resources/tex-v33.json')
        self.folder=self.cache/'bundles/data'/self.meta['bundle']
        self.proc=None
        self.temp=None
        self.biber=shutil.which('biber')
        self.search=QLineEdit()
        self.search.setPlaceholderText(tr('Search filenames, e.g. natbib, unsrt.bst'))
        self.search.textChanged.connect(self.filter)
        self.box.addLayout(line(self.search,button(tr('Open cache folder'),self.openFolder,role='outline')))
        self.list=table([tr('File'),tr('Category'),tr('Size')],0)
        self.box.addWidget(self.list,1)
        self.info=hint('')
        self.box.addWidget(self.info)
        self.log=QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(144)
        self.log.setPlainText(tr('BibTeX   ·   Built into Tectonic\nBiber   ·   ')+(self.biber or tr('No installation found.'))+
          tr("\nBibLaTeX must be compatible with the document's backend. Check citation styles and sorting options before converting."))
        self.box.addWidget(self.log)
        self.action(tr('Switch BibLaTeX backend'),self.fallback)
        self.runBtn=self.action(tr('Get missing packages'),self.sync,True)
        self.timeout=QTimer(self,singleShot=True,interval=300000)
        self.timeout.timeout.connect(self.cancel)
        self.refresh()

    def refresh(self):
        self.entries=sorted(p for p in self.folder.iterdir() if p.is_file() and not p.is_symlink())
        self.filter()

    def filter(self,*_):
        term=self.search.text().strip().lower()
        self.list.setRowCount(0)
        for p in self.entries:
            if term in p.name.lower():
                item(self.list,p.name,tr('Bundled') if p.name in self.meta['files'] else tr('Added'),f'{p.stat().st_size/1024:.1f} KiB')
        self.info.setText(tr('Bundled: {0}   ·   Cached: {1}   ·   Matches: {2}', len(self.meta["files"]), len(self.entries), self.list.rowCount()))

    def openFolder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))

    def fallback(self):
        if self.proc:return
        try:
            src=self.studio.source.toPlainText()
            result=bibtex_backend(src)
            if result==src:self.notice.setText(tr('Already using BibTeX.'));return
            if not confirm(self,tr('Switch backend'),tr('Some styles, sorting and language options may change. Apply changes?\n\n')+text_diff(src,result)[:1100]):return
            pair=self.pr.sidecars()
            self.studio.commitText(result,pair,pair,'bib-backend',src)
            self.notice.setText(tr('Switched to BibTeX. Check the PDF.'))
        except Exception as exc:warn(self,exc)

    def sync(self):
        if self.proc:
            self.cancel()
            return
        if not confirm(self,tr('Download packages'),tr('Tectonic will compile a temporary copy and fetch missing TeX files from the bundle server.\nThe server receives file requests and connection information. The manuscript stays on your computer.\nContinue with this trusted manuscript?')):return
        try:
            self.temp=tempfile.TemporaryDirectory(prefix='rs-tex-')
            dest=Path(self.temp.name)
            for p,rel in self.pr.assets():
                path=inside(dest,rel.as_posix())
                path.parent.mkdir(exist_ok=True,parents=True)
                shutil.copyfile(p,path)
            self.proc=QProcess(self)
            self.proc.setWorkingDirectory(str(dest))
            self.proc.setProcessChannelMode(QProcess.MergedChannels)
            self.proc.readyReadStandardOutput.connect(self.output)
            self.proc.finished.connect(self.finish)
            self.proc.errorOccurred.connect(self.failed)
            self.runBtn.setText(tr('Stop'))
            self.log.clear()
            self.notice.setText(tr('Checking online for packages…'))
            self.proc.start(str(host.ENGINE),[a for a in FLAGS if a!='--only-cached'])
            self.timeout.start()
        except Exception as exc:
            self.discard()
            warn(self,exc)

    def output(self):
        if not self.proc:return
        chunk=bytes(self.proc.readAllStandardOutput()).decode('utf8','replace')
        if chunk:self.log.appendPlainText(chunk.rstrip()[-4000:])

    def failed(self,err):
        if err==QProcess.FailedToStart:
            self.notice.setText(tr('Cannot start the TeX engine.'))
            self.discard()

    def cancel(self):
        if self.proc:self.proc.kill()

    def finish(self,status,*_):
        self.output()
        self.discard()
        self.refresh()
        if status:
            self.notice.setText(tr('Check the package or manuscript. Your manuscript is unchanged.'))
        else:
            self.notice.setText(tr('Done  ·  Recompiling manuscript.'))
            self.studio.manual()

    def discard(self):
        self.timeout.stop()
        self.runBtn.setText(tr('Get missing packages'))
        if self.proc:self.proc.deleteLater()
        self.proc=None
        if self.temp:
            try:self.temp.cleanup()
            except OSError:pass
            self.temp=None

    def reject(self):
        if self.proc:
            self.cancel()
            self.notice.setText(tr('Stopping the task…'))
            return
        super().reject()
