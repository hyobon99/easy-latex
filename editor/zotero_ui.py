"""Explicit project saves and local working copies for Zotero users."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import tempfile

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QFrame,
                               QLineEdit, QMessageBox, QVBoxLayout)

from i18n import tr
from localapps import zotero_path
from panels import Panel, button, current, hint, item, lab, line, run_local, table, warn
from paper_reader import launch_zotero
from zotero_projects import current_link, local_match, needs_reminder, prepare, restore, send
from zotero_store import Store, ZoteroError


def size_text(value):
    amount = float(value)
    for unit in ('B', 'KiB', 'MiB', 'GiB'):
        if amount < 1024 or unit == 'GiB':
            return f'{amount:.0f} B' if unit == 'B' else f'{amount:.1f} {unit}'
        amount /= 1024


def reveal(parent, record=None):
    url = ''
    if record:
        url = 'zotero://select/library/items/' + (record.attachment or record.document)
    if not launch_zotero(zotero_path(), url):
        warn(parent, tr('Install or enable Zotero in External apps to use project sync.'))


def _card():
    box = QFrame()
    box.setObjectName('zoteroInfo')
    box.setStyleSheet('QFrame#zoteroInfo{background:#f0f8f7;border:1px solid #cfE5e0;border-radius:7px;}')
    col = QVBoxLayout(box)
    col.setContentsMargins(14, 11, 14, 11)
    col.setSpacing(6)
    title = lab('', 'strong')
    title.setTextFormat(Qt.PlainText)
    title.setWordWrap(True)
    detail = hint('')
    col.addWidget(title)
    col.addWidget(detail)
    return box, title, detail


def _notice(widget, text, problem=False):
    widget.setText(text)
    widget.setStyleSheet('color:#9a4616;' if problem else 'color:#176658;')


def _remind():
    check = QCheckBox(tr('Remind me before closing if local files change'))
    check.setChecked(True)
    return check


class SaveVersion(Panel):
    def __init__(self, parent, scratch, store=None):
        super().__init__(parent, tr('Save to Zotero'), size=(808, 610))
        self.editor = parent
        self.store = self.provided = store
        self.scratch = scratch
        self.prepared = self.saved = None
        self.openButton = button(tr('Open Zotero'), lambda: reveal(self), role='inline')
        self.refreshButton = button(tr('Refresh'), self.refresh, 'compile', 'outline')
        self.top.addWidget(self.openButton)
        self.top.addWidget(self.refreshButton)
        card, self.project, self.destination = _card()
        self.box.addWidget(card)
        self.tally = lab('', 'strong')
        self.total = lab('', 'tip')
        self.box.addLayout(line(self.tally, None, self.total))
        self.files = table([tr('Files in this version'), tr('Size')])
        self.box.addWidget(self.files, 1)
        self.info = hint(tr('Each save creates a stored ZIP. Check the list for data, code, notes, deleted text and change reasons. Older versions use file storage.'))
        self.box.addWidget(self.info)
        self.warning = hint('')
        self.box.addWidget(self.warning)
        self.confirmSplit = QCheckBox(tr('Keep both versions and save these edits separately'))
        self.box.addWidget(self.confirmSplit)
        self.remind = _remind()
        self.box.addWidget(self.remind)
        self.go = self.action(tr('Save to Zotero'), self.submit, True)
        self.go.setEnabled(False)
        self.confirmSplit.toggled.connect(self.check)
        self.warning.hide()
        self.confirmSplit.hide()
        self.project.setText(tr('Review the files before saving'))
        self.destination.setText(tr('Select My Library or a personal collection in Zotero.'))

    def refresh(self):
        self.go.setEnabled(False)
        self.remind.setEnabled(False)
        if self.prepared:
            try:
                self.prepared.path.unlink(missing_ok=True)
            except OSError:
                pass  # The temporary directory also cleans up on close.
        self.prepared = None
        self.files.setRowCount(0)
        self.confirmSplit.setChecked(False)
        self.confirmSplit.hide()
        self.warning.hide()
        self.tally.clear()
        self.total.clear()
        self.notice.clear()
        self.go.setText(tr('Save to Zotero'))
        self.project.setText(tr('Review the files before saving'))
        self.destination.setText(tr('Select My Library or a personal collection in Zotero.'))
        if not self.editor.save():
            self.reject()
            return
        try:
            self.store = self.provided or Store.desktop()
            base = self.editor.pr.base
            p = run_local(self, tr('Preparing a private copy for review…'),
                          lambda: prepare(self.store, base, self.scratch))
        except Exception as exc:
            self.warning.show()
            _notice(self.warning, str(exc), True)
            return
        self.prepared = p
        self.remind.setEnabled(True)
        self.remind.setChecked(p.previous.remind if p.previous else True)
        self.project.setText(p.version.label + '   ·   ' + tr('Version {0}', (p.unchanged or p.version).number))
        self.destination.setText('   ·   '.join(('Zotero ' + p.destination.app_version,
                                                p.destination.name, self.store.service)))
        self.tally.setText(tr('{0} files', len(p.files)))
        self.total.setText(tr('ZIP size   {0}', size_text(p.version.size)))
        self.files.setUpdatesEnabled(False)
        try:
            for name, (size, _) in p.files.items():
                item(self.files, name, size_text(size))
        finally:
            self.files.setUpdatesEnabled(True)
        self.files.scrollToTop()
        reasons = []
        if p.skipped:
            reasons.append(tr('Excluded private settings or logs ({0}).', len(p.skipped)))
        if p.divergent:
            if p.heads:
                reasons.append(tr('Zotero contains other edits. Open from Zotero to review them. Existing versions will be kept.'))
            else:
                reasons.append(tr('The previous version is missing from this library. Check the account and finish syncing first.'))
            self.confirmSplit.setVisible(not p.unchanged)
        if reasons:
            _notice(self.warning, ' '.join(reasons), True)
            self.warning.show()
        if p.unchanged:
            _notice(self.notice, tr('Already saved. No duplicate ZIP will be created.'))
            self.go.setText(tr('Done'))
        else:
            _notice(self.notice, tr('Nothing has been sent yet.'))
            self.go.setText(tr('Save separate version') if p.divergent else tr('Save to Zotero'))
        self.check()

    def check(self):
        p = self.prepared
        self.go.setEnabled(bool(p and (p.unchanged or not p.divergent or self.confirmSplit.isChecked())))

    def submit(self):
        if not self.go.isEnabled() or not self.prepared:
            return
        try:
            p = self.prepared
            split, remind = self.confirmSplit.isChecked(), self.remind.isChecked()
            self.go.setEnabled(False)
            self.saved = run_local(self, tr('Verifying files and saving in Zotero…'),
                                   lambda: send(self.store, p, acknowledge_split=split, remind=remind))
        except Exception as exc:
            self.warning.show()
            _notice(self.warning, str(exc), True)
            _notice(self.notice, tr('Refresh before trying again.'), True)
            return
        self.accept()


class OpenVersion(Panel):
    def __init__(self, parent, store=None):
        super().__init__(parent, tr('Open from Zotero'),
                         tr('Sync Zotero on this computer first. Opening a ZIP creates an editable folder and keeps all earlier copies.'), (900, 587))
        self.target = None
        self.store = self.provided = store
        self.library = None
        self.entries = {}
        self.copy = None
        self.top.addWidget(button(tr('Open Zotero'), lambda: reveal(self), role='inline'))
        self.top.addWidget(button(tr('Refresh'), self.refresh, 'compile', 'outline'))
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr('Search project names'))
        self.search.setClearButtonEnabled(True)
        self.allVersions = QCheckBox(tr('Show earlier versions'))
        self.box.addLayout(line(self.search, self.allVersions))
        self.grid = table([tr('Project'), tr('Version'), tr('Saved on'), tr('Attachment')])
        self.box.addWidget(self.grid, 1)
        self.empty = hint('')
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setStyleSheet('background:#f4f8fa;border-radius:6px;padding:18px;')
        self.box.addWidget(self.empty, 1)
        self.empty.hide()
        card, self.name, self.details = _card()
        self.box.addWidget(card)
        self.remind = _remind()
        self.remind.setText(tr('Remind me before closing a new copy with local changes'))
        self.box.addWidget(self.remind)
        self.showItem = self.action(tr('Show in Zotero'), self.show_selected)
        self.resume = self.action(tr('Continue local edits'), self.local)
        self.extract = self.action(tr('Open a new copy'), self.open_copy, True)
        self.search.textChanged.connect(self.render)
        self.allVersions.toggled.connect(self.render)
        self.grid.itemSelectionChanged.connect(self.choose)
        self.grid.itemDoubleClicked.connect(self.activate)
        self.choose()

    def activate(self, *_):
        if self.copy:
            self.local()
        elif self.extract.isEnabled():
            self.open_copy()
        else:
            self.show_selected()

    def refresh(self):
        self.library = None
        self.search.setEnabled(False)
        self.allVersions.setEnabled(False)
        try:
            self.store = self.provided or Store.desktop()
            self.library = run_local(self, tr('Reading saved versions from Zotero…'), self.store.library)
        except Exception as exc:
            self.render()
            self.empty.setText(str(exc))
            return
        self.search.setEnabled(True)
        self.allVersions.setEnabled(True)
        self.render()

    def selected(self):
        return self.entries.get(current(self.grid))

    def render(self):
        selected_id = current(self.grid)
        self.grid.setRowCount(0)
        self.entries = {}
        self.heads = set()
        if self.library:
            self.heads = {v.uid for v in self.library.all_heads()}
            numbers = Counter((v.project, v.number) for v in self.library.versions)
            search = self.search.text().strip().casefold()
            for entry in (*self.library.versions, *self.library.pending):
                if not self.allVersions.isChecked() and entry.attachment and entry.uid not in self.heads:
                    continue
                if search and search not in (entry.label + ' ' + entry.project[:8]).casefold():
                    continue
                self.entries[entry.uid] = entry
                version = 'v' + str(entry.number)
                if numbers[(entry.project, entry.number)] > 1:
                    version += ' · ' + entry.uid[:6]
                item(self.grid, entry.label, version, entry.date, entry.status(), data=entry.uid)
        self.empty.setVisible(not bool(self.entries))
        self.grid.setVisible(bool(self.entries))
        if self.entries:
            keys = list(self.entries)
            self.grid.selectRow(keys.index(selected_id) if selected_id in keys else 0)
        elif self.search.text():
            self.empty.setText(tr('No matching project.'))
        else:
            self.empty.setText(tr('No projects yet. In the editor, choose Zotero → Save to Zotero. Then sync both computers and refresh.'))
        self.choose()

    def choose(self):
        from home import suggestions
        v = self.selected()
        self.copy = local_match(suggestions(), v) if v else None
        self.showItem.setEnabled(bool(v))
        self.extract.setEnabled(bool(v and v.available))
        self.resume.setVisible(bool(self.copy))
        self.remind.setEnabled(bool(v and v.available))
        self.remind.setVisible(bool(v and v.available))
        if not v:
            self.name.setText(tr('Personal library'))
            self.details.setText(tr('Both computers need the same Zotero account and file sync service.'))
            self.notice.clear()
            return
        self.resume.setToolTip(str(self.copy or ''))
        self.name.setText(v.label + '   ·   ' + v.project[:8] + '   ·   v' + str(v.number) + '   ·   ' + size_text(v.size))
        if not v.available:
            self.details.setText(tr('Finish file sync or download this ZIP in Zotero, then refresh.'))
        elif self.copy:
            self.details.setText(tr('Local working copy   {0}', str(self.copy)))
        else:
            self.details.setText(tr('Choose a destination folder. Review any scripts before running them.'))
        if len(self.library.heads(v.project)) > 1:
            _notice(self.notice, tr('Parallel edits. Choose the version to open.'), True)
        elif v.uid not in self.heads and v.attachment:
            _notice(self.notice, tr('Earlier version'), True)
        else:
            _notice(self.notice, v.status(), not v.available)

    def show_selected(self):
        if self.selected():
            reveal(self, self.selected())

    def local(self):
        if self.copy:
            self.target = self.copy
            self.accept()

    def open_copy(self):
        v = self.selected()
        if not v or not v.available:
            return
        home = Path.home()
        dest = home / 'Documents' if (home / 'Documents').is_dir() else home
        folder = QFileDialog.getExistingDirectory(self, tr('Where to create the editable project folder'), str(dest))
        if not folder:
            return
        try:
            remind = self.remind.isChecked()
            self.target = run_local(self, tr('Checking the ZIP and opening a new copy…'),
                                    lambda: restore(self.store, v, folder, remind=remind))
            self.accept()
        except Exception as exc:
            warn(self, exc)


def _run(panel):
    QTimer.singleShot(0, panel, panel.refresh)
    try:
        return panel.exec() == QDialog.Accepted
    finally:
        panel.deleteLater()


def choose_project(parent, project=''):
    panel = OpenVersion(parent)
    if project:
        panel.search.setText(project[:8])
    return panel.target if _run(panel) else None


def check_local(parent, base):
    """Give recent local copies a chance to catch up. Offline editing always works."""
    link = current_link(base)
    if not link:
        return base
    try:
        heads = Store.desktop().library().heads(link.version.project)
    except (OSError, ValueError, RuntimeError):
        return base
    if not heads or any(v.uid == link.version.uid for v in heads):
        return base
    dialog = QMessageBox(parent)
    dialog.setTextFormat(Qt.PlainText)
    dialog.setWindowTitle(tr('Open from Zotero'))
    dialog.setText(tr('Zotero has another version of this project.'))
    dialog.setInformativeText(tr('This folder is based on version {0}. Opening a new copy keeps your local edits.', link.version.number))
    review = dialog.addButton(tr('Open from Zotero…'), QMessageBox.AcceptRole)
    local = dialog.addButton(tr('Continue local edits'), QMessageBox.ActionRole)
    cancel = dialog.addButton(QMessageBox.Cancel)
    dialog.setDefaultButton(review)
    dialog.setEscapeButton(cancel)
    dialog.exec()
    if dialog.clickedButton() == review:
        return choose_project(parent, link.version.project)
    return base if dialog.clickedButton() == local else None


def save_version(editor):
    if not editor.save():
        return False
    try:
        with tempfile.TemporaryDirectory(prefix='easy-latex-upload-') as scratch:
            panel = SaveVersion(editor, scratch)
            if not _run(panel) or not panel.saved:
                return False
            v = panel.saved
            if panel.prepared.unchanged:
                return True
            detail = tr('Wait for Zotero file sync to finish here. On the other computer, sync Zotero and choose Open from Zotero on the start screen.')
            if panel.store.prefs.get('sync.autoSync') is False:
                detail = tr('Automatic sync is off. Click Sync in Zotero.') + '\n\n' + detail
            box = QMessageBox(editor)
            box.setWindowTitle(tr('Save to Zotero'))
            box.setIcon(QMessageBox.Information)
            box.setTextFormat(Qt.PlainText)
            box.setText(tr('Version {0} was verified in your local Zotero library.', v.number))
            box.setInformativeText(detail)
            view = box.addButton(tr('Show in Zotero'), QMessageBox.ActionRole)
            box.addButton(QMessageBox.Ok)
            box.exec()
            if box.clickedButton() == view:
                reveal(editor, v)
            return True
    except Exception as exc:
        warn(editor, exc)
        return False


def allow_close(editor):
    if not needs_reminder(editor.pr.base):
        return True
    dialog = QMessageBox(editor)
    dialog.setWindowTitle(tr('Save to Zotero'))
    dialog.setText(tr('This computer has changes that are not in Zotero.'))
    dialog.setInformativeText(tr('Review and save a version before switching computers. Your local files are already saved.'))
    review = dialog.addButton(tr('Review and save…'), QMessageBox.AcceptRole)
    keep = dialog.addButton(tr('Close with local changes only'), QMessageBox.DestructiveRole)
    cancel = dialog.addButton(QMessageBox.Cancel)
    dialog.setDefaultButton(review)
    dialog.setEscapeButton(cancel)
    dialog.exec()
    chosen = dialog.clickedButton()
    if chosen == review:
        return save_version(editor) and not needs_reminder(editor.pr.base)
    return chosen == keep
