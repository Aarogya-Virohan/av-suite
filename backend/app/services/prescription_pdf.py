"""
Exercise prescription PDF: template, image embedding and rendering.

The look follows the posture report (app/services/posture/pdf_service.py):
same palette, fonts, letterhead band, cream page, watermark and "powered by"
footer. The brand helpers come from app/services/brand.py, shared with the
posture report, so both documents stay in step when the brand changes.

Speed, 20 October 2026: the old template pointed <img> at the exercise's
remote image URL, so WeasyPrint downloaded every image one after another at
full size while blocking the event loop (about 18 s and 2.8 MB for a short
prescription). Images are now fetched here in parallel with a timeout,
shrunk with Pillow, cached in memory and embedded as data URIs, and the
render itself runs in a worker thread.
"""

from __future__ import annotations

import asyncio
import base64
import html
import io
import ipaddress
import logging
import socket
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, datetime
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

import httpx

from app.services.brand import (
    BAND_END,
    BAND_TINT,
    INK,
    MUTED,
    RULE_SOFT,
    font_faces,
)
from app import i18n
from app.schemas.age_dob import current_age
from app.services.exercise_structure import RX_BLOCKED
from app.services.instruction_points import instruction_points
from app.services.pdf_text import bdi, block_dir, isolate, label, label_html
from app.services.pdf_fonts import PDF_LANGUAGE_CSS, html_open_tag, with_script_fonts
from app.services.report_letterhead import (
    ClinicBrand,
    PatientBox,
    age_sex_text,
    clinical_band_html,
    clinical_footer_html,
    clinical_page_css,
    format_address,
    letterhead_logo,
    patient_box_html,
)

try:
    from weasyprint import HTML
except (ImportError, OSError):  # pragma: no cover - native libs missing
    HTML = None

logger = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")
DOC_TITLE = "Home Exercise Programme"
# Founders' feedback 23 Oct 2026, item 4 (was "Physical Therapy & Rehabilitation").
LETTERHEAD_SUBTITLE = "Exercise Prescription Tool"

# Stop-pain line closing every prescription (plan C5, EL-D-015). Founders can
# change the wording at any time; it lives only here.
# Printed as bullet points, one per line (issue 3, 9 Dec 2026).
SAFETY_POINTS = (
    "Prepared for {patient} only; please do not share.",
    "Breathe normally and do not hold your breath.",
    "Stop and contact your physiotherapist if you feel sharp or increasing pain, "
    "pain spreading into an arm or leg, numbness or tingling, dizziness or new swelling.",
    "For chest pain or breathlessness, stop exercising and go to the nearest emergency "
    "department, or call 112.",
)
SAFETY_NOTE = " ".join(SAFETY_POINTS)


def safety_points(patient_name: str) -> list[str]:
    """RR-7: the safety points, with the patient's name filled in (English)."""
    name = (patient_name or "the patient").strip() or "the patient"
    return [point.format(patient=name) for point in SAFETY_POINTS]


def safety_points_html(patient_name: str, lang: str | None) -> list[str]:
    """The safety points in the patient's language, as HTML: the name is isolated so it
    keeps its own direction inside the sentence."""
    name = (patient_name or "").strip() or label("rx.patientFallback", lang)
    return [label_html(f"rx.safety.{n}", lang, patient=bdi(name, lang)) for n in range(1, len(SAFETY_POINTS) + 1)]


def safety_note(patient_name: str) -> str:
    """The safety points as one text."""
    return " ".join(safety_points(patient_name))


CAREGIVER_LABEL = "Caregiver-assisted"
SAFETY_RED = "#b03a2e"  # the safety line's rule, as before Round 4

# Image fetching limits.
IMAGE_TIMEOUT_S = 6.0
IMAGE_MAX_BYTES = 8 * 1024 * 1024
IMAGE_MAX_PX = 1400
IMAGE_CONCURRENCY = 6
IMAGE_CACHE_SIZE = 256
_MAX_REDIRECTS = 3

_image_cache: "OrderedDict[str, str]" = OrderedDict()


