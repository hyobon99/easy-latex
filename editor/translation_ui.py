"""Selection-only, session-only translation. Never send an earlier selection."""
from __future__ import annotations
from i18n import tr
from collections import OrderedDict
import hashlib
from queue import Empty, Queue
import threading
from PySide6.QtCore import Qt, QTimer, QObject, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFrame, QFormLayout, QLabel,
                               QLineEdit, QVBoxLayout, QTextEdit, QSizePolicy)
from math_input import beside
from panels import button, hint, lab, line
import translation as api


class TranslationSettings(QDialog):
    def __init__(self, owner, session):
        super().__init__(owner)
        self.setWindowTitle(tr('Translate selection  ·  Google Cloud'))
        self.setMinimumWidth(450)
        self.resize(485, 320)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 21, 22, 18)
        layout.setSpacing(13)
        layout.addWidget(lab(tr('Translate selected text'), 'section'))
        layout.addWidget(hint(tr('When enabled, text selected in the visual editor is sent to Google Cloud Translation. The source language is detected automatically. The translation stays outside the manuscript.')))
        form = QFormLayout()
        form.setSpacing(10)
        self.target = QComboBox()
        self.target.setEditable(True)
        self.target.setInsertPolicy(QComboBox.NoInsert)
        for code, name in api.TARGETS.items():
            self.target.addItem(f'{name}   ({code})', code)
        if session.target in api.TARGETS:
            self.target.setCurrentIndex(self.target.findData(session.target))
        else:
            self.target.setEditText(session.target)
        self.target.setToolTip(tr('Choose from the list or enter a Google language code.'))
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.Password)
        self.token.setMaxLength(256)
        self.token.setPlaceholderText(tr('Cloud Translation Basic (v2) key'))
        self.token.setText(session.key)
        form.addRow(tr('Target language'), self.target)
        form.addRow(tr('API key'), self.token)
        layout.addLayout(form)
        layout.addWidget(hint(tr('Usage may incur charges on your Google account. Select only text you may share externally. Your key and translations are cleared when you turn this off or close the manuscript window.')))
        self.error = hint('')
        self.error.setStyleSheet('color: #a82c38')
        self.error.hide()
        layout.addWidget(self.error)
        help_btn = button(tr('Get a key ↗'), lambda: QDesktopServices.openUrl(
            QUrl('https://cloud.google.com/translate/docs/authentication#api_keys')), role='inline')
        prices = button(tr('Pricing ↗'), lambda: QDesktopServices.openUrl(
            QUrl('https://cloud.google.com/translate/pricing')), role='inline')
        layout.addLayout(line(help_btn, prices, None))
        layout.addStretch()
        self.on = button(tr('Apply settings') if session.enabled else tr('Enable translation'), self.enable, role='primary')
        self.on.setDefault(True)
        self.off = button(tr('Disable translation'), self.disable, role='outline')
        self.off.setVisible(session.enabled)
        layout.addLayout(line(self.off, None, button(tr('Cancel'), self.reject), self.on))
        self.options = None

    def enable(self):
        i = self.target.currentIndex()
        code = self.target.currentData() if i >= 0 and self.target.currentText() == self.target.itemText(i) \
            else self.target.currentText().strip()
        token = self.token.text().strip()
        try:
            api.validate(code, token)
        except api.TranslationError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.options = (code, token)
        self.accept()

    def disable(self):
        self.options = ('ko', '')
        self.accept()


