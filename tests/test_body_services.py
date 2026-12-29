"""Service boundaries are tested with synthetic selections and local stubs only."""
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'editor'))
from PySide6.QtCore import Qt, QTimer, QCoreApplication, QEvent
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QLabel, QLineEdit, QMainWindow, QPlainTextEdit,
                               QVBoxLayout, QWidget)
import evidence
import host
import paper_reader
from editors import Visual
from home import new_project
from prose_tools import ProseTools, ChangeList
from theme import STYLE
import translation
from translation_ui import TranslationSettings
from workspace import Project
from zlibrary import Document, Entry, Library, project_document


class TranslationTests(unittest.TestCase):
    def test_wire_format(self):
        message = 'A measured difference < 4%.'
        token = 'unusable-test-only'
        response = {'data': {'translations': [{'translatedText':'측정 차이 < 4%.', 'detectedSourceLanguage':'en'}]}}
        with patch('translation.urllib.request.build_opener') as factory:
            factory.return_value.open.return_value = io.BytesIO(json.dumps(response).encode())
            self.assertEqual(translation.translate(message, 'ko', token), ('측정 차이 < 4%.', 'en'))
            self.assertTrue(any(isinstance(h, translation.NoRedirect) for h in factory.call_args.args))
            req = factory.return_value.open.call_args.args[0]
            self.assertEqual(req.get_method(), 'POST')
            self.assertEqual(req.full_url, 'https://translation.googleapis.com/language/translate/v2')
            self.assertEqual(req.get_header('X-goog-api-key'), token)
            self.assertNotIn(token, req.full_url)
            self.assertNotIn(token.encode(), req.data)
            self.assertEqual(json.loads(req.data), {'q':message,'format':'text','target':'ko'})

    def test_private_errors_and_limits(self):
        token = 'invalid-input-test'
        with patch('translation.urllib.request.build_opener') as factory:
            for text, target in (('', 'ko'), ('x'*5001, 'ko'), ('a', 'ko?query')):
                with self.assertRaises(translation.TranslationError):
                    translation.translate(text, target, token)
            factory.assert_not_called()
            for code in (400,403,429,503):
                factory.return_value.open.side_effect = HTTPError(
                    'https://invalid.example', code, token, {}, io.BytesIO(token.encode()))
                with self.assertRaises(translation.TranslationError) as msg:
                    translation.translate('example', 'ko', token)
                self.assertNotIn(token, str(msg.exception))
                self.assertIn(str(code), str(msg.exception))
            factory.return_value.open.side_effect = None
            factory.return_value.open.return_value = io.BytesIO(b'not json')
            with self.assertRaises(translation.TranslationError):
                translation.translate('x', 'ko', token)