# --------------------------------------------------------------------------
# Data passed to the template
# --------------------------------------------------------------------------


@dataclass
class RxItem:
    title: str
    body_part: str
    instructions: str
    sets: int
    reps: int
    hold: int
    frequency: str
    note: str | None
    image_url: str | None
    image_src: str = ""
    # The clinic's own photos (front, side) as data URIs, EL-D-004. They print
    # as an extra block under the exercise; the library picture stays.
    exercise_id: str | None = None
    photo_srcs: list[str] = field(default_factory=list)
    photo_angles: list[str] = field(default_factory=list)  # same order as photo_srcs
    # EL-D-013 / EL-D-014: caregiver label and the side the therapist picked.
    rx_mode: str = "PATIENT"
    side: str | None = None
    # Tried in turn when image_url cannot be fetched (EL-7 fallback order).
    alt_image_urls: list[str] = field(default_factory=list)
    # EL-D-023: set only when a translation fits; title and instructions stay English.
    translated_title: str | None = None
    translated_instructions: str = ""
    # The body part of a clinic's own exercise prints as the clinic wrote it.
    part_as_written: bool = False

    @property
    def by_time(self) -> bool:
        """Done for a time that the note gives ("10 to 15 minutes"), not in sets and
        reps: saved as 1 x 1 without a hold (EL-D-022)."""
        return self.sets == 1 and self.reps == 1 and not self.hold and bool((self.note or "").strip())

    @property
    def in_clinic(self) -> bool:
        """Done by the therapist in the clinic, never at home (EL-D-020)."""
        return self.rx_mode == RX_BLOCKED


@dataclass
class RxDoc:
    rx_id: str
    clinic_name: str
    physio_name: str
    patient_name: str
    patient_phone: str | None
    patient_dob: date | None
    prescribed_on: datetime | None
    physio_notes: str | None
    items: list[RxItem] = field(default_factory=list)
    # "ADP-000003"; empty = row left out. Label on the PDF is "Patient ID".
    patient_id: str | None = None
    # Raw clinics.branding_logo_url; resolved into clinic_logo_src at render.
    clinic_logo: str | None = None
    clinic_logo_src: str = ""
    # Clinic profile shown on the letterhead (D-036); empty fields are left out.
    address_line: str | None = None
    city: str | None = None
    state: str | None = None
    pincode: str | None = None
    phone: str | None = None
    email: str | None = None
    website: str | None = None
    # Round 4 (BR-b, BR-h, BR-l, D-043).
    display_doctor_name: str | None = None
    logo_bg_mode: str = "as_is"
    clinic_logo_render: str | None = None
    document_number: str | None = None
    patient_age: int | None = None
    patient_sex: str | None = None
    # Language of the document (registry code). Sets lang and dir on <html>; English when empty.
    lang: str = "en"

    @property
    def home_items(self) -> list[RxItem]:
        return [it for it in self.items if not it.in_clinic]

    @property
    def clinic_items(self) -> list[RxItem]:
        return [it for it in self.items if it.in_clinic]


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------


def display_title(raw: str) -> str:
    """Same rule as the library (displayTitle.ts): titles show as written,
    except titles mostly in capitals ("CHIN TUCKS"), shown in sentence case."""
    title = " ".join((raw or "").split())
    letters = [c for c in title if c.isascii() and c.isalpha()]
    if not letters:
        return title
    upper = sum(1 for c in letters if c.isupper())
    text = title.lower() if upper / len(letters) >= 0.6 else title
    return text[:1].upper() + text[1:]


def _esc(value: object) -> str:
    return html.escape(str(value)) if value not in (None, "") else ""


def ist_date(value: datetime | None) -> date:
    """Calendar date in India. A naive datetime is taken as UTC."""
    if value is None:
        return datetime.now(IST).date()
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZoneInfo("UTC"))
    return value.astimezone(IST).date()


def display_date(d: date, lang: str | None = None) -> str:
    """"1 Dec 2026" in English; DD/MM/YYYY in every other language."""
    if i18n.pick_language(lang) != i18n.DEFAULT_LANGUAGE:
        return d.strftime("%d/%m/%Y")
    return d.strftime("%d %b %Y").lstrip("0")


