"""Exercise native input, the cleaner TeX representation and local review history."""
from pathlib import Path
import os
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'editor'))
from PySide6.QtCore import Qt, QEvent, QMimeData, QPoint, QTimer
from PySide6.QtGui import QInputMethodEvent, QTextCursor, QHelpEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolTip, QLineEdit, QDialogButtonBox
from editors import Prose, Visual, units
from manuscript import Block, parse, chip_label, tokenize
from notation import ORDER, SYMBOLS, ARGUMENTS, inline, citation_keys
from tracked import TrackedEdits, NAME
from theme import STYLE


def app():
    q = QApplication.instance() or QApplication([])
    q.setQuitOnLastWindowClosed(False)
    q.setStyle('Fusion')
    q.setStyleSheet(STYLE)
    return q


def select(f, start, end=None):
    c = f.textCursor()
    c.setPosition(start)
    if end is not None:
        c.setPosition(end, QTextCursor.KeepAnchor)
    f.setTextCursor(c)


def point(f, n):
    c = f.textCursor()
    c.setPosition(n)
    return f.cursorRect(c).center()


class TestFields(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = app()

    def field(self, text='', kind='para', track=None):
        f = Prose(Block(2, 2, kind, text), {'key':'1'}, {})
        self.addCleanup(f.deleteLater)
        self.addCleanup(f.close)
        if track:
            f.tracking = track
        f.resize(660, f.height())
        f.show()
        f.activateWindow()
        f.setFocus()
        self.app.processEvents()
        f.moveCursor(QTextCursor.End)
        return f

    def test_full_palette_and_safe_partial_command(self):
        f = self.field('Korean 한글 🌐 2 ')
        QTest.keyClicks(f, '\\')
        m = f.picker()
        self.assertEqual(m.options.count(), len(ORDER))
        self.assertTrue(m.isVisible())
        QTest.keyClicks(f, 'times')
        self.assertEqual(m.prefix, 'times')
        self.assertIn(r'\textbackslash{}times', f.fullLine())
        QTest.keyClick(f, Qt.Key_Space)
        self.assertEqual(f.fullLine(), r'Korean 한글 🌐 2 $\times$ ')
        self.assertTrue(f.representation(display=True).endswith('2 × '))
        self.assertFalse(m.isVisible())
        f.undo()
        self.assertTrue(f.fullLine().endswith(r'\textbackslash{}times'))
        f.redo()
        self.assertTrue(f.fullLine().endswith(r'$\times$ '))

    def test_space_conversion_after_scroll_or_popup_hidden(self):
        f = self.field('Text ')
        f.tracking.active = True
        QTest.keyClicks(f, r'\times')
        f.closePicker()
        f.clearFocus()
        QTest.keyClick(f, Qt.Key_Space)
        self.assertEqual(f.fullLine(), r'Text $\times$ ')
        self.assertEqual(f.representation(display=True), 'Text × ')
        f.changeHistory(set(f.tracking.groups()), False)
        self.assertEqual(f.fullLine(), 'Text ')

    def test_menu_keyboard_and_mouse(self):
        f = self.field()
        QTest.keyClicks(f, '\\')
        QTest.keyClick(f, Qt.Key_Down)
        QTest.keyClick(f, Qt.Key_Return)
        self.assertEqual(f.fullLine(), r'$\cdot$')
        QTest.keyClicks(f, r'\Omega')
        QTest.keyClick(f, Qt.Key_Tab)
        self.assertTrue(f.fullLine().endswith(r'$\Omega$'))
        QTest.keyClicks(f, r'\be')
        m = f.picker()
        self.app.processEvents()
        QTest.mouseClick(m.options.viewport(), Qt.LeftButton, Qt.NoModifier,
                         m.options.visualItemRect(m.options.item(0)).center())
        self.assertTrue(f.fullLine().endswith(r'$\beta$'))
        QTest.keyClicks(f, r'\unknown ')
        self.assertTrue(f.fullLine().endswith(r'\textbackslash{}unknown '))
        QTest.keyClicks(f, r'\mu')
        QTest.keyClick(f, Qt.Key_Escape)
        self.assertFalse(m.isVisible())
        QTest.keyClick(f, Qt.Key_Space)
        self.assertTrue(f.fullLine().endswith(r'\textbackslash{}mu '))

    def test_old_literal_and_recolor_after_the_edit(self):
        f = self.field(r'2 \textbackslash{}times')
        QTest.keyClick(f, Qt.Key_Space)
        self.assertEqual(f.fullLine(), r'2 $\times$ ')
        f.tracking.active = True
        f.insertPlainText('3')
        old = next(iter(f.tracking.groups()))
        new = f.recolor(old, '#4455aa')
        self.assertIn(new, f.tracking.groups())
        self.assertEqual(f.formatAt(4).foreground().color().name(), '#4455aa')
        f.undo()
        self.assertIn(old, f.tracking.groups())
        self.assertEqual(f.fullLine(), r'2 $\times$ 3')

    def test_argument_and_paste(self):
        f = self.field()
        m = QMimeData()
        m.setText(r'\times')
        f.insertFromMimeData(m)
        QTest.keyClick(f, Qt.Key_Space)
        self.assertEqual(f.fullLine(), r'$\times$ ')
        QTest.keyClicks(f, r'\frac')

        def fill():
            d = self.app.activeModalWidget()
            edits = d.findChildren(QLineEdit)
            edits[0].setText('a')
            edits[1].setText('b')
            d.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok).click()
        QTimer.singleShot(20, fill)
        QTest.keyClick(f, Qt.Key_Return)
        self.assertTrue(f.fullLine().endswith(r'$\frac{a}{b}$'))
        with self.assertRaises(ValueError):
            inline('frac', ('a', '{x'))
        with self.assertRaises(ValueError):
            inline('unknown')

    def test_all_symbols_roundtrip_and_named_citations(self):
        for name in ORDER:
            args = () if name in SYMBOLS else ('x',) * (len(ARGUMENTS[name])-1)
            tex = inline(name, args)
            self.assertEqual(list(tokenize(tex)), [(True, tex)])
            if name in SYMBOLS:
                self.assertEqual(chip_label(tex, {}, {}), SYMBOLS[name])
        raw = r'\citep[see][p. 5]{key, other}'
        self.assertEqual(list(tokenize(raw)), [(True, raw)])
        self.assertEqual(citation_keys(raw), ['key','other'])
        self.assertEqual(citation_keys(r'\nocite{key}'), [])
        self.assertEqual(citation_keys(r'\ref{key}'), [])
        self.assertFalse(parse('\\begin{document}\n\\parencite{key}\n\\end{document}')[0].source)

    def test_style_tooltip_copy_undo_reject(self):
        f = self.field('Keep old phrase. Second sentence.')
        QTest.keyClick(f, Qt.Key_Insert)
        f.tracking.reason = '측정 오차 < 1%'
        f.tracking.color = '#513caa'
        select(f, 5, 8)
        QTest.keyClicks(f, 'new')
        key = next(iter(f.tracking.groups()))
        self.assertEqual(f.fullLine(), 'Keep new phrase. Second sentence.')
        self.assertTrue(f.formatAt(6).fontStrikeOut())
        self.assertEqual(f.formatAt(6).foreground().color().name(), '#513caa')
        self.assertFalse(f.formatAt(9).fontStrikeOut())
        self.assertEqual(f.formatAt(9).foreground().color().name(), '#513caa')
        self.assertEqual(f.reasonAt(1), f.tracking.reason)
        self.assertFalse(f.reasonAt(23))
        at = point(f, 6)
        with patch.object(QToolTip, 'showText') as tip:
            self.app.sendEvent(f.viewport(), QHelpEvent(QEvent.ToolTip, at, f.viewport().mapToGlobal(at)))
            self.assertIn('&lt; 1%', tip.call_args.args[1])
        f.selectAll()
        mime = f.createMimeDataFromSelection()
        self.assertNotIn('old', mime.text())
        self.assertNotIn(b'old', bytes(mime.data('application/x-rs-latex-text')))
        QTest.keyClick(f, Qt.Key_Insert)
        self.assertFalse(f.tracking.active)
        f.changeHistory({key}, True)
        self.assertFalse(f.tracking.groups())
        f.undo()
        self.assertIn(key, f.tracking.groups())
        f.changeHistory({key}, False)
        self.assertEqual(f.fullLine(), 'Keep old phrase. Second sentence.')
        self.assertFalse(f.tracking.groups())

    def test_erase_repeated_and_cancel_insert(self):
        for backwards in (True, False):
            f = self.field('abc')
            f.tracking.active = True
            if not backwards:
                select(f, 0)
            for _ in range(3):
                QTest.keyClick(f, Qt.Key_Backspace if backwards else Qt.Key_Delete)
            self.assertEqual(f.fullLine(), '')
            self.assertEqual(f.toPlainText(), 'abc')
            self.assertEqual(len(f.tracking.groups()), 1)
            QTest.keyClicks(f, 'x')
            QTest.keyClick(f, Qt.Key_Backspace)
            self.assertEqual(f.toPlainText(), 'abc')
            f.changeHistory(set(f.tracking.groups()), False)
            self.assertEqual(f.fullLine(), 'abc')

    def test_korean_input_and_math_in_one_revision(self):
        f = self.field('측정 ')
        f.tracking.active = True
        self.app.sendEvent(f, QInputMethodEvent('조', []))
        self.assertEqual(f.fullLine(), '측정 ')
        e = QInputMethodEvent('건', [])
        e.setCommitString('조')
        self.app.sendEvent(f, e)
        e = QInputMethodEvent('', [])
        e.setCommitString('건')
        self.app.sendEvent(f, e)
        QTest.keyClicks(f, r' 2 \times 3')
        self.assertEqual(f.fullLine(), r'측정 조건 2 $\times$ 3')
        self.assertNotIn('textbackslash', str(f.tracking.groups()))
        f.changeHistory(set(f.tracking.groups()), False)
        self.assertEqual(f.fullLine(), '측정 ')

    def test_cut_paste_token_and_clean_off_mode(self):
        f = self.field(r'A \cite{key} X')
        f.tracking.active = True
        select(f, 2, 3)
        data = f.createMimeDataFromSelection()
        with patch.object(f, "copy"):
            f.cut()
        self.assertEqual(f.fullLine(), 'A  X')
        self.assertTrue(f.markAt(2).startswith('-'))
        f.moveCursor(QTextCursor.End)
        f.insertFromMimeData(data)
        self.assertEqual(f.fullLine(), r'A  X\cite{key}')
        f.tracking.active = False
        QTest.keyClicks(f, ' plain')
        self.assertTrue(f.fullLine().endswith(r'\cite{key} plain'))
        self.assertFalse(f.markAt(f.textCursor().position()-1))
        f.changeHistory(set(f.tracking.groups()), False)
        self.assertEqual(f.fullLine(), r'A \cite{key} X plain')

    def test_whole_line_and_detached_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            pr = SimpleNamespace(base=Path(tmp), state=Path(tmp)/'.session')
            log = TrackedEdits(pr)
            f = self.field('가나다 🌐', track=log)
            log.active = True
            f.selectAll()
            QTest.keyClick(f, Qt.Key_Delete)
            text = '\\begin{document}\n\nText\n\\end{document}'
            log.flush(text)
            after = TrackedEdits(pr)
            blocks = after.attach(parse(text), text)
            self.assertEqual(blocks[0].line, 2)
            self.assertEqual(after.rows[2]['runs'][0][1], '가나다 🌐')
            changed = text.replace('\n\nText', '\nNew source\nText')
            after.attach(parse(changed), changed)
            self.assertFalse(after.rows)
            self.assertTrue(after.detached)
            after.forget(next(iter(after.groups())))
            self.assertFalse(after.groups())
            self.assertEqual(changed.splitlines()[1], 'New source')

    def test_tracking_can_start_with_escaped_punctuation_after_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            for i, start in enumerate(['%', '#', '$', '_', '&', '{', '}', '^', '~', '\\', '\n']):
                pr = SimpleNamespace(base=Path(tmp)/str(i), state=Path(tmp)/str(i)/'.session')
                log = TrackedEdits(pr)
                f = self.field('Original.', track=log)
                log.active = True
                f.selectAll()
                f.insertPlainText('  '+start+' New.')
                text = '\\begin{document}\n'+f.fullLine()+'\n\\end{document}'
                log.flush(text)
                fresh = TrackedEdits(pr)
                parts = fresh.attach(parse(text), text)
                self.assertFalse(fresh.detached, start)
                self.assertEqual(fresh.rows[2]['clean'], f.fullLine())
                self.assertFalse(parts[0].source)

    def test_conflicting_sidecar_and_unreadable_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            pr = SimpleNamespace(base=Path(tmp), state=Path(tmp)/'.session')
            log = TrackedEdits(pr)
            f = self.field('old', track=log)
            log.active = True
            f.insertPlainText(' update')
            (pr.base/NAME).write_text('unrelated content', 'utf8')
            with self.assertRaises(OSError):
                log.flush('\\begin{document}\nold update\n\\end{document}')
            self.assertEqual((pr.base/NAME).read_text('utf8'), 'unrelated content')
            self.assertTrue((pr.state/'pending-tracked-edits.json').exists())
            self.assertTrue(TrackedEdits(pr).error)
            log.preserve_external()
            log.flush('\\begin{document}\nold update\n\\end{document}')
            self.assertFalse(TrackedEdits(pr).error)
            backup = next(pr.state.glob('tracked-edits-external-*.json'))
            self.assertEqual(backup.read_text('utf8'), 'unrelated content')
