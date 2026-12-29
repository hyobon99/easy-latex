"""Interactive project, artwork and references commands for the manuscript editor."""
from __future__ import annotations
from i18n import tr
import os,sys,subprocess,io,zipfile,re,json,difflib,shutil
from pathlib import Path
from PySide6.QtCore import QUrl,Qt
from PySide6.QtWidgets import QDialog,QMenu,QFileDialog,QMessageBox,QInputDialog
from PySide6.QtGui import QDesktopServices
from workspace import Conflict,read_text,atomic,digest
from editors import units
from manuscript import tokenize
from theme import button
from figtools import catalog
from figure_ui import FigureDialog
from zlibrary import Document,project_document
from library_ui import References

import host
ROOT=host.ROOT
DEFAULT=host.LAUNCH_DIR/'Project'

def read_links(raw):
    try:
        obj=json.loads(raw.decode('utf-8-sig'))
        if isinstance(obj,dict):return obj
    except (ValueError,UnicodeError):pass
    raise ValueError(tr("Check the project's links.json file."))

def as_text(raw):
    return raw.decode('utf-8-sig').replace('\r\n','\n')

def as_bytes(text,original):
    if text==as_text(original):return original
    eol='\r\n' if b'\r\n' in original else '\n'
    return text.replace('\n',eol).encode('utf-8-sig' if original.startswith(b'\xef\xbb\xbf') else 'utf8')

from project_io import project_files, archive, write_archive

def valid_project(root):
    return (root/'paper'/'main.tex').is_file()

def bib_hash(text):
    a=text.find(r'\begin{thebibliography}')
    b=text.find(r'\end{thebibliography}',a+1)
    if b>a>=0:return digest(text[a:b].encode('utf-8'))
    if r'\bibliography{' in text or r'\addbibresource' in text:
        return digest(text.encode('utf-8'))
    return None

