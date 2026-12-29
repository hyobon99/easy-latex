"""Real PDF build, save, reopen and reject. Only the distributed sample is used."""
from pathlib import Path
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import io
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'editor'))
from PySide6.QtCore import Qt, QCoreApplication, QEvent
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
import host
from home import new_project
from notation import ORDER, SYMBOLS, ARGUMENTS, inline
from studio import Studio
from theme import STYLE
from tracked import NAME
from workspace import read_text
from project_io import project_files


@unittest.skipUnless(host.ENGINE.is_file(), 'Prepare Tectonic and its offline cache before integration testing')
class BodyWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.app.setStyle('Fusion')
        cls.app.setStyleSheet(STYLE)

    def build_finished(self, w):
        deadline = time.monotonic() + 150
        while time.monotonic() < deadline:
            self.app.processEvents()
            if (w.watch.isActive() and not w.busy and not w.dirty and not w.saveTimer.isActive()
                    and not w.buildTimer.isActive()):
                self.assertTrue(w.lastGood, w.warnText)
                return
            time.sleep(.02)
        self.fail('Timed out waiting for the PDF')

    def dispose(self, w):
        w.stopping = True
        w.bodyTools.shutdown()
        for timer in (w.buildTimer, w.saveTimer, w.watch, w.timeout):
            timer.stop()
        if w.busy:
            w.prog.kill()
            w.prog.waitForFinished(4000)
        w.lock.unlock()
        w.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_offline_math_autosave_reopen_and_clean_exports(self):
        with tempfile.TemporaryDirectory(prefix='RS editing ') as tmp, \
             patch.dict(os.environ, {'RS_STUDIO_NO_MATLAB':'1','RS_STUDIO_NO_ZOTERO':'1'}):
            path = new_project(Path(tmp)/'Article')
            main = path/'paper/main.tex'
            content = read_text(main)
            # This also catches missing physical fonts in the offline app.
            formulas = [inline(k, () if k in SYMBOLS else ('x',)*(len(ARGUMENTS[k])-1)) for k in ORDER]
            table = '\n\n'.join(' '.join(formulas[i:i+9]) for i in range(0, len(formulas), 9))
            content = content.replace(r'\end{document}', table+'\n'+r'\end{document}')
            main.write_text(content, 'utf8', newline='\n')
            w = Studio(path)
            try:
                w.show()
                w.activateWindow()
                self.build_finished(w)
                n = next(n for n, f in w.prose.fields.items() if f.fullLine().startswith('Edit this paragraph'))
                old = w.prose.fields[n].fullLine()
                self.assertFalse((path/NAME).exists())
                w.setView('visual', n)
                f = w.prose.fields[n]
                self.app.processEvents()
                QTest.keyClick(f, Qt.Key_Insert)
                self.assertTrue(w.bodyTools.track.active)
                w.bodyTools.reason.setText('Clarify observation')
                f.selectAll()
                QTest.keyClicks(f, r'Clean result 2 \times 3.')
                self.build_finished(w)
                self.assertEqual(f.fullLine(), r'Clean result 2 $\times$ 3.')
                self.assertIn(r'Clean result 2 $\times$ 3.', read_text(main))
                self.assertNotIn(old, read_text(main))
                self.assertIn('Clarify observation', read_text(path/NAME))
                output = ' '.join(page.get_text() for page in w.preview.doc)
                self.assertIn('Clean result 2', output)
                self.assertNotIn('Edit this paragraph', output)
                self.assertNotIn('Clarify observation', output)
                with zipfile.ZipFile(io.BytesIO(w.pr.source_zip())) as zipped:
                    self.assertNotIn(NAME, zipped.namelist())
                    self.assertNotIn(b'Clarify observation', zipped.read('main.tex'))
                self.assertIn(NAME, [str(name) for _, name in project_files(w.pr)])
                w.setView('source')
                self.assertFalse(w.bodyTools.isVisible())
                w.source.setPlainText(w.source.toPlainText().replace(r'\maketitle', '\\maketitle\n% shifted'))
                w.setView('visual', n+1)
                self.assertEqual(w.prose.fields[n+1].reasonAt(5), 'Clarify observation')
                self.build_finished(w)
            finally:
                self.dispose(w)

            w = Studio(path)
            try:
                self.build_finished(w)
                w.setView('visual', n+1)
                field = w.prose.fields[n+1]
                self.assertEqual(field.reasonAt(5), 'Clarify observation')
                self.assertFalse(w.bodyTools.track.active)
                w.bodyTools.apply(set(w.bodyTools.track.groups()), False)
                self.build_finished(w)
                self.assertEqual(field.fullLine(), old)
                self.assertIn(old, read_text(main))
                self.assertNotIn('Clarify observation', read_text(path/NAME))
            finally:
                self.dispose(w)
