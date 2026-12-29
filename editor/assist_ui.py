"""On-device editorial checks and explicit, reviewable requests to a chosen model."""
from __future__ import annotations
from i18n import tr
import ast
import difflib
import json
import queue
import threading
import urllib.parse
from PySide6.QtCore import QTimer,Qt
from PySide6.QtWidgets import (QCheckBox,QDialog,QLineEdit,QPlainTextEdit,QSplitter,
                               QTabWidget,QVBoxLayout,QWidget)
from PySide6.QtGui import QTextCursor

import assistance as ai
from changes import raw,update
from panels import Panel,table,item,current,line,combo,hint,warn,confirm,plain_dialog
from theme import button,lab
from provenance import load,store,dump
from research_ui import source_range
from workspace import read_text
import host


class Request(Panel):
    def __init__(self,parent,url,body):
        super().__init__(parent,tr('Review before sending'),tr('Only the content below and the model name are included in the request. Your key is sent to the specified server. It is never shown here or saved to a file.'),(805,618))
        self.box.addWidget(hint(tr('Destination  ')+url))
        self.text=QPlainTextEdit()
        self.text.setPlainText(json.dumps(body,indent=2,ensure_ascii=False))
        self.text.setReadOnly(True)
        self.box.addWidget(self.text,1)
        self.action(tr('Send this request'),self.accept,True)
        self.notice.setText(tr("Check the external service's logging and data retention policies.") if not ai.checked_endpoint(url)[1] else tr('Check the local model and server logs policy, too.'))


