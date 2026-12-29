"""Portable source inventory, platform metadata and reproducibility checks."""
import hashlib
import json
import os
from pathlib import Path
import plistlib
import shutil
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from io import BytesIO, StringIO, TextIOWrapper

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'editor')]
from tools import app_metadata,source_archive,package_app
from version import APP_NAME,VERSION,NATIVE_VERSION
from texbundle import prepare,verify_bundle,checksum


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)

    def test_multilingual_report_on_redirected_windows_streams(self):
        from run import save_report
        report={'name':'easy latex','languages':['English','日本語','简体中文','한국어'],
                'ja':'フォルダーを開く','ok':True}
        target=self.base/'reports'/'check.json'
        for encoding in ('cp949','cp932','gbk','cp1252','utf-8'):
            with self.subTest(encoding=encoding):
                raw=BytesIO()
                with TextIOWrapper(raw, encoding=encoding) as stream:
                    with redirect_stdout(stream):
                        save_report(target,report)
                    self.assertEqual(json.loads(raw.getvalue().decode(encoding)),report)
                text=target.read_text('utf-8')
                self.assertIn('フォルダーを開く',text)
                self.assertEqual(json.loads(text),report)

    def test_public_inventory(self):
        names=set(source_archive.file_list())
        files=[p for folder in ['editor','tests','tools'] for p in (ROOT/folder).glob('*.py')]
        for p in files:
            self.assertIn(p.relative_to(ROOT).as_posix(),names)
        self.assertEqual([n for n in sorted(names) if n.endswith('.pdf')],
                         ['starter/paper/Fig1.pdf','starter/plots/original/Fig1.pdf'])
        self.assertEqual([n for n in names if n.endswith('.csv')],['starter/plots/data/example.csv'])
        self.assertFalse(any(Path(n).suffix in {'.exe','.zip','.gz','.whl','.pyd','.sqlite','.key','.pem'} for n in names))
        for name in ('LICENSE','README.md','docs/MACOS.md','docs/PROJECTS.md','guide.md','macos/build.command'):
            self.assertIn(name,names)

    def test_public_archive_rebuild(self):
        with redirect_stdout(StringIO()):
            out=source_archive.package(self.base)
            with zipfile.ZipFile(out) as z:
                self.assertIsNone(z.testzip())
                self.assertTrue(z.getinfo('easy-latex/macos/build.command').external_attr>>16 & 0o111)
                self.assertNotIn(b'\r',z.read('easy-latex/macos/build.command'))
                self.assertIn(b'\r\n',z.read('easy-latex/windows/build.cmd'))
                z.extractall(self.base)
            copy=self.base/'easy-latex'
            (copy/'editor/local-draft.py').write_text('# not in the list','utf-8')
            (copy/'personal-notes.csv').write_text('data','utf-8')
            other=source_archive.package(self.base/'other',copy)
            self.assertEqual(out.read_bytes(),other.read_bytes())

    def test_version_and_native_targets(self):
        bundle=self.base/'easy latex.app'
        macinfo=bundle/'Contents/Info.plist'
        macinfo.parent.mkdir(parents=True)
        macinfo.write_bytes(plistlib.dumps({'CFBundleExecutable':APP_NAME,'CFBundlePackageType':'APPL'}))
        app_metadata.update_macos(bundle)
        props=plistlib.loads(macinfo.read_bytes())
        self.assertEqual(props['EasyLatexVersion'],VERSION)
        self.assertEqual(props['CFBundleDisplayName'],'easy latex')
        self.assertEqual(props['CFBundleDevelopmentRegion'],'en')
        self.assertEqual(props['CFBundleLocalizations'],['en','ja','zh-Hans','ko'])
        self.assertEqual(props['CFBundleShortVersionString'],NATIVE_VERSION)
        self.assertEqual(props['LSMinimumSystemVersion'],'13.0')
        meta=app_metadata.windows_version(self.base/'windows-version.txt')
        self.assertIn(VERSION,meta.read_text('utf8'))
        cmd=package_app.freeze_arguments(self.base,self.base/'d',self.base/'tectonic.exe','AMD64',False)
        self.assertEqual(cmd[cmd.index('--version-file')+1],meta)
        for key in ('arm64','x86_64'):
            mac=package_app.freeze_arguments(self.base,self.base/'d',self.base/'tectonic',key,True)
            self.assertEqual(mac[mac.index('--target-arch')+1],key)
            self.assertNotIn('--version-file',mac)
            self.assertIn(app_metadata.IDENTIFIER,mac)

    def test_qt_source_notices_cover_metadata_only_wheels(self):
        from tools.notices import qt_notices
        for package in ('PySide6-Essentials','shiboken6'):
            folder=self.base/package
            self.assertEqual(qt_notices(package,folder),3)
            for name in ('LGPLv3.txt','GPLv3.txt','Qt-GPL-exception-1.0.txt'):
                self.assertEqual((folder/'qt-source-licenses'/name).read_bytes(),(ROOT/'licenses'/name).read_bytes())
        self.assertEqual(qt_notices('other',self.base),0)

    def test_tex_seed_is_content_based(self):
        # Do not download, parse or execute actual TeX in this unit test.
        manifest=self.base/'test.json'
        bundle='a'*64
        raw=b'one test file'
        index=b'index'
        manifest.write_text(json.dumps({'bundle':bundle,'index':checksum(index),
                    'files':{'test.cls':[0,len(raw),checksum(raw)]}}),'utf8')
        work=self.base/'tex-downloads'/bundle
        work.mkdir(parents=True)
        data=work/'test.cls'
        data.write_bytes(raw)
        (work.parent/(bundle+'.index')).write_bytes(index)
        a=prepare(manifest,self.base/'a.zip')
        os.utime(data,(1672531200,1672531200))
        b=prepare(manifest,self.base/'b.zip')
        verify_bundle(manifest,a)
        self.assertEqual(a.read_bytes(),b.read_bytes())


if __name__=='__main__':unittest.main()
