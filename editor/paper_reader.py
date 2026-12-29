"""Open the exact cited item in Zotero or a separate local PDF window."""
from __future__ import annotations
from i18n import tr
from pathlib import Path
from queue import Queue, Empty
import re
import threading
import time

from PySide6.QtCore import Qt, QObject, QTimer, QProcess
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QMenu, QMessageBox, QComboBox,
                               QSizePolicy, QSpinBox)
import host
import localapps
import mac_desktop
import evidence
from panels import button, lab, line
from preview import Preview
from workspace import read_text, Sync
from zlibrary import KEY, fetch, project_document, title_id


def launch_zotero(exe, url=''):
    if not exe or url and not re.fullmatch(r'zotero://(?:select|open-pdf)/library/items/[A-Z0-9]{8}', url):
        return False
    args = ['-url', url] if url else []
    launch = mac_desktop.zotero_launch(exe, url) if host.MAC else (str(exe), args, str(exe.parent))
    ok, _ = QProcess.startDetached(*launch)
    return ok


def resolve(doc, key, library):
    """Prefer an explicit attachment relationship. Never choose a fuzzy title."""
    ref = doc.refs.get(key)
    if not library or key in doc.duplicates:
        return None
    linked = doc.links.get(key) or (ref.zk if ref else '')
    entries = library.items
    if linked:
        return next((e for e in entries if e.zk == linked), None)
    if ref and ref.doi:
        matches = [e for e in entries if e.doi == ref.doi]
        if matches:
            return max(matches, key=lambda e: (bool(e.pdfurl), library.selected in e.folders))
    label = title_id(ref.title) if ref else ''
    eligible = [e for e in entries if not ref or not (
        e.doi and ref.doi and e.doi != ref.doi or e.year and ref.year and e.year != ref.year)]
    keyed = [e for e in eligible if e.citekey and e.citekey == key]
    if len(keyed) == 1:
        return keyed[0]
    if len(label) >= 10:
        matches = [e for e in eligible if title_id(e.title) == label]
        if len(matches) == 1:
            return matches[0]
    return None


def fetch_background(queue, file):
    try:
        queue.put((fetch(file), ''))
    except Exception:
        queue.put((None, tr('Could not read the Zotero library. Check the data file and connection.')))


class PaperWindow(QDialog):
    """A second, non-modal reader. It shares neither pages nor zoom with the draft."""
    def __init__(self, owner, file, title, zotero=None):
        super().__init__(owner, Qt.Window)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(title + tr('  ·  Full text'))
        screen = owner.screen().availableGeometry()
        self.resize(min(900, screen.width()-36), min(1000, screen.height()-60))
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 8, 0, 0)
        self.pdf = Preview()
        self.pdf.viewport().setToolTip('')
        self.page = QSpinBox()
        self.page.setMinimum(1)
        self.total = lab('', 'counter')
        self.pdf.pageChanged.connect(self.position)
        self.page.valueChanged.connect(lambda n: self.pdf.go(n-1))
        title_widget = lab('  ' + title, 'strong')
        title_widget.setTextFormat(Qt.PlainText)
        title_widget.setToolTip(file.name)
        title_widget.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.zoom = QComboBox()
        for label, value in [(tr('Fit width'),'width'), (tr('Fit page'),'page'), ('75%',75), ('100%',100),
                             ('125%',125), ('150%',150), ('200%',200)]:
            self.zoom.addItem(label, value)
        self.zoom.currentIndexChanged.connect(lambda _: self.pdf.zoomTo(self.zoom.currentData()))
        self.pdf.zoomRequested.connect(self.zoomBy)
        app_button = button(tr('Open in Zotero'), zotero, role='outline')
        app_button.setVisible(bool(zotero))
        box.addLayout(line(title_widget, button('',lambda:self.pdf.go(self.pdf.current-1),'prev',tip=tr('Previous page')),
                           self.page, self.total, button('',lambda:self.pdf.go(self.pdf.current+1),'next',tip=tr('Next page')),
                           self.zoom, app_button, button(tr('Close'), self.close)))
        box.addWidget(self.pdf, 1)
        try:
            if file.stat().st_size > 250 * 1024**2:
                raise ValueError(tr('Open PDFs larger than 250 MB in Zotero.'))
            self.pdf.load(file.read_bytes(), Sync())
        except Exception:
            self.deleteLater()
            raise

    def zoomBy(self, step):
        self.zoom.setCurrentIndex(max(0, min(self.zoom.count()-1, self.zoom.currentIndex()+step)))

    def position(self, n, total):
        self.page.blockSignals(True)
        self.page.setMaximum(total)
        self.page.setValue(n)
        self.page.blockSignals(False)
        self.total.setText('/ ' + str(total))

    def closeEvent(self, event):
        if self.pdf.doc:
            self.pdf.doc.close()
            self.pdf.doc = None
        super().closeEvent(event)


