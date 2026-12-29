"""Lossless review runs for the visual editor. The TeX file always reads as edited.

A run is (is_tex, content, signed_change_id). Empty signs denote ordinary text.
Only exact matches can attach on reload. Unmatched history stays reviewable
without ever writing an earlier version over a manually edited source line.
"""
from __future__ import annotations
from i18n import tr
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import re
import uuid

from manuscript import Block, encode_plain, tokenize
from project_io import inside
from workspace import atomic

NAME = 'tracked-edits.json'
RED = '#c43141'
LIMIT = 16 * 1024 * 1024
COLOR = re.compile(r'#[0-9a-fA-F]{6}')
IDENT = re.compile(r'[0-9a-f]{16}')


class ReviewConflict(OSError):
    pass


def as_tex(kind, atom, text):
    if atom:
        return text
    sep = r'\\' if kind == 'title' else r'\par ' if kind in ('abstract', 'item', 'para') else ' '
    return encode_plain(text).replace('\u2028', sep).replace('\n', sep).replace('\r', '')


def serialize(kind, runs):
    return ''.join(as_tex(kind, atom, text) for atom, text, mark in runs if not mark.startswith('-'))


def merge(runs):
    out = []
    for atom, text, mark in runs:
        if not text:
            continue
        if not atom and out and not out[-1][0] and out[-1][2] == mark:
            out[-1] = (False, out[-1][1] + text, mark)
        else:
            out.append((atom, text, mark))
    return out


def decide(runs, keys, accept):
    for atom, text, mark in runs:
        if mark and mark[1:] in keys:
            if mark.startswith('+') == accept:
                yield atom, text, ''
        else:
            yield atom, text, mark


def deleted(runs, key):
    """Striking old prose and cancelling unsaved insertions are different edits."""
    for atom, text, mark in runs:
        if mark.startswith('-'):
            yield atom, text, mark
        elif key and not mark:
            yield atom, text, '-' + key


def tag(line):
    return hashlib.sha256(line.encode('utf8')).hexdigest()[:16]


def neighborhood(lines, index):
    return [tag(lines[n]) if 0 <= n < len(lines) else '' for n in (index-1, index+1)]


def check(data):
    if data['version'] != 1 or not isinstance(data['rows'], list) or not isinstance(data['marks'], dict):
        raise ValueError()
    for key, note in data['marks'].items():
        if (not IDENT.fullmatch(key) or not COLOR.fullmatch(note['color']) or
                not isinstance(note['reason'], str) or len(note['reason']) > 1000 or
                not isinstance(note['time'], str) or len(note['time']) > 48):
            raise ValueError()
    for row in data['rows']:
        if (type(row['line']) is not int or not 0 < row['line'] < 2**31 or
                row['kind'] not in ('para','item','abstract','title','heading','subhead','caption','meta') or
                not all(isinstance(row[k], str) for k in ('prefix','suffix','clean','label')) or
                not isinstance(row['runs'], list) or not isinstance(row['near'], list) or len(row['near']) != 2):
            raise ValueError()
        for atom, text, mark in row['runs']:
            if type(atom) is not bool or not isinstance(text, str) or not isinstance(mark, str):
                raise ValueError()
            if mark and (mark[0] not in '-+' or mark[1:] not in data['marks']):
                raise ValueError()
            if '\ufffc' in text or '\r' in text or '\u2029' in text:
                raise ValueError()
            if atom and ('\n' in text or list(tokenize(text)) != [(True, text)]):
                raise ValueError()
        if row['prefix'] + serialize(row['kind'], row['runs']) + row['suffix'] != row['clean']:
            raise ValueError()
        if '\n' in row['clean'] or '\r' in row['clean']:
            raise ValueError()
    return data


