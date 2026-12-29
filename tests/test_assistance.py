"""The assistant is inert without an explicit user action. No model is needed for CI."""
import io
import json
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'editor'))
from i18n import tr
import assistance as ai
from home import new_project
from workspace import Project,read_text
from provenance import store


class Assistance(unittest.TestCase):
    def test_selected_only_not_project(self):
        phrase=r'See \cite{source} at 7 Hz.'
        body=ai.payload(ai.DEFAULT,'demo','proof',phrase)
        self.assertFalse(body['stream'])
        self.assertIn('7 Hz',body['prompt'])
        self.assertNotIn('main.tex',json.dumps(body))
        self.assertNotIn('token',body)
        with self.assertRaises(ValueError):ai.payload(ai.DEFAULT,'demo','claim',phrase)
        with self.assertRaises(ValueError):ai.payload(ai.DEFAULT,'demo','Python','print(1)')

    def test_only_local_plain_http_and_no_redirect(self):
        for endpoint in ('http://example.invalid/api/generate','file:///api/generate',
                         'https://secret@example.invalid/api/generate','http://localhost:8/api/generate?k=example',
                         'http://localhost:8/other'):
            with self.assertRaises(ValueError):ai.checked_endpoint(endpoint)
        with self.assertRaises(ValueError):ai.run('https://example.invalid/v1/chat/completions',{})
        self.assertTrue(ai.checked_endpoint('http://[::1]:8080/v1/chat/completions')[1])
        self.assertIsNone(ai.NoRedirect().redirect_request('anything'))

    def test_both_response_formats(self):
        messages=[]
        for endpoint,data in [(ai.DEFAULT,{'response':'test'}),('http://127.0.0.1:8080/v1/chat/completions',
                 {'choices':[{'message':{'content':'test'}}]})]:
            class Opener:
                def open(self,req,timeout=None):
                    messages.append(req.data)
                    return io.BytesIO(json.dumps(data).encode())
            with patch('urllib.request.build_opener',return_value=Opener()):
                payload=ai.payload(endpoint,'demo','ko','Example')
                self.assertEqual(ai.run(endpoint,payload,'synthetic-value'),'test')
        self.assertNotIn(b'synthetic-value',b''.join(messages))

    def test_numeric_and_reference_guard(self):
        self.assertFalse(ai.changes('This was 15 Hz.','The value was 15 Hz.'))
        self.assertTrue(ai.changes('5 Hz','15 Hz'))
        self.assertTrue(ai.changes('60Hz','30Hz'))
        self.assertTrue(ai.changes('4.25e-4mm','4.25e-2mm'))
        self.assertTrue(ai.changes(r'\ref{a}',r'\ref{b}'))
        self.assertTrue(ai.changes(r'$x$',r'$y$'))
        self.assertTrue(ai.changes(r'\RSvalue{A}',r'\RSvalue{B}'))

    def test_terminology_and_units(self):
        terms=ai.parse_terms('high speed = high-speed | highspeed')
        with tempfile.TemporaryDirectory() as folder:
            pr=Project(new_project(Path(folder)/'Demo'))
            store(pr.base/'lab.json',{'terms':terms})
            findings=ai.checks(pr,'The the highspeed test at 110Hz.')
            self.assertEqual({r[0] for r in findings},{tr('Terminology'),tr('Unit'),tr('Repetition')})


if __name__=='__main__':unittest.main()