class Integration:
    def installProjectMenu(self,h):
        self.pairs=[]
        title=self.pr.base.name
        self.pathlab=button((title if len(title)<=16 else title[:14]+'…')+'  ▾',role='plain',tip=str(self.pr.base))
        menu=QMenu(self)
        self.ui.action(menu,'Start screen…',self.launchHome)
        self.ui.action(menu,'Open project…',self.openProject)
        self.ui.action(menu,'Open from Zotero…',self.openZotero)
        self.ui.action(menu,'Save to Zotero…',self.saveZotero)
        self.ui.action(menu,'Duplicate project…',self.cloneProject)
        self.ui.action(menu,'Show project folder',lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.pr.base))))
        menu.addSeparator()
        self.ui.action(menu,'Import from the previous editor…',self.importPrevious)
        from program_ui import settings
        self.ui.action(menu,'External apps…',lambda:settings(self))
        self.ui.action(menu,'User guide',self.help)
        from language_ui import language_menu
        self.languageMenu=language_menu(menu,self.switchLanguage)
        menu.insertMenu(menu.actions()[-1],self.languageMenu)
        self.pathlab.setMenu(menu)
        h.addWidget(self.pathlab)
    def openZotero(self):
        from zotero_ui import choose_project
        try:
            target=choose_project(self)
            if target and target.resolve()!=self.pr.base.resolve():self.launchProject(target)
        except Exception as exc:QMessageBox.warning(self,tr('Open from Zotero'),str(exc))
    def saveZotero(self):
        from zotero_ui import save_version
        return save_version(self)
    def launchHome(self):
        from home import Home
        hub=Home(self)
        if hub.exec()==QDialog.Accepted:
            try:self.launchProject(hub.target)
            except Exception as exc:QMessageBox.warning(self,tr('Open project'),str(exc))
        hub.deleteLater()
    def launchProject(self,root):
        root=root.resolve()
        from home import project_root
        root=project_root(root)
        if root==self.pr.base.resolve():raise ValueError(tr('This project is already open in this window.'))
        subprocess.Popen(host.studio_command('--project',root),env=host.reentry_env(),
                         cwd=str(host.LAUNCH_DIR),creationflags=host.CREATE_FLAGS)
    def openProject(self):
        folder=QFileDialog.getExistingDirectory(self,tr('Open an easy latex project'),str(self.pr.base.parent))
        if not folder:return
        try:
            from home import resolve_project
            from zotero_ui import check_local
            p=resolve_project(self,Path(folder))
            if p:p=check_local(self,p)
            if p:self.launchProject(p)
        except Exception as e:QMessageBox.warning(self,tr('Open project'),str(e))
    def cloneProject(self):
        if not self.save():return
        path,_=QFileDialog.getSaveFileName(self,tr('New project folder name'),str(self.pr.base.parent/(self.pr.base.name+'_copy')),tr('Project folder (*)'))
        if not path:return
        try:
            target=Path(path).resolve()
            if target==self.pr.base or target.is_relative_to(self.pr.base.resolve()):raise ValueError(tr('Choose a new folder outside this project.'))
            if target.exists():raise ValueError(tr('Enter a different folder name.'))
            target.mkdir(parents=True)
            for p,name in project_files(self.pr):
                dst=target/name
                dst.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(p,dst)
            self.launchProject(target)
        except Exception as e:QMessageBox.warning(self,tr('Duplicate project'),str(e))
    def exportResearch(self):
        if not self.save():return
        try:
            out,_=QFileDialog.getSaveFileName(self,tr('Research ZIP includes raw data, code, notes, deleted text and reasons for edits'),str(self.pr.base.parent/(self.pr.base.name+'_research.zip')),'ZIP (*.zip)')
            if out:
                path=Path(out).resolve()
                if path.is_relative_to(self.pr.state) or path.is_relative_to(self.pr.base/'plots') or path.is_relative_to(self.pr.paper):
                    raise ValueError(tr("Save outside the project's data folders."))
                manifest=write_archive(self.pr,path)
                self.hint.setText(tr('Research files saved: {0}  ·  {1}', len(manifest['files']), path))
        except Exception as e:QMessageBox.warning(self,tr('Export project'),str(e))
    def importPrevious(self):
        if not self.save():return
        pick,_=QFileDialog.getOpenFileName(self,tr('Select a legacy RS manuscript'),str(host.LAUNCH_DIR),tr('Manuscript (main.tex)'))
        if not pick:return
        base=Path(pick).parent
        try:
            source=as_text((base/'main.tex').read_bytes())
            expected=self.pr.sidecars()
            bib=(base/'library.bib').read_bytes() if (base/'library.bib').is_file() else expected[0]
            current=self.source.toPlainText()
            diff=self.compareSource(current,source,expected,(bib,expected[1]),tr('Previous editor'))
            if not diff:
                QMessageBox.information(self,tr('Previous editor'),tr('The manuscript and references are already identical.'));return
            intro=tr('Replace main.tex and library.bib with the copies saved in the previous editor.\nFigures and analysis code will stay as they are. You can restore the previous files from History.\n\n')
            if self.textDialog(tr('Import manuscript  ·  Review changes'),intro+diff,True):
                self.commitText(source,(bib,expected[1]),expected,'import',current)
        except Exception as e:QMessageBox.warning(self,tr('Import manuscript'),str(e))
    @staticmethod
    def compareSource(old,new,a,b,label):
        parts=[]
        for name,one,two in [('main.tex',old,new),('library.bib',as_text(a[0]),as_text(b[0])),('links.json',as_text(a[1]),as_text(b[1]))]:
            if one!=two:parts.extend(difflib.unified_diff(one.splitlines(),two.splitlines(),fromfile=tr('Current ')+name,tofile=label+' '+name,lineterm='',n=1))
        return '\n'.join(parts)
    def graphAt(self,n):
        line=self.source.document().findBlockByNumber(n-1).text()
        m=re.search(r'\\includegraphics(?:\[[^\]]*\])?\s*\{(?:\./)?([A-Za-z0-9][\w.\-]*?)(?:\.pdf)?\}',line)
        return m[1] if m and m[1] in catalog(self.pr) else None
    def handleCode(self,n,word):
        key=self.graphAt(n)
        if key:self.openPlots(key)
        elif re.search(r'\\begin\{(?:tabular\*?|tabularx)\}',self.source.document().findBlockByNumber(n-1).text()):
            self.line=n
            self.research('table')
        elif re.search(r'\\begin\{(?:equation|align|gather|multline|displaymath)\*?\}',self.source.document().findBlockByNumber(n-1).text()):
            self.line=n
            self.research('math')
        elif (m:=re.search(r'\\bibitem(?:\[[^]]*\])?\{([^{}]+)\}',self.source.document().findBlockByNumber(n-1).text())):
            self.cite(True,m[1])
        else:self.setView('source',n,word)
    def openPlots(self,key=None):
        if not self.save():return
        main=self.source.toPlainText()
        lines={self.graphAt(n):n for n,s in enumerate(main.splitlines(),1) if r'\includegraphics' in s}
        figures=catalog(self.pr)
        if not figures:
            QMessageBox.information(self,tr('Link figures'),tr('Place a .py or .m file with the same base name as the figure PDF in plots/Python or plots/MATLAB.'));return
        if key not in figures:
            near=[k for k in lines if k]
            key=min(near,key=lambda k:abs(lines[k]-self.line)) if near else next(iter(figures))
        try:
            d=FigureDialog(self,key)
            self.fitDialog(d)
            accepted=d.exec()==QDialog.Accepted
            result=d.resultKey
            d.deleteLater()
            self.updateResearch(True)
            if accepted and result:
                self.lastGood=False;self.exPdf.setEnabled(False)
                if result in lines:
                    self.setView(self.view,lines[result])
                    self.follow(True)
                self.manual()
                self.hint.setText(result+tr('  ·  Figure updated   |   Restore earlier versions in the figure editor'))
        except Exception as e:QMessageBox.warning(self,tr('Edit figures'),str(e))
    def fitDialog(self,d):
        screen=self.screen().availableGeometry()
        if screen.width()>980 and screen.height()>660:
            d.resize(min(d.size().width(),screen.width()-30),min(d.size().height(),screen.height()-62))
    def citationPos(self,text):
        if self.view=='source':
            return len(text.encode('utf-16-le')[:2*self.source.textCursor().selectionEnd()].decode('utf-16-le'))
        f=self.prose.getField()
        if not f:return -1
        n=f.b.line
        starts=sum(len(l)+1 for l in text.split('\n')[:n-1])
        return starts+len(f.b.prefix)+len(f.representation(0,f.textCursor().selectionEnd()))
    def placeCaret(self,text,pos):
        n=text.count('\n',0,pos)+1
        prefix=text[text.rfind('\n',0,pos)+1:pos]
        self.setView(self.view,n)
        if self.view=='source':self.source.jump(n,offset=units(prefix))
        elif (f:=self.prose.fields.get(n)):
            size=sum(1 if chip else units(v) for chip,v in tokenize(prefix[len(f.b.prefix):]))
            cur=f.textCursor();cur.setPosition(f.visualPosition(size))
            f.setTextCursor(cur);f.setFocus();self.prose.reveal(n,True)
    def commitText(self,text,pair,expected,note,current,citation_caret=None):
        if self.source.toPlainText()!=current:raise Conflict(tr('The manuscript has changed. Try again.'))
        if not self.pr.saveBundle(text,pair,expected,note):return False
        old,new=bib_hash(current),bib_hash(text)
        if pair!=expected and old and new and old!=new:
            self.pairs=(self.pairs+[(old,expected,new,pair)])[-40:]
        if current!=text:
            if citation_caret is not None and self.view=='visual':
                self.bodyTools.captureCitation(current,text,citation_caret)
            self.replaceAll(text)
        self.manual()
        return True
    def undoSidecars(self,text):
        # Only undo our own matching reference changes. Never overwrite an external BibTeX edit.
        if not self.pairs:return False
        prev=bib_hash(as_text(self.pr.last))
        now=bib_hash(text)
        if prev==now:return False
        current=self.pr.sidecars()
        for a,old,b,new in reversed(self.pairs):
            if prev==b and current==new and now==a:return self.pr.saveBundle(text,old,current,'library')
            if prev==a and current==old and now==b:return self.pr.saveBundle(text,new,current,'library')
        return False
    def cite(self,goOnly=False,initial=''):
        if not self.save():return
        try:
            text=self.source.toPlainText()
            expected=self.pr.sidecars()
            doc=project_document(self.pr,text,as_text(expected[0]),read_links(expected[1]))
            pos=self.citationPos(text)
            file=self.pr.state/'zotero-path.txt'
            db=read_text(file).strip()
            d=References(self,doc,goOnly,Path(db) if db else None,initial)
            self.fitDialog(d)
            if pos<0 and not goOnly:
                d.positionMissing=True
                d.use.setEnabled(False)
                d.use.setText(tr('Choose an insertion point'))
                d.use.setToolTip(tr('Place the cursor where you want the citation, then open Cite.'))
            done=d.exec()==QDialog.Accepted
            action=d.action
            if d.file:atomic(file,str(d.file).encode('utf8'))
            elif file.exists():file.unlink(missing_ok=True)
            d.deleteLater()
            if not done or not action:return
            verb,r,e=action
            if verb=='evidence' and r:
                self.research('evidence',(r.key,e.pdf if e else '',dpath if (dpath:=read_text(file).strip()) else ''))
                return
            if verb=='jump' and r:
                self.setView('source',r.line);self.follow(True);return
            caret=None
            if verb=='sort':new=doc.sort();status=tr('Sort references by first citation')
            elif verb=='update':new=doc.refresh(e,r.key);status=r.key+tr(' metadata updated')
            elif verb=='remove':new=doc.remove(r.key);status=r.key+tr(' uncited references excluded')
            elif verb in ('pair','unpair'):
                links=dict(doc.links)
                if verb=='pair':links[r.key]=e.zk
                else:links.pop(r.key,None)
                new=Document(doc.text,doc.bib,links)
                status=r.key+(tr(' Zotero link saved') if verb=='pair' else tr(' manual link removed'))
            elif verb=='cite':
                new,key,caret=doc.insert(pos,r.key if r else None,e)
                status=tr('Cited {0}  ·  References: {1}',key,len(new.refs))
            else:return
            links=expected[1] if doc.links==new.links else (json.dumps(new.links,ensure_ascii=False,indent=2)+'\n').encode('utf8')
            pair=as_bytes(new.bib,expected[0]),links
            if self.commitText(new.text,pair,expected,'library',text,citation_caret=caret):
                if caret is not None:self.placeCaret(new.text,caret)
                elif verb=='update':self.setView('source',new.refs[r.key].line)
                self.hint.setText(status+tr('   |   See History for the previous version.'))
            else:self.hint.setText(tr('Already up to date.'))
        except Exception as e:QMessageBox.warning(self,tr('Manage references'),str(e))