# The frequencies the Exercise Library offers (DosageFields.tsx), lower case -> text key.
FREQUENCY_KEYS = {
    "daily": "rx.freq.daily",
    "twice daily": "rx.freq.twiceDaily",
    "3 times daily": "rx.freq.threeTimesDaily",
    "every other day": "rx.freq.everyOtherDay",
    "as needed": "rx.freq.asNeeded",
    "once daily": "rx.freq.onceDaily",
}


def frequency_text(stored: str, lang: str | None) -> str:
    """A listed frequency in the patient's language; English and any other text as stored."""
    key = FREQUENCY_KEYS.get((stored or "").strip().lower())
    if key and i18n.pick_language(lang) != i18n.DEFAULT_LANGUAGE:
        return label(key, lang)
    return stored


# The body parts of the library, lower case -> text key (EL-D-023).
BODY_PART_KEYS = {
    "general": "rx.part.general",
    "whole body": "rx.part.wholeBody",
    "shoulder": "rx.part.shoulder",
    "hip": "rx.part.hip",
    "hand": "rx.part.hand",
    "lower back": "rx.part.lowerBack",
    "knee": "rx.part.knee",
    "balance & gait": "rx.part.balanceGait",
    "ankle & foot": "rx.part.ankleFoot",
    "neck": "rx.part.neck",
    "thoracic": "rx.part.thoracic",
    "pelvis": "rx.part.pelvis",
    "elbow": "rx.part.elbow",
    "cardiopulmonary": "rx.part.cardiopulmonary",
    "neuro": "rx.part.neuro",
    "sports": "rx.part.sports",
    "jaw": "rx.part.jaw",
    "vestibular": "rx.part.vestibular",
    "respiratory": "rx.part.respiratory",
    "general strength": "rx.part.generalStrength",
    "paediatric": "rx.part.paediatric",
    "mobility & flexibility": "rx.part.mobilityFlexibility",
    "older adult": "rx.part.olderAdult",
    "post-op rehab": "rx.part.postOpRehab",
    "upper back": "rx.part.upperBack",
    "arms": "rx.part.arms",
    "face": "rx.part.face",
    "legs": "rx.part.legs",
}


def body_part_text(item: RxItem, lang: str | None) -> str:
    """A library body part in the patient's language; English and any other text as stored."""
    key = None if item.part_as_written else BODY_PART_KEYS.get(item.body_part.strip().lower())
    if key and i18n.pick_language(lang) != i18n.DEFAULT_LANGUAGE:
        return label(key, lang)
    return item.body_part


def shown_title(item: RxItem) -> str:
    """The translated name as it was written, else the English one. display_title is for
    English only: it would turn "SLR" inside a translated name into small letters."""
    return " ".join(item.translated_title.split()) if item.translated_title else display_title(item.title)


def _title_html(item: RxItem, lang: str) -> str:
    """The name, isolated. A translated one runs in the direction of its language, also
    when it begins with a Latin word ("SLR ...")."""
    own = i18n.direction(i18n.pick_language(lang)) if item.translated_title else None
    return bdi(shown_title(item), lang, force=own)


def _english_name_html(item: RxItem, lang: str) -> str:
    """The English name under a translated one, small, so the therapist finds it too."""
    english = display_title(item.title)
    if not item.translated_title or shown_title(item).casefold() == english.casefold():
        return ""
    return f'<p class="ex-en">{bdi(english, lang)}</p>'


def age_on(dob: date, on: date) -> int:
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def rx_reference(rx_id: str) -> str:
    return "RX-" + rx_id.replace("-", "")[:8].upper()


# --------------------------------------------------------------------------
# Images
# --------------------------------------------------------------------------


def _is_public_host(host: str) -> bool:
    """False for loopback, private, link-local and similar addresses, so an
    exercise image URL can never make the server call into its own network."""
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            return False
    return bool(infos)


