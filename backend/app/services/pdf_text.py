"""Texts and direction helpers for the patient-facing PDFs (prescription, posture report).

Labels come from the ``pdf`` area of the patient-text files (app/i18n), in the patient's
language; a key a language lacks shows English for that key. Numbers are never formatted
by a locale: every digit printed here is 0-9 in every language (LANG-2b safety rule).

Mixed direction: a value that is not in the page's language (a name, an exercise title, a
date, a phone number, a dose) is wrapped in ``<bdi dir="ltr|rtl">``. WeasyPrint only isolates
a ``bdi`` that has an explicit ``dir``, so the direction is chosen here from the first strong
letter of the value. The shared letterhead escapes its values, so for those the same effect
is made with Unicode isolate characters instead of tags.
"""

from __future__ import annotations

import html
import re
import unicodedata

from app import i18n

AREA = "pdf"

_PLACEHOLDER = re.compile(r"\{(\w+)\}")

# Unicode isolates (UAX 9): first-strong, left-to-right, right-to-left, and the closer.
FSI, LRI, RLI, PDI = "\u2068", "\u2066", "\u2067", "\u2069"


def label(key: str, lang: str | None, *, area: str = AREA, **values: object) -> str:
    """Text of ``key`` in ``lang``; English for the key when the language lacks it."""
    chosen = i18n.texts(i18n.pick_language(lang), area) or {}
    text = chosen.get(key)
    if text is None or not text.strip():
        text = (i18n.texts(i18n.DEFAULT_LANGUAGE, area) or {})[key]
    return _PLACEHOLDER.sub(lambda m: str(values.get(m.group(1), m.group(0))), text)


def text_direction(value: str) -> str:
    """"rtl" when the first strong letter of ``value`` is right to left, else "ltr"."""
    for char in value:
        kind = unicodedata.bidirectional(char)
        if kind in ("R", "AL"):
            return "rtl"
        if kind == "L":
            return "ltr"
    return "ltr"


def bdi(value: object, lang: str | None = None, *, force: str | None = None) -> str:
    """``value`` escaped and, on a right to left page, isolated with an explicit direction.

    On a left to right page a value that is itself right to left (an Arabic name on an English
    page) is isolated too; an ordinary left to right value there needs no tag.
    """
    raw = "" if value is None else str(value)
    if not raw:
        return ""
    page = i18n.direction(i18n.pick_language(lang))
    own = force or text_direction(raw)
    escaped = html.escape(raw)
    if page == "ltr" and own == "ltr":
        return escaped
    return f'<bdi dir="{own}">{escaped}</bdi>'


def isolate(value: str, lang: str | None = None) -> str:
    """The same isolation for text that is escaped later (the letterhead): Unicode isolates."""
    if not value:
        return value
    page = i18n.direction(i18n.pick_language(lang))
    own = text_direction(value)
    if page == "ltr" and own == "ltr":
        return value
    return f"{LRI if own == 'ltr' else RLI}{value}{PDI}"


def ascii_digits(text: str) -> str:
    """``text`` with any non-ASCII decimal digit turned into 0-9 (belt and braces)."""
    return "".join(str(unicodedata.digit(c)) if c.isdigit() and not c.isascii() else c for c in text)


def label_html(key: str, lang: str | None, **html_values: str) -> str:
    """Text of ``key`` escaped, with each ``{name}`` replaced by ready-made HTML (for example a ``bdi``)."""
    markers = {name: f"\x00{name}\x00" for name in html_values}
    escaped = html.escape(label(key, lang, **markers))
    for name, value in html_values.items():
        escaped = escaped.replace(markers[name], value)
    return escaped


def block_dir(value: object, lang: str | None = None) -> str:
    """`` dir="ltr"`` / `` dir="rtl"`` for a paragraph of stored text that runs the other way
    from the page; empty when it runs the same way (so a page in English is unchanged)."""
    raw = "" if value is None else str(value)
    page = i18n.direction(i18n.pick_language(lang))
    own = text_direction(raw)
    return "" if own == page else f' dir="{own}"'


def bdi_html(fragment: str, lang: str | None = None, *, dir: str = "ltr") -> str:
    """Ready-made HTML wrapped in ``<bdi dir>`` on a page that runs right to left; unchanged
    on a left to right page (so an English page stays byte for byte as it was)."""
    page = i18n.direction(i18n.pick_language(lang))
    if page == "ltr" and dir == "ltr":
        return fragment
    return f'<bdi dir="{dir}">{fragment}</bdi>'
