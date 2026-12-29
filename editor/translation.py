"""Opt-in Google Cloud Translation Basic for an explicitly selected, visible passage."""
from __future__ import annotations
from i18n import tr, localized
import json
import re
import urllib.error
import urllib.request

ENDPOINT = 'https://translation.googleapis.com/language/translate/v2'
MAX_CHARS = 5000
TARGETS = localized(lambda: {
    'ko':tr('Korean'), 'en':tr('English'), 'ja':tr('Japanese'), 'zh-CN':tr('Chinese (Simplified)'), 'zh-TW':tr('Chinese (Traditional)'),
    'de':tr('German'), 'fr':tr('French'), 'es':tr('Spanish'), 'it':tr('Italian'), 'pt':tr('Portuguese'),
    'vi':tr('Vietnamese'), 'th':tr('Thai'), 'ru':tr('Russian'), 'ar':tr('Arabic'), 'hi':tr('Hindi'),
})


class TranslationError(ValueError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def validate(target, key):
    if not re.fullmatch('[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8}){0,2}', target):
        raise TranslationError(tr('Choose a target language or enter a language code such as ko or en.'))
    if not re.fullmatch(r'[a-zA-Z0-9_-]{8,256}', key):
        raise TranslationError(tr('Check your Google Cloud Translation API key.'))


def translate(text, target, key):
    """Do not put the key or any manuscript content in URLs, logs or errors."""
    validate(target, key)
    if not text.strip() or len(text) > MAX_CHARS:
        raise TranslationError(tr('Select between 1 and 5,000 characters at a time.'))
    data = json.dumps({'q': text, 'target': target, 'format': 'text'}, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(ENDPOINT, data=data, method='POST', headers={
        'Content-Type': 'application/json; charset=utf-8', 'X-Goog-Api-Key': key,
        'Accept': 'application/json',
    })
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(req, timeout=12) as response:
            body = response.read(512 * 1024 + 1)
            if len(body) > 512 * 1024:
                raise ValueError()
            result = json.loads(body.decode('utf-8'))['data']['translations'][0]
            translated = result['translatedText']
            detected = result.get('detectedSourceLanguage', '')
            if not isinstance(translated, str) or not translated.strip() or not isinstance(detected, str):
                raise ValueError()
            return translated, detected[:24]
    except urllib.error.HTTPError as error:
        code = error.code
        error.close()
        message = {
            400:tr('Check your API key and target language code.'),
            401:tr('Check your Google Cloud API key.'),
            403:tr('Check key permissions, Cloud Translation API activation and your billing account.'),
            429:tr('Usage limit reached. Select the text again later.'),
        }.get(code, tr('Google could not complete the translation. Select the text again later.'))
        raise TranslationError(f'{message} (HTTP {code})') from None
    except (OSError, TimeoutError):
        raise TranslationError(tr('Cannot reach Google. Check your internet connection.')) from None
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
        raise TranslationError(tr('Cannot read the translation response. Try again.')) from None
