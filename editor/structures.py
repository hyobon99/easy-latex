"""Edit only the selected tabular cells or a single math environment."""
from __future__ import annotations
from i18n import tr
from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
import tempfile
import shutil

from PySide6.QtCore import Qt,QTimer
from PySide6.QtGui import QPixmap,QTextCursor,QKeySequence,QShortcut
from PySide6.QtWidgets import (QWidget,QTableWidget,QTableWidgetItem,QPlainTextEdit,QAbstractItemView,QLabel,
     QVBoxLayout,QTabWidget,QScrollArea,QLineEdit,QHeaderView,QFileDialog,QInputDialog,QDialog)
from panels import Panel,line,combo,hint,confirm,warn,run_local
from theme import lab,button
from journal_ui import numbers
from manuscript import brace_end
from research_ui import source_range
from changes import insert_before_end
from workspace import FLAGS,Sync,read_text
import metrics
import host
from zlibrary import tex
import pdf_engine

BLOCKS={'table':r'tabular\*?|tabularx','math':r'equation\*?|align\*?|gather\*?|multline\*?|displaymath'}
LEADING=re.compile(r'(?:\s*\\(?:toprule|midrule|bottomrule|hline|addlinespace|cline|cmidrule)(?:\s*\[[^\]]*\])?(?:\([lr]+\))?(?:\{\s*[\d-]+\s*\})?)*\s*')
DEFAULT_TABLE=r"""\begin{tabular}{lrr}
\hline
Quantity & Result & Unit \\
\hline
Value & 0 & Hz \\
\hline
\end{tabular}"""
DEFAULT_EQ=r"""\begin{equation}
y(t) = A \sin(2\pi f t + \phi)
\end{equation}"""


def blocks(src,kind):
    expr=r'\\begin\{('+BLOCKS[kind]+r')\}[\s\S]*?\\end\{\1\}'
    if kind=='math':expr+=r'|\\\[[\s\S]*?\\\]|\$\$[\s\S]*?\$\$'
    for m in re.finditer(expr,src):
        if re.search(r'(?<!\\)%',src[src.rfind('\n',0,m.start())+1:m.start()]):continue
        yield m.start(),m.end(),m[0]


@dataclass
class Cell:
    start:int
    end:int
    value:str
    span:int=1


def table_bounds(text):
    m=re.match(r'\\begin\{(tabular\*?|tabularx)\}',text)
    if not m:raise ValueError(tr('Select a tabular table.'))
    pos=m.end()
    for i in range(1 if m[1]=='tabular' else 2):
        while pos<len(text) and text[pos].isspace():pos+=1
        if text[pos:pos+1]=='[':pos=text.index(']',pos+1)+1
        while pos<len(text) and text[pos].isspace():pos+=1
        start=pos
        pos=brace_end(text,pos)
        if not pos:raise ValueError(tr('Cannot read the column specification. Check the LaTeX tab.'))
    return start,pos,text.rfind(r'\end{'+m[1]+'}')


def rows(text):
    _,pos,end=table_bounds(text)
    if end<pos or re.search(r'(?<!\\)%|\\(?:begin|end)\{',text[pos:end]):
        raise ValueError(tr('This table contains nested tables or comments. Edit its source in the LaTeX tab.'))
    result=[]
    while pos<end:
        pos=LEADING.match(text,pos).end()
        if pos>=end:break
        row=[]
        while pos<=end:
            a=pos
            while pos<end:
                if text[pos]=='&' or text.startswith('\\\\',pos) or text.startswith(r'\tabularnewline',pos):break
                if text[pos]=='{':
                    pos=brace_end(text,pos)
                    if not pos or pos>end:raise ValueError(tr('Check matching brackets.'))
                elif text[pos]=='\\':pos+=2
                else:pos+=1
            value=text[a:pos].strip()
            start=a+(len(text[a:pos])-len(text[a:pos].lstrip()))
            span=re.match(r'\\multicolumn\{(\d+)\}',value)
            row.append(Cell(start,start+len(value),value,min(128,max(1,int(span[1]))) if span else 1))
            if pos>=end or text[pos]!='&':break
            pos+=1
        if len(row)>1 or any(c.value for c in row):result.append(row)
        if pos>=end:break
        pos+=len(r'\tabularnewline') if text.startswith(r'\tabularnewline',pos) else 2
        extra=re.match(r'\*?(?:\s*\[[^\]]*\])?',text[pos:end])
        pos+=extra.end()
    if not result or len(result)>500 or max(sum(c.span for c in row) for row in result)>128:
        raise ValueError(tr('The cell editor supports 500 rows and 128 columns. Use the LaTeX tab for larger tables.'))
    return result