class BodyServices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.app.setStyle('Fusion')
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        state = patch.object(host, 'STATE', root/'state')
        state.start()
        self.addCleanup(state.stop)
        w = self.w = QMainWindow()
        w.pr = Project(new_project(root/'Test'))
        w.source = QPlainTextEdit()
        self.source = '\n'.join([r'\begin{document}', r'First old sentence. Second sentence \cite{abc}.',
                                 r'\begin{thebibliography}{9}', r'\bibitem{abc} Example journal article.',
                                 r'\end{thebibliography}', r'\end{document}'])
        w.source.setPlainText(self.source)
        w.view = 'visual'
        w.stopping = False
        w.line = 2
        w.hint = QLabel()
        w.save = Mock()
        w.saveTimer = QTimer(w)
        w.saveTimer.setInterval(5000)
        w.saveTimer.setSingleShot(True)
        center = QWidget()
        box = QVBoxLayout(center)
        self.tools = t = ProseTools(w)
        w.bodyTools = t
        box.addWidget(t)
        w.prose = Visual()
        w.prose.tools = t
        box.addWidget(w.prose)
        w.setCentralWidget(center)
        w.prose.load(self.source, {'abc':'1'}, {})
        w.resize(720, 440)
        w.show()
        w.activateWindow()
        self.f = w.prose.fields[2]
        self.f.setFocus()
        self.app.processEvents()
        self.svc = t.translator
        self.reader = t.reader
        self.reader.offerLink = Mock()

    def tearDown(self):
        self.tools.shutdown()
        self.w.close()
        self.w.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def wait(self, test):
        deadline = time.monotonic() + 5
        while not test() and time.monotonic() < deadline:
            self.app.processEvents()
            QTest.qWait(12)
        self.assertTrue(test())

    def point(self, n):
        c = self.f.textCursor()
        c.setPosition(n)
        return self.f.cursorRect(c).center()

    def drag(self, a, b):
        view = self.f.viewport()
        QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, self.point(a))
        QTest.mouseMove(view, self.point(b), 5)
        QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, self.point(b))
        self.app.processEvents()

    def test_drag_translation_is_opt_in_clean_cached_and_cancellable(self):
        f, s = self.f, self.svc
        self.tools.toggle()
        c = f.textCursor()
        c.setPosition(6)
        c.setPosition(9, QTextCursor.KeepAnchor)
        f.setTextCursor(c)
        QTest.keyClicks(f, 'new')
        end = f.toPlainText().index('.')+1
        with patch('translation.translate', return_value=('첫 문장.','en')) as api:
            self.drag(0, end)
            self.assertIsNone(s.pending)
            api.assert_not_called()
            s.setOptions('ko', 'test-token')
            self.drag(0, end)
            QTest.keyClick(f, Qt.Key_Right)
            self.assertFalse(s.wait.isActive())
            api.assert_not_called()
            self.drag(0, end)
            self.wait(lambda: s.card.text.toPlainText() == '첫 문장.')
            api.assert_called_once_with('First new sentence.', 'ko', 'test-token')
            self.assertEqual(f.fullLine(), r'First new sentence. Second sentence \cite{abc}.')
            self.drag(0, end)
            self.wait(lambda: s.card.isVisible())
            self.assertEqual(api.call_count, 1)
            QTest.keyClick(f, Qt.Key_Escape)
            self.assertFalse(s.visible())
            s.setOptions('ko', '')
            self.assertFalse(s.key or s.cache)
            self.assertNotIn('test-token', json.dumps(self.tools.track.record(f.fullLine())))

    def test_late_result_does_not_replace_new_selection(self):
        lock = threading.Event()
        def reply(text, code, token):
            lock.wait(3)
            return text.upper(), 'en'
        with patch('translation.translate', side_effect=reply):
            self.svc.setOptions('ko', 'test-token')
            self.drag(0, 5)
            self.wait(lambda:self.svc.working)
            self.drag(6, 9)
            lock.set()
            self.wait(lambda:self.svc.card.text.toPlainText() == 'OLD')
            self.assertNotIn('FIRST', self.svc.card.text.toPlainText())
            self.assertEqual(len(self.svc.cache), 1)

    def test_settings_default_and_custom_language(self):
        d = TranslationSettings(self.w, self.svc)
        self.assertEqual(d.token.echoMode(), QLineEdit.Password)
        self.assertFalse(self.svc.enabled)
        self.assertEqual(d.target.currentData(), 'ko')
        d.target.setEditText('nl')
        d.token.setText('test-token')
        d.enable()
        self.assertEqual(d.options, ('nl', 'test-token'))
        d.deleteLater()

    def test_exact_match_and_native_launch_arguments(self):
        doc = Document(self.source, '', {'abc':'ABCD1234'})
        item = Entry(zk='ABCD1234', pdf='EFGH1234', title='Example journal article.')
        lib = Library([item], {}, 'sample')
        self.assertEqual(paper_reader.resolve(doc, 'abc', lib), item)
        self.assertIsNone(paper_reader.resolve(doc, 'unknown', lib))
        with patch.object(paper_reader.host, 'MAC', False), patch('paper_reader.QProcess.startDetached',
                                                                  return_value=(True, 1)) as launch:
            executable = Path('Zotero/Zotero.exe')
            self.assertTrue(paper_reader.launch_zotero(executable, item.pdfurl))
            launch.assert_called_once_with(str(executable), ['-url','zotero://open-pdf/library/items/EFGH1234'],
                                           str(executable.parent))
            self.assertFalse(paper_reader.launch_zotero(executable, 'https://example.org/'))
            self.assertFalse(paper_reader.launch_zotero(executable, item.pdfurl+'?redirect=1'))
            self.assertEqual(launch.call_count, 1)

    def test_single_click_opens_only_the_matched_paper(self):
        item = Entry(zk='ABCD1234', pdf='EFGH1234', citekey='abc')
        pos = next(i for i, _, tex in self.f.fragments() if tex)
        at = (self.point(pos) + self.point(pos+1)) * .5
        self.assertEqual(self.f.atPoint(at)[1], r'\cite{abc}')
        with patch('paper_reader.localapps.zotero_path', return_value=Path('Zotero.exe')), \
             patch('paper_reader.fetch', return_value=Library([item], {}, 'sample')), \
             patch('paper_reader.launch_zotero', return_value=True) as launch:
            QTest.mouseClick(self.f.viewport(), Qt.LeftButton, Qt.NoModifier, at)
            self.wait(lambda: launch.called)
            launch.assert_called_once_with(Path('Zotero.exe'), item.pdfurl)
            self.reader.offerLink.assert_not_called()
            with patch.object(self.f, 'editAtom') as edit:
                QTest.mouseDClick(self.f.viewport(), Qt.LeftButton, Qt.NoModifier, at)
                edit.assert_called_once_with(pos, r'\cite{abc}')
                self.assertFalse(self.f._clickTimer.isActive())
                self.assertEqual(launch.call_count, 1)

    def test_separate_pdf_and_missing_item_without_zotero(self):
        with patch('paper_reader.localapps.zotero_path', return_value=None), \
             patch('paper_reader.fetch') as fetch:
            self.reader.open(['abc'], True, self.point(0))
            self.reader.offerLink.assert_called_once()
            fetch.assert_not_called()
            evidence.remember(self.w.pr, 'abc', self.w.pr.paper/'Fig1.pdf')
            self.reader.open(['abc'], True, self.point(0))
            window = next(iter(self.reader.windows.values()))
            self.assertTrue(window.isVisible())
            self.assertEqual(len(window.pdf.doc), 1)
            self.assertFalse(window.isModal())
            self.assertTrue(self.w.isVisible())

    def test_citation_and_existing_tracking_survive_library_rewrite(self):
        f, t = self.f, self.tools
        t.toggle()
        t.reason.setText('Shorter claim')
        f.moveCursor(QTextCursor.Start)
        QTest.keyClicks(f, 'New ')
        self.w.source.setPlainText(self.source.replace('First old', 'New First old'))
        before = self.w.source.toPlainText()
        doc = project_document(self.w.pr, before)
        changed, _, caret = doc.insert(before.index('First old') + 5, 'abc')
        t.captureCitation(before, changed.text, caret)
        self.w.prose.load(changed.text, {'abc':'1'}, {})
        self.assertFalse(t.track.detached)
        self.assertEqual(len(t.track.groups()), 2)
        ins = next(k for k, val in t.track.groups().items() if 'cite' in val['+'])
        panel = ChangeList(t, ins)
        panel.changeReason('Source added')
        self.assertEqual(t.track.marks[ins]['reason'], 'Source added')
        from PySide6.QtGui import QColor
        with patch('prose_tools.QColorDialog.getColor', return_value=QColor('#1122aa')):
            panel.recolor()
        self.assertNotIn(ins, t.track.groups())
        self.assertTrue(any(t.track.marks[k]['color'] == '#1122aa' for k in t.track.groups()))
        panel.one(False)
        self.assertEqual(self.w.prose.fields[2].fullLine(), before.splitlines()[1])
        self.assertEqual(len(t.track.groups()), 1)
        panel.reject()
        panel.deleteLater()
