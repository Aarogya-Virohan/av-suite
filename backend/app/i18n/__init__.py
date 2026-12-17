"""Patient-facing texts the backend serves, one dictionary file per language.

Scope today: the summary phrases and resource texts of the shared report.
Consent and questionnaire texts live next to their own code because they
need approval word for word (screening/consent.py, screening/instruments/).

A later language = one new ``messages_<code>.py`` file with a ``MESSAGES``
dict, listed in ``_DICTIONARIES`` below. A missing key falls back to English
for that key only. Text typed by staff (advice, custom links) never goes
through here.
"""

from __future__ import annotations

import re

from app.i18n import messages_en, messages_hi

DEFAULT_LANGUAGE = "en"

_DICTIONARIES: dict[str, dict[str, str]] = {
    "en": messages_en.MESSAGES,
    "hi": messages_hi.MESSAGES,
}

SUPPORTED_LANGUAGES: tuple[str, ...] = tuple(_DICTIONARIES)

_CODE = re.compile(r"^[a-z]{2,3}$")


def normalize_language(code: str | None) -> str | None:
    """"hi-IN", "HI", " hi " -> "hi". Anything that is not a 2-3 letter code -> None."""
    if not code:
        return None
    primary = code.strip().lower().replace("_", "-").split("-")[0]
    return primary if _CODE.match(primary) else None


def pick_language(code: str | None) -> str:
    """The language the backend can serve for ``code``; English when it has none."""
    normalized = normalize_language(code)
    return normalized if normalized in _DICTIONARIES else DEFAULT_LANGUAGE


def translate(key: str, lang: str | None, default: str | None = None) -> str:
    """Text for ``key`` in ``lang``; English for this key when the language lacks it.

    ``default`` is used only when even English has no such key (a resource added
    in code before its texts reach the dictionaries).
    """
    chosen = _DICTIONARIES.get(pick_language(lang), {})
    text = chosen.get(key)
    if text is not None and text.strip():
        return text
    if key in messages_en.MESSAGES:
        return messages_en.MESSAGES[key]
    if default is None:
        raise KeyError(key)
    return default
