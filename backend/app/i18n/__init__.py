"""Patient-facing texts: one registry, one flat JSON file per language and area.

    registry.json                 the languages (code, own name, English name,
                                  direction, date locale, live) and the areas
    locales/<code>/<area>.json    key -> text, for screener / booking / whatsapp / report

English is the source: every key exists there, and a language may leave any key
out (the page then shows English for that key only). Adding a language needs
no code change: put its files in ``locales/<code>/`` and, when it is ready for
patients, set ``live`` to true in the registry. The backend serves the registry
and one area in one language on ``/api/v1/i18n/public/...``; the report texts
the backend writes itself (summary phrases, resource titles) come from the
``report`` area through ``translate``.

Consent and PHQ-9 / GAD-7 are not here: they live next to their own code
(screening/consent.py, screening/instruments/) because they need approved or
official text, word for word. Text typed by staff never goes through here.
"""

from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
LOCALES = HERE / "locales"
REGISTRY_FILE = HERE / "registry.json"

DEFAULT_LANGUAGE = "en"
# Texts the backend itself writes into a response (report summary phrases, resources).
BACKEND_AREA = "report"

_CODE = re.compile(r"^[a-z]{2,3}$")


@lru_cache(maxsize=1)
def registry() -> dict[str, Any]:
    return json.loads(REGISTRY_FILE.read_text(encoding="utf-8"))


def areas() -> tuple[str, ...]:
    return tuple(registry()["areas"])


def all_languages() -> list[dict[str, Any]]:
    return list(registry()["languages"])


def language_codes() -> tuple[str, ...]:
    return tuple(entry["code"] for entry in all_languages())


def is_production() -> bool:
    from app.core.config import settings

    return settings.ENVIRONMENT.strip().lower() == "production"


def offered_languages(production: bool | None = None) -> list[dict[str, Any]]:
    """Languages patients may be offered: only ``live`` ones in production, all of them elsewhere (staging)."""
    prod = is_production() if production is None else production
    return [entry for entry in all_languages() if entry["live"] or not prod]


def offered_codes(production: bool | None = None) -> tuple[str, ...]:
    return tuple(entry["code"] for entry in offered_languages(production))


@lru_cache(maxsize=64)
def _read(code: str, area: str) -> dict[str, str] | None:
    path = LOCALES / code / f"{area}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def texts(code: str, area: str) -> dict[str, str] | None:
    """The flat key -> text file of a language and area; None when it has none."""
    if code not in language_codes() or area not in areas():
        return None
    return _read(code, area)


@lru_cache(maxsize=1)
def version() -> str:
    """Changes whenever the registry or any text file changes. Part of the public address."""
    digest = hashlib.sha256()
    digest.update(REGISTRY_FILE.read_bytes())
    for path in sorted(LOCALES.glob("*/*.json")):
        digest.update(str(path.relative_to(LOCALES)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def normalize_language(code: str | None) -> str | None:
    """"hi-IN", "HI", " hi " -> "hi". Anything that is not a 2-3 letter code -> None."""
    if not code:
        return None
    primary = code.strip().lower().replace("_", "-").split("-")[0]
    return primary if _CODE.match(primary) else None


def pick_language(code: str | None) -> str:
    """The language the backend serves for ``code``: in the registry and offered here; else English."""
    normalized = normalize_language(code)
    return normalized if normalized in offered_codes() else DEFAULT_LANGUAGE


def translate(key: str, lang: str | None, default: str | None = None) -> str:
    """Text for ``key`` in ``lang``; English for this key when the language lacks it.

    ``default`` is used only when even English has no such key.
    """
    chosen = texts(pick_language(lang), BACKEND_AREA) or {}
    text = chosen.get(key)
    if text is not None and text.strip():
        return text
    english = texts(DEFAULT_LANGUAGE, BACKEND_AREA) or {}
    if key in english:
        return english[key]
    if default is None:
        raise KeyError(key)
    return default


def direction(code: str | None) -> str:
    """"ltr" or "rtl" for a language code, from the registry; unknown codes read left to right."""
    normalized = normalize_language(code)
    for entry in all_languages():
        if entry["code"] == normalized:
            return "rtl" if entry.get("direction") == "rtl" else "ltr"
    return "ltr"
