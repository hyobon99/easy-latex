"""Offline display language. Project files and the translation service have their own settings."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

LANGUAGES = {'en': 'English', 'ja': '日本語', 'zh-CN': '简体中文', 'ko': '한국어'}
DEFAULT = 'en'
_bindings = []


def preference_path() -> Path:
    from host import STATE
    return STATE / 'display.json'


def saved_language(path=None):
    try:
        settings = json.loads((path or preference_path()).read_text(encoding='utf-8-sig'))
        code = settings.get('language') if isinstance(settings, dict) else None
        if isinstance(code, str) and code in LANGUAGES:
            return code
    except (OSError, ValueError):
        pass
    return DEFAULT


@lru_cache(maxsize=len(LANGUAGES))
def catalogue(code):
    if code == DEFAULT:
        return {}
    if code not in LANGUAGES:
        raise ValueError(code)
    from host import ROOT
    data = json.loads((ROOT / 'resources' / 'i18n' / (code + '.json')).read_text('utf-8'))
    if not isinstance(data, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in data.items()):
        raise ValueError(code)
    return data


def language():
    return _code


def tr(source, *args):
    """English is the fallback. Only interpolate arguments supplied by the caller."""
    message = _messages.get(source, source)
    return message.format(*args) if args else message


def localized(factory):
    """Refresh imported lists and dictionaries in place on a language change."""
    values = factory()
    _bindings.append((values, factory))
    return values


def set_language(code, *, persist=True):
    global _code, _messages
    messages = catalogue(code)
    if persist:
        from workspace import atomic
        atomic(preference_path(), (json.dumps({'language': code}) + '\n').encode('utf-8'))
    _code, _messages = code, messages
    for values, factory in _bindings:
        updated = factory()
        if isinstance(values, list):
            values[:] = updated
        else:
            values.clear()
            values.update(updated)


def guide_path():
    from host import ROOT
    if _code != DEFAULT:
        path = ROOT / 'docs' / ('guide-' + _code + '.md')
        if path.is_file():
            return path
    return ROOT / 'guide.md'


_code = saved_language()
try:
    _messages = catalogue(_code)
except (OSError, ValueError):
    _code, _messages = DEFAULT, {}
