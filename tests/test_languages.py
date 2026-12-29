"""Regression tests for offline localization and pre-rename manuscripts."""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'editor'))
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QMainWindow, QPlainTextEdit
import host
import i18n
import metrics
from evidence import ASSESSMENTS, assessment_label
from evidence_ui import Evidence
from home import Home, new_project
from language_ui import configure_qt
from notation import TITLES
from revision_ui import ReviewForm, Revisions
from revisions import STATUS, make_review, review_label
from studio import Studio
from verification import display_languages
from workspace import Project


def literal_sources():
    """Include bound labels as well as calls that translate immediately."""
    sources = set()
    for path in [ROOT / 'run.py', *sorted((ROOT / 'editor').glob('*.py'))]:
        tree = ast.parse(path.read_text('utf-8'))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = ast.unparse(node.func)
            params = []
            if fn in ('tr', 'self.statusText', 'self.ui.button') or (path.stem == 'desk' and fn == 'add'):
                params.extend(node.args[:1])
            if fn in ('self.ui.action', 'self.ui.bind'):
                params.extend(node.args[1:2])
            if fn == 'self.ui.button':
                params.extend(node.args[4:5])
                params.extend(k.value for k in node.keywords if k.arg == 'tip')
            for param in params:
                for option in ([param.body, param.orelse] if isinstance(param, ast.IfExp) else [param]):
                    if isinstance(option, ast.Constant) and isinstance(option.value, str):
                        if re.search('[A-Za-z]', option.value):
                            sources.add(option.value)
    return sources