class TranslationCard(QFrame):
    def __init__(self, owner, dismiss):
        super().__init__(owner, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setObjectName('translationCard')
        self.setStyleSheet("""
            QFrame#translationCard {background:white; border:1px solid #97b6be; border-radius:8px}
            QTextEdit {background:white; color:#152f41; font-size:15px; border:none}
            QPushButton#inline {font-size:12px; padding:2px 6px}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 9, 11, 12)
        layout.setSpacing(5)
        self.title = lab('', 'eyebrow')
        self.title.setTextFormat(Qt.PlainText)
        self.title.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.text = QTextEdit()
        self.text.setReadOnly(True)
        self.text.setFocusPolicy(Qt.NoFocus)
        self.text.setFrameShape(QFrame.NoFrame)
        self.text.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.text.document().setDocumentMargin(0)
        self.copy = button(tr('Copy'), self.copyContent, role='inline')
        self.closeBtn = button(tr('Close'), dismiss, role='inline', tip='Esc')
        for control in (self.copy, self.closeBtn):
            control.setFocusPolicy(Qt.NoFocus)
            control.setFixedWidth(60)
        layout.addLayout(line(self.title, self.copy, self.closeBtn))
        layout.addWidget(self.text)

    def copyContent(self):
        QApplication.clipboard().setText(self.text.toPlainText())
        self.copy.setText(tr('Copied'))

    def display(self, field, title, value, success=False):
        self.setFixedWidth(min(450, max(310, field.width())))
        self.closeBtn.setText(tr('Close'))
        self.title.setText(title)
        self.text.setPlainText(value)
        self.copy.setText(tr('Copy'))
        self.copy.setVisible(success)
        self.text.document().setTextWidth(self.width()-50)
        height = self.text.document().size().height()
        self.text.setFixedHeight(min(215, max(25, int(height)+7)))
        self.adjustSize()
        beside(self, field, field.textCursor())


def request_result(out, serial, text, code, token):
    try:
        data, lang = api.translate(text, code, token)
        out.put((serial, data, lang, ''))
    except api.TranslationError as exc:
        out.put((serial, '', '', str(exc)))
    except Exception:
        out.put((serial, '', '', tr('Translation failed. Check the connection and settings.')))


class TranslationSession(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.target = 'ko'
        self.key = ''
        self.cache = OrderedDict()
        self.field = None
        self.pending = None
        self.serial = 0
        self.working = False
        self.queue = Queue()
        self.card = TranslationCard(owner, self.dismiss)
        self.wait = QTimer(self)
        self.wait.setSingleShot(True)
        self.wait.timeout.connect(self.dispatch)
        self.poll = QTimer(self)
        self.poll.setInterval(40)
        self.poll.timeout.connect(self.collect)

    @property
    def enabled(self):
        return bool(self.key)

    def visible(self):
        return self.card.isVisible() or self.field is not None

    def configure(self):
        self.dismiss()
        dialog = TranslationSettings(self.owner, self)
        if dialog.exec() and dialog.options:
            self.setOptions(*dialog.options)
        dialog.token.clear()
        dialog.options = None
        dialog.deleteLater()

    def setOptions(self, code, token):
        self.dismiss()
        self.cache.clear()
        if token:
            api.validate(code, token)
        self.target = code
        self.key = token

    def dismiss(self):
        self.wait.stop()
        self.serial += 1
        self.field = None
        self.pending = None
        self.card.hide()
        self.card.text.clear()

    def shutdown(self):
        self.setOptions('ko', '')
        self.poll.stop()

    def select(self, field):
        self.dismiss()
        if not self.enabled or not field.isVisible():
            return
        c = field.textCursor()
        a, b = c.selectionStart(), c.selectionEnd()
        text = field.representation(a, b, True).strip()
        if not text:
            return
        self.field = field
        if len(text) > api.MAX_CHARS:
            self.card.display(field, tr('Google Translate'), tr('Select up to 5,000 characters at once.'))
            return
        self.pending = (a, b, text, (self.target, hashlib.sha256(text.encode('utf8')).digest()))
        self.wait.start(300)

    def valid(self):
        f = self.field
        if not (self.pending and self.enabled and f and f.isVisible() and f.hasFocus()):
            return False
        a, b, text, _ = self.pending
        c = f.textCursor()
        return (c.selectionStart(), c.selectionEnd()) == (a, b) and f.representation(a, b, True).strip() == text

    def dispatch(self):
        if not self.valid():
            self.dismiss()
            return
        _, _, text, cache_key = self.pending
        if cache_key in self.cache:
            self.showResult(*self.cache[cache_key])
            return
        self.card.display(self.field, tr('Google Translate'), tr('Translating the selection…'))
        if self.working:
            return
        self.working = True
        threading.Thread(target=request_result,
                         args=(self.queue, self.serial, text, self.target, self.key), daemon=True).start()
        self.poll.start()

    def collect(self):
        try:
            serial, result, detected, error = self.queue.get_nowait()
        except Empty:
            return
        self.working = False
        self.poll.stop()
        if serial != self.serial:
            if self.pending and not self.wait.isActive():
                self.dispatch()
            return
        if not self.valid():
            self.dismiss()
        elif error:
            self.card.display(self.field, tr('Google Translate  ·  Check settings'), error)
        else:
            self.cache[self.pending[-1]] = (result, detected)
            if len(self.cache) > 20:
                self.cache.popitem(last=False)
            self.showResult(result, detected)

    def showResult(self, result, detected):
        source = api.TARGETS.get(detected, detected or tr('Auto'))
        target = api.TARGETS.get(self.target, self.target)
        self.card.display(self.field, tr('Google Translate  ·  {0} → {1}', source, target), result, True)
