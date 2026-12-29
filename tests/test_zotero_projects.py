"""Offline tests. Never access a desktop profile, user library or network."""
from __future__ import annotations

from contextlib import closing
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'editor'))
from project_io import file_hash
from zotero_projects import (LINK, current_link, local_match, needs_reminder,
                             prepare, restore, send)
from zotero_store import (Destination, Library, Store, Version, ZoteroError,
                          _path, _preferences, is_project, read_library)


class LocalCopies(Store):
    def __init__(self, base):
        super().__init__(base / 'offline' / 'sample.sqlite', 23119, {})
        self.records = []
        self.target = Destination(1, 7, 'Tests', '9.0')

    def destination(self, library):
        return self.target

    def library(self):
        return Library(1, tuple(reversed(self.records)))

    def save(self, path, entry, target, expected):
        if target != self.target or {v.uid for v in self.library().revisions(entry.project)} != expected:
            raise ZoteroError('Stale review')
        copy = self.db.parent / (entry.uid + '.zip')
        copy.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(path, copy)
        row = replace(entry, document='PPPP2345', attachment='AAAA6789', path=copy)
        self.records.append(row)
        return row


class ProjectVersions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='transfer ')
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.project = self.work / '稿件 실험'
        self.scratch = self.work / 'stage'
        self.scratch.mkdir()
        self.store = LocalCopies(self.work)
        self.data = {
            'paper/main.tex': r'\documentclass{article}\begin{document}A\end{document}',
            'paper/library.bib': '@article{A, title={Data}}',
            'paper/그림.png': 'preview',
            'plots/data/test.csv': 'time,x\n0,2\n',
            'plots/Python/result.py': 'raise RuntimeError("Do not run")',
            'plots/MATLAB/Fig1.m': 'error("Do not run")',
            'rsstudio.json': '{"version": 3}',
            'links.json': '{"A":"BBBBAAAA"}',
            'team/notes.md': 'Follow up',
            'tracked-edits.json': '{"reason":"Recheck figure"}',
            'results.json': '{"values":[]}',
        }
        for name, text in self.data.items():
            self.add(name, text)

    def add(self, name, text, folder=None):
        path = (folder or self.project) / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text, 'utf-8')
        return path

    def review(self, folder=None):
        return prepare(self.store, folder or self.project, self.scratch)

    def publish(self, folder=None, **kwargs):
        return send(self.store, self.review(folder), **kwargs)

    def test_copy_is_editable_portable_and_keeps_machine_settings_private(self):
        for name in ('.session/trust.json', '.session/recovery.draft', 'paper/main.pdf',
                     'plots/data/private.token', 'plots/data/.env', 'plots/data/credentials.json',
                     'plots/data/client_secret-key.json', 'plots/data/job.log', 'plots/inbox/new.m',
                     'plots/data/db.sqlite', 'plots/data/install.exe', 'plots/data/key.pem'):
            self.add(name, 'private')
        p = self.review()
        self.assertEqual(set(p.files), set(self.data))
        with zipfile.ZipFile(p.path) as z:
            self.assertEqual(set(z.namelist()), set(self.data) | {'rs-manifest.json'})
            self.assertNotIn(str(self.work), z.read('rs-manifest.json').decode('utf-8'))
        self.assertEqual(self.store.records, [])
        v = send(self.store, p)
        first = restore(self.store, v, self.work)
        second = restore(self.store, v, self.work)
        self.assertEqual(len({self.project, first, second}), 3)
        self.assertFalse((first/'.session/trust.json').exists())
        self.assertEqual(local_match([first, second], v), first)
        for name in self.data:
            self.assertEqual((first/name).read_bytes(), (self.project/name).read_bytes())
        self.assertFalse(needs_reminder(first))
        self.add('paper/main.tex', 'New revision', first)
        self.assertTrue(needs_reminder(first))
        v2 = self.publish(first)
        self.assertEqual((v2.project, v2.number, v2.parent), (v.project, 2, v.uid))
        self.assertFalse(needs_reminder(first))
        self.assertEqual(local_match([first, second], v), second)
        self.assertNotEqual((self.project/'paper/main.tex').read_bytes(), (first/'paper/main.tex').read_bytes())

    def test_nested_example_does_not_replace_the_main_document(self):
        self.add('paper/examples/paper/main.tex', r'\documentclass{book}')
        v = self.publish()
        clone = restore(self.store, v, self.work)
        self.assertEqual((clone/'paper/main.tex').read_text('utf-8'), self.data['paper/main.tex'])
        self.assertTrue((clone/'paper/examples/paper/main.tex').is_file())

    def test_unchanged_version_can_disable_close_prompt_without_new_attachment(self):
        first = self.publish()
        self.assertEqual(self.publish(remind=False), first)
        self.assertEqual(self.store.records, [first])
        self.add('paper/main.tex', 'new edits')
        self.assertFalse(needs_reminder(self.project))
        self.assertFalse(current_link(self.project).remind)

    def test_cannot_send_changed_bytes_even_if_timestamp_and_size_match(self):
        p = self.review()
        name = self.project/'paper/main.tex'
        before = name.stat()
        name.write_bytes(b'z'*before.st_size)
        os.utime(name, ns=(before.st_atime_ns, before.st_mtime_ns))
        with self.assertRaises(ZoteroError):
            send(self.store, p)
        self.assertFalse(self.store.records)
        self.assertFalse((self.project/LINK).exists())

    def test_parallel_edits_require_consent_and_never_destroy_one_another(self):
        start = self.publish()
        remote = restore(self.store, start, self.work)
        self.add('paper/main.tex', 'B', remote)
        self.add('paper/main.tex', 'A')
        stale = self.review()
        edited = self.publish(remote)
        with self.assertRaises(ZoteroError):
            send(self.store, stale)
        p = self.review()
        self.assertTrue(p.divergent)
        with self.assertRaises(ZoteroError):
            send(self.store, p)
        split = send(self.store, p, acknowledge_split=True)
        self.assertEqual(set(self.store.library().all_heads()), {split, edited})
        self.assertEqual(split.parent, edited.parent)
        self.assertEqual(len(self.store.records), 3)
        self.assertEqual((restore(self.store, edited, self.work)/'paper/main.tex').read_text('utf8'), 'B')
        self.assertEqual((restore(self.store, split, self.work)/'paper/main.tex').read_text('utf8'), 'A')

    def test_missing_base_or_different_library_is_never_silent(self):
        self.publish()
        self.store.records.clear()
        p = self.review()
        self.assertTrue(p.divergent)
        with self.assertRaises(ZoteroError):
            send(self.store, p)
        self.assertEqual(self.store.records, [])

    def test_missing_or_tampered_attachment_leaves_no_partial_folder(self):
        v = self.publish()
        previous = set(self.work.iterdir())
        self.store.records[0] = replace(v, path=None)
        with self.assertRaises(ZoteroError):
            restore(self.store, v, self.work)
        self.store.records[0] = v
        v.path.write_bytes(b'0'*v.size)
        with self.assertRaises(ZoteroError):
            restore(self.store, v, self.work)
        self.assertEqual(set(self.work.iterdir()), previous)
        self.assertEqual(current_link(self.project).version.uid, v.uid)

    def test_file_manifest_and_paths_checked_independently_of_the_zip_hash(self):
        row = self.publish()
        with zipfile.ZipFile(row.path) as z:
            original = {name: z.read(name) for name in z.namelist()}
        for change in ({'paper/main.tex': b'corrupt'}, {'../escape.txt': b'outside'},
                       {'rs-manifest.json': b'{"files":{}}'}):
            with self.subTest(file=next(iter(change))):
                with zipfile.ZipFile(row.path, 'w') as z:
                    for name, data in (original | change).items():
                        z.writestr(name, data)
                v = replace(row, checksum=file_hash(row.path), size=row.path.stat().st_size)
                self.store.records[0] = v
                before = set(self.work.iterdir())
                with self.assertRaises((ZoteroError, ValueError)):
                    restore(self.store, v, self.work)
                self.assertEqual(set(self.work.iterdir()), before)

    def test_disabled_sync_and_unsafe_locations(self):
        with self.assertRaises(ZoteroError):
            prepare(self.store, self.project, self.project)
        row = self.publish()
        with self.assertRaises(ZoteroError):
            restore(self.store, row, self.store.db.parent)
        self.store.prefs['sync.storage.enabled'] = False
        with self.assertRaises(ZoteroError):
            self.review()
        with patch('localapps.zotero_path', return_value=None):
            with self.assertRaises(ZoteroError):
                Store.desktop()

    def test_group_or_read_only_library_cannot_receive_a_project(self):
        selected = {'libraryID': 1, 'filesEditable': True, 'libraryEditable': True,
                    'editable': True, 'id': 9, 'name': 'Paper drafts'}
        desktop = Store(self.store.db)
        for bad in ({'libraryID': 2}, {'filesEditable': False}, {'editable': False},
                    {'libraryEditable': False}, {'id': 'wrong'}, {'libraryID': True}):
            with patch.object(desktop, '_post', return_value=('9', selected | bad)) as post:
                with self.assertRaises(ZoteroError):
                    desktop.destination(self.store.library())
                post.assert_called_once_with('getSelectedCollection', {}, 200)
        with patch.object(desktop, '_post', return_value=('9', selected)):
            self.assertEqual(desktop.destination(self.store.library()).collection, 9)

    def test_changed_collection_or_unverified_parent_stops_before_bytes_are_sent(self):
        p = self.review()
        desktop = Store(self.store.db)
        changed = replace(p.destination, collection=999)
        library = self.store.library()
        envelope = replace(p.version, document='DDDD2222')
        for parent, choices, expected in ((None, [p.destination], 1), (envelope, [changed], 0),
                                          (envelope, [p.destination, changed], 1)):
            with (patch.object(desktop, '_post') as post,
                  patch.object(desktop, 'destination', side_effect=choices),
                  patch.object(desktop, 'library', return_value=library),
                  patch.object(desktop, '_locate', return_value=(parent, library))):
                with self.assertRaises(ZoteroError):
                    desktop.save(p.path, p.version, p.destination, p.expected)
                self.assertEqual([c.args[0] for c in post.call_args_list], ['saveItems'] * expected)
                if expected:
                    payload = json.dumps(post.call_args.args[1], ensure_ascii=False)
                    self.assertNotIn(self.project.name, payload)
                    self.assertNotIn(str(self.work), payload)
        p.path.write_bytes(b'changed')
        with patch.object(desktop, '_post') as post:
            with self.assertRaises(ZoteroError):
                desktop.save(p.path, p.version, p.destination, p.expected)
            post.assert_not_called()

    def test_only_loopback_is_used_and_redirects_are_rejected(self):
        desktop = Store(self.store.db, 24121)
        with patch('http.client.HTTPConnection') as connection:
            reply = connection.return_value.getresponse.return_value
            reply.status = 302
            reply.getheader.side_effect = ('9.0', '3')
            with self.assertRaises(ZoteroError):
                desktop.destination(self.store.library())
            self.assertEqual(connection.call_args.args, ('127.0.0.1', 24121))
            calls = connection.return_value.request.call_args_list
            self.assertEqual([c.args[1] for c in calls], ['/connector/getSelectedCollection'])
            connection.return_value.close.assert_called_once()
        with self.assertRaises(ValueError):
            desktop._post('unrelated', {}, 200)

    def test_zip_paths_and_metadata_are_not_commands_or_arbitrary_paths(self):
        v = self.review().version
        self.assertEqual(Version.parse(v.metadata()).uid, v.uid)
        self.assertIsNone(Version.parse(v.metadata() + ' x'))
        self.assertIsNone(Version.parse(replace(v, parent=v.uid).metadata()))
        self.assertIsNone(Version.parse(replace(v, created='bad-date').metadata()))
        self.assertTrue(is_project({'itemType':'document', 'extra':v.metadata()}))
        self.assertFalse(is_project({'itemType':'article', 'extra':v.metadata()}))
        for name in ('storage:../../escape.zip', 'storage:/etc/file.zip', 'storage:unsafe.exe',
                     'storage:C:\\x.zip', 'file:///x.zip', 'storage:../x.zip'):
            self.assertIsNone(_path(self.work, 'AAAABBBB', name, 5))
        self.assertIsNone(_path(self.work, 'A/../BBB', 'storage:file.zip', 5))

    def test_only_non_secret_zotero_flags_are_retained(self):
        profile = self.work / 'profile'
        settings = {'sync.storage.protocol': 'webdav', 'sync.storage.enabled': True, 'httpServer.port': 25000}
        extras = {'sync.storage.url':'example.invalid', 'sync.server.username':'private',
                  'sync.storage.username':'secret'}
        self.add('prefs.js', '\n'.join('user_pref("extensions.zotero.'+k+'", '+json.dumps(v)+');'
                                       for k, v in (settings | extras).items()), profile)
        self.assertEqual(_preferences(profile), settings)
        self.assertEqual(Store(self.store.db, prefs=settings).service, 'WebDAV')

    def test_only_complete_personal_stored_attachments_are_available(self):
        p = self.review()
        db = self.store.db
        db.parent.mkdir()
        with closing(sqlite3.connect(db)) as conn:
            conn.executescript("""
                CREATE TABLE libraries(libraryID,type);
                CREATE TABLE itemTypes(itemTypeID,typeName);
                CREATE TABLE items(itemID, libraryID, itemTypeID, key, synced);
                CREATE TABLE itemData(itemID, fieldID, valueID);
                CREATE TABLE fields(fieldID, fieldName);
                CREATE TABLE itemDataValues(valueID,value);
                CREATE TABLE itemAttachments(parentItemID,itemID,linkMode,contentType,path,syncState);
                CREATE TABLE deletedItems(itemID);
                INSERT INTO libraries VALUES(1,'user'),(2,'group');
                INSERT INTO itemTypes VALUES(1,'document'),(2,'attachment');
                INSERT INTO fields VALUES(1,'extra'),(2,'title');
                INSERT INTO itemDataValues VALUES(20,'easy latex · Example');
            """)
            for i in range(1, 8):
                v = replace(p.version,uid=str(i)*32,project=str(i)*32)
                lib = 2 if i==2 else 1
                conn.execute('INSERT INTO items VALUES(?,?,1,?,1)', (i, lib, f'MAIN{i:04}'))
                conn.execute('INSERT INTO itemData VALUES(?,1,?)', (i, i))
                conn.execute('INSERT INTO itemDataValues VALUES(?,?)', (i, v.metadata()))
                if i==4:
                    continue
                key = f'FILE{i:04}'
                conn.execute('INSERT INTO items VALUES(?,?,2,?,1)', (i+10, lib, key))
                conn.execute('INSERT INTO itemData VALUES(?,2,20)', (i+10,))
                conn.execute('INSERT INTO itemAttachments VALUES(?,?,?,?,?,2)',
                             (i, i+10, 2 if i==5 else 1, 'application/zip', 'storage:x.zip'))
                if i==3:
                    conn.execute('INSERT INTO deletedItems VALUES(?)', (i,))
                if i==6:
                    conn.execute('INSERT INTO deletedItems VALUES(?)', (i+10,))
                if i!=7:
                    path = db.parent/'storage'/key
                    path.mkdir(parents=True)
                    shutil.copyfile(p.path, path/'x.zip')
            conn.commit()
        before = {f.relative_to(db.parent):file_hash(f) for f in db.parent.rglob('*') if f.is_file()}
        library = read_library(db)
        self.assertEqual({v.uid for v in library.versions}, {'1'*32, '7'*32})
        self.assertEqual({v.uid for v in library.pending}, {'4'*32, '5'*32, '6'*32})
        self.assertEqual(library.find('1'*32).title, 'Example')
        self.assertTrue(library.find('1'*32).available)
        self.assertFalse(library.find('7'*32).available)
        self.assertEqual(before, {f.relative_to(db.parent):file_hash(f)
                                  for f in db.parent.rglob('*') if f.is_file()})
        # A live WAL must not be ignored, even if the main file looks valid.
        Path(str(db)+'-wal').write_bytes(b'pending writes')
        with patch('zotero_store.time.sleep'), self.assertRaises(ZoteroError):
            read_library(db)


if __name__ == '__main__':
    unittest.main()
