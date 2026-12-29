"""Completion at the prose caret. No window activation or input in the source view."""
from i18n import tr
from PySide6.QtCore import Qt, QPoint, QSize
from PySide6.QtGui import QGuiApplication, QTextCursor
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QFrame, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout)
from notation import ARGUMENTS, COMMAND, ORDER, SYMBOLS, TITLES, completions, inline


def beside(popup, field, caret):
    rect = field.cursorRect(caret)
    top = field.viewport().mapToGlobal(rect.topLeft())
    bottom = field.viewport().mapToGlobal(rect.bottomLeft())
    screen = QGuiApplication.screenAt(bottom) or field.screen()
    bounds = screen.availableGeometry().adjusted(6, 6, -6, -6)
    x = min(max(bounds.left(), bottom.x()), bounds.right() - popup.width())
    y = bottom.y() + 6
    if y + popup.height() > bounds.bottom():
        y = top.y() - popup.height() - 6
    popup.move(QPoint(max(x, bounds.left()), max(bounds.top(), y)))
    popup.show()


def expression(field, name):
    if name not in ARGUMENTS:
        return inline(name)
    dialog = QDialog(field)
    dialog.setWindowTitle(tr('Insert math  ·  \\') + name)
    dialog.setMinimumWidth(320)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel(tr('Enter LaTeX in each field without the $ delimiters.')))
    form = QFormLayout()
    edits = []
    for label in ARGUMENTS[name][1:]:
        edit = QLineEdit()
        edit.setMaxLength(512)
        form.addRow(label, edit)
        edits.append(edit)
    layout.addLayout(form)
    sample = QLabel()
    sample.setTextFormat(Qt.PlainText)
    sample.setStyleSheet('color: #08756c; padding: 6px; background: #edf7f5;')
    sample.setWordWrap(True)
    layout.addWidget(sample)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText(tr('Insert'))
    buttons.button(QDialogButtonBox.Cancel).setText(tr('Cancel'))
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)

    def preview():
        try:
            sample.setText(inline(name, [e.text() for e in edits]))
            valid = True
        except ValueError as exc:
            sample.setText(str(exc))
            valid = False
        buttons.button(QDialogButtonBox.Ok).setEnabled(valid)
    for e in edits:
        e.textChanged.connect(preview)
    preview()
    result = sample.text() if dialog.exec() else ''
    dialog.deleteLater()
    return result


class MathPicker(QFrame):
    def __init__(self, parent):
        super().__init__(parent, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus)
        self.setObjectName('mathPicker')
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedWidth(300)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 4, 5, 5)
        layout.setSpacing(3)
        self.caption = QLabel()
        self.caption.setObjectName('pickerTitle')
        layout.addWidget(self.caption)
        self.options = QListWidget()
        self.options.setFocusPolicy(Qt.NoFocus)
        self.options.setUniformItemSizes(True)
        self.options.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.options.setCursor(Qt.PointingHandCursor)
        self.options.itemClicked.connect(lambda item: self.choose(item.data(Qt.UserRole)))
        layout.addWidget(self.options)
        hint = QLabel(tr('↑ ↓  Navigate     Enter / Tab  Insert     Esc  Close'))
        self.hint = hint
        hint.setObjectName('pickerHelp')
        layout.addWidget(hint)
        self.setStyleSheet("""
            QFrame#mathPicker {background: white; border: 1px solid #a9becb; border-radius: 7px}
            QLabel#pickerTitle {padding: 4px 8px; font-weight: 600; color: #095f5c}
            QLabel#pickerHelp {padding: 4px 7px; font-size: 12px; color: #5a7183}
            QListWidget {border: none; background: white; font-size: 14px}
            QListWidget::item {padding: 0 8px; color: #193346}
            QListWidget::item:selected {background: #d9f3ef; color: #074c49; border-radius: 4px}
            QListWidget::item:hover:!selected {background: #f0f5f8}
        """)
        self.field = None
        self.prefix = ''

    def dismiss(self):
        self.hide()
        self.field = None

    def updateFor(self, field, toolbar=False):
        c = field.textCursor()
        if (c.hasSelection() and not toolbar) or not field.hasFocus():
            self.dismiss()
            return
        # Bound the lookbehind. Qt offsets are UTF-16, even for an emoji before a command.
        head = QTextCursor(c)
        head.setPosition(max(0, c.position() - 48), QTextCursor.KeepAnchor)
        match = COMMAND.search(head.selectedText())
        choices = ORDER if toolbar else completions(match[1]) if match else []
        if not choices:
            self.dismiss()
            return
        self.field = field
        self.toolbar = toolbar
        self.prefix = '' if toolbar else match[1]
        self.end = c.selectionEnd()
        self.start = c.selectionStart() if toolbar else self.end - len(self.prefix) - 1
        self.caption.setText(tr('Math  ·  \\') + self.prefix + '    (' + str(len(choices)) + ')')
        self.options.clear()
        for key in choices:
            icon = SYMBOLS[key] if key in SYMBOLS else ARGUMENTS[key][0]
            item = QListWidgetItem('  ' + icon + '     \\' + key + '     ' + TITLES.get(key, ''))
            item.setSizeHint(QSize(254, 29))
            item.setData(Qt.UserRole, key)
            self.options.addItem(item)
        self.options.setCurrentRow(0)
        self.options.scrollToTop()
        self.options.setFixedHeight(29 * min(len(choices), 7))
        self.adjustSize()
        beside(self, field, c)

    def choose(self, key):
        field = self.field
        self.dismiss()
        if field is None or key not in ORDER:
            return False
        c = field.textCursor()
        if c.selectionEnd() != self.end or (c.hasSelection() and not self.toolbar):
            return False
        c.setPosition(self.end)
        c.setPosition(self.start, QTextCursor.KeepAnchor)
        value = c.selectedText()
        if not self.toolbar and (value[:1] not in ('\\', '₩', '￦') or value[1:] != self.prefix):
            return False
        formula = expression(field, key)
        if formula:
            field.replaceRuns(c, [(True, formula)], command=not self.toolbar)
        field.setFocus()
        return True

    def handle(self, field, event):
        if self.field is not field or not self.isVisible():
            return False
        key = event.key()
        if key == Qt.Key_Escape:
            field.literalPosition = self.end if not self.toolbar else None
            self.dismiss()
            return True
        if key in (Qt.Key_Down, Qt.Key_Up):
            step = 1 if key == Qt.Key_Down else -1
            self.options.setCurrentRow((self.options.currentRow()+step) % self.options.count())
            return True
        if key in (Qt.Key_Tab, Qt.Key_Enter, Qt.Key_Return):
            return self.choose(self.options.currentItem().data(Qt.UserRole))
        return False
