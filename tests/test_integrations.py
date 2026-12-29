"""No real MATLAB, Zotero installation, user profile, or network is accessed."""
import json
import os
from pathlib import Path
import plistlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'editor'))
import host
import localapps
import mac_desktop as mac
import zlibrary


class DesktopPrograms(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory(prefix='RS Mac 연동 ')
        self.addCleanup(workspace.cleanup)
        self.base = Path(workspace.name).resolve()
        self.apps = self.base/'Applications'
        self.apps.mkdir()

    def binary(self, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text('# Test fixture only\n', encoding='utf-8')
        target.chmod(0o755)
        return target

    def matlab(self, release='R2024b'):
        app = self.apps/('MATLAB_'+release+'.app')
        exe = self.binary(app/'bin/matlab')
        (app/'toolbox/matlab').mkdir(parents=True)
        return app, exe

    def zotero(self):
        app = self.apps/'Zotero.app'
        exe = self.binary(app/'Contents/MacOS/zotero')
        info = dict(CFBundleExecutable='zotero', CFBundleIdentifier='org.zotero.zotero',
                    CFBundleShortVersionString='7.0.0')
        (app/'Contents/Info.plist').write_bytes(plistlib.dumps(info))
        return app, exe

    def test_matlab_most_recent_and_manual(self):
        _, old = self.matlab('R2023a')
        app, exe = self.matlab('R2025b')
        self.assertEqual(next(mac.candidates('MATLAB', [self.apps])), app)
        self.assertEqual(mac.valid('MATLAB', app), exe)
        self.assertEqual(mac.valid('MATLAB', old), old)
        self.assertEqual(mac.version('MATLAB', exe), 'R2025b')
        (app/'toolbox/matlab').rmdir()
        self.assertIsNone(mac.valid('MATLAB', app))
        self.assertIsNone(mac.valid('MATLAB', self.binary(self.base/'matlab')))

    def test_mac_matlab_batch_command(self):
        app, exe = self.matlab()
        cmd = host.matlab_command(exe, self.base, "plot's.m", windows=False)
        self.assertNotIn('-wait', cmd)
        self.assertEqual(cmd[cmd.index('-sd')+1], str(self.base))
        self.assertIn("run('plot''s.m')", cmd[cmd.index('-batch')+1])
        self.assertIn('-wait', host.matlab_command(exe, self.base, 'Fig1.m', windows=True))

    def test_zotero_bundle_and_deep_link(self):
        app, exe = self.zotero()
        self.assertEqual(mac.valid('Zotero', app), exe)
        self.assertEqual(mac.valid('Zotero', exe), exe)
        self.assertEqual(mac.version('Zotero', exe), '7.0.0')
        url = 'zotero://select/library/items/ABCDEFGH'
        self.assertEqual(mac.zotero_launch(exe, url),
                         ('/usr/bin/open', ['-a', str(app), url], str(self.apps)))
        self.assertEqual(mac.zotero_launch(exe, 'https://example.invalid')[1], [str(app)])
        (app/'Contents/Info.plist').write_bytes(plistlib.dumps({'CFBundleExecutable': 'other'}))
        self.assertIsNone(mac.valid('Zotero', app))

    def test_persist_user_selection_without_launch(self):
        app, exe = self.matlab()
        config = self.base/'prefs'/'programs.json'
        with mock.patch.object(host, 'MAC', True), mock.patch.object(localapps, 'CONFIG', config), \
             mock.patch.dict(os.environ, {'RS_STUDIO_NO_MATLAB':'0','RS_STUDIO_NO_ZOTERO':'0'}):
            localapps.save_settings({'MATLAB': str(app), 'Zotero': 'off'})
            self.assertEqual(localapps.matlab_path(), exe)
            self.assertIsNone(localapps.zotero_path())
            self.assertEqual(localapps.preferences()['Zotero'], 'off')

    def test_missing_apps_do_not_read_any_profile(self):
        with mock.patch.dict(os.environ, {'RS_STUDIO_NO_MATLAB':'1','RS_STUDIO_NO_ZOTERO':'1'}), \
             mock.patch.object(zlibrary, 'apiread') as api, mock.patch.object(zlibrary, 'dbread') as db:
            self.assertIsNone(localapps.matlab_path())
            self.assertIsNone(zlibrary.fetch(self.base/'zotero.sqlite'))
            api.assert_not_called()
            db.assert_not_called()

    def test_custom_zotero_location(self):
        root = mac.profile_root(self.base)
        self.assertEqual(root, self.base/'Library/Application Support/Zotero')
        profile = root/'Profiles/abcd.default'
        profile.mkdir(parents=True)
        (root/'profiles.ini').write_text(
            '[Profile0]\nIsRelative=1\nPath=Profiles/abcd.default\nDefault=1\n', encoding='utf-8')
        custom = self.base/'연구 서재'
        (profile/'prefs.js').write_text('user_pref("extensions.zotero.useDataDir", true);\n'
            'user_pref("extensions.zotero.dataDir", '+json.dumps(str(custom))+');\n', encoding='utf-8')
        self.assertEqual(localapps.zotero_db(root), custom/'zotero.sqlite')

    def test_collection_citation_round_trip(self):
        def get(endpoint):
            if 'collections?' in endpoint:
                return [{'key':'TESTCOLL', 'data':{'name':'SampleLab'}}]
            return [{'key':'ABCDEFGH', 'data':{
                'itemType':'journalArticle', 'title':'Synthetic example', 'date':'2026',
                'creators':[{'creatorType':'author', 'lastName':'Example', 'firstName':'A'}],
                'publicationTitle':'Test', 'collections':['TESTCOLL']}}]
        library = zlibrary.apiread(get)
        self.assertEqual(library.selected, 'TESTCOLL')
        article, = library.group()
        text = (ROOT/'starter/paper/main.tex').read_text('utf-8')
        doc = zlibrary.Document(text, '')
        new, key, end = doc.insert(text.index('a citation.')+len('a citation'), entry=article)
        again, reused, _ = new.insert(end, entry=article)
        self.assertEqual(key, reused)
        self.assertEqual(again.cited, [key, key])
        self.assertEqual(len(again.refs), 1)
        self.assertIn(key, again.bitems)
        self.assertEqual(again.links[key], 'ABCDEFGH')


if __name__ == '__main__':
    unittest.main()