def _shrink_to_data_uri(raw: bytes) -> str:
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(raw)) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            bg = Image.new("RGB", img.size, (255, 255, 255))  # white page (Round 4)
            bg.paste(img, mask=img.getchannel("A"))
            img = bg
        else:
            img = img.convert("RGB")
        img.thumbnail((IMAGE_MAX_PX, IMAGE_MAX_PX))
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=80, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode("ascii")


async def _download(client: httpx.AsyncClient, url: str) -> bytes | None:
    for _ in range(_MAX_REDIRECTS + 1):
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname:
            return None
        if not await asyncio.to_thread(_is_public_host, parts.hostname):
            return None
        async with client.stream("GET", url) as resp:
            if resp.is_redirect and "location" in resp.headers:
                url = urljoin(url, resp.headers["location"])
                continue
            if resp.status_code != 200:
                return None
            chunks, size = [], 0
            async for chunk in resp.aiter_bytes():
                size += len(chunk)
                if size > IMAGE_MAX_BYTES:
                    return None
                chunks.append(chunk)
            return b"".join(chunks)
    return None


async def _fetch_one(client: httpx.AsyncClient, sem: asyncio.Semaphore, url: str) -> str:
    cached = _image_cache.get(url)
    if cached is not None:
        _image_cache.move_to_end(url)
        return cached
    async with sem:
        try:
            raw = await asyncio.wait_for(_download(client, url), IMAGE_TIMEOUT_S)
            if not raw:
                return ""
            data_uri = await asyncio.to_thread(_shrink_to_data_uri, raw)
        except Exception as exc:  # timeout, network, unreadable image
            logger.warning("Prescription image skipped: %s", type(exc).__name__)
            return ""
    _image_cache[url] = data_uri
    while len(_image_cache) > IMAGE_CACHE_SIZE:
        _image_cache.popitem(last=False)
    return data_uri


async def embed_images(
    urls: list[str], transport: httpx.AsyncBaseTransport | None = None
) -> dict[str, str]:
    """Fetch every distinct URL in parallel. Failed ones map to "".
    `transport` is for tests only."""
    unique = list(dict.fromkeys(u for u in urls if u))
    if not unique:
        return {}
    sem = asyncio.Semaphore(IMAGE_CONCURRENCY)
    timeout = httpx.Timeout(IMAGE_TIMEOUT_S, connect=4.0)
    async with httpx.AsyncClient(
        timeout=timeout, follow_redirects=False, transport=transport
    ) as client:
        results = await asyncio.gather(*(_fetch_one(client, sem, u) for u in unique))
    return dict(zip(unique, results))


# --------------------------------------------------------------------------
# Template
# --------------------------------------------------------------------------


def clinic_brand(doc: RxDoc) -> ClinicBrand:
    """The letterhead for this prescription (Round 4, BR-e..BR-i)."""
    return ClinicBrand(
        name=doc.clinic_name or "",
        logo_src=doc.clinic_logo_src,
        logo_bg_mode=doc.logo_bg_mode,
        doctor_name=doc.display_doctor_name or "",
        phone=doc.phone or "",
        email=doc.email or "",
        address=format_address(doc.address_line, doc.city, doc.state, doc.pincode),
        website=doc.website or "",
    )


def document_number(doc: RxDoc) -> str:
    """D-043 number stored on the row; the old reference for a row without one."""
    return doc.document_number or rx_reference(doc.rx_id)


def _patient_box(doc: RxDoc, on: date) -> str:
    # The same age as every other screen: from the date of birth when there is
    # one (on the day of the prescription), else the stored age.
    age = current_age(doc.patient_age, doc.patient_dob, on)
    # The letterhead escapes its values, so on a page that runs right to left each value
    # is isolated with Unicode isolates (a name, an ID, a date and a number keep their own order).
    lang = doc.lang

    def iso(value: str) -> str:
        return isolate(value or "", lang)

    return patient_box_html(
        PatientBox(
            name=iso(doc.patient_name),
            patient_id=iso(doc.patient_id or ""),
            age_sex=iso(age_sex_text(age, doc.patient_sex, lang)),
            date=iso(display_date(on, lang)),
            therapist=iso(doc.physio_name or ""),
            report_no=iso(document_number(doc)),
        ),
        lang=lang,
    )


