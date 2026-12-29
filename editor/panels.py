"""Shared Qt controls used by the research panels."""
from __future__ import annotations
from i18n import tr
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget,QDialog,QVBoxLayout,QHBoxLayout,QTableWidget,QTableWidgetItem,
                               QHeaderView,QAbstractItemView,QMessageBox,QFileDialog,QComboBox,QPlainTextEdit)
from theme import button,lab,row,vbox,icon


def hint(text):
    label=lab(text,'tip')
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    return label


def line(*controls):
    layout=QHBoxLayout()
    layout.setContentsMargins(0,0,0,0)
    layout.setSpacing(8)
    for item in controls:
        if item is None:
            layout.addStretch()
        elif isinstance(item,str):
            layout.addWidget(lab(item,'tip'))
        elif isinstance(item,QWidget):
            layout.addWidget(item)
        else:
            layout.addLayout(item)
    return layout


def combo(choices):
    control=QComboBox()
    for value,label in choices:
        control.addItem(label,value)
    return control


def table(headers,stretch=0):
    t=QTableWidget(0,len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.verticalHeader().hide()
    t.verticalHeader().setDefaultSectionSize(36)
    t.setAlternatingRowColors(True)
    t.setShowGrid(False)
    t.setWordWrap(False)
    head=t.horizontalHeader()
    head.setMinimumSectionSize(40)
    head.setDefaultAlignment(Qt.AlignVCenter|Qt.AlignLeft)
    head.setSectionResizeMode(QHeaderView.ResizeToContents)
    head.setResizeContentsPrecision(60)
    if stretch is not None:
        head.setSectionResizeMode(stretch,QHeaderView.Stretch)
    return t


def item(t,*cells,data=None,checked=None):
    index=t.rowCount()
    t.insertRow(index)
    for k,value in enumerate(cells):
        entry=QTableWidgetItem(str(value))
        entry.setToolTip(str(value))
        if k==0:
            entry.setData(Qt.UserRole,data)
            if checked is not None:
                entry.setFlags(entry.flags()|Qt.ItemIsUserCheckable)
                entry.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        t.setItem(index,k,entry)
    return index


def current(t):
    row=t.currentRow()
    return t.item(row,0).data(Qt.UserRole) if row>=0 and t.item(row,0) is not None else None


def selected(t):
    return [t.item(i,0).data(Qt.UserRole) for i in range(t.rowCount())
            if t.item(i,0).checkState()==Qt.Checked]


def warn(parent,exc):
    QMessageBox.warning(parent,'easy latex',str(exc)[:1400])


def confirm(parent,title,message):
    return QMessageBox.question(parent,title,message,QMessageBox.Yes|QMessageBox.No,
                                QMessageBox.No)==QMessageBox.Yes


class Panel(QDialog):
    def __init__(self,parent,title,subtitle='',size=(910,650)):
        super().__init__(parent)
        self.setWindowTitle(title+'  ·  easy latex')
        self.setWindowIcon(icon('brand',d=48))
        self.resize(*size)
        outer=vbox(self)
        bar,top=row('top',18,10,57)
        top.addWidget(lab(title,'brand'))
        top.addStretch()
        self.top=top
        outer.addWidget(bar)
        body=QWidget()
        self.box=QVBoxLayout(body)
        self.box.setContentsMargins(18,16,18,16)
        self.box.setSpacing(12)
        if subtitle:
            self.box.addWidget(hint(subtitle))
        outer.addWidget(body,1)
        bar,self.foot=row('foot',18,9,57)
        self.notice=hint('')
        self.foot.addWidget(self.notice,1)
        self.foot.addWidget(button(tr('Close'),self.reject))
        outer.addWidget(bar)

    def action(self,text,callback,primary=False):
        b=button(text,callback,role='primary' if primary else 'outline')
        b.setAutoDefault(False)
        self.foot.addWidget(b)
        return b


def plain_dialog(parent,title,content,editable=False):
    dialog=Panel(parent,title,size=(840,610))
    edit=QPlainTextEdit()
    edit.setPlainText(content)
    edit.setReadOnly(not editable)
    dialog.box.addWidget(edit)
    if editable:
        dialog.action(tr('Apply changes'),dialog.accept,True)
    return edit.toPlainText() if dialog.exec()==QDialog.Accepted else None


def run_local(parent,title,task):
    """Run long file-only work without blocking Qt or touching widgets in a worker."""
    import queue
    import threading
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QProgressBar
    class Wait(QDialog):
        def reject(self):pass
    dialog=Wait(parent)
    dialog.setWindowTitle('easy latex')
    dialog.setMinimumWidth(378)
    dialog.setWindowFlag(Qt.WindowCloseButtonHint,False)
    box=QVBoxLayout(dialog)
    box.setContentsMargins(20,20,20,20)
    box.addWidget(hint(title))
    bar=QProgressBar()
    bar.setRange(0,0)
    box.addWidget(bar)
    result=queue.Queue()
    def worker():
        try:result.put((True,task()))
        except BaseException as exc:result.put((False,exc))
    thread=threading.Thread(target=worker,daemon=True)
    timer=QTimer(dialog,interval=60)
    timer.timeout.connect(lambda:None if result.empty() else dialog.accept())
    thread.start()
    timer.start()
    dialog.exec()
    timer.stop()
    ok,value=result.get()
    dialog.deleteLater()
    if not ok:raise value
    return value
