"""Body-editing toolbar and review list. No formatting commands in the paper."""
from __future__ import annotations
from i18n import tr
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QTextCursor
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLineEdit, QPlainTextEdit, QColorDialog, QHeaderView,
                               QSizePolicy, QMessageBox)
from math_input import MathPicker
from manuscript import tokenize
from prose_edit import units
from theme import FittingLabel
from panels import button, hint, lab, line, table, item, current, Panel, confirm
from paper_reader import CitationOpener
from tracked import TrackedEdits, serialize
from translation_ui import TranslationSession


class ChangeList(Panel):
    def __init__(self, tools, key=''):
        super().__init__(tools.studio, tr('Review changes'),
                         tr('Accept keeps the edit and removes its markup. Reject restores the original wording. Revision marks and reasons stay out of the PDF.'), (820, 545))
        self.tools = tools
        self.track = tools.track
        self.top.addWidget(button(tr('Reject all'), lambda: self.allChanges(False), role='outline'))
        self.top.addWidget(button(tr('Accept all'), lambda: self.allChanges(True), role='outline'))
        self.grid = table([tr('Location'), tr('Deleted'), tr('Added'), tr('Reason for change')], None)
        for column in (1, 2, 3):
            self.grid.horizontalHeader().setSectionResizeMode(column, QHeaderView.Stretch)
        self.grid.itemSelectionChanged.connect(self.showRecord)
        self.grid.itemDoubleClicked.connect(self.jump)
        self.box.addWidget(self.grid, 2)
        self.old = QPlainTextEdit()
        self.new = QPlainTextEdit()
        for pane in (self.old, self.new):
            pane.setReadOnly(True)
            pane.setMinimumHeight(62)
            pane.setStyleSheet('border: 1px solid #dbe5e9; border-radius: 5px; background: #f8fafb; padding: 6px')
        self.box.addLayout(line(lab(tr('Deleted text'), 'strong'), self.old, lab(tr('Inserted text'), 'strong'), self.new), 1)
        self.reason = QLineEdit()
        self.reason.setPlaceholderText(tr('Hover over the sentence to see this reason.'))
        self.reason.setMaxLength(1000)
        self.reason.textEdited.connect(self.changeReason)
        self.swatch = button(tr('Markup color'), self.recolor, role='outline')
        self.box.addLayout(line(lab(tr('Reason for change'), 'strong'), self.reason, self.swatch))
        self.goto = self.action(tr('Go to sentence'), self.jump)
        self.rejectOne = self.action(tr('Reject'), lambda: self.one(False))
        self.acceptOne = self.action(tr('Accept'), lambda: self.one(True), True)
        self.forget = self.action(tr('Remove detached record'), self.forgetOne)
        self.populate(key)

    def populate(self, key=''):
        previous = self.grid.currentRow()
        self.groups = self.track.groups()
        self.grid.blockSignals(True)
        self.grid.setRowCount(0)
        select = max(0, min(previous, len(self.groups)-1))
        for i, (uid, data) in enumerate(self.groups.items()):
            note = self.track.marks[uid]
            location = tr('Line {0}',data['line']) if data['live'] else tr('Detached')
            n = item(self.grid, location, data['-'] or '—', data['+'] or '—', note['reason'], data=uid)
            for k in (1, 2):
                self.grid.item(n, k).setForeground(QColor(note['color']))
            self.grid.item(n, 0).setToolTip(note['time'])
            if uid == key:
                select = n
        if self.groups:
            self.grid.selectRow(select)
        self.grid.blockSignals(False)
        self.showRecord()

    def showRecord(self):
        key = current(self.grid)
        record = self.groups.get(key, {})
        live = record.get('live', False)
        self.old.setPlainText(record.get('-', ''))
        self.new.setPlainText(record.get('+', ''))
        self.reason.setText(self.track.marks.get(key, {}).get('reason', ''))
        self.reason.setEnabled(bool(record))
        self.swatch.setEnabled(live)
        color = self.track.marks.get(key, {}).get('color', '#506474')
        self.swatch.setStyleSheet('QPushButton#outline {color:'+color+';border-color:'+color+';}')
        for action in (self.goto, self.acceptOne, self.rejectOne):
            action.setEnabled(live)
        self.forget.setVisible(bool(record and not live))
        if not self.groups:
            self.notice.setText(tr('No changes left to review.'))
        elif not live:
            self.notice.setText(tr('The manuscript changed and the original location is uncertain. The text will stay as it is.'))
        else:
            self.notice.setText(tr('Changes: {0}  ·  Reasons are saved automatically.', len(self.groups)))

    def recolor(self):
        key = current(self.grid)
        if not key or not self.groups[key]['live']:
            return
        note = self.track.marks[key]
        color = QColorDialog.getColor(QColor(note['color']), self, tr('Color for selected change'))
        if color.isValid() and color.name() != note['color']:
            field = self.tools.studio.prose.fields[self.groups[key]['line']]
            self.populate(field.recolor(key, color.name()))

    def changeReason(self, value):
        key = current(self.grid)
        if key:
            self.track.marks[key]['reason'] = value
            self.track.last = ''
            cell = self.grid.item(self.grid.currentRow(), 3)
            cell.setText(value)
            cell.setToolTip(value)
            self.track.dirty = True
            self.tools.edited()

    def jump(self, *_):
        key = current(self.grid)
        if key and self.groups[key]['live']:
            self.accept()
            self.tools.jump(self.groups[key]['line'], key)

    def one(self, accept):
        key = current(self.grid)
        if key and self.groups[key]['live']:
            self.tools.apply({key}, accept)
            self.populate()

    def allChanges(self, accept):
        keys = {k for k, r in self.groups.items() if r['live']}
        verb = tr('Accept') if accept else tr('Reject')
        if keys and confirm(self, tr('Review changes'), tr('{1} all {0} changes linked to the text?', len(keys), verb)):
            self.tools.apply(keys, accept)
            self.populate()

    def forgetOne(self):
        key = current(self.grid)
        if key and not self.groups[key]['live'] and confirm(self, tr('Detached record'), tr('Remove this record and its reason? The manuscript will stay unchanged.')):
            self.track.forget(key)
            self.tools.edited()
            self.populate()


