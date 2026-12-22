"""Fonts, language and direction for the patient PDFs (prescription, posture report).

One CSS font stack serves every language: Inter first (the brand face, Latin
only), then the Noto face of each script the registry languages use. Text is
drawn glyph by glyph from the first face in the list that has it, so no code
looks at the language to choose a font, and Latin text (names, numbers,
English labels) keeps its look on every page.

The Noto files are installed by backend/Dockerfile (a build stage copies only the files
listed here). Where fonts-noto-core is installed from the system package
(CI, a developer machine) the same files are found in the Noto folder.

Right to left pages (Urdu, Arabic) get ``dir="rtl"`` on <html> from the
registry. The page CSS uses logical properties (margin-inline-start, text-align:
start) so one template serves both directions.
"""

from __future__ import annotations

import os
import re
from html import escape
from pathlib import Path

from app.i18n import DEFAULT_LANGUAGE, direction, pick_language

# CSS family name -> files (regular and bold). Add a script here, nowhere else.
FONT_FILES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Noto Sans", ("NotoSans-Regular.ttf", "NotoSans-Bold.ttf")),  # Latin extended, Cyrillic
    ("Noto Sans Devanagari", ("NotoSansDevanagari-Regular.ttf", "NotoSansDevanagari-Bold.ttf")),
    ("Noto Sans Bengali", ("NotoSansBengali-Regular.ttf", "NotoSansBengali-Bold.ttf")),  # also Assamese
    ("Noto Sans Gurmukhi", ("NotoSansGurmukhi-Regular.ttf", "NotoSansGurmukhi-Bold.ttf")),
    ("Noto Sans Gujarati", ("NotoSansGujarati-Regular.ttf", "NotoSansGujarati-Bold.ttf")),
    ("Noto Sans Oriya", ("NotoSansOriya-Regular.ttf", "NotoSansOriya-Bold.ttf")),
    ("Noto Sans Tamil", ("NotoSansTamil-Regular.ttf", "NotoSansTamil-Bold.ttf")),
    ("Noto Sans Telugu", ("NotoSansTelugu-Regular.ttf", "NotoSansTelugu-Bold.ttf")),
    ("Noto Sans Kannada", ("NotoSansKannada-Regular.ttf", "NotoSansKannada-Bold.ttf")),
    ("Noto Sans Malayalam", ("NotoSansMalayalam-Regular.ttf", "NotoSansMalayalam-Bold.ttf")),
    ("Noto Sans Arabic", ("NotoSansArabic-Regular.ttf", "NotoSansArabic-Bold.ttf")),  # Arabic and Urdu
)

# The brand's own face first; the Noto families after it, then the generic fallback.
NOTO_FAMILIES = ", ".join(f"'{family}'" for family, _ in FONT_FILES)
FONT_STACK = f"'Inter', {NOTO_FAMILIES}, sans-serif"

# Where the files live: the folder the Dockerfile copies them to, then the system package's.
_DEFAULT_DIRS = (
    "/usr/share/fonts/truetype/av-noto",
    "/usr/share/fonts/truetype/noto",
)


def font_dirs() -> tuple[Path, ...]:
    extra = os.environ.get("AV_PDF_FONT_DIRS", "")
    return tuple(Path(p) for p in [*filter(None, extra.split(os.pathsep)), *_DEFAULT_DIRS])


def font_path(filename: str) -> Path | None:
    for folder in font_dirs():
        candidate = folder / filename
        if candidate.is_file():
            return candidate
    return None


_FAMILY_DECLARATION = re.compile(r"(font-family\s*:\s*)([^;}\"]*?)(\s*)(?=[;}\"])", re.IGNORECASE)


def with_script_fonts(css: str) -> str:
    """Put the Noto families before the closing ``sans-serif`` of every font-family in ``css``.

    The shared letterhead and brand CSS names Inter, Helvetica or Plus Jakarta Sans and ends in
    the generic ``sans-serif``. Latin text keeps those faces; any other script falls through
    to the Noto face that has it. Declarations without ``sans-serif`` are left alone.
    """

    def widen(match: re.Match[str]) -> str:
        names = match.group(2)
        if not names.rstrip().lower().endswith("sans-serif") or "Noto Sans Devanagari" in names:
            return match.group(0)
        head = names.rstrip()[: -len("sans-serif")].rstrip()
        head = head if head.endswith(",") or not head else head + ","
        return f"{match.group(1)}{head} {NOTO_FAMILIES}, sans-serif{match.group(3)}"

    return _FAMILY_DECLARATION.sub(widen, css)


# Letter spacing pulls joined scripts (Arabic, Urdu) apart and mis-spaces Indic conjuncts, so
# only the languages written in Latin or Cyrillic keep the spaced small caps of the design.
_SPACED_LANGUAGES = ("en", "es", "fr", "ru")
SCRIPT_SAFETY_CSS = (
    "html"
    + "".join(f":not(:lang({code}))" for code in _SPACED_LANGUAGES)
    + " * { letter-spacing: normal !important; }"
)

# The letterhead (report_letterhead.py, CRM lane) is the clinic's mark on the left and AV's on
# the right on every page (brand rule), and carries phone numbers and an English footer line.
# It stays left to right on a right to left page; the rest of the page mirrors.
LETTERHEAD_LTR_CSS = ".cl-band, .cl-footer { direction: ltr; }"

# One block appended to each PDF's CSS, after the letterhead CSS.
PDF_LANGUAGE_CSS = f"{LETTERHEAD_LTR_CSS}\n{SCRIPT_SAFETY_CSS}"


def pdf_language(code: str | None) -> tuple[str, str]:
    """(language code, direction) a PDF is written in: the registry's offered languages, else English."""
    lang = pick_language(code) if code else DEFAULT_LANGUAGE
    return lang, direction(lang)


def html_open_tag(code: str | None) -> str:
    """``<html lang=".." dir="..">`` for a PDF in ``code``."""
    lang, dir_ = pdf_language(code)
    return f'<html lang="{escape(lang)}" dir="{dir_}">'