class Languages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.app.setStyle('Fusion')

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.enterContext(patch.object(host, 'STATE', self.base / 'prefs'))
        self.enterContext(patch.dict(os.environ, {'RS_STUDIO_NO_MATLAB':'1', 'RS_STUDIO_NO_ZOTERO':'1'}))
        self.previous = i18n.language()
        i18n.set_language('en', persist=False)
        configure_qt(self.app)

    def tearDown(self):
        i18n.set_language(self.previous, persist=False)
        configure_qt(self.app)
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_explicit_english_default_and_invalid_preferences(self):
        file = i18n.preference_path()
        self.assertEqual(i18n.DEFAULT, 'en')
        self.assertEqual(i18n.saved_language(), 'en')
        self.assertFalse(file.exists())
        file.parent.mkdir(exist_ok=True)
        for raw in (b'invalid', b'[]', b'{"language":"fr"}', b'{"language":[]}', b'\xff'):
            file.write_bytes(raw)
            self.assertEqual(i18n.saved_language(), 'en')
        with self.assertRaises(ValueError):
            i18n.set_language('../invalid')
        self.assertEqual(i18n.language(), 'en')
        self.assertEqual(file.read_bytes(), b'\xff')

    def test_catalogues_and_substitutions(self):
        expected = literal_sources()
        all_sources = set(i18n.catalogue('ko'))
        self.assertGreater(len(all_sources), 1400)
        self.assertFalse(expected - all_sources)
        for code in ('ko', 'ja', 'zh-CN'):
            messages = i18n.catalogue(code)
            self.assertEqual(set(messages), all_sources)
            i18n.set_language(code, persist=False)
            for source, text in messages.items():
                self.assertTrue(text.strip(), source)
                self.assertEqual(sorted(re.findall(r'\{\w+\}', source)),
                                 sorted(re.findall(r'\{\w+\}', text)), (code, source))
                self.assertNotRegex(source, '[가-힣]')
                if code != 'ko':
                    self.assertNotRegex(text, '[가-힣]')
                tokens = re.findall(r'\{(\d+)\}', source)
                if tokens:
                    args = ['ARG' + i for i in sorted(set(tokens))]
                    self.assertEqual(i18n.tr(source, *args), text.format(*args))
                    for arg in args:
                        self.assertIn(arg, i18n.tr(source, *args))
        self.assertFalse(i18n.preference_path().exists())

    def test_offline_guides_and_qt_buttons(self):
        self.assertEqual(set(display_languages(self.app)), {'en', 'ja', 'zh-CN', 'ko'})
        self.assertEqual(i18n.language(), 'en')
        self.assertFalse(i18n.preference_path().exists())

    def test_start_screen_persists_selection_and_reverts_on_write_error(self):
        home = Home()
        self.addCleanup(home.deleteLater)
        self.assertEqual(home.folderBtn.text(), 'Open folder')
        self.assertEqual([a.text() for a in home.languageButton.menu().actions()],
                         ['English','日本語','简体中文','한국어'])
        for code, text in [('ja','フォルダーを開く'), ('zh-CN','打开文件夹'), ('ko','폴더 열기'), ('en','Open folder')]:
            choice = next(a for a in home.languageButton.menu().actions() if a.data() == code)
            choice.trigger()
            self.app.processEvents()
            self.assertEqual(home.folderBtn.text(), text)
            self.assertEqual(i18n.saved_language(), code)
            self.assertEqual(json.loads(i18n.preference_path().read_text('utf-8')), {'language':code})
        with patch('workspace.atomic', side_effect=OSError('readonly')), patch('language_ui.QMessageBox.warning') as warning:
            home.languageButton.menu().actions()[1].trigger()
            warning.assert_called_once()
        self.assertTrue(home.languageButton.menu().actions()[0].isChecked())
        self.assertEqual(i18n.saved_language(), 'en')
        self.assertEqual(i18n.language(), 'en')
        home.reject()

    def test_review_and_evidence_keep_legacy_ids(self):
        project = Project(new_project(self.base / 'Study'))
        studio = QMainWindow()
        self.addCleanup(studio.deleteLater)
        studio.pr = project
        studio.line = 1
        text = project.main.read_text('utf-8-sig')
        studio.source = QPlainTextEdit(text, studio)
        row = make_review(text, 'Reviewer', '', 1, 'Question', 'Answer', '완료')
        for code in i18n.LANGUAGES:
            i18n.set_language(code, persist=False)
            panel = Revisions(studio)
            dialog = ReviewForm(panel, row)
            self.assertEqual(dialog.status.currentData(), '완료')
            self.assertEqual(dialog.status.currentText(), review_label('완료'))
            self.assertEqual([dialog.status.itemData(i) for i in range(dialog.status.count())], list(STATUS))
            dialog.accept()
            self.assertEqual(dialog.saved['status'], '완료')
            panel.reject()
            panel.deleteLater()
            panel = Evidence(studio)
            self.assertEqual([panel.status.itemData(i) for i in range(panel.status.count())], list(ASSESSMENTS))
            self.assertEqual(panel.status.itemText(1), assessment_label('직접 지지'))
            panel.reject()
            panel.deleteLater()

    def test_pre_rename_value_file_updates_after_approval(self):
        project = Project(new_project(self.base / 'Values'))
        records = {'Peak': {'value':'1.25'}}
        old = metrics.macro_source(records).decode().replace('easy latex', 'RS Studio')
        path = project.paper / 'rs-values.tex'
        path.write_text(old, encoding='utf-8')
        project.load()
        metrics.save_metrics(project, records, project.main.read_text('utf-8-sig'))
        self.assertTrue(path.read_text('utf-8').startswith(metrics.HEADER))
        self.assertIn(r'\csname RSresultPeak\endcsname{1.25}', path.read_text('utf-8'))

    @unittest.skipUnless(host.ENGINE.is_file(), 'Build with the bundled TeX engine')
    def test_live_switch_keeps_the_document_selection_undo_and_translator(self):
        self.enterContext(patch.object(host, 'CACHE', self.base / 'cache'))
        project = new_project(self.base / 'Example')
        editor = Studio(project)
        try:
            # This is a UI test. The live compilation tests exercise the engine separately.
            editor.buildTimer.stop()
            editor.watch.stop()
            editor.setView('source', 3)
            original = editor.source.toPlainText()
            cursor = editor.source.textCursor()
            cursor.movePosition(QTextCursor.End)
            cursor.insertText('\n% Language · 日本語 · 简体中文 · 한국어')
            cursor.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor, 3)
            editor.source.setTextCursor(cursor)
            before = editor.source.toPlainText()
            editor.bodyTools.translator.target = 'de'
            for code, label in [('ja','掛け算'), ('ko','곱하기'), ('zh-CN','乘号'), ('en','Multiply')]:
                next(a for a in editor.languageMenu.actions() if a.data() == code).trigger()
                self.assertEqual(editor.source.toPlainText(), before)
                self.assertEqual(editor.source.textCursor().selectedText(), '한국어')
                self.assertTrue(editor.source.document().isUndoAvailable())
                self.assertEqual(TITLES['times'], label)
                self.assertEqual(editor.pBtn.text(), i18n.tr('Visual'))
                self.assertEqual(editor.bodyTools.translator.target, 'de')
                self.assertFalse(editor.bodyTools.translator.enabled)
                self.assertEqual(i18n.saved_language(), code)
            editor.source.undo()
            self.assertEqual(editor.source.toPlainText(), original)
            editor.setView('visual')
            field = next(f for f in editor.prose.fields.values() if f.toPlainText())
            field.selectAll()
            selected = field.textCursor().selectedText()
            editor.languageButton.menu().actions()[1].trigger()
            self.assertEqual(field.textCursor().selectedText(), selected)
            self.assertEqual(editor.source.toPlainText(), original)
            self.assertEqual(editor.bodyTools.mathButton.text(), '∑  数式')
        finally:
            editor.stopping = True
            for timer in (editor.watch, editor.saveTimer, editor.buildTimer, editor.timeout):
                timer.stop()
            if editor.busy:
                editor.prog.kill()
                editor.prog.waitForFinished(4000)
            editor.bodyTools.shutdown()
            editor.lock.unlock()
            editor.deleteLater()


if __name__ == '__main__':
    unittest.main()
