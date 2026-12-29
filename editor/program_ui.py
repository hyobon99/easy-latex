"""User-scoped paths for optional desktop integrations."""
from i18n import tr
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QComboBox,
                                 QLineEdit,QFileDialog,QMessageBox,QFrame)
from theme import lab,button,row,vbox,icon
import localapps as apps
import host,mac_desktop

def text(value,role='tip'):
    w=lab(value,role)
    w.setWordWrap(True);w.setTextFormat(Qt.PlainText)
    return w

class Programs(QDialog):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr('External apps  ·  easy latex'))
        self.setMinimumWidth(548);self.resize(628,455)
        self.setWindowIcon(icon('brand',d=48))
        main=vbox(self)
        top,b=row('top',22,10,55)
        b.addWidget(lab(tr('App connections'),'brand'));b.addStretch()
        b.addWidget(button(tr('Scan again'),self.refresh,'compile'))
        main.addWidget(top)
        center=QVBoxLayout();center.setContentsMargins(23,15,23,14);center.setSpacing(12)
        center.addWidget(text(tr('Installed apps are detected automatically. If installed elsewhere, select the path manually. Settings are saved for this user on this computer.')))
        presets=apps.preferences()
        self.modes={};self.paths={};self.badges={};self.browse={};self.custom={}
        for name in apps.PROGRAMS:
            card=QFrame();card.setObjectName('appConfig')
            card.setStyleSheet('QFrame#appConfig{background:#f4f8f9;border:1px solid #e0e9ec;border-radius:8px;}')
            body=QVBoxLayout(card);body.setSpacing(8);body.setContentsMargins(16,11,16,12)
            head=QHBoxLayout();head.setSpacing(11);head.addWidget(lab(name,'strong'))
            badge=lab('','eyebrow');head.addWidget(badge);head.addStretch()
            mode=QComboBox()
            for v,txt in [('auto',tr('Auto-detect')),('manual',tr('Manual')),('off',tr('Disabled'))]:mode.addItem(txt,v)
            mode.setMinimumWidth(144);mode.setMinimumHeight(29)
            saved=presets.get(name,'')
            self.custom[name]=saved if saved!='off' else ''
            mode.setCurrentIndex(2 if saved=='off' else 1 if saved else 0)
            head.addWidget(mode);body.addLayout(head)
            line=QLineEdit();line.setReadOnly(True);line.setMinimumHeight(26);line.setStyleSheet('font-size:12px;')
            line.textEdited.connect(lambda value,n=name:self.custom.__setitem__(n,value.strip()))
            h=QHBoxLayout();h.addWidget(line,1)
            pick=button(tr('Browse'),lambda _,n=name:self.select(n),role='outline')
            h.addWidget(pick);body.addLayout(h)
            body.addWidget(text(tr('Compute values, render .m figures and edit .fig objects.') if name=='MATLAB' else tr('Reads your local library. Sign in and sync in Zotero.')))
            center.addWidget(card)
            self.modes[name]=mode;self.paths[name]=line;self.badges[name]=badge;self.browse[name]=pick
            mode.currentIndexChanged.connect(lambda _,n=name:self.showProgram(n))
        center.addStretch();main.addLayout(center,1)
        bar,b=row('foot',21,10,58);b.addStretch()
        b.addWidget(button(tr('Cancel'),self.reject));b.addWidget(button(tr('Save settings'),self.save,role='primary'))
        main.addWidget(bar);self.refresh()
    def value(self,name):
        return {'auto':'','manual':self.custom[name],'off':'off'}[self.modes[name].currentData()]
    def showProgram(self,name):
        mode=self.modes[name].currentData()
        setting=self.value(name)
        found=apps.detect(name,setting) if setting or mode=='auto' else None
        status=apps.version(name,found) if found else tr('Disabled') if mode=='off' else tr('Not detected') if mode=='auto' else tr('Check path')
        self.badges[name].setText(status)
        self.badges[name].setStyleSheet('color:#057260;' if found else 'color:#6a7886;')
        info=self.paths[name]
        display=mac_desktop.bundle(found) if host.MAC and found else found
        info.setText(str(display) if display else setting if mode=='manual' else '')
        info.setReadOnly(not (host.MAC and mode=='manual'))
        info.setCursorPosition(0);info.setToolTip(info.text())
        info.setPlaceholderText(tr('Integration disabled on this computer.') if mode=='off' else tr('Choose {0}',apps.LABELS[name]))
        self.browse[name].setEnabled(mode!='off')
    def refresh(self):
        for name in apps.PROGRAMS:self.showProgram(name)
    def select(self,name):
        start=Path(self.paths[name].text()).parent if self.paths[name].text() else Path('/Applications' if host.MAC else 'C:/Program Files')
        filename,_=QFileDialog.getOpenFileName(self,tr('Choose {0}',name),str(start),tr('Applications (*.app)') if host.MAC else name+' ('+apps.LABELS[name]+')')
        if not filename:return
        if not apps.valid_program(name,filename):
            QMessageBox.warning(self,name,tr('Select {1} in the {0} installation folder.',name,apps.LABELS[name]));return
        self.custom[name]=filename
        self.modes[name].setCurrentIndex(1);self.showProgram(name)
    def save(self):
        try:
            data={}
            for name in apps.PROGRAMS:
                if self.modes[name].currentData()=='manual' and not self.custom[name]:
                    raise ValueError(tr('Select the {0} executable or choose Auto-detect.',name))
                data[name]=self.value(name)
            apps.save_settings(data)
        except (OSError,ValueError) as e:
            QMessageBox.warning(self,tr('Save settings'),str(e));return
        self.accept()

def settings(parent):
    d=Programs(parent)
    ok=d.exec()==QDialog.Accepted
    d.deleteLater()
    return ok