def _photos_html(item: RxItem, lang: str = "en") -> str:
    """The library picture. The clinic's own photos print in their own block."""
    if item.image_src:
        return f'<img src="{item.image_src}" alt="" />'
    return f'<div class="noimg">{_esc(label("rx.noImage", lang))}</div>'


def _angle_label(angle: str, lang: str) -> str:
    key = f"rx.angle.{angle.strip().lower()}"
    if angle.strip().lower() in ("front", "side"):
        return label(key, lang)
    return angle.capitalize()


def _clinic_photos_html(item: RxItem, lang: str = "en") -> str:
    """The clinic's own photos of this exercise, under its card (issue 2)."""
    pairs = [(src, angle) for src, angle in zip(item.photo_srcs, item.photo_angles or [""] * len(item.photo_srcs)) if src][:2]
    if not pairs:
        return ""
    cells = "".join(
        f'<td><img src="{src}" alt="" />'
        + (f'<p class="cp-cap">{bdi(_angle_label(angle, lang), lang)}</p>' if angle else "")
        + "</td>"
        for src, angle in pairs
    )
    return (
        '<div class="clinic-photos">'
        f'<p class="cp-title">{label_html("rx.clinicPhotos", lang, exercise=_title_html(item, lang))}</p>'
        f'<table class="pair"><tr>{cells}</tr></table></div>'
    )


def _exercise_card(index: int, item: RxItem, lang: str = "en") -> str:
    """BR-j: picture on the left half, name, description and dose on the right."""
    # The hold is a number and a unit in the patient's language ("5 s"); digits stay 0-9 and
    # the pair is isolated, so a unit that falls back to English still reads "5 s" in an
    # Urdu or Arabic page.
    hold = bdi(label("rx.holdSeconds", lang, seconds=item.hold), lang).replace(" ", "&nbsp;") if item.hold else "&ndash;"
    # "1" and "1" would mislead the patient when the note gives the time.
    sets, reps = ("&ndash;" if item.by_time else bdi(n, lang, force="ltr") for n in (item.sets, item.reps))
    note = (
        f'<div class="ex-note"><p class="lbl">{_esc(label("rx.note", lang))}</p>'
        f'<p{block_dir(item.note, lang)}>{_esc(item.note)}</p></div>'
        if item.note
        else ""
    )
    # Only the brief description prints (plan C3).
    if item.translated_title:
        text, own_dir = item.translated_instructions, ""  # in the language of the page
    else:
        text, own_dir = item.instructions, block_dir(item.instructions, lang)
    points = instruction_points(text)
    if len(points) > 1:  # EL-D-024: easier to read than a paragraph
        instructions = f'<ul class="ex-instr"{own_dir}>{"".join(f"<li>{_esc(p)}</li>" for p in points)}</ul>'
    else:
        instructions = f'<p class="ex-instr"{own_dir}>{_esc(text)}</p>' if text else ""
    flags = ""
    if item.side in ("left", "right"):
        flags += f'<span class="ex-flag">{_esc(label(f"rx.side.{item.side}", lang))}</span>'
    if item.rx_mode == "CAREGIVER":
        flags += f'<span class="ex-flag">{_esc(label("rx.caregiver", lang))}</span>'
    part = f'<p class="ex-part">{bdi(body_part_text(item, lang), lang)}</p>' if item.body_part else ""
    return f"""
<table class="ex-card"><tr>
  <td class="ex-img"><div class="in">{_photos_html(item, lang)}</div></td>
  <td class="ex-body"><div class="in">
    <p class="ex-title"><span class="ex-num">{bdi(f"{index}.", lang, force="ltr")}</span> {_title_html(item, lang)}</p>
    {_english_name_html(item, lang)}{part}
    {f'<p class="ex-flags">{flags}</p>' if flags else ""}
    {instructions}
    <table class="dose grid"><tr><th>{_esc(label("rx.sets", lang))}</th><th>{_esc(label("rx.reps", lang))}</th><th>{_esc(label("rx.hold", lang))}</th><th>{_esc(label("rx.frequency", lang))}</th></tr>
      <tr><td>{sets}</td><td>{reps}</td><td>{hold}</td><td>{bdi(frequency_text(item.frequency, lang), lang)}</td></tr></table>
    {note}
  </div></td>
</tr></table>
"""


