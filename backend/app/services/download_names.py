"""File names for every generated PDF download (N2, 30 Nov 2026).

One rule for the whole suite: ``<Patient Name> (<document number>).pdf``

    Priya Sharma (INV-2627-000012).pdf     invoice
    Priya Sharma (RCP-2627-000031).pdf     receipt, one per payment
    Priya Sharma (ASC-RX-000007).pdf       prescription
    Priya Sharma (ASC-POS-000004).pdf      posture screening report
    Priya Sharma (ASC-PSY-000002).pdf      psychosocial summary

The name is built here, on the server, and sent in Content-Disposition with
a safe ASCII ``filename`` plus an RFC 5987 ``filename*`` when the patient
name is not plain ASCII (Hindi and other scripts keep their own letters in
the saved file). The frontends read the same header and fall back to the
same rule if the browser hides it.
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import quote

# Windows + macOS + Linux illegal file name characters, and all control characters.
_ILLEGAL = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')
_SPACES = re.compile(r"\s+")

_MAX_NAME = 80
_MAX_NUMBER = 40
_FALLBACK_NAME = "Patient"
_FALLBACK_NUMBER = "document"


def clean_part(value: str | None, *, limit: int) -> str:
    """Remove characters that cannot be in a file name, tidy spaces, cap length.

    Letters of any script are kept. Leading and trailing dots and spaces are
    dropped (Windows refuses them), and a name made only of dots is empty."""

    text = unicodedata.normalize("NFC", str(value or ""))
    text = _ILLEGAL.sub(" ", text)
    text = _SPACES.sub(" ", text).strip(" .")
    return text[:limit].strip(" .")


def document_filename(patient_name: str | None, document_number: str | None) -> str:
    """``<Patient Name> (<document number>).pdf``; never empty, never illegal."""

    name = clean_part(patient_name, limit=_MAX_NAME) or _FALLBACK_NAME
    number = clean_part(document_number, limit=_MAX_NUMBER) or _FALLBACK_NUMBER
    return f"{name} ({number}).pdf"


def _ascii(value: str) -> str:
    """Accents lose their marks, letters of other scripts drop out."""

    plain = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    return _SPACES.sub(" ", _ILLEGAL.sub(" ", plain)).strip(" .")


def document_disposition(patient_name: str | None, document_number: str | None) -> str:
    """Content-Disposition value for a generated PDF.

    Always a quoted ASCII ``filename`` (a name written only in another script
    becomes "Patient"); when the real name is not ASCII, also the RFC 5987
    ``filename*=UTF-8''...`` form carrying the real letters."""

    filename = document_filename(patient_name, document_number)
    number = clean_part(document_number, limit=_MAX_NUMBER) or _FALLBACK_NUMBER
    name = clean_part(patient_name, limit=_MAX_NAME)
    fallback = f"{_ascii(name) or _FALLBACK_NAME} ({_ascii(number) or _FALLBACK_NUMBER}).pdf"
    value = f'attachment; filename="{fallback}"'
    if fallback != filename:
        value += f"; filename*=UTF-8''{quote(filename, safe='')}"
    return value


def attachment_disposition(label: str | None, extension: str | None) -> str:
    """Content-Disposition for an uploaded file, safe for names in any script."""

    stem = clean_part(label, limit=_MAX_NAME) or _FALLBACK_NUMBER
    ext = re.sub(r"[^A-Za-z0-9]", "", extension or "")[:8].lower()
    if ext and stem.lower().endswith(f".{ext}"):
        stem = stem[: -(len(ext) + 1)].strip(" .") or _FALLBACK_NUMBER
    suffix = f".{ext}" if ext and ext != "bin" else ""
    filename = f"{stem}{suffix}"
    fallback = f"{_ascii(stem) or _FALLBACK_NUMBER}{suffix}"
    value = f'attachment; filename="{fallback}"'
    if fallback != filename:
        value += f"; filename*=UTF-8''{quote(filename, safe='')}"
    return value
