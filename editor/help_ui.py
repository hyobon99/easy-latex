from i18n import tr
from i18n import guide_path
from PySide6.QtWidgets import QDialog,QVBoxLayout,QTextBrowser
from PySide6.QtGui import QDesktopServices
from theme import button
def show_guide(parent):
    d=QDialog(parent);d.setWindowTitle(tr('easy latex help'));d.resize(760,680)
    v=QVBoxLayout(d);v.setContentsMargins(16,14,16,15)
    doc=QTextBrowser();doc.setOpenLinks(False);doc.setOpenExternalLinks(False)
    doc.anchorClicked.connect(lambda url:QDesktopServices.openUrl(url) if url.scheme()=='https' else None)
    doc.document().setDefaultStyleSheet('body{color:#173247;} h1,h2{color:#0b615d;}')
    doc.setMarkdown(guide_path().read_text('utf8'))
    v.addWidget(doc,1);v.addWidget(button(tr('Close'),d.accept,role='primary'))
    d.exec();d.deleteLater()