class SelectionAssistant(Panel):
    def __init__(self,parent,source,mode='proof',context='',pr=None):
        super().__init__(parent,tr('Review AI suggestions'),tr('The default address uses Ollama on this computer. Enter an installed model name or a compatible server URL. Models are never downloaded and requests are only sent with your approval.'),(1115,791))
        self.source=source
        self.pr=pr
        self.output=None
        self.busy=False
        self.generated=None
        self.previousMode=mode
        self.contextDefault=context
        self.isCode=mode in ('Python','MATLAB')
        choices=[mode] if self.isCode or mode=='response' else ['proof','en','ko','terms','claim','numbers']
        self.mode=combo([(n,ai.TASKS[n][0]) for n in choices])
        self.mode.setCurrentIndex(max(0,self.mode.findData(mode)))
        self.mode.currentIndexChanged.connect(self.changedMode)
        url,model=ai.prefer()
        self.server=QLineEdit(url)
        self.server.setClearButtonEnabled(True)
        self.server.setPlaceholderText('http://127.0.0.1:11434/api/generate')
        self.model=QLineEdit(model)
        self.model.setPlaceholderText(tr('Installed model name'))
        self.token=QLineEdit()
        self.token.setEchoMode(QLineEdit.Password)
        self.token.setPlaceholderText(tr('API key if required'))
        self.remote=QCheckBox(tr('Allow external HTTPS'))
        self.remember=QCheckBox(tr('Remember URL and model only'))
        self.box.addLayout(line(tr('Task'),self.mode,tr('Model'),self.model,tr('Authentication'),self.token,None,self.remember))
        self.box.addLayout(line(tr('Server'),self.server,button('Ollama',lambda:self.server.setText(ai.DEFAULT)),
                                button(tr('Compatible API'),lambda:self.server.setText('http://127.0.0.1:8080/v1/chat/completions')),self.remote))
        self.prompt=QLineEdit()
        self.prompt.setPlaceholderText(tr('Request, e.g. change the second line to orange dashes') if self.isCode else tr('Additional instructions, e.g. preserve technical terms and significant digits'))
        self.box.addWidget(self.prompt)
        split=QSplitter(Qt.Horizontal)
        left=QWidget()
        a=QVBoxLayout(left)
        a.setContentsMargins(0,0,4,0)
        self.inputs=QPlainTextEdit()
        self.inputs.setPlainText(source)
        self.inputs.setReadOnly(True)
        self.extra=QPlainTextEdit()
        self.extra.setPlaceholderText(tr('Keep only the evidence and notes you want to send.'))
        a.addWidget(lab(tr('Selected text'),'strong'))
        a.addWidget(self.inputs,3)
        a.addLayout(line(lab(tr('Additional context'),'strong'),None,button(tr('Clear context'),self.extra.clear,role='inline')))
        a.addWidget(self.extra,2)
        split.addWidget(left)
        self.tabs=QTabWidget()
        self.resultText=QPlainTextEdit()
        self.resultText.setPlaceholderText(tr('Edit the proposed wording, then compare it with the original.'))
        self.diff=QPlainTextEdit()
        self.diff.setReadOnly(True)
        self.tabs.addTab(self.resultText,tr('Edit suggestion'))
        self.tabs.addTab(self.diff,tr('Compare with original'))
        split.addWidget(self.tabs)
        split.setSizes([480,602])
        self.box.addWidget(split,1)
        self.risk=hint('')
        self.risk.setStyleSheet('color:#9c4d0f;')
        self.box.addWidget(self.risk)
        self.queue=queue.Queue()
        self.timer=QTimer(self,interval=100)
        self.timer.timeout.connect(self.receive)
        self.wait=QTimer(self,interval=180,singleShot=True)
        self.wait.timeout.connect(self.updateDiff)
        self.resultText.textChanged.connect(self.changed)
        self.sendBtn=self.action(tr('Review before sending'),self.send)
        self.applyBtn=self.action(tr('Apply to selection'),self.apply,True)
        self.changedMode()

    def changedMode(self,*_):
        mode=self.mode.currentData()
        if self.pr:
            self.extra.setPlainText(ai.context(self.pr,mode,self.source))
        else:self.extra.setPlainText(self.contextDefault)
        self.generated=None
        self.resultText.clear()
        self.tabs.setCurrentIndex(0)
        self.applyBtn.setVisible(mode not in ai.READ_ONLY)
        self.applyBtn.setEnabled(False)
        self.notice.setText(tr('This review leaves the manuscript unchanged.') if mode in ai.READ_ONLY else tr('Your manuscript and code are unchanged until you apply the suggestion.'))
        self.updateDiff()

    def changed(self):
        self.wait.start()
        self.applyBtn.setEnabled(bool(self.resultText.toPlainText().strip()) and not self.busy)

    def updateDiff(self):
        s=self.resultText.toPlainText()
        self.diff.setPlainText('\n'.join(difflib.unified_diff(self.source.splitlines(),s.splitlines(),
                                      fromfile=tr('Selected text'),tofile=tr('Suggestion'),lineterm='',n=3)) if s else '')
        alert=ai.changes(self.source,s,self.isCode) if s and self.mode.currentData() not in ai.READ_ONLY else []
        self.risk.setText('  ·  '.join(alert))

    def request(self):
        url=self.server.text().strip()
        mode=self.mode.currentData()
        body=ai.payload(url,self.model.text(),mode,self.source,self.prompt.text(),self.extra.toPlainText())
        local=ai.checked_endpoint(url)[1]
        if not local and not self.remote.isChecked():
            raise ValueError(tr('To send to an external server, select Allow external HTTPS.'))
        return url,body

    def send(self):
        if self.busy:return
        try:
            url,body=self.request()
            if Request(self,url,body).exec()!=QDialog.Accepted:return
            if self.remember.isChecked():store(host.STATE/'model.json',dict(url=url,model=body['model']))
            self.begin(url,body)
        except Exception as exc:warn(self,exc)

    def begin(self,url,body):
        channel=self.queue
        secret=self.token.text().strip()
        self.token.clear()
        remote=self.remote.isChecked()
        self.busy=True
        self.controls(False)
        self.notice.setText(tr('Waiting for the model…'))
        def run():
            try:channel.put(ai.run(url,body,secret,remote))
            except Exception as exc:channel.put(exc)
        threading.Thread(target=run,daemon=True).start()
        self.timer.start()

    def controls(self,on):
        for w in (self.mode,self.sendBtn,self.server,self.token,self.remote,self.remember,self.model,self.prompt,self.extra):
            w.setEnabled(on)
        self.resultText.setReadOnly(not on)
        self.applyBtn.setEnabled(on and bool(self.resultText.toPlainText().strip()))

    def receive(self):
        if self.queue.empty():return
        self.timer.stop()
        self.busy=False
        self.controls(True)
        result=self.queue.get()
        if isinstance(result,Exception):
            self.notice.setText(str(result))
            return
        self.generated=result
        self.resultText.setPlainText(result)
        self.updateDiff()
        self.tabs.setCurrentIndex(0 if self.mode.currentData() in ai.READ_ONLY else 1)
        self.notice.setText(tr('Check the evidence and numbers yourself. Model suggestions may contain factual errors.'))

    def apply(self):
        if self.busy or self.mode.currentData() in ai.READ_ONLY:return
        text=self.resultText.toPlainText()
        if not text.strip():return
        if self.mode.currentData()=='Python':
            try:ast.parse(text)
            except SyntaxError as exc:
                self.notice.setText(tr('Check the Python syntax on line {0}. ', exc.lineno)+str(exc.msg))
                return
        risks=ai.changes(self.source,text,self.isCode)
        if risks and not confirm(self,tr('Review changes'),'\n'.join(risks)+tr('\n\nApply to the selection?')):return
        self.output=text
        self.accept()

    def reject(self):
        if self.busy and not confirm(self,tr('Waiting for a response'),tr('A request already sent may still run. Close without waiting for the response?')):return
        self.timer.stop()
        self.token.clear()
        super().reject()


