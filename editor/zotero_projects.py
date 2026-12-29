"""Transfer an editable project between computers via versioned Zotero attachments."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
from types import SimpleNamespace
import unicodedata
from uuid import uuid4
import zipfile

from host import safe_component
from i18n import tr
from project_io import archive, project_files, file_hash, import_zip, inside
from workspace import atomic
from zotero_store import Version, Destination, ZoteroError, STAMP, display_title

LINK = '.session/zotero-project.json'
# These are unintentional additions a shared data directory can contain.
PRIVATE = re.compile(r'(?i)(?:credentials?|client[_-]?secrets?|service[_-]?account|oauth[_-]?token|'
                     r'api[_-]?key|passwords?|access[_-]?token|id_(?:rsa|ed25519|ecdsa))'
                     r'(?:[._-].*)?$')


def _digest(data):
    encoded = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(encoded.encode('utf-8')).hexdigest()


def content_id(files):
    """Ignore ZIP timestamps, OS and runtime versions when comparing two copies."""
    return _digest({unicodedata.normalize('NFC', k): v for k, v in dict(files).items()})


def _files(base):
    out, skipped, seen = {}, set(), set()
    for path, name in project_files(SimpleNamespace(base=base)):
        if PRIVATE.fullmatch(path.name) or path.suffix.lower() in {'.log', '.token', '.secret', '.keystore'}:
            skipped.add(name)
            continue
        key = unicodedata.normalize('NFC', name).casefold()
        if key in seen:
            raise ValueError(tr('Possible filename conflict on another operating system. ') + name)
        seen.add(key)
        # Verify every component, including Windows junctions, before reading.
        real = inside(base, name, allow_missing=False)
        stat = real.stat()
        out[name] = (stat.st_size, stat.st_mtime_ns)
    return out, skipped


def _hash_files(base, names):
    return content_id({n: file_hash(inside(base, n, allow_missing=False)) for n in names})


@dataclass(frozen=True)
class Link:
    version: Version
    stamp: str
    remind: bool


def current_link(base):
    try:
        path = inside(Path(base), LINK)
        if not path.is_file() or path.stat().st_size > 16384:
            return None
        raw = json.loads(path.read_text('utf8'))
        version = Version.parse(raw.get('meta'))
        if version:
            return Link(replace(version, title=display_title(raw.get('title', ''))),
                        raw.get('stamp', ''), raw.get('remind', True) is True)
    except (OSError, ValueError, TypeError, AttributeError, RuntimeError):
        pass
    return None


def remember(base, version, stamp, remind):
    # Per-checkout metadata is deliberately outside the export and trust lists.
    payload = dict(meta=version.metadata(), title=version.title, stamp=stamp, remind=remind)
    atomic(inside(base, LINK), (json.dumps(payload, ensure_ascii=False) + '\n').encode('utf8'))


def needs_reminder(base):
    link = current_link(base)
    if not link or not link.remind:
        return False
    try:
        state, _ = _files(base)
        return _digest(state) != link.stamp
    except (OSError, ValueError, RuntimeError):
        return True


def local_match(paths, version):
    for folder in paths:
        link = current_link(folder)
        if (link and link.version.metadata() == version.metadata()
                and (Path(folder) / 'paper/main.tex').is_file()):
            return Path(folder)
    return None


def _safe_destination(store, target):
    target = Path(target).expanduser().resolve()
    if target.is_relative_to(store.db.resolve().parent):
        raise ZoteroError(tr('Choose a working folder outside the Zotero data directory.'))
    if not target.is_dir():
        raise ZoteroError(tr('Choose an existing folder for the new working copy.'))
    return target


@dataclass
class Prepared:
    base: Path
    path: Path
    version: Version
    destination: Destination
    files: dict
    skipped: tuple
    expected: frozenset
    heads: tuple
    previous: Link | None
    unchanged: Version | None
    stamp: str

    @property
    def divergent(self):
        if not self.previous:
            return False
        return (not self.heads or len(self.heads) > 1
                or self.heads[0].uid != self.previous.version.uid)


def prepare(store, base, scratch):
    """Stage a stable ZIP privately and provide the exact file list for review."""
    base = _safe_destination(store, base)
    scratch = Path(scratch)
    if scratch.resolve().is_relative_to(base):
        raise ZoteroError(tr('Choose a temporary folder outside the project.'))
    if store.prefs.get('sync.storage.enabled') is False:
        raise ZoteroError(tr('Enable attachment file syncing in Zotero on both computers and try again.'))
    library = store.library()
    destination = store.destination(library)
    link = current_link(base)
    project = link.version.project if link else uuid4().hex
    prior = link.version.uid if link else ''
    older = library.revisions(project)
    number = max([link.version.number if link else 0, *(v.number for v in older)]) + 1
    title = display_title(link.version.title if link and link.version.title else base.name)
    before, skipped = _files(base)
    path = scratch / (uuid4().hex + '.zip')
    manifest = archive(SimpleNamespace(base=base), path, title=title, exclude=skipped)
    records = manifest['files']
    now, ignored = _files(base)
    if before != now or skipped != ignored or set(before) != set(records):
        raise ZoteroError(tr('The project changed while the ZIP was being prepared. Refresh to review the new files.'))
    size = path.stat().st_size
    if size >= 2**32:
        raise ZoteroError(tr('This ZIP is too large for Zotero. Reduce the data or use a local project export.'))
    # Validate the archive against the same limits and file names used on import.
    with zipfile.ZipFile(path) as z:
        if z.getinfo('rs-manifest.json').file_size > 8 * 1024**2 or z.testzip() is not None:
            raise ZoteroError(tr('Cannot verify the project ZIP.'))
    content = content_id(records)
    heads = library.heads(project)
    # Reuse the same local revision if there were no edits, even if another
    # machine published a newer version in the meantime.
    unchanged = next((v for v in older if v.content == content and
                      (v.uid == prior or v in heads) and v.available), None)
    if unchanged and file_hash(unchanged.path) != unchanged.checksum:
        unchanged = None
    version = Version(project, uuid4().hex, prior, number, datetime.now(timezone.utc).strftime(STAMP),
                      content, file_hash(path), size, title)
    return Prepared(base, path, version, destination, before, tuple(sorted(skipped)),
                    frozenset(v.uid for v in older), heads, link, unchanged, _digest(before))


def send(store, prepared, *, acknowledge_split=False, remind=True):
    """Save only the reviewed bytes. A stale review must never trigger a transfer."""
    p = prepared
    if p.divergent and not acknowledge_split and not p.unchanged:
        raise ZoteroError(tr('Another computer has a different version. Review the differences before saving a separate version.'))
    state, skipped = _files(p.base)
    if (state != p.files or set(p.skipped) != skipped
            or _hash_files(p.base, state) != p.version.content):
        raise ZoteroError(tr('Files changed after review. Refresh before saving to Zotero.'))
    if p.unchanged:
        row = store.library().find(p.unchanged.uid)
        if (not row or not row.available or row.metadata() != p.unchanged.metadata()
                or file_hash(row.path) != p.unchanged.checksum):
            raise ZoteroError(tr('Another version arrived. Refresh and review it before saving.'))
    else:
        row = store.save(p.path, p.version, p.destination, p.expected)
    try:
        remember(p.base, row, p.stamp, bool(remind))
    except (OSError, ValueError, RuntimeError) as exc:
        raise ZoteroError(tr('Saved in Zotero, but this folder could not remember the version. Open it from Zotero before editing again.')) from exc
    return row


def restore(store, entry, folder, *, remind=True):
    """Copy first. Validate the ZIP and manifest before exposing a new project."""
    folder = _safe_destination(store, folder)
    actual = store.library().find(entry.uid)
    if not actual or actual.metadata() != entry.metadata():
        raise ZoteroError(tr('The selected version changed or was removed. Refresh the list.'))
    if not actual.available:
        raise ZoteroError(tr('Finish file sync or download this ZIP in Zotero, then refresh.'))
    name = actual.label[:64].strip().rstrip('.')
    if not safe_component(name) or name.startswith('.'):
        name = 'easy latex ' + actual.project[:8]
    with tempfile.TemporaryDirectory(prefix='easy-latex-receive-') as tmp:
        source = Path(tmp) / (name + '.zip')
        shutil.copyfile(actual.path, source)
        if source.stat().st_size != actual.size or file_hash(source) != actual.checksum:
            raise ZoteroError(tr('This ZIP is incomplete or changed. Re-download the attachment in Zotero.'))
        with zipfile.ZipFile(source) as z:
            if (len(z.infolist()) > 25000 or 'rs-manifest.json' not in z.namelist()
                    or z.getinfo('rs-manifest.json').file_size > 8 * 1024**2):
                raise ZoteroError(tr('Cannot verify the project ZIP.'))
            manifest = json.loads(z.read('rs-manifest.json'))
            if (not isinstance(manifest, dict) or not isinstance(manifest.get('files'), dict)
                    or content_id(manifest['files']) != actual.content):
                raise ZoteroError(tr('Cannot verify the project ZIP.'))
        # import_zip checks all paths, links, duplicate names, sizes and
        # individual file hashes in a temporary directory before renaming it.
        dest = import_zip(source, folder)
    state, _ = _files(dest)
    remember(dest, actual, _digest(state), bool(remind))
    return dest