class ProseTools(QFrame):
    def __init__(self, studio):
        super().__init__(studio)
        from language_ui import EditorLabels
        self.ui = EditorLabels()
        self.studio = studio
        self.track = TrackedEdits(studio.pr)
        self.math = MathPicker(studio)
        self.translator = TranslationSession(studio)
        self.reader = CitationOpener(studio)
        self.setObjectName('proseTools')
        self.setFixedHeight(43)
        self.setStyleSheet("""
            QFrame#proseTools {background: #f8fafb; border-bottom: 1px solid #d9e3e8}
            QPushButton#inline {padding: 4px 6px; color: #28485b; font-size:13px; font-weight:500}
            QPushButton#inline:hover {background:#e6eff2}
            QPushButton#inline:checked {color:#fff; background:#0a776d}
            QLineEdit {font-size:13px; padding:4px 7px; min-height:16px}
            QLabel#shortcutHint {font-size:12px; color:#657b8c}
        """)
        bar = QHBoxLayout(self)
        bar.setContentsMargins(11, 5, 11, 5)
        bar.setSpacing(5)
        self.mathButton = self.ui.button('∑  Math', self.showMath, role='inline',
                                 tip='Type a command after \\. For example, \times + Space → ×')
        self.trackButton = self.ui.button('Track changes', self.toggle, role='inline',
                                  tip='Toggle tracking  ·  Insert or Ctrl + Shift + E')
        self.trackButton.setCheckable(True)
        self.colorButton = self.ui.button('●', self.color, role='inline', tip='Choose the color for new text and strikethroughs')
        self.colorButton.setFixedSize(27, 27)
        self.ui.bind(self.colorButton.setAccessibleName, 'Change color')
        self.reason = QLineEdit()
        self.ui.bind(self.reason.setPlaceholderText, 'Reason (optional)')
        self.ui.bind(self.reason.setToolTip, 'Applies to future edits. Edit previous reasons in Review changes.')
        self.reason.setMaxLength(1000)
        self.reason.setMinimumWidth(40)
        self.reason.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.reason.setClearButtonEnabled(True)
        self.reason.textChanged.connect(self.reasonChanged)
        self.reason.returnPressed.connect(self.focusField)
        self.explain = FittingLabel(tr('  Type \\ for math commands'), 'shortcutHint',hide_when_short=True)
        self.ui.bind(self.explain.setText, '  Type \\ for math commands')
        self.explain.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.count = self.ui.button('Changes 0', lambda: self.review(), role='inline',
                            tip='Review changes, edit reasons, accept or reject')
        self.language = self.ui.button('Translate off  ▾', self.configure, role='inline',
                               tip='Google Cloud translation for selected text')
        for widget in (self.mathButton, self.trackButton, self.colorButton):
            bar.addWidget(widget)
        bar.addWidget(self.explain, 1)
        bar.addWidget(self.reason, 1)
        bar.addWidget(self.count)
        bar.addWidget(self.language)
        self.refresh()
        self.paintColor()
        if self.track.error:
            self.trackButton.setToolTip(self.track.error)
            self.trackButton.setEnabled(False)

    def focusField(self):
        field = self.studio.prose.getField()
        if not field and self.studio.prose.fields:
            field = min(self.studio.prose.fields.values(), key=lambda f: abs(f.b.line - self.studio.line))
        if field:
            field.setFocus()
            self.studio.prose.reveal(field.b.line)
        return field

    def showMath(self):
        if self.math.isVisible():
            self.math.dismiss()
            return
        field = self.focusField()
        if field:
            self.math.updateFor(field, toolbar=True)

    def refresh(self):
        n = len(self.track.groups())
        self.count.setText(tr('Changes ') + str(n) + (' !' if self.track.detached else ''))
        self.count.setEnabled(bool(n))
        self.trackButton.setChecked(self.track.active)
        self.colorButton.setVisible(self.track.active)
        self.reason.setVisible(self.track.active)
        self.explain.setVisible(not self.track.active)

    def toggle(self):
        if self.studio.view != 'visual':
            return
        if self.track.error:
            QMessageBox.information(self.studio, tr('Track changes'), self.track.error)
            return
        self.dismiss()
        self.track.active = not self.track.active
        self.track.last = ''
        self.refresh()
        self.studio.hint.setText(tr('Tracking on  ·  Deletions are struck through and additions use your chosen color.')
                                 if self.track.active else tr('Tracking off  ·  Accept or reject existing edits in Review changes.'))
        self.focusField()

    def paintColor(self):
        self.colorButton.setStyleSheet('QPushButton#inline {font-size:20px; padding:0; color:'
                                       + self.track.color + '; background:#fff; border: 1px solid #c7d6da}')

    def color(self):
        selected = QColorDialog.getColor(QColor(self.track.color), self, tr('Tracking color'))
        if selected.isValid():
            self.track.color = selected.name()
            self.track.last = ''
            self.paintColor()

    def reasonChanged(self, value):
        self.track.reason = value.strip()
        self.track.last = ''

    def edited(self):
        self.refresh()
        self.studio.saveTimer.start()

    def review(self, key=''):
        self.dismiss()
        dialog = ChangeList(self, key)
        self.studio.fitDialog(dialog)
        dialog.exec()
        dialog.deleteLater()

    def jump(self, line, key):
        field = self.studio.prose.fields.get(line)
        if not field:
            return
        for pos, _, _, mark in field.formatted():
            if mark[1:] == key:
                cur = QTextCursor(field.document())
                cur.setPosition(pos)
                field.setTextCursor(cur)
                field.setFocus()
                self.studio.prose.reveal(line, True)
                return

    def apply(self, keys, accept):
        affected = {info['line'] for k, info in self.track.groups().items() if k in keys and info['live']}
        for n in affected:
            field = self.studio.prose.fields.get(n)
            if field:
                field.changeHistory(keys, accept)
        self.edited()
        self.studio.save()

    def configure(self):
        self.math.dismiss()
        self.translator.configure()
        self.refreshTranslation()

    def refreshTranslation(self):
        state = self.translator
        self.language.setText((tr('Translate ') + state.target.upper() if state.enabled else tr('Translate off')) + '  ▾')
        self.language.setStyleSheet('QPushButton#inline {color:#056c61;background:#d8f3eb;}' if state.enabled else '')
        self.language.setToolTip(tr('Selected text is sent to Google. Click to configure or turn off.')
                                 if state.enabled else tr('Google Cloud translation for selected text'))

    def captureCitation(self, old, new, caret):
        # The library may reorder bibliography lines in the same transaction.
        # Only merge its verified local insertion into the marked paragraph.
        n = new.count('\n', 0, caret) + 1
        field = self.studio.prose.fields.get(n)
        if not field or not field.trackingHere() or self.studio.prose.isStale:
            return
        previous = field.fullLine()
        line = new.split('\n')[n-1]
        end = caret - new.rfind('\n', 0, caret) - 1
        start = end - (len(line) - len(previous))
        if (start < len(field.b.prefix) or start >= end or previous != old.split('\n')[n-1]
                or previous[:start] + line[start:end] + previous[start:] != line):
            return
        segment = previous[len(field.b.prefix):start]
        size = sum(1 if atom else units(v) for atom, v in tokenize(segment))
        pos = field.visualPosition(size)
        key = self.track.new_key(set())
        added = [(atom, value, '+' + key if key else '') for atom, value in tokenize(line[start:end])]
        runs = list(field.runs(0, pos)) + added + list(field.runs(pos))
        if field.b.prefix + serialize(field.typ, runs) + field.b.suffix == line:
            self.track.remember(field.b, runs)
            self.track.last = ''

    def openCitation(self, keys, separate, point):
        self.dismiss()
        self.reader.open(keys, separate, point)

    def dismiss(self):
        self.math.dismiss()
        self.translator.dismiss()

    def shutdown(self):
        self.math.dismiss()
        self.translator.shutdown()
        self.reader.shutdown()