class Assistant(Panel):
    def __init__(self,studio,arg=None):
        super().__init__(studio,tr('Manuscript checks and AI assistant'),tr('These checks run on this computer. Select text or a row to preview what you can send in the panel on the right.'),(1090,716))
        self.studio=studio
        self.pr=studio.pr
        self.text=studio.source.toPlainText()
        self.pick=None
        self.a,self.b=source_range(studio)
        self.top.addWidget(button(tr('Glossary'),self.terms,role='outline'))
        self.top.addWidget(button(tr('Check again'),self.refresh,role='outline'))
        split=QSplitter(Qt.Horizontal)
        self.table=table([tr('Item'),tr('Line'),tr('What to check')],2)
        self.table.cellClicked.connect(self.click)
        self.table.cellDoubleClicked.connect(self.jump)
        split.addWidget(self.table)
        side=QWidget()
        lay=QVBoxLayout(side)
        lay.setContentsMargins(9,0,0,0)
        self.label=lab(tr('Selected sentence'),'strong')
        lay.addLayout(line(self.label,None,button(tr('Go to text'),self.jump,role='inline')))
        self.source=QPlainTextEdit()
        self.source.setReadOnly(True)
        lay.addWidget(self.source,1)
        lay.addWidget(hint(tr('You can narrow the selection before sending. Compare numbers and citations with the original before applying changes.')))
        self.mode=combo([(key,name) for key,(name,_) in ai.TASKS.items() if key not in ('Python','MATLAB','response')])
        lay.addLayout(line(self.mode,button(tr('Get AI suggestions'),self.use,role='outline')))
        split.addWidget(side)
        split.setSizes([555,490])
        self.box.addWidget(split,1)
        self.action(tr('Check evidence'),self.evidence)
        self.action(tr('Review values'),self.numbers)
        self.refresh()
        if self.b<=self.a or self.a<0:self.selectLine(studio.line)
        else:self.setSelection(self.a,self.b)

    def refresh(self):
        self.table.setRowCount(0)
        self.issues=ai.checks(self.pr,self.text)
        for group,n,detail in self.issues:item(self.table,group,n or '–',detail,data=n)
        self.notice.setText(tr('Local findings: {0}  ·  Glossary entries: {1}', len(self.issues), len(ai.glossary(self.pr))))

    def setSelection(self,a,b):
        self.a,self.b=a,b
        self.n=self.text.count('\n',0,a)+1
        self.label.setText(tr('Selected text  ·  Line {0}', self.n))
        self.source.setPlainText(self.text[a:b])

    def selectLine(self,n):
        parts=self.text.split('\n')
        n=max(1,min(len(parts),n))
        start=sum(len(line)+1 for line in parts[:n-1])
        self.setSelection(start,start+len(parts[n-1]))

    def click(self,i,*_):
        group,n,desc=self.issues[i]
        if n:self.selectLine(n)
        key={tr('Values'):'numbers',tr('Evidence'):'claim',tr('Citations'):'claim',tr('Terminology'):'terms'}.get(group)
        if key:self.mode.setCurrentIndex(self.mode.findData(key))

    def jump(self,*_):
        self.pick=('line',self.n)
        self.accept()

    def evidence(self):
        self.pick=('tool','evidence')
        self.accept()

    def numbers(self):
        self.pick=('tool','metrics')
        self.accept()

    def terms(self):
        try:
            path=self.pr.base/'lab.json'
            before=raw(path)
            terms=ai.glossary(self.pr)
            text='\n'.join(k+' = '+' | '.join(v) for k,v in terms.items())
            result=plain_dialog(self,tr('preferred term = variant | variant'),text,True)
            if result is None:return
            obj=load(path)
            obj['terms']=ai.parse_terms(result)
            update(self.pr,{path:dump(obj)},{path:before},'terms')
            self.refresh()
        except Exception as exc:warn(self,exc)

    def use(self):
        a,b=self.a,self.b
        cur=self.source.textCursor()
        if cur.hasSelection():
            buf=self.source.toPlainText().encode('utf-16-le')
            a,b=(self.a+len(buf[:pos*2].decode('utf-16-le')) for pos in (cur.selectionStart(),cur.selectionEnd()))
        original=self.text[a:b]
        if not original.strip():
            self.notice.setText(tr('Select a nonempty line or sentence in the manuscript.'))
            return
        try:
            d=SelectionAssistant(self,original,self.mode.currentData(),pr=self.pr)
            if d.exec()!=QDialog.Accepted or d.output is None:return
            value=self.text[:a]+d.output+self.text[b:]
            if value!=self.text:
                pair=self.pr.sidecars()
                self.studio.commitText(value,pair,pair,'proposal',self.text)
                self.pick=('line',self.text.count('\n',0,a)+1)
                self.accept()
        except Exception as exc:warn(self,exc)
