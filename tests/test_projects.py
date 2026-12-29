"""Offline, isolated tests of project IO, resources, and the staged plot runner."""
from __future__ import annotations
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'editor'), str(ROOT/'tools'), str(ROOT)]
import host
import prepare_tectonic as native
import run
from figtools import Artwork, DEFAULTS
from home import import_zip, new_project, project_root
from workspace import Project
from tools.package_app import freeze_arguments


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='한글 RS project ')
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()

    def test_create_and_find(self):
        project = new_project(self.dir/'Example')
        self.assertEqual(project_root(project/'paper/main.tex'), project)
        self.assertEqual(project_root(project/'plots'), project)
        with self.assertRaises(ValueError):
            new_project(project)
        self.assertFalse((project/'.session').exists())

    def test_import_zip_ignores_state_and_does_not_execute(self):
        archive = self.dir/'Project.zip'
        with zipfile.ZipFile(archive, 'w') as z:
            z.writestr('folder/paper/main.tex', 'Test')
            z.writestr('folder/.session/old.log', 'skip')
            z.writestr('folder/plots/Python/Fig1.py', 'raise RuntimeError("do not run")')
            z.writestr('folder/plots/Python/other.exe', 'skip')
        folder = import_zip(archive, self.dir)
        self.assertTrue((folder/'plots/Python/Fig1.py').is_file())
        self.assertFalse((folder/'.session').exists())
        self.assertFalse((folder/'plots/Python/other.exe').exists())
        self.assertNotEqual(folder, import_zip(archive, self.dir))

    def test_rejects_parent_and_reserved_names(self):
        for bad in ('../outside', 'plots/../../outside', 'paper/a:b', 'plots/CON.txt',
                    'plots\\..\\..\\outside', '/outside', 'plots/ending.'):
            with self.subTest(name=bad):
                archive = self.dir/'Unsafe.zip'
                with zipfile.ZipFile(archive, 'w') as z:
                    z.writestr('paper/main.tex', 'test')
                    z.writestr(bad, 'must not be extracted')
                with self.assertRaises(ValueError):
                    import_zip(archive, self.dir)
                self.assertFalse((self.dir/'outside').exists())

    def test_staged_plot_reentry_and_optional_matlab(self):
        pr = Project(new_project(self.dir/'Example'))
        art = Artwork(pr, 'Fig1')
        with mock.patch.dict(os.environ, {'RS_STUDIO_NO_MATLAB':'1'}):
            with self.assertRaises(RuntimeError):
                art.stage('MATLAB', art.script('MATLAB'), DEFAULTS)
        path, args, env = art.stage('Python', art.script('Python'), DEFAULTS)
        self.assertIn('--render-plot', args)
        self.assertEqual(Path(args[-1]), path/'Fig1.py')
        self.assertEqual(Path(env['RS_FIG_STYLE']), path/'style.json')
        self.assertEqual(Path(env['RS_FIG_DATA']), pr.base/'plots/data')
        self.assertFalse((path/'Fig1.pdf').exists())
        with mock.patch.object(host, 'FROZEN', True):
            self.assertEqual(host.plot_command(path/'Fig1.py'),
                             [sys.executable, '--render-plot', str(path/'Fig1.py')])
            self.assertEqual(host.reentry_env()['PYINSTALLER_RESET_ENVIRONMENT'], '1')
        with self.assertRaises(ValueError):
            run.plot_worker(art.paths['Python'])

    def test_cache_seed_and_reuse(self):
        seed = host.seed_location()
        self.assertEqual(hashlib.sha256(seed.read_bytes()).hexdigest(),
                         seed.with_suffix('.sha256').read_text('ascii').strip())
        with mock.patch.object(host, 'CACHE', self.dir/'cache'):
            cache = host.seed_cache()
            self.assertTrue((cache/'bundles/data').is_dir())
            self.assertTrue((cache/'.ready').is_file())
            self.assertFalse(list(cache.rglob('*.fmt')))
            self.assertEqual(cache, host.seed_cache())

    def test_macos_assets_match_architecture(self):
        self.assertEqual(set(native.ASSETS), {'arm64', 'x86_64','windows-x64'})
        for key, name in [('arm64','aarch64'), ('x86_64','x86_64')]:
            info = native.ASSETS[key]
            self.assertIn(name+'-apple-darwin', info['filename'])
            self.assertTrue(info['url'].endswith('/'+info['filename']))
            self.assertRegex(info['sha256'], r'^[0-9a-f]{64}$')
            broken = self.dir/info['filename']
            broken.write_bytes(b'not valid')
            with self.assertRaises(ValueError):
                native.read_executable(broken, key)
            cmd = list(map(str, freeze_arguments(self.dir, self.dir/'out',
                                                  self.dir/'tectonic', key, True)))
            self.assertEqual(cmd[cmd.index('--target-arch')+1], key)
            self.assertTrue(any('tex-seed-v33.zip' in arg for arg in cmd))
            self.assertFalse(any('windows-fonts' in arg for arg in cmd))
            self.assertFalse(any('paper/main.tex' in arg.replace(chr(92),'/') for arg in cmd))

    def test_release_requirements_are_pinned(self):
        lock = (ROOT/'macos/requirements.lock').read_text('utf-8').replace('\\\n', ' ')
        packages = {}
        for line in lock.splitlines():
            if not line.strip() or line.startswith('#'):
                continue
            item, *hashes = line.split()
            self.assertIn('==', item)
            packages[item.lower()] = len(hashes)
            self.assertTrue(hashes)
            for value in hashes:
                self.assertRegex(value, r'^--hash=sha256:[0-9a-f]{64}$')
        for line in (ROOT/'requirements.txt').read_text('utf-8-sig').splitlines():
            if line.strip() and not line.startswith('#'):
                self.assertIn(line.lower(), packages)


if __name__ == '__main__':
    unittest.main()
