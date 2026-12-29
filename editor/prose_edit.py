"""Review-aware edit operations for one paragraph in the visual editor."""
from i18n import tr
import html
import re
from PySide6.QtCore import Qt, QEvent, QTimer
from PySide6.QtGui import (QColor, QInputMethodEvent, QKeySequence, QTextCharFormat,
                           QTextCursor, QTextFormat)
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QToolTip
from manuscript import tokenize
from math_input import MathPicker, expression
from notation import COMMAND, ORDER, citation_keys
from tracked import TrackedEdits, decide, deleted, merge

TEX = int(QTextFormat.UserProperty) + 47
MARK = int(QTextFormat.UserProperty) + 48


def units(text):
    return len(text.encode('utf-16-le')) // 2


def slice_text(text, start, end):
    return text.encode('utf-16-le')[2*max(0, start):2*max(0, end)].decode('utf-16-le', 'ignore')


class ProseEditing:
    def initTools(self, tools):
        self.tools = tools
        self.tracking = tools.track if tools else TrackedEdits()
        self._math = None
        self.literalPosition = None
        self._press = None
        self._click = None
        self._moved = False
        self._clickTimer = QTimer(self)
        self._clickTimer.setSingleShot(True)
        self._clickTimer.timeout.connect(self.followCitation)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)

    def picker(self, create=False):
        if self.tools:
            return self.tools.math
        if not self._math and create:
            self._math = MathPicker(self)
        return self._math

    def closePicker(self):
        picker = self.picker()
        if picker and picker.field is self:
            picker.dismiss()

    def formatted(self):
        block = self.document().begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.isValid():
                    fmt = frag.charFormat()
                    tex = fmt.property(TEX) if fmt.isImageFormat() else None
                    yield frag.position(), frag.text(), tex, fmt.property(MARK) or ''
                it += 1
            block = block.next()
            if block.isValid():
                yield block.position()-1, '\n', None, ''

    def fragments(self):
        for pos, text, tex, mark in self.formatted():
            if not mark.startswith('-'):
                yield pos, text, tex

    def visualPosition(self, size):
        """Position of a caret measured in clean visual UTF-16 units."""
        for pos, text, tex in self.fragments():
            count = units(text)
            if size <= count:
                return pos + size
            size -= count
        return self.document().characterCount() - 1

    def runs(self, start=0, end=2**31):
        for pos, text, tex, mark in self.formatted():
            if pos >= end:
                break
            if pos + units(text) <= start:
                continue
            portion = slice_text(text, start-pos, end-pos)
            if tex:
                for _ in portion:
                    yield True, tex, mark
            elif portion:
                yield False, portion, mark

    def formatAt(self, offset):
        if offset < 0 or offset >= self.document().characterCount() - 1:
            return QTextCharFormat()
        c = QTextCursor(self.document())
        c.setPosition(offset)
        c.setPosition(offset + 1, QTextCursor.KeepAnchor)
        return c.charFormat()

    def markAt(self, offset):
        return self.formatAt(offset).property(MARK) or ''

    def trackingHere(self):
        return self.tracking.active or self.b.line in self.tracking.rows

    def putRuns(self, c, runs):
        for atom, text, mark in runs:
            if atom:
                self.addChip(c, text, mark)
                continue
            fmt = QTextCharFormat()
            if mark:
                fmt.setProperty(MARK, mark)
                fmt.setForeground(QColor(self.tracking.marks[mark[1:]]['color']))
                fmt.setFontStrikeOut(mark.startswith('-'))
                if mark.startswith('-'):
                    wash = QColor(self.tracking.marks[mark[1:]]['color'])
                    wash.setAlpha(22)
                    fmt.setBackground(wash)
            # A line separator is a styled character. A paragraph break has
            # no character format in Qt and would lose its revision marker.
            c.insertText(text.replace('\n', '\u2028'), fmt)

    def changeHistory(self, keys, accept):
        before = list(self.runs())
        target = merge(decide(before, keys, accept))
        if before != target:
            self.rewrite(target)

    def recolor(self, key, color):
        new = self.tracking.recolor(key, color)
        self.rewrite([(atom, text, mark[0] + new if mark[1:] == key else mark)
                      for atom, text, mark in self.runs()])
        return new

    def rewrite(self, target):
        c = self.textCursor()
        pos = c.position()
        c.beginEditBlock()
        c.select(QTextCursor.Document)
        c.removeSelectedText()
        self.putRuns(c, target)
        c.endEditBlock()
        c.setPosition(min(pos, self.document().characterCount()-1))
        self.setTextCursor(c)
        self.tracking.last = ''

    def replaceRuns(self, c, content, *, backwards=False, command=False):
        if self.isReadOnly():
            return
        content = [(atom, value) for atom, value in content if value]
        if not content and not c.hasSelection():
            return
        lo, hi = c.selectionStart(), c.selectionEnd()
        # A completion consumes the temporary spelling, not the original
        # sentence. Replacing a tracked token should not strike it a second time.
        selected = [] if command or lo == hi else list(self.runs(lo, hi))
        adjacent = {self.markAt(lo - 1)[1:], self.markAt(hi)[1:]}
        adjacent.update(mark[1:] for _, _, mark in selected if mark)
        if command:
            adjacent.add(self.markAt(lo)[1:])
        key = self.tracking.new_key(adjacent)
        old = list(deleted(selected, key))
        new = [(atom, text, '+' + key if key else '') for atom, text in content]
        # Keep native word grouping for simple typing. Replacements, math
        # completions and a strike plus insertion form one undo action.
        grouped = c.hasSelection() or len(new) > 1 or any(atom for atom, _, _ in new)
        if grouped:
            c.beginEditBlock()
        if c.hasSelection():
            c.removeSelectedText()
        self.putRuns(c, old + new)
        if backwards:
            c.setPosition(lo)
        if grouped:
            c.endEditBlock()
        self.setTextCursor(c)

    def erase(self, backwards, word=False, line=False):
        c = self.textCursor()
        if not c.hasSelection():
            step = QTextCursor.PreviousCharacter if backwards else QTextCursor.NextCharacter
            # Repeated Backspace/Delete must skip text already struck out.
            for pos, text, tex, mark in (reversed(list(self.formatted())) if backwards else self.formatted()):
                inside = c.position() - int(backwards)
                if pos <= inside < pos + units(text):
                    if not mark.startswith('-'):
                        break
                    c.setPosition(pos if backwards else pos + units(text))
            if word:
                step = QTextCursor.PreviousWord if backwards else QTextCursor.NextWord
            if line:
                step = QTextCursor.StartOfLine if backwards else QTextCursor.EndOfLine
            if not c.movePosition(step, QTextCursor.KeepAnchor):
                self.setTextCursor(c)
                return
        self.replaceRuns(c, [], backwards=backwards)

    def insertPlainText(self, text):
        text = text.replace('\r\n', '\n').replace('\r', '\n').replace('\ufffc', '').replace('\u2029', '\n')
        if self.typ in ('title', 'meta', 'caption', 'subhead', 'heading'):
            text = ' '.join(text.splitlines())
        self.replaceRuns(self.textCursor(), [(False, text)])

    def cut(self):
        c = self.textCursor()
        if c.hasSelection() and not self.isReadOnly():
            self.copy()
            self.replaceRuns(c, [])

    def inputMethodEvent(self, event):
        if not self.trackingHere() or self.isReadOnly():
            return super().inputMethodEvent(event)
        # Native pre-edit stays under the IME. Commit text only once, including
        # replacements from Korean, Japanese and Chinese input methods.
        commit = event.commitString()
        c = self.textCursor()
        if commit or event.replacementLength() or (c.hasSelection() and event.preeditString()):
            if event.replacementLength() or event.replacementStart():
                n = self.document().characterCount()-1
                first = max(0, min(n, c.position() + event.replacementStart()))
                c.setPosition(first)
                c.setPosition(min(n, max(0, first + event.replacementLength())), QTextCursor.KeepAnchor)
            super().inputMethodEvent(QInputMethodEvent('', []))
            self.replaceRuns(c, [(False, commit.replace('\ufffc','').replace('\r','').replace('\u2029','\n'))])
        super().inputMethodEvent(QInputMethodEvent(event.preeditString(), event.attributes()))
        event.accept()

    def event(self, event):
        if getattr(self, 'ready', False):
            if event.type() == QEvent.ShortcutOverride:
                picker = self.picker()
                if (event.key() == Qt.Key_Escape and
                        ((picker and picker.field is self) or (self.tools and self.tools.translator.visible()))):
                    event.accept()
                    return True
            if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Tab:
                picker = self.picker()
                if picker and picker.handle(self, event):
                    event.accept()
                    return True
        return super().event(event)

    def keyPressEvent(self, e):
        key = e.key()
        mods = e.modifiers()
        simple = not (mods & (Qt.ControlModifier | Qt.MetaModifier | Qt.AltModifier))
        picker = self.picker()
        if key == Qt.Key_Space and simple and self.completeAtCaret():
            return
        if simple and picker and picker.handle(self, e):
            return
        if self.tools and key == Qt.Key_Escape and self.tools.translator.visible():
            self.tools.translator.dismiss()
            return
        if key == Qt.Key_Insert and simple and not (mods & Qt.ShiftModifier):
            if self.tools:
                self.tools.toggle()
            else:
                self.tracking.active = not self.tracking.active
            return
        if e.matches(QKeySequence.Paste):
            self.paste()
            return
        if e.matches(QKeySequence.Cut):
            self.cut()
            return
        if key in (Qt.Key_Return, Qt.Key_Enter) and self.typ in ('heading', 'subhead', 'caption', 'meta'):
            self.nextField.emit(self.b.line, 1)
            return
        if key == Qt.Key_Down and self.textCursor().atEnd():
            self.nextField.emit(self.b.line, 1)
            return
        if key == Qt.Key_Up and self.textCursor().atStart():
            self.nextField.emit(self.b.line, -1)
            return
        if self.trackingHere():
            if key in (Qt.Key_Backspace, Qt.Key_Delete):
                word = e.matches(QKeySequence.DeleteStartOfWord) or e.matches(QKeySequence.DeleteEndOfWord)
                line = e.matches(QKeySequence.DeleteEndOfLine)
                self.erase(key == Qt.Key_Backspace, word, line)
                if picker and picker.isVisible():
                    picker.updateFor(self)
                return
            if key in (Qt.Key_Enter, Qt.Key_Return):
                self.insertPlainText('\n')
                return
        value = e.text()
        if (value and value[0] >= ' ' and value[0] != '\x7f' and
                (simple or mods & Qt.AltModifier and not mods & Qt.MetaModifier)):
            if value in ('₩', '￦'):
                value = '\\'
            if self.trackingHere() or value == '\\':
                self.insertPlainText(value)
            else:
                super().keyPressEvent(e)
            if value == '\\' or value.isascii() and value.isalpha():
                self.maybeMath()
            else:
                self.closePicker()
            return
        super().keyPressEvent(e)
        if key == Qt.Key_Backspace:
            self.maybeMath()
        elif key not in (Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta):
            self.closePicker()

    def completeAtCaret(self):
        # Conversion is independent of the popup. Scrolling the paragraph, losing
        # activation for an instant, or opening an older file can hide the menu.
        c = self.textCursor()
        if c.hasSelection() or self.literalPosition == c.position():
            return False
        head = QTextCursor(c)
        head.setPosition(max(0, c.position()-48), QTextCursor.KeepAnchor)
        match = COMMAND.search(head.selectedText())
        if not match or match[1] not in ORDER:
            return False
        self.closePicker()
        c.setPosition(c.position()-len(match[0]), QTextCursor.KeepAnchor)
        value = expression(self, match[1])
        if value:
            self.replaceRuns(c, [(True, value), (False, ' ')], command=True)
        return True

    def maybeMath(self):
        c = self.textCursor()
        if not c.hasSelection():
            c.setPosition(max(0, c.position()-48), QTextCursor.KeepAnchor)
            if '\\' in c.selectedText() or '₩' in c.selectedText() or '￦' in c.selectedText():
                self.picker(True).updateFor(self)
                return
        self.closePicker()

    def focusOutEvent(self, event):
        self.closePicker()
        if self.tools and self.tools.translator.field is self:
            self.tools.translator.dismiss()
        super().focusOutEvent(event)

    def atPoint(self, point):
        pos = self.document().documentLayout().hitTest(
            point + type(point)(self.horizontalScrollBar().value(), self.verticalScrollBar().value()),
            Qt.ExactHit)
        fmt = self.formatAt(pos)
        return pos, fmt.property(TEX) or '', fmt.property(MARK) or ''

    def reasonAt(self, pos, mark=''):
        if pos < 0 or self.b.line not in self.tracking.rows:
            return ''
        if mark:
            return self.tracking.marks.get(mark[1:], {}).get('reason', '')
        raw = self.document().toRawText()
        before = slice_text(raw, 0, pos)
        after = raw[len(before):]
        boundary = r'[.!?。！？](?=\s|$)|[\n\u2028\u2029]'
        ends = list(re.finditer(boundary, before))
        end = re.search(boundary, after)
        left = units(before[:ends[-1].end()]) if ends else 0
        right = pos + units(after[:end.end()] if end else after)
        reasons = []
        for _, _, ident in self.runs(left, right):
            note = self.tracking.marks.get(ident[1:], {}).get('reason', '')
            if note and note not in reasons:
                reasons.append(note)
        return '\n'.join(reasons)

    def viewportEvent(self, e):
        if e.type() == QEvent.ToolTip and getattr(self, 'ready', False):
            pos, tex, mark = self.atPoint(e.pos())
            reason = self.reasonAt(pos, mark)
            parts = []
            if mark:
                parts.append(tr('Deleted') if mark.startswith('-') else tr('Added'))
            if reason:
                parts.append(tr('Reason  ·  ') + reason)
            elif mark:
                parts.append(tr('Right-click to add a reason'))
            if citation_keys(tex) and self.tools:
                parts.extend([tr('Click  ·  Open in Zotero'), tr('Alt + click  ·  Open PDF in a separate window'), tr('Double-click  ·  Edit citation')])
            elif tex:
                parts.extend([tex, tr('Double-click  ·  Edit LaTeX')])
            if parts:
                body = '<br>'.join(html.escape(x).replace('\n', '<br>') for x in parts)
                QToolTip.showText(e.globalPos(), '<div style="white-space:pre-wrap">' + body + '</div>',
                                  self.viewport())
                return True
        return super().viewportEvent(e)

    def mousePressEvent(self, e):
        self.closePicker()
        self._clickTimer.stop()
        if self.tools:
            self.tools.translator.dismiss()
        self._press = e.position().toPoint() if e.button() == Qt.LeftButton else None
        self._moved = False
        # Qt normally starts a drag-and-drop move if the pointer starts inside
        # the old selection. A fresh gesture here should select a passage again.
        c = self.textCursor()
        if (self._press is not None and c.hasSelection() and not e.modifiers() & Qt.ShiftModifier
                and (self.trackingHere() or self.tools and self.tools.translator.enabled)):
            c.clearSelection()
            self.setTextCursor(c)
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        super().mouseMoveEvent(e)
        point = e.position().toPoint()
        if self._press is not None and (self._press-point).manhattanLength() >= QApplication.startDragDistance():
            self._moved = True
        if not e.buttons() and self.tools:
            _, tex, _ = self.atPoint(point)
            self.viewport().setCursor(Qt.PointingHandCursor if citation_keys(tex) else Qt.IBeamCursor)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        first, self._press = self._press, None
        if e.button() != Qt.LeftButton or first is None or not self.tools:
            return
        point = e.position().toPoint()
        c = self.textCursor()
        if c.hasSelection() and point != first:
            self.tools.translator.select(self)
            return
        if self._moved or c.hasSelection() or (first-point).manhattanLength() >= QApplication.startDragDistance():
            return
        pos, tex, _ = self.atPoint(point)
        keys = citation_keys(tex)
        if keys and self.atPoint(first)[0] == pos:
            self._click = (keys, bool(e.modifiers() & Qt.AltModifier), self.viewport().mapToGlobal(point))
            self._clickTimer.start(QApplication.doubleClickInterval())

    def followCitation(self):
        if self._click and self.isVisible():
            self.tools.openCitation(*self._click)
        self._click = None

    def editAtom(self, pos, raw):
        c = self.textCursor()
        c.setPosition(pos)
        c.setPosition(pos+1, QTextCursor.KeepAnchor)
        new, ok = QInputDialog.getText(self, tr('Edit math and citations'), tr('Edit the LaTeX expression.'), text=raw)
        if ok and new != raw:
            self.replaceRuns(c, list(tokenize(new)))

    def mouseDoubleClickEvent(self, e):
        self._clickTimer.stop()
        self._press = self._click = None
        pos, tex, mark = self.atPoint(e.position().toPoint())
        if tex and not mark.startswith('-'):
            self.editAtom(pos, tex)
            return
        super().mouseDoubleClickEvent(e)

    def contextMenuEvent(self, event):
        pos, tex, mark = self.atPoint(event.pos())
        keys = citation_keys(tex)
        if not (self.trackingHere() or keys or tex):
            return super().contextMenuEvent(event)
        menu = QMenu(self)
        if keys and self.tools:
            menu.addAction(tr('Open in Zotero'), lambda: self.tools.openCitation(keys, False, event.globalPos()))
            menu.addAction(tr('Open PDF in separate window'), lambda: self.tools.openCitation(keys, True, event.globalPos()))
        if tex and not mark.startswith('-'):
            menu.addAction(tr('Edit LaTeX…'), lambda: self.editAtom(pos, tex))
        if mark and self.tools:
            menu.addAction(tr('Edit reason…'), lambda: self.tools.review(mark[1:]))
            menu.addAction(tr('Accept this change'), lambda: self.tools.apply({mark[1:]}, True))
            menu.addAction(tr('Reject this change'), lambda: self.tools.apply({mark[1:]}, False))
        if not menu.isEmpty():
            menu.addSeparator()
        menu.addAction(tr('Undo'), self.undo).setEnabled(self.document().isUndoAvailable())
        menu.addAction(tr('Redo'), self.redo).setEnabled(self.document().isRedoAvailable())
        menu.addSeparator()
        selected = self.textCursor().hasSelection()
        menu.addAction(tr('Cut'), self.cut).setEnabled(selected)
        menu.addAction(tr('Copy'), self.copy).setEnabled(selected)
        menu.addAction(tr('Paste'), self.paste).setEnabled(self.canPaste())
        menu.addAction(tr('Select all'), self.selectAll)
        menu.exec(event.globalPos())
        menu.deleteLater()