def _clinic_row(item: RxItem, lang: str) -> str:
    """Name, side if set, note if any. Never the instructions, a picture or a dose."""
    side = (
        f' <span class="ex-flag">{_esc(label(f"rx.side.{item.side}", lang))}</span>'
        if item.side in ("left", "right")
        else ""
    )
    text = (item.note or "").strip()
    note = f'<p class="ic-note">{bdi(text, lang)}</p>' if text else ""
    return f'<div class="ic-row"><p class="ic-name">{_title_html(item, lang)}{side}</p>{_english_name_html(item, lang)}{note}</div>'


def _clinic_part(items: list[RxItem], lang: str) -> str:
    """The "In clinic" list (EL-D-020). The heading, its line and the first row stay on
    one page, so the heading never stands alone at the bottom."""
    if not items:
        return ""
    first, *rest = [_clinic_row(it, lang) for it in items]
    return (
        '<div class="in-clinic"><div class="ic-top">'
        f'<p class="strip">{_esc(label("rx.clinic.title", lang))}</p>'
        f'<p class="ic-line">{_esc(label("rx.clinic.line", lang))}</p>'
        f'{first}</div>{"".join(rest)}</div>\n'
    )


# Only on a prescription with in-clinic rows: any other one keeps its HTML as it was.
_CLINIC_CSS = f""".in-clinic {{ margin-top: 5mm; }}
.ic-top, .ic-row {{ page-break-inside: avoid; }}
.ic-line {{ font-size: 9.5pt; font-weight: 600; margin-bottom: 1.5mm !important; }}
.ic-row {{ padding: 1.8mm 0; border-bottom: 0.2mm solid {RULE_SOFT}; }}
.ic-name {{ font-size: 10pt; font-weight: 700; color: {INK}; }}
.ic-name .ex-flag {{ margin-inline-start: 1.4mm; }}
.ic-note {{ font-size: 9.5pt; line-height: 1.45; margin-top: 0.8mm !important; white-space: pre-line; overflow-wrap: anywhere; }}
"""


# Only on a prescription that prints a translated exercise, for the same reason.
_TRANSLATED_CSS = f""".ex-en {{ font-size: 8pt; line-height: 1.3; color: {MUTED}; margin-top: 0.6mm !important; }}
.ex-title, .ic-name, .ex-instr, .ex-en, .cp-title {{ overflow-wrap: anywhere; }}
.auto-tr {{ font-size: 8pt; line-height: 1.4; color: {MUTED}; margin-top: 3mm !important; }}
"""


# Only on a prescription that prints a list. The tighter spacing pays for the lines a list
# adds: six exercises still fit on 2 pages (EL-D-024). The text stays 9.5pt.
_LIST_CSS = """ul.ex-instr { line-height: 1.35; margin: 0; margin-top: 1.4mm !important; padding: 0; padding-inline-start: 3.2mm; }
ul.ex-instr + table.dose { margin-top: 2mm; }
ul.ex-instr ~ .ex-note { margin-top: 1.2mm !important; }
"""


# BR-j: exercises per page. 3 chosen (Onkar 26 Nov 23:42); 3 is
# only allowed while the picture stays at least 55 mm tall and the body text
# at least 9.5 pt. Card heights below are sized so the first page (which
# also carries the patient box) holds the same number as the pages after it.
EXERCISES_PER_PAGE = 3
_CARD_H_MM = {2: 94.0, 3: 59.0}
_CARD_GAP_MM = 4.0
_CARD_PAD_MM = 2.0


def card_image_height_mm(per_page: int) -> float:
    return _CARD_H_MM[per_page] - 2 * _CARD_PAD_MM


def _guidance(doc: RxDoc) -> str | None:
    """The app's own starting note prints in the patient's language; every other note prints as written."""
    note = doc.physio_notes
    if doc.lang != "en" and " ".join((note or "").split()) == label("rx.defaultGuidance", "en"):
        return label("rx.defaultGuidance", doc.lang)
    return note