class TrackedEdits:
    def __init__(self, project=None):
        self.project = project
        self.active = False
        self.color = RED
        self.reason = ''
        self.marks = {}
        self.rows = {}
        self.detached = []
        self.dirty = False
        self.error = ''
        self.last = ''
        self.disk = None
        if project:
            try:
                path = inside(project.base, NAME)
                if path.exists():
                    if path.stat().st_size > LIMIT:
                        raise ValueError()
                    self.disk = path.read_bytes()
                    data = check(json.loads(self.disk.decode('utf-8-sig')))
                    self.detached = data['rows']
                    self.marks = data['marks']
            except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError):
                self.error = tr('Cannot read {0}. Existing records are preserved and tracking is locked.', NAME)

    def new_key(self, adjacent):
        if not self.active or self.error:
            return ''
        note = self.marks.get(self.last)
        if (note and self.last in adjacent and note['reason'] == self.reason and
                note['color'] == self.color):
            return self.last
        key = uuid.uuid4().hex[:16]
        self.marks[key] = dict(color=self.color, reason=self.reason,
                               time=datetime.now(timezone.utc).isoformat(timespec='seconds'))
        self.last = key
        return key

    def recolor(self, key, color):
        # Give the restyled run a new identifier so native Undo restores its old colour too.
        if not COLOR.fullmatch(color):
            raise ValueError(tr('Check the color code.'))
        new = uuid.uuid4().hex[:16]
        self.marks[new] = dict(self.marks[key], color=color)
        return new

    def attach(self, parts, text):
        previous = list(self.rows.values()) + self.detached
        self.rows, self.detached, self.last = {}, [], ''
        if not previous:
            return parts
        lines = text.split('\n')
        by_line = {b.line: b for b in parts}
        candidates = defaultdict(list)
        for n, line in enumerate(lines, 1):
            candidates[line].append(n)
        start = next((i for i, t in enumerate(lines, 1) if r'\begin{document}' in t), 0)
        stop = next((i for i, t in enumerate(lines, 1) if t.strip().startswith(r'\end{document}')), len(lines)+1)
        for row in previous:
            exact = candidates[row['clean']]
            old = row['line']
            # Repeated lines need surrounding context. Never guess across identical paragraphs.
            if len(exact) == 1 and row['clean'].strip():
                matches = exact
            else:
                matches = [n for n in exact if neighborhood(lines, n-1) == row['near']]
                if old in matches:
                    matches = [old]
            n = matches[0] if len(matches) == 1 else None
            part = by_line.get(n)
            if (n and start and start < n < stop and not part and not row['clean'].strip()
                    and row['kind'] in ('para', 'abstract') and not (row['prefix'] or row['suffix'])):
                part = Block(n, n, row['kind'], row['clean'])
                by_line[n] = part
                parts.append(part)
            if (part and not part.source and n not in self.rows and part.kind == row['kind'] and
                    row['prefix'] == part.prefix and row['suffix'] == part.suffix):
                if old != n:
                    row['line'] = n
                    self.dirty = True
                self.rows[n] = row
            else:
                self.detached.append(row)
        return sorted(parts, key=lambda part: part.line)

    def remember(self, block, runs):
        n = block.line
        if any(mark for _, _, mark in runs):
            row = dict(line=n, kind=block.kind, prefix=block.prefix, suffix=block.suffix,
                       label=block.tag, runs=merge(runs), near=self.rows.get(n, {}).get('near', ['', '']),
                       clean=block.prefix + serialize(block.kind, runs) + block.suffix)
            self.rows[n] = row
        elif n in self.rows:
            self.rows.pop(n)
        else:
            return False
        self.dirty = True
        return True

    def forget(self, key):
        for row in self.detached:
            row['runs'] = merge(decide(row['runs'], {key}, True))
        self.detached = [r for r in self.detached if any(mark for _, _, mark in r['runs'])]
        self.dirty = True

    def groups(self):
        records = {}
        for live, rows in ((True, self.rows.values()), (False, self.detached)):
            for row in sorted(rows, key=lambda r: r['line']):
                for atom, text, mark in row['runs']:
                    if mark:
                        change = records.setdefault(mark[1:], {'line': row['line'], 'live': live, '-': '', '+': ''})
                        change[mark[0]] += text
        return records

    def record(self, text):
        lines = text.split('\n')
        for n, row in self.rows.items():
            if 0 < n <= len(lines) and lines[n-1] == row['clean']:
                row['near'] = neighborhood(lines, n-1)
        rows = list(self.rows.values()) + self.detached
        marks = {key: self.marks[key] for key in self.groups()}
        return dict(version=1, rows=rows, marks=marks)

    def preserve_external(self):
        # Only called when the user explicitly chooses this window in the conflict dialog.
        path = inside(self.project.base, NAME)
        if path.exists() and path.stat().st_size > LIMIT:
            raise OSError(tr('Check the size of the revision history file.'))
        original = path.read_bytes() if path.exists() else None
        if original is not None:
            name = 'tracked-edits-external-' + uuid.uuid4().hex[:12] + '.json'
            atomic(inside(self.project.state, name), original)
        self.disk = original

    def flush(self, text):
        if not self.project or not self.dirty or self.error:
            return
        data = self.record(text)
        try:
            path = inside(self.project.base, NAME)
            raw = (json.dumps(data, ensure_ascii=False, indent=1) + '\n').encode('utf8')
            if len(raw) > LIMIT:
                raise ValueError(tr('Revision history is too large to save. Accept the changes you have reviewed.'))
            check(data)
            if path.exists() and path.stat().st_size > LIMIT:
                raise ValueError()
            if (path.read_bytes() if path.exists() else None) != self.disk:
                atomic(self.project.state / 'pending-tracked-edits.json', raw)
                raise ReviewConflict(tr('Revisions changed externally. A copy was saved in .session/pending-tracked-edits.json.'))
            if raw != self.disk and (data['rows'] or self.disk is not None):
                atomic(path, raw)
                self.disk = raw
            self.dirty = False
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise OSError(str(exc) or tr('Check the revision history and save location.')) from None
