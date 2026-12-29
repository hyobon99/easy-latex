"""Exercise real Qt autosave and the TeX process with a disposable project."""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'editor'))
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QCoreApplication, QEvent
import host
from home import new_project
from studio import Studio
from theme import STYLE
from figure_ui import FigureDialog
from library_ui import References
from zlibrary import Document


@unittest.skipUnless(host.ENGINE.is_file(), 'Run macos/build.command to prepare Tectonic')
class EditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.app.setStyle('Fusion')
        cls.app.setStyleSheet(STYLE)

    def wait_for_compile(self, editor):
        until = time.monotonic() + 140
        while time.monotonic() < until:
            self.app.processEvents()
            if (editor.watch.isActive() and not editor.busy and not editor.dirty
                    and not editor.saveTimer.isActive() and not editor.buildTimer.isActive()):
                if not editor.lastGood:
                    self.fail('LaTeX failed. ' + editor.warnText[:300])
                return
            time.sleep(0.02)
        self.fail('No PDF arrived within the time limit.')

    def test_live_editor(self):
        with tempfile.TemporaryDirectory(prefix='RS 원고 ') as tmp, \
             patch.dict(os.environ, {'RS_STUDIO_NO_MATLAB':'1','RS_STUDIO_NO_ZOTERO':'1'}), \
             patch.object(host, 'CACHE', Path(tmp)/'cache'):
            project = new_project(Path(tmp)/'예제 project')
            editor = Studio(project)
            try:
                self.wait_for_compile(editor)
                before = editor.pr.pdf.read_bytes()
                editor.setView('source')
                original = editor.source.toPlainText()
                marker = 'Live preview works'
                updated = original.replace('Edit this paragraph', marker + '. 한국어 시험')
                self.assertNotEqual(original, updated)
                editor.source.setPlainText(updated)
                self.wait_for_compile(editor)
                self.assertNotEqual(before, editor.pr.pdf.read_bytes())
                self.assertIn(marker, editor.pr.main.read_text('utf-8-sig'))
                self.assertIn(marker, ' '.join(p.get_text() for p in editor.preview.doc))
                editor.setView('visual')
                self.assertTrue(editor.prose.fields)
                fig = FigureDialog(editor, 'Fig1')
                self.assertEqual(fig.engine.currentData(), 'Python')
                self.assertIsNone(fig.matlab)
                fig.reject()
                refs = References(editor, Document(updated, ''))
                self.assertIsNone(refs.zotero)
                self.assertFalse(refs.busy)
                refs.reject()
            finally:
                editor.stopping = True
                editor.buildTimer.stop()
                editor.saveTimer.stop()
                editor.watch.stop()
                editor.timeout.stop()
                if editor.busy:
                    editor.prog.kill()
                    editor.prog.waitForFinished(4000)
                editor.lock.unlock()
                editor.deleteLater()
                QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


if __name__ == '__main__':
    unittest.main()
