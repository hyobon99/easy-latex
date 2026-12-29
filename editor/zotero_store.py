"""Project versions carried by local Zotero desktop and its own attachment sync.

Each user-confirmed save creates a private document and one stored ZIP. The
Connector binds the file to the document's session, even if focus changes.
No credentials, API keys, writes to the Zotero database, or cloud clients.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import http.client
import json
import re
import sqlite3
import time

import localapps
from host import safe_component
from i18n import tr
from project_io import file_hash, inside, LIMIT_BYTES


MARKER = 'easy-latex/project/v1 '
TAG = 'easy latex projects'
TITLE_PREFIX = 'easy latex · '
KEY = re.compile(r'[A-Z0-9]{8}')
ID = re.compile(r'[0-9a-f]{32}')
HASH = re.compile(r'[0-9a-f]{64}')
STAMP = '%Y%m%dT%H%M%SZ'


class ZoteroError(RuntimeError):
    pass


def is_project(document):
    return (document.get('itemType') == 'document'
            and str(document.get('extra', '')).startswith(MARKER))


def display_title(value):
    text = ' '.join(str(value).split())
    return ''.join(x for x in text if ord(x) >= 32 and x not in '\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069')[:100].strip()


@dataclass(frozen=True)
class Version:
    project: str
    uid: str
    parent: str
    number: int
    created: str
    content: str
    checksum: str
    size: int
    title: str = ''
    document: str = ''
    attachment: str = ''
    path: Path | None = None
    sync: int = -1
    synced: bool = False

    def metadata(self):
        return MARKER + ' '.join((self.project, self.uid, self.parent or '-', str(self.number),
                                 self.created, self.content, self.checksum, str(self.size)))

    @classmethod
    def parse(cls, value):
        if not isinstance(value, str) or not value.startswith(MARKER):
            return None
        try:
            project, uid, parent, number, created, content, checksum, size = value[len(MARKER):].split()
            if parent == '-':
                parent = ''
            if (not ID.fullmatch(project) or not ID.fullmatch(uid) or parent == uid
                    or (parent and not ID.fullmatch(parent)) or not HASH.fullmatch(content)
                    or not HASH.fullmatch(checksum) or not 0 < int(number) < 10**9
                    or not 0 < int(size) <= LIMIT_BYTES or len(created) != 16):
                return None
            datetime.strptime(created, STAMP)
            return cls(project, uid, parent, int(number), created, content, checksum, int(size))
        except (ValueError, OverflowError):
            return None

    @property
    def available(self):
        return self.path is not None

    @property
    def date(self):
        dt = datetime.strptime(self.created, STAMP).replace(tzinfo=timezone.utc)
        try:
            return dt.astimezone().strftime('%Y-%m-%d %H:%M')
        except (ValueError, OverflowError, OSError):
            return dt.strftime('%Y-%m-%d %H:%M UTC')

    @property
    def label(self):
        return self.title or tr('Project {0}', self.project[:8])

    @property
    def record_title(self):
        # The envelope contains no manuscript path or title. Attach the named
        # file only after checking the committed parent in the personal library.
        dt = datetime.strptime(self.created, STAMP).strftime('%Y-%m-%d %H.%M')
        return f'easy latex · {self.project[:8]} · v{self.number} · {dt} UTC'

    def status(self):
        if not self.available:
            return tr('Download in Zotero') if self.attachment else tr('Waiting for ZIP')
        if self.sync == 5:
            return tr('Check sync conflict')
        if self.sync in (0, 3) or not self.synced:
            return tr('Pending sync')
        if self.sync in (1, 4):
            return tr('Check download')
        return tr('On this computer')


@dataclass(frozen=True)
class Library:
    personal: int
    versions: tuple[Version, ...]
    # A parent may arrive before its attachment. An incomplete parent does
    # not displace the last completed version in the list.
    pending: tuple[Version, ...] = ()

    def revisions(self, project):
        return tuple(v for v in self.versions if v.project == project)

    def heads(self, project):
        versions = self.revisions(project)
        parents = {v.parent for v in versions}
        return tuple(v for v in versions if v.uid not in parents) or versions

    def all_heads(self):
        parents = {(v.project, v.parent) for v in self.versions}
        return tuple(v for v in self.versions if (v.project, v.uid) not in parents)

    def find(self, uid, *, include_pending=False):
        entries = self.versions + self.pending if include_pending else self.versions
        return next((v for v in entries if v.uid == uid), None)


@dataclass(frozen=True)
class Destination:
    library: int
    collection: int | None
    name: str
    app_version: str


def _path(root, key, stored, size):
    if not isinstance(stored, str) or not stored.startswith('storage:') or not KEY.fullmatch(key):
        return None
    filename = stored[8:]
    if not safe_component(filename) or not filename.lower().endswith('.zip'):
        return None
    try:
        path = inside(root, f'storage/{key}/{filename}', allow_missing=False)
        if path.stat().st_size == size:
            return path
    except (ValueError, OSError, RuntimeError):
        pass
    return None


def _query_records(conn):
    conn.execute('PRAGMA query_only = ON')
    conn.execute('PRAGMA trusted_schema = OFF')
    user = conn.execute("SELECT libraryID FROM libraries WHERE type = 'user'").fetchone()
    if not user:
        raise ZoteroError(tr('No personal Zotero library was found.'))
    # Include undownloaded attachments so an older copy is never
    # silently substituted when file sync is set to "as needed".
    rows = conn.execute("""
      SELECT d.key, e.value, a.key, a.synced, ia.path, ia.syncState, title.value
      FROM items d JOIN itemTypes it ON it.itemTypeID=d.itemTypeID
      JOIN itemData f ON d.itemID=f.itemID
      JOIN fields ef ON ef.fieldID=f.fieldID AND ef.fieldName='extra'
      JOIN itemDataValues e ON e.valueID=f.valueID
      LEFT JOIN itemAttachments ia ON ia.parentItemID=d.itemID
           AND ia.linkMode IN (0,1) AND ia.contentType='application/zip'
           AND ia.itemID NOT IN (SELECT itemID FROM deletedItems)
      LEFT JOIN items a ON ia.itemID=a.itemID AND a.libraryID=d.libraryID
      LEFT JOIN itemData t ON a.itemID=t.itemID
           AND t.fieldID=(SELECT fieldID FROM fields WHERE fieldName='title')
      LEFT JOIN itemDataValues title ON title.valueID=t.valueID
      WHERE d.libraryID=? AND it.typeName='document' AND e.value LIKE ?
        AND d.itemID NOT IN (SELECT itemID FROM deletedItems)
      ORDER BY d.itemID DESC, a.itemID DESC""", (user[0], MARKER + '%')).fetchall()
    return user, rows


def _generation(db):
    # Zotero normally uses a rollback journal. Never open a hot database or
    # ignore pending WAL pages. Detect commits during the two short SELECTs.
    journal = Path(str(db) + '-journal')
    wal = Path(str(db) + '-wal')
    if wal.exists() and wal.stat().st_size:
        return None
    if journal.exists():
        with journal.open('rb') as f:
            if any(f.read(8)):
                return None
    with db.open('rb') as f:
        header = f.read(100)
    info = db.stat()
    return (header, info.st_size, info.st_mtime_ns, info.st_ino)


def _committed_records(db):
    # Read only the needed rows. No live journal, temporary copy of a user's
    # library, write access, SQLite lock or in-memory size limit is required.
    uri = db.resolve().as_uri() + '?mode=ro&immutable=1'
    for attempt in range(8):
        if attempt:
            time.sleep(.13)
        try:
            before = _generation(db)
            if before is None:
                continue
            with closing(sqlite3.connect(uri, uri=True, timeout=0)) as conn:
                result = _query_records(conn)
            if _generation(db) == before:
                return result
        except (sqlite3.Error, OSError) as exc:
            if attempt == 7:
                raise ZoteroError(tr('Could not read the Zotero library. Finish syncing and refresh.')) from exc
    raise ZoteroError(tr('Zotero is saving your library. Refresh in a moment.'))


def read_library(db):
    """Read only personal project records, then locate their stored files."""
    db = Path(db)
    if not db.is_file():
        raise ZoteroError(tr('Open Zotero once on this computer, then refresh.'))
    user, rows = _committed_records(db)
    found, pending = {}, {}
    for parent, extra, key, synced, stored, state, title in rows:
        item = Version.parse(extra)
        if not item or not KEY.fullmatch(parent or ''):
            continue
        item = replace(item, document=parent)
        if not key or not KEY.fullmatch(key):
            pending.setdefault(item.uid, item)
            continue
        if not isinstance(stored, str) or not stored.startswith('storage:'):
            continue
        title = display_title((title or '').removeprefix(TITLE_PREFIX))
        item = replace(item, attachment=key, title=title, sync=state, synced=bool(synced),
                       path=_path(db.parent, key, stored, item.size))
        if item.uid not in found or (item.path and not found[item.uid].path):
            found[item.uid] = item
    entries = tuple(sorted(found.values(), key=lambda v: (v.created, v.number, v.uid), reverse=True))
    return Library(user[0], entries, tuple(v for k, v in pending.items() if k not in found))


def _preferences(profile):
    """Only non-secret desktop flags. Never load logins or WebDAV addresses."""
    if not profile:
        return {}
    result = {}
    pattern = re.compile(r'\s*user_pref\("extensions\.zotero\.(httpServer\.port|sync\.storage\.(?:enabled|protocol)|sync\.autoSync)"\s*,\s*(.+)\);\s*')
    try:
        with (Path(profile) / 'prefs.js').open(encoding='utf-8', errors='replace') as lines:
            for line in lines:
                m = pattern.fullmatch(line)
                if m:
                    try:
                        result[m[1]] = json.loads(m[2])
                    except ValueError:
                        continue
    except OSError:
        pass
    return result


class Store:
    """Transport between easy latex and the running Zotero desktop application."""

    def __init__(self, db, port=23119, prefs=None):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ZoteroError(tr('Check the Zotero desktop port.'))
        self.db = Path(db)
        self.port = port
        self.prefs = prefs or {}

    @classmethod
    def desktop(cls):
        if not localapps.zotero_path():
            raise ZoteroError(tr('Install or enable Zotero in External apps to use project sync.'))
        prefs = _preferences(localapps.active_profile())
        return cls(localapps.zotero_db(), prefs.get('httpServer.port', 23119), prefs)

    @property
    def service(self):
        if self.prefs.get('sync.storage.enabled') is False:
            return tr('File syncing is off')
        if self.prefs.get('sync.storage.protocol') == 'webdav':
            return 'WebDAV'
        return 'Zotero Storage'

    def library(self):
        return read_library(self.db)

    def _post(self, action, body, expected, metadata=None):
        # Connect to loopback directly, ignore HTTP proxy environment settings,
        # and never follow a redirect or a URL returned by a library record.
        if action not in ('getSelectedCollection', 'saveItems', 'saveAttachment'):
            raise ValueError(action)
        h = {'X-Zotero-Connector-API-Version': '3', 'User-Agent': 'easy latex',
             'Content-Type': 'application/json', 'Connection': 'close'}
        if metadata is not None:
            h.update({'X-Metadata': json.dumps(metadata, ensure_ascii=True),
                      'Content-Type': 'application/zip', 'Content-Length': str(metadata['bytes'])})
        else:
            body = json.dumps(body).encode('utf-8')
        conn = http.client.HTTPConnection('127.0.0.1', self.port,
                                          timeout=90 if metadata else 12, blocksize=256 * 1024)
        try:
            conn.request('POST', '/connector/' + action, body=body, headers=h)
            response = conn.getresponse()
            version = response.getheader('X-Zotero-Version', '')
            protocol = response.getheader('X-Zotero-Connector-API-Version', '')
            if (response.status != expected or not re.fullmatch(r'\d[\w.-]{0,40}', version)
                    or not protocol.isdigit() or int(protocol) < 3):
                raise ZoteroError(tr('Zotero declined the request (HTTP {0}). Check the desktop app and your personal library.', response.status))
            if action == 'getSelectedCollection':
                # Selected-collection responses can contain tags. Keep no copy.
                data = json.loads(response.read(16 * 1024 * 1024))
                if not isinstance(data, dict):
                    raise ValueError('collection')
                return version, data
            response.read(1024)
            return version, {}
        except (http.client.HTTPException, OSError, ValueError, OverflowError) as exc:
            raise ZoteroError(tr('Start Zotero on this computer and try again. Check the local connection in Zotero.')) from exc
        finally:
            conn.close()

    def destination(self, library):
        version, info = self._post('getSelectedCollection', {}, 200)
        if (type(info.get('libraryID')) is not int or info['libraryID'] != library.personal
                or not info.get('filesEditable') or not info.get('libraryEditable')
                or not info.get('editable')):
            raise ZoteroError(tr('Select My Library or one of its collections in Zotero. Group libraries cannot receive projects.'))
        collection = info.get('id')
        if collection is not None and type(collection) is not int:
            raise ZoteroError(tr('Check the selected collection in Zotero.'))
        name = tr('My Library')
        if collection is not None:
            name += '  /  ' + display_title(info.get('name') or '')
        return Destination(library.personal, collection, name, version)

    def _locate(self, entry, *, complete=False):
        for interval in (0, .12, .35, .7):
            if interval:
                time.sleep(interval)
            library = self.library()
            row = library.find(entry.uid, include_pending=not complete)
            if row and row.metadata() == entry.metadata() and (not complete or row.available):
                return row, library
        return None, library

    def save(self, path, entry, target, expected):
        """Bind a private document first, then send only its reviewed ZIP."""
        if self.prefs.get('sync.storage.enabled') is False:
            raise ZoteroError(tr('Enable attachment file syncing in Zotero on both computers and try again.'))
        path = Path(path)
        if (path.is_symlink() or path.stat().st_size != entry.size
                or file_hash(path) != entry.checksum or Version.parse(entry.metadata()) is None):
            raise ZoteroError(tr('The project ZIP changed. Prepare the version again.'))
        library = self.library()
        if {v.uid for v in library.revisions(entry.project)} != set(expected):
            raise ZoteroError(tr('Another version arrived. Refresh and review it before saving.'))
        if self.destination(library) != target:
            raise ZoteroError(tr('The selected Zotero collection changed. Refresh before saving.'))
        session = uuid4().hex
        document = dict(id='1', itemType='document', title=entry.record_title, extra=entry.metadata(),
                        tags=[{'tag': TAG}], attachments=[], creators=[])
        # A reserved, non-resolving URL is only metadata for Connector imports.
        # The ZIP is streamed from this computer, never fetched from the URL.
        origin = 'https://easy-latex.invalid/'
        self._post('saveItems', {'sessionID': session, 'uri': origin, 'items': [document]}, 201)
        parent, library = self._locate(entry)
        if not parent or parent.attachment or self.destination(library) != target:
            raise ZoteroError(tr('The personal Zotero record could not be verified. No project file was sent.'))
        if {v.uid for v in library.revisions(entry.project)} != set(expected):
            raise ZoteroError(tr('Another version arrived. Refresh and review it before saving.'))
        metadata = dict(sessionID=session, parentItemID='1', title=TITLE_PREFIX + entry.title,
                        url=origin + entry.uid + '.zip', bytes=entry.size)
        try:
            with path.open('rb') as stream:
                self._post('saveAttachment', stream, 201, metadata)
        except ZoteroError:
            # A lost acknowledgement must not trigger an automatic second upload.
            pass
        row, _ = self._locate(entry, complete=True)
        if not row or row.document != parent.document or file_hash(row.path) != entry.checksum:
            raise ZoteroError(tr('Could not verify the saved ZIP. Check Zotero and refresh before retrying. Your local files are unchanged.'))
        return row