def build_prescription_html(doc: RxDoc, per_page: int | None = None) -> str:
    per_page = per_page or EXERCISES_PER_PAGE
    if per_page not in _CARD_H_MM:
        raise ValueError("per_page must be 2 or 3")
    on = ist_date(doc.prescribed_on)
    brand = clinic_brand(doc)
    home, clinic = doc.home_items, doc.clinic_items
    # Nothing to do at home: it is not a home exercise programme (EL-D-020).
    title_key = "rx.titlePlan" if clinic and not home else "rx.title"
    cards = "".join(
        f'<div class="ex-item">{_exercise_card(i + 1, it, doc.lang)}{_clinic_photos_html(it, doc.lang)}</div>'
        for i, it in enumerate(home)
    )
    card_h = _CARD_H_MM[per_page]
    img_h = card_image_height_mm(per_page)
    guidance = _guidance(doc)
    notes = (
        f'<div class="guidance"><p class="strip">{_esc(label("rx.guidance", doc.lang))}</p>'
        f'<p{block_dir(guidance, doc.lang)}>{_esc(guidance)}</p></div>'
        if guidance
        else ""
    )

    translated = any(it.translated_title for it in doc.items)
    auto_line = f'\n  <p class="auto-tr">{_esc(label("rx.autoTranslated", doc.lang))}</p>' if translated else ""

    list_css = _LIST_CSS if '<ul class="ex-instr"' in cards else ""

    css = with_script_fonts(f"""
{font_faces()}
{clinical_page_css(brand, lang=doc.lang)}
p {{ margin: 0; }}
.ex-card {{ width: 100%; height: {card_h}mm; border-collapse: collapse; table-layout: fixed;
  border: 0.3mm solid {RULE_SOFT}; border-radius: 2.5mm; margin: 0;
  page-break-inside: avoid; }}
.ex-item {{ page-break-inside: avoid; }}
.ex-item + .ex-item {{ margin-top: {_CARD_GAP_MM}mm; }}
.clinic-photos {{ margin-top: 2mm; padding: 2mm; border: 0.3mm solid {RULE_SOFT}; border-radius: 2.5mm; }}
.cp-title {{ font-size: 8pt; font-weight: 600; color: {MUTED}; margin-bottom: 1.5mm !important; }}
.cp-cap {{ font-size: 8pt; color: {MUTED}; margin-top: 0.8mm !important; }}
.clinic-photos img {{ max-width: 100%; max-height: 50mm; width: auto; height: auto; }}
.ex-card td {{ vertical-align: top; padding: 0; }}
.ex-card td.ex-img, .ex-card td.ex-body {{ width: 50%; }}
.ex-img .in {{ height: {img_h}mm; padding: {_CARD_PAD_MM}mm; text-align: center; }}
.ex-body .in {{ padding: {_CARD_PAD_MM}mm; padding-inline-start: 4mm; }}
.ex-img img {{ max-width: 100%; max-height: {img_h}mm; width: auto; height: auto; }}
.pair {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
.pair td {{ width: 50%; padding: 0 0.8mm; text-align: center; vertical-align: middle; }}
.noimg {{ height: {img_h}mm; line-height: {img_h}mm; color: {MUTED}; font-size: 8pt;
  border: 0.3mm dashed {RULE_SOFT}; border-radius: 2mm; }}
.ex-title {{ font-family: 'Plus Jakarta Sans', 'Inter', sans-serif; font-weight: 700; font-size: 12pt;
  line-height: 1.25; color: {INK}; }}
.ex-num {{ color: {BAND_END}; }}
.ex-part {{ font-size: 8pt; font-weight: 600; color: {MUTED}; margin-top: 0.8mm !important; }}
.ex-flags {{ margin-top: 1.6mm !important; }}
.ex-flag {{ display: inline-block; font-size: 8pt; font-weight: 600; color: {INK}; background: {BAND_TINT};
  border: 0.2mm solid {RULE_SOFT}; border-radius: 1.4mm; padding: 0.4mm 1.8mm; margin-inline-end: 1.4mm; }}
.ex-instr {{ font-size: 9.5pt; line-height: 1.45; margin-top: 2.4mm !important; }}
table.dose {{ width: 100%; border-collapse: collapse; margin-top: 3mm; }}
table.dose th, table.dose td {{ padding: 1.2mm 2mm; border: 0.2mm solid {RULE_SOFT}; text-align: start; }}
table.dose td {{ font-size: 10pt; font-weight: 700; }}
.ex-note {{ margin-top: 2.4mm !important; font-size: 9.5pt; }}
.ex-note .lbl {{ font-size: 7.6pt; font-weight: 600; color: {MUTED}; }}
.closing {{ page-break-inside: avoid; margin-top: 5mm; }}
.guidance {{ margin-bottom: 4mm; }}
.safety {{ font-size: 9.5pt; border-inline-start: 0.8mm solid {SAFETY_RED}; margin: 0; padding: 0; padding-inline-start: 7mm; }}
.safety li {{ margin: 0 0 1.2mm 0; }}
{list_css}{_CLINIC_CSS if clinic else ""}{_TRANSLATED_CSS if translated else ""}{PDF_LANGUAGE_CSS}
""")

    return f"""<!DOCTYPE html>
{html_open_tag(doc.lang)}<head><meta charset="utf-8" />
<title>{_esc(label(title_key, doc.lang))} - {_esc(doc.patient_name)}</title>
<style>
{css}
</style></head>
<body>
{clinical_band_html(brand)}
{clinical_footer_html(brand, document_number(doc), lang=doc.lang)}
<p class="doc-title">{_esc(label(title_key, doc.lang))}</p>
{_patient_box(doc, on)}
{cards}
{_clinic_part(clinic, doc.lang)}<div class="closing">
  {notes}
  <p class="strip">{_esc(label("rx.safety", doc.lang))}</p>
  <ul class="safety">{"".join(f"<li>{p}</li>" for p in safety_points_html(doc.patient_name, doc.lang))}</ul>{auto_line}
</div>
</body></html>
"""