class CitationOpener(QObject):
    def __init__(self, studio):
        super().__init__(studio)
        self.studio = studio
        self.windows = {}
        self.queue = Queue()
        self.busy = False
        self.current = None
        self.last = None
        self.cache = None
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.finished)

    def choose(self, doc, keys, point):
        if len(keys) == 1:
            return keys[0]
        menu = QMenu(self.studio)
        for key in keys:
            r = doc.refs.get(key)
            title = ('['+str(r.number)+']  '+r.title[:76]+'   ·   ' if r else '') + key
            action = menu.addAction(title.replace('&','&&'))
            action.setData(key)
        selected = menu.exec(point)
        menu.deleteLater()
        return selected.data() if selected else ''

    def open(self, keys, separate, point):
        if not keys or self.studio.stopping:
            return
        try:
            doc = project_document(self.studio.pr, self.studio.source.toPlainText())
            key = self.choose(doc, keys, point)
            if not key:
                return
            self.current = (doc, key, separate)
            file = read_text(self.studio.pr.state/'zotero-path.txt').strip()
            db = Path(file) if file else None
            if not localapps.zotero_path():
                self.present(None, None, tr('Zotero is not connected.'))
                return
            if self.cache and self.cache[0] == db and time.monotonic() - self.cache[1] < 60:
                self.present(self.cache[2], db)
                return
            if self.busy:
                return
            self.busy = True
            self.last = db
            self.studio.hint.setText(tr('Looking up the citation in Zotero…'))
            threading.Thread(target=fetch_background, args=(self.queue, db), daemon=True).start()
            self.timer.start()
        except (OSError, ValueError, TypeError, KeyError) as exc:
            QMessageBox.warning(self.studio, tr('Cited reference'), str(exc))

    def finished(self):
        try:
            library, message = self.queue.get_nowait()
        except Empty:
            return
        self.timer.stop()
        self.busy = False
        if self.studio.stopping or not self.current:
            return
        if library:
            self.cache = self.last, time.monotonic(), library
        self.present(library, self.last, message)

    def openApp(self, entry):
        exe = localapps.zotero_path()
        url = entry.pdfurl or entry.browse
        if not url or not launch_zotero(exe, url):
            return False
        if entry.pdfurl:
            label = tr('PDF requested in Zotero  ·  For a new window, see Zotero Settings → General → Reader.')
        else:
            label = tr('No PDF attached. Opened the item in Zotero.')
        self.studio.hint.setText(label)
        self.studio.hint.setToolTip(label)
        return True

    def present(self, library, db, message=''):
        doc, key, separate = self.current
        self.current = None
        entry = resolve(doc, key, library)
        if entry and not separate and self.openApp(entry):
            return
        file = None
        try:
            if entry and entry.pdfurl:
                file = evidence.zotero_pdf(entry.pdf, db)
            file = file or evidence.lookup(self.studio.pr, key)
            if file:
                ref = doc.refs.get(key)
                title = (ref.title if ref else '') or key
                self.showPaper(file, title, entry)
                self.studio.hint.setText(tr('Separate PDF window  ·  ') + key)
                return
        except Exception:
            message = tr('Could not open the local PDF. Check that it has been downloaded.')
        if entry and separate and self.openApp(entry):
            self.studio.hint.setText(tr('No local PDF found. Requested the full text from Zotero.'))
            return
        self.offerLink(key, message or tr('No matching item in Zotero.'))

    def showPaper(self, file, title, entry):
        file = Path(file).resolve()
        if file not in self.windows:
            opener = (lambda: self.openApp(entry)) if entry else None
            window = PaperWindow(self.studio, file, title, opener)
            self.windows[file] = window
            window.destroyed.connect(lambda *_: self.windows.pop(file, None))
        window = self.windows[file]
        window.showNormal()
        window.raise_()
        window.activateWindow()

    def offerLink(self, key, reason):
        self.studio.hint.setText(reason)
        dialog = QMessageBox(self.studio)
        dialog.setWindowTitle(tr('Cited reference  ·  ') + key)
        dialog.setTextFormat(Qt.PlainText)
        dialog.setText(reason)
        dialog.setInformativeText(tr('Link a record in Cite or choose its PDF under Evidence.'))
        link = dialog.addButton(tr('Cite'), QMessageBox.ActionRole)
        pdf = dialog.addButton(tr('Link full text'), QMessageBox.ActionRole)
        dialog.addButton(tr('Close'), QMessageBox.RejectRole)
        dialog.exec()
        self.cache = None
        if dialog.clickedButton() == link:
            self.studio.cite(True, key)
        if dialog.clickedButton() == pdf:
            self.studio.research('evidence', (key, '', ''))
        dialog.deleteLater()

    def shutdown(self):
        self.current = self.cache = None
        self.timer.stop()
        for window in list(self.windows.values()):
            window.close()