def patch_cells(text,replacements):
    for cell,new in sorted(replacements,key=lambda e:e[0].start,reverse=True):
        if cell.value!=new:
            text=text[:cell.start]+new+text[cell.end:]
    return text


def from_grid(data):
    count=max((len(r) for r in data),default=0)
    if not 1<=count<=128 or not 1<=len(data)<=500:raise ValueError(tr('Use 1–500 rows and 1–128 columns.'))
    lines=[r'\begin{tabular}{'+'l'+'r'*(count-1)+'}',r'\hline']
    for i,row in enumerate(data):
        lines.append(' & '.join(list(row)+['']*(count-len(row)))+r' \\')
        if i==0:lines.append(r'\hline')
    lines.extend([r'\hline',r'\end{tabular}'])
    return '\n'.join(lines)


def compile_preview(pr,text,n):
    with tempfile.TemporaryDirectory(prefix='rs-proof-') as tmp:
        dest=Path(tmp)
        for file,rel in pr.assets():
            path=dest/rel
            path.parent.mkdir(parents=True,exist_ok=True)
            if file==pr.main:path.write_bytes(pr.encode(text))
            else:shutil.copyfile(file,path)
        job=subprocess.run([str(host.ENGINE),*FLAGS],cwd=dest,timeout=180,capture_output=True,creationflags=host.CREATE_FLAGS)
        if job.returncode:
            output=(job.stdout+job.stderr).decode('utf-8','replace')
            raise ValueError(output[-1260:])
        location=Sync(text,(dest/'main.synctex.gz').read_bytes()).find(n)
        return (dest/'main.pdf').read_bytes(),location,read_text(dest/'main.log')


class DraftPDF(Panel):
    def __init__(self,parent,raw,location,log=''):
        super().__init__(parent,tr('Preview changes'),tr('Compiled a temporary copy. Apply to change the manuscript file.'),(870,810))
        self.doc=pdf_engine.Document(raw)
        self.area=QScrollArea()
        self.area.setAlignment(Qt.AlignTop|Qt.AlignHCenter)
        self.img=QLabel()
        self.area.setWidget(self.img)
        self.box.addWidget(self.area,1)
        self.page=numbers(1,len(self.doc),location.page+1 if location else 1)
        self.top.addLayout(line(tr('Pages'),self.page,'/ '+str(len(self.doc))))
        self.page.valueChanged.connect(self.render)
        self.note=log.count('Overfull')
        self.render()
        if location:
            QTimer.singleShot(0,self,lambda:self.area.verticalScrollBar().setValue(max(0,round(location.y*1.25)-135)))

    def render(self,*_):
        img=self.doc[self.page.value()-1].image(1.875)
        pix=QPixmap.fromImage(img)
        pix.setDevicePixelRatio(1.5)
        self.img.setPixmap(pix)
        self.img.adjustSize()
        self.notice.setText(tr('Compiled  ·  Overfull box warnings: {0}',self.note))

    def done(self,r):
        self.doc.close()
        super().done(r)