def _render(html_content: str) -> bytes:
    if HTML is None:
        raise RuntimeError(
            "PDF generation requires WeasyPrint and its native libraries."
        )
    return HTML(string=html_content).write_pdf()


async def fetch_logo(
    url: str, transport: httpx.AsyncBaseTransport | None = None
) -> bytes | None:
    """Download a remote clinic logo with the same rules as exercise images:
    https only, public hosts only, size cap, timeout. `transport` is for tests."""
    timeout = httpx.Timeout(IMAGE_TIMEOUT_S, connect=4.0)
    async with httpx.AsyncClient(
        timeout=timeout, follow_redirects=False, transport=transport
    ) as client:
        return await asyncio.wait_for(_download(client, url), IMAGE_TIMEOUT_S)


async def render_prescription_pdf(doc: RxDoc) -> bytes:
    """Embed images and the clinic logo, build the HTML and render it off the
    event loop."""
    # In-clinic rows print no picture, so none is downloaded.
    home = [it for it in doc.items if not it.in_clinic]
    images, logo = await asyncio.gather(
        # The library picture stays on every card; clinic photos are extra.
        embed_images([it.image_url for it in home if it.image_url]),
        letterhead_logo(doc.clinic_logo, doc.logo_bg_mode, doc.clinic_logo_render, fetch_logo),
    )
    doc.clinic_logo_src = logo
    for it in home:
        it.image_src = images.get(it.image_url or "", "")
    pending = [it for it in home if not it.image_src]
    for depth in range(max((len(it.alt_image_urls) for it in pending), default=0)):
        pending = [it for it in pending if not it.image_src and depth < len(it.alt_image_urls)]
        if not pending:
            break
        more = await embed_images([it.alt_image_urls[depth] for it in pending])
        for it in pending:
            it.image_src = more.get(it.alt_image_urls[depth], "")
    html_content = build_prescription_html(doc)
    return await asyncio.to_thread(_render, html_content)