class Structured(Panel):
    def __init__(self,studio,kind):
        super().__init__(studio,tr('Table editor') if kind=='table' else tr('Equation editor'),
            tr("Choose a location or insert an item. The preview uses the manuscript's class, macros and data links."),(1020,699))
        self.studio=studio
        self.pr=studio.pr
        self.kind=kind
        self.pick=None
        self.src=studio.source.toPlainText()
        self.begin,self.end=source_range(studio)
        self.blocks=list(blocks(self.src,kind))
        self.target=combo([(None,tr('Add new item'))])
        self.loaded=None
        self.original=''
        selected=0
        for i,(a,b,content) in enumerate(self.blocks,1):
            first=self.src.count('\n',0,a)+1
            last=self.src.count('\n',0,b)+1
            label=re.search(r'\\label\{([^{}]+)\}',content)
            self.target.addItem(tr('{0}   ·   Lines {1}–{2}', i, first, last)+('    '+label[1] if label else ''),i-1)
            if first<=studio.line<=last or a<=self.begin<=b:selected=i
        self.target.setCurrentIndex(selected)
        self.target.currentIndexChanged.connect(self.choose)
        self.where=combo([('cursor',tr('After current line')),('end',tr('Before references'))])
        self.value=combo([('', tr('Choose linked value'))]+[(k,k+'   '+str(v.get('value',''))) for k,v in metrics.metrics(self.pr).items()])
        self.box.addLayout(line(tr('Target'),self.target,self.where,None,self.value,button(tr('Insert value'),self.insertValue,role='outline')))
        self.editor=QPlainTextEdit()
        self.editor.setLineWrapMode(QPlainTextEdit.NoWrap)
        if kind=='table':
            self.tableUI()
        else:
            self.mathUI()
        self.action(tr('Preview in manuscript'),self.preview)
        self.action(tr('Apply to manuscript'),self.commit,True)
        self.choose()

    def mathUI(self):
        box=line()
        for title,code in [(tr('Fraction'),r'\frac{•}{}'),(tr('Square root'),r'\sqrt{•}'),(tr('Summation'),r'\sum_{i=1}^{N} •'),
           (tr('Integral'),r'\int_{0}^{T} •\,dt'),(tr('Matrix'),r'\begin{bmatrix}• & 0\\0 & 1\end{bmatrix}'),
           (tr('Subscript'),r'_{•}'),(tr('Superscript'),r'^{•}'),(tr('Reference key'),r'\label{eq:•}')]:
            box.addWidget(button(title,lambda _,s=code:self.addSymbol(s),role='outline'))
        box.addStretch()
        self.box.addLayout(box)
        self.box.addWidget(self.editor,1)
        self.box.addWidget(hint(tr('Select part of an equation and choose a tool to apply a command. You can also edit the full LaTeX source.')))

    def tableUI(self):
        self.tabs=QTabWidget()
        sheet=QWidget()
        area=QVBoxLayout(sheet)
        self.table=QTableWidget()
        self.table.setAlternatingRowColors(True)
        self.table.setTabKeyNavigation(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setDefaultSectionSize(154)
        self.table.verticalHeader().setDefaultSectionSize(35)
        self.table.itemChanged.connect(self.editCell)
        self.cells={}
        self.loading=False
        self.tabs.addTab(sheet,tr('Edit cells'))
        self.tabs.addTab(self.editor,'LaTeX')
        self.tools=[]
        row=line()
        for title,fn in [(tr('Add row'),self.addRow),(tr('Delete row'),self.deleteRow),(tr('Add column'),self.addColumn),(tr('Delete column'),self.deleteColumn),
                         (tr('Import data'),self.importData)]:
            control=button(title,fn,role='outline')
            self.tools.append(control)
            row.addWidget(control)
        row.addStretch()
        area.addLayout(row)
        area.addWidget(self.table)
        self.box.addWidget(self.tabs,1)
        self.tabs.currentChanged.connect(self.switch)
        self.help=hint(tr('Cells contain LaTeX. Editing an existing table preserves its column definitions and merged cells.'))
        self.box.addWidget(self.help)

    def choose(self,*_):
        i=self.target.currentData()
        if self.original and self.editor.toPlainText()!=self.original and not confirm(self,tr('Item being edited'),tr('Close without applying and open another item?')):
            self.target.blockSignals(True)
            self.target.setCurrentIndex(0 if self.loaded is None else self.loaded+1)
            self.target.blockSignals(False)
            return
        self.loaded=i
        self.where.setVisible(i is None)
        self.original=self.blocks[i][2] if i is not None else DEFAULT_TABLE if self.kind=='table' else DEFAULT_EQ
        self.editor.setPlainText(self.original)
        self.notice.setText('')
        if self.kind=='table':
            for control in self.tools:control.setEnabled(i is None)
            self.fill()
        else:
            self.editor.moveCursor(QTextCursor.NextBlock)
            self.editor.moveCursor(QTextCursor.EndOfBlock)

    def switch(self,index):
        if index==0:self.fill()

    def fill(self):
        self.loading=True
        try:
            src=self.editor.toPlainText()
            data=rows(src)
            self.originalCells=src
            self.cells={}
            self.table.clearSpans()
            self.table.clear()
            self.table.setRowCount(len(data))
            self.table.setColumnCount(max(sum(c.span for c in row) for row in data))
            for i,row in enumerate(data):
                j=0
                for cell in row:
                    self.cells[i,j]=cell
                    self.table.setItem(i,j,QTableWidgetItem(cell.value))
                    if cell.span>1:self.table.setSpan(i,j,1,cell.span)
                    j+=cell.span
            self.tabs.setCurrentIndex(0)
            self.table.setCurrentCell(0,0)
            self.notice.setText(tr('Preserves cell spacing and row separators.'))
        except Exception as exc:
            self.notice.setText(str(exc))
            self.tabs.setCurrentIndex(1)
        finally:self.loading=False

    def editCell(self,*_):
        if self.loading:return
        replacements=[(c,self.table.item(i,j).text()) for (i,j),c in self.cells.items()]
        self.editor.setPlainText(patch_cells(self.originalCells,replacements))

    def addSymbol(self,code):
        c=self.editor.textCursor()
        value=c.selectedText().replace('\u2029','\n')
        src=code.replace('•',value)
        c.insertText(src)
        if not value and '•' in code:
            c.movePosition(QTextCursor.PreviousCharacter,QTextCursor.MoveAnchor,len(code.split('•')[1]))
        self.editor.setTextCursor(c)
        self.editor.setFocus()

    def insertValue(self):
        k=self.value.currentData()
        if not k:return
        macro=r'\RSvalue{'+k+'}'
        if self.kind=='table' and self.tabs.currentIndex()==0:
            cell=self.table.currentItem()
            if cell:cell.setText(macro)
        else:self.addSymbol(macro)

    def grid(self):
        return [[self.table.item(i,j).text() if self.table.item(i,j) else '' for j in range(self.table.columnCount())]
                 for i in range(self.table.rowCount())]

    def reshape(self,grid):
        try:
            self.editor.setPlainText(from_grid(grid))
            self.fill()
        except Exception as exc:warn(self,exc)

    def addRow(self):
        data=self.grid()
        data.insert(self.table.currentRow()+1,['']*len(data[0]))
        self.reshape(data)

    def deleteRow(self):
        data=self.grid()
        if len(data)>1:
            data.pop(self.table.currentRow())
            self.reshape(data)

    def addColumn(self):
        data=self.grid()
        for row in data:row.insert(self.table.currentColumn()+1,'')
        self.reshape(data)

    def deleteColumn(self):
        data=self.grid()
        if len(data[0])>1:
            for row in data:row.pop(self.table.currentColumn())
            self.reshape(data)

    def importData(self):
        file,_=QFileDialog.getOpenFileName(self,tr('Data to import into the table'),str(self.pr.base/'plots/data'),'Data (*.csv *.tsv *.xlsx *.txt *.npy *.npz)')
        if not file:return
        try:
            data=[[tex(str(v) if v is not None else '') for v in row] for row in metrics.dataset(Path(file),limit=500)]
            if len(data)>500:raise ValueError(tr('Choose a summary table with at most 500 rows.'))
            self.reshape(data)
        except Exception as exc:warn(self,exc)

    def result(self):
        fragment=self.editor.toPlainText()
        if not fragment.strip():raise ValueError(tr('Enter content.'))
        if self.loaded is not None:
            a,b,_=self.blocks[self.loaded]
            new=self.src[:a]+fragment+self.src[b:]
        else:
            if self.kind=='table':
                n=1
                while '{tab:results'+str(n)+'}' in self.src:n+=1
                fragment='\\begin{table}[htbp]\n\\centering\n\\caption{Results}\n\\label{tab:results'+str(n)+'}\n'+fragment+'\n\\end{table}'
            line=self.studio.line
            pos=sum(len(row) for row in self.src.splitlines(keepends=True)[:line])
            start=self.src.find(r'\begin{document}')
            end=self.src.rfind(r'\end{document}')
            inside=self.src[start:pos]
            balanced=len(re.findall(r'\\begin\{',inside))==1+len(re.findall(r'\\end\{',inside))
            if self.where.currentData()=='cursor' and start<pos<=end and balanced:
                new=self.src[:pos]+'\n'+fragment+'\n\n'+self.src[pos:]
            else:
                new=insert_before_end(self.src,fragment)
            a=new.find(fragment)
        if metrics.MARKER.search(fragment):new=metrics.with_input(new)
        return new,new.count('\n',0,max(a,0))+1

    def preview(self):
        try:
            text,n=self.result()
            result=run_local(self,tr('Compiling the edited copy…'),lambda:compile_preview(self.pr,text,n+1))
            DraftPDF(self,*result).exec()
        except Exception as exc:warn(self,exc)

    def commit(self):
        try:
            text,n=self.result()
            if text!=self.src:
                pair=self.pr.sidecars()
                self.studio.commitText(text,pair,pair,self.kind,self.src)
            self.pick=('line',n)
            self.accept()
        except Exception as exc:warn(self,exc)
