"""Exercises the therapist does (rx_mode BLOCKED) on a prescription (EL-D-020).

API: accepted on POST and PATCH in any mix, order kept. PDF: they print only in
the "In clinic" list, never as home exercises; no picture is fetched for them.
A prescription without them keeps its HTML.
"""

from __future__ import annotations

import html as htmllib
import io
import re
import uuid
from datetime import date, datetime, timezone

import pytest
from httpx import AsyncClient
from pypdf import PdfReader
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app import i18n
from app.core.config import settings
from app.enums.product import EntitlementStatus
from app.models.exercise import Exercise
from app.models.patient import Patient
from app.models.product import WorkspaceProduct
from app.services import exercise_photos, prescription_pdf, prescription_service
from app.services.pdf_text import label
from app.services.prescription_pdf import RxDoc, RxItem, build_prescription_html, render_prescription_pdf
from tests.test_prescription_pdf import _FakeStorage, _setup

API = settings.API_V1_PREFIX
LANGS = list(i18n.language_codes())
HEADING, LINE = label("rx.clinic.title", "en"), label("rx.clinic.line", "en")


def _item(title: str, mode: str = "PATIENT", **kw) -> RxItem:
    base = dict(title=title, body_part="Thoracic", instructions=f"How to do {title}.", sets=7, reps=77, hold=0,
                frequency="Every other day", note=None, image_url=f"https://img.test/{title}.png", rx_mode=mode)
    base.update(kw)
    return RxItem(**base)


def _doc(*items: RxItem, lang: str = "en", notes: str | None = "Walk daily.") -> RxDoc:
    return RxDoc(
        rx_id="11111111-1111-1111-1111-111111111111", clinic_name="Grove Physio", physio_name="Asha Rao",
        patient_name="Priya Sharma", patient_phone=None, patient_dob=date(1990, 1, 1), lang=lang,
        prescribed_on=datetime(2026, 12, 23, 5, 0, tzinfo=timezone.utc), physio_notes=notes, items=list(items),
    )


def _clinic_block(page: str) -> str:
    start = page.index('<div class="in-clinic">')
    return page[start:page.index('<div class="closing">', start)]


# ------------------------------------------------------------------ HTML


@pytest.mark.parametrize("lang", LANGS)
def test_home_part_and_page_are_the_same_with_and_without_clinic_rows(lang: str) -> None:
    home = [_item("Bridge"), _item("Assisted standing", "CAREGIVER")]
    plain = build_prescription_html(_doc(*home, lang=lang))
    mixed = build_prescription_html(_doc(_item("PA glide", "BLOCKED"), *home, lang=lang))
    assert "in-clinic" not in plain and "ic-row" not in plain
    # Taking the clinic list and its CSS out gives the home-only page back, byte for byte.
    assert mixed.replace(_clinic_block(mixed), "").replace(prescription_pdf._CLINIC_CSS, "") == plain


def test_mixed_numbers_home_only_and_lists_clinic_rows_before_the_closing() -> None:
    page = build_prescription_html(_doc(
        _item("PA glide", "BLOCKED", note="Grade 2", side="left", photo_srcs=["data:x"], photo_angles=["front"],
              image_src="data:y"),
        _item("Bridge"), _item("Assisted standing", "CAREGIVER"),
    ))
    assert re.findall(r'class="ex-num">(\d+)\.', page) == ["1", "2"]
    assert label("rx.title", "en") in page and label("rx.titlePlan", "en") not in page
    assert page.count("Caregiver-assisted") == 1
    block = _clinic_block(page)
    assert page.index("Assisted standing") < page.index(block) < page.index("Walk daily.")
    for shown in (HEADING, LINE, "PA glide", "Left side", "Grade 2"):
        assert shown in block
    for hidden in ("How to do", "<img", "data:", "77", "Every other day", "Bridge", "Thoracic"):
        assert hidden not in block
    assert "How to do PA glide" not in page and "data:x" not in page and "data:y" not in page


def test_clinic_only_is_a_treatment_plan_without_a_home_part() -> None:
    page = build_prescription_html(_doc(_item("PA glide", "BLOCKED"), notes=None))
    assert page.count("Treatment Plan") == 2  # document title and heading
    assert "Home Exercise Programme" not in page
    assert 'class="ex-card"' not in page and 'class="guidance"' not in page


@pytest.mark.parametrize("note", [None, "", "   "])
def test_an_empty_note_prints_nothing(note: str | None) -> None:
    assert 'class="ic-note"' not in build_prescription_html(_doc(_item("PA glide", "BLOCKED", note=note)))


def test_names_and_notes_are_escaped() -> None:
    page = build_prescription_html(_doc(_item("<b>Glide</b>", "BLOCKED", note="<i>x</i>")))
    assert "<b>Glide" not in page and "<i>x" not in page


@pytest.mark.parametrize("lang", LANGS)
def test_every_language_has_its_own_three_texts(lang: str) -> None:
    page = build_prescription_html(_doc(_item("PA glide", "BLOCKED"), lang=lang))
    for key in ("rx.titlePlan", "rx.clinic.title", "rx.clinic.line"):
        assert htmllib.escape(label(key, lang)) in page
        assert lang == "en" or label(key, lang) != label(key, "en")


# ------------------------------------------------------------------ rendered PDF


@pytest.mark.asyncio
async def test_no_picture_is_downloaded_for_clinic_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    async def embed(urls, transport=None):
        asked.extend(urls)
        return {}

    monkeypatch.setattr(prescription_pdf, "embed_images", embed)
    await render_prescription_pdf(_doc(
        _item("glide", "BLOCKED", alt_image_urls=["https://img.test/glide-2.png"]), _item("bridge"),
    ))
    assert asked == ["https://img.test/bridge.png"]


@pytest.mark.asyncio
@pytest.mark.parametrize("home", range(0, 7))
async def test_a_long_list_runs_over_pages_and_the_heading_never_stands_alone(home: int) -> None:
    clinic = [_item(f"Glide number {n}", "BLOCKED", note="Slow and gentle. " * (25 if n in (0, 7) else 1)) for n in range(15)]
    rows = [_item(f"Home {n}", image_url=None) for n in range(home)]
    pages = [" ".join(p.extract_text().split()) for p in PdfReader(io.BytesIO(await render_prescription_pdf(_doc(*rows, *clinic)))).pages]
    text = " ".join(pages)
    assert all(f"Glide number {n}" in text for n in range(15))
    heading_page = next(p for p in pages if HEADING in p)
    assert LINE in heading_page and "Glide number 0" in heading_page
    assert text.count("Slow and gentle.") == 13 + 2 * 25


# ------------------------------------------------------------------ API


async def _exercise(db: AsyncSession, title: str, mode: str = "PATIENT", **kw) -> str:
    ex = Exercise(title=title, body_part="Thoracic", is_free=True, rx_mode=mode, description=f"How to do {title}.", **kw)
    db.add(ex)
    await db.commit()
    return str(ex.id)


@pytest.fixture
def printed(monkeypatch: pytest.MonkeyPatch) -> list[RxDoc]:
    """The documents handed to the renderer."""
    docs: list[RxDoc] = []

    async def render(doc: RxDoc) -> bytes:
        docs.append(doc)
        return b"%PDF-"

    monkeypatch.setattr(prescription_service, "render_prescription_pdf", render)
    monkeypatch.setattr(prescription_service, "_storage_client", lambda s=_FakeStorage(): s)
    return docs


async def _save(client: AsyncClient, headers, patient_id: uuid.UUID, items: list[dict]) -> dict:
    r = await client.post(f"{API}/prescriptions", headers=headers,
                          json={"patient_id": str(patient_id), "items": items})
    assert r.status_code == 201, r.text
    return r.json()["data"]


async def _print(client: AsyncClient, headers, rx_id: str, docs: list[RxDoc]) -> str:
    r = await client.post(f"{API}/prescriptions/{rx_id}/pdf", headers=headers)
    assert r.status_code == 200, r.text
    return build_prescription_html(docs[-1])


@pytest.mark.asyncio
async def test_home_to_mixed_and_back_reopen_and_save_again(client: AsyncClient, db_session: AsyncSession, printed) -> None:
    _c, _u, patient, bridge, headers = await _setup(db_session)
    glide = await _exercise(db_session, "PA glide", "BLOCKED")
    home = {"exercise_id": str(bridge.id), "sets": 3}
    clinic = {"exercise_id": glide, "note": "Grade 2"}
    rx = await _save(client, headers, patient.id, [home])
    url = f"{API}/prescriptions/{rx['id']}"
    assert "in-clinic" not in await _print(client, headers, rx["id"], printed)

    r = await client.patch(url, headers=headers, json={"items": [clinic, home]})
    assert r.status_code == 200, r.text
    assert "PA glide" in _clinic_block(await _print(client, headers, rx["id"], printed))

    # Reopen, send back what was read: same rows, same order.
    keep = ("exercise_id", "sets", "reps", "hold", "frequency", "note", "side")
    items = [{k: i[k] for k in keep} for i in (await client.get(url, headers=headers)).json()["data"]["items"]]
    assert [i["exercise_id"] for i in items] == [glide, str(bridge.id)]
    r = await client.patch(url, headers=headers, json={"items": items})
    assert [{k: i[k] for k in keep} for i in r.json()["data"]["items"]] == items

    r = await client.patch(url, headers=headers, json={"items": [home]})
    assert r.status_code == 200
    assert "in-clinic" not in await _print(client, headers, rx["id"], printed)


@pytest.mark.asyncio
async def test_side_rule_holds_for_a_clinic_exercise(client: AsyncClient, db_session: AsyncSession, printed) -> None:
    _c, _u, patient, _e, headers = await _setup(db_session)
    epley = await _exercise(db_session, "Epley manoeuvre", "BLOCKED", requires_side=True)
    r = await client.post(f"{API}/prescriptions", headers=headers,
                          json={"patient_id": str(patient.id), "items": [{"exercise_id": epley}]})
    assert r.status_code == 422 and "affected side" in r.text
    rx = await _save(client, headers, patient.id, [{"exercise_id": epley, "side": "right"}])
    assert "Right side" in _clinic_block(await _print(client, headers, rx["id"], printed))


@pytest.mark.asyncio
async def test_an_exercise_that_became_blocked_later_prints_in_the_clinic_part(
    client: AsyncClient, db_session: AsyncSession, printed
) -> None:
    _c, _u, patient, bridge, headers = await _setup(db_session)
    rx = await _save(client, headers, patient.id, [{"exercise_id": str(bridge.id)}])
    await db_session.execute(update(Exercise).where(Exercise.id == bridge.id).values(rx_mode="BLOCKED"))
    await db_session.commit()
    page = await _print(client, headers, rx["id"], printed)
    assert "Bridge" in _clinic_block(page) and "Treatment Plan" in page and 'class="ex-card"' not in page


@pytest.mark.asyncio
async def test_a_template_with_a_clinic_row_fills_a_prescription(client: AsyncClient, db_session: AsyncSession) -> None:
    clinic, _u, patient, bridge, headers = await _setup(db_session)
    patient_id, home_id = patient.id, str(bridge.id)
    db_session.add(WorkspaceProduct(clinic_id=clinic.id, product_id="exercise-library", status=EntitlementStatus.ENABLED))
    glide = await _exercise(db_session, "PA glide", "BLOCKED")
    r = await client.post(f"{API}/exercise-templates", headers=headers, json={
        "name": "Neck week 1", "items": [{"exercise_id": glide, "note": "Grade 2"}, {"exercise_id": home_id}]})
    assert r.status_code == 201, r.text
    rows = r.json()["data"]["items"]
    assert rows[0]["exercise"]["rx_mode"] == "BLOCKED"
    rx = await _save(client, headers, patient_id,
                     [{k: i[k] for k in ("exercise_id", "sets", "reps", "hold", "frequency", "note")} for i in rows])
    assert [i["exercise_id"] for i in rx["items"]] == [glide, home_id]


@pytest.mark.asyncio
async def test_another_clinics_blocked_exercise_is_refused(client: AsyncClient, db_session: AsyncSession) -> None:
    other, *_ = await _setup(db_session)
    _c, _u, patient, _e, headers = await _setup(db_session)
    theirs = await _exercise(db_session, "Their glide", "BLOCKED", clinic_id=other.id)
    r = await client.post(f"{API}/prescriptions", headers=headers,
                          json={"patient_id": str(patient.id), "items": [{"exercise_id": theirs}]})
    assert r.status_code == 422 and "EXERCISE_NOT_AVAILABLE" in r.text


@pytest.mark.asyncio
async def test_clinic_photos_are_loaded_for_home_rows_only(
    client: AsyncClient, db_session: AsyncSession, printed, monkeypatch: pytest.MonkeyPatch
) -> None:
    _c, _u, patient, bridge, headers = await _setup(db_session)
    glide = await _exercise(db_session, "PA glide", "BLOCKED")
    asked: list[uuid.UUID] = []

    async def photos_for(db, clinic_id, ids):
        asked.extend(ids)
        return {}

    monkeypatch.setattr(exercise_photos, "photos_for", photos_for)
    rx = await _save(client, headers, patient.id, [{"exercise_id": glide}, {"exercise_id": str(bridge.id)}])
    await _print(client, headers, rx["id"], printed)
    assert asked == [bridge.id]


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["hi", "ur"])
async def test_the_patients_language_is_used(client: AsyncClient, db_session: AsyncSession, printed, lang: str) -> None:
    _c, _u, patient, _e, headers = await _setup(db_session)
    await db_session.execute(update(Patient).where(Patient.id == patient.id).values(preferred_language=lang))
    await db_session.commit()
    glide = await _exercise(db_session, "PA glide", "BLOCKED")
    rx = await _save(client, headers, patient.id, [{"exercise_id": glide}])
    block = _clinic_block(await _print(client, headers, rx["id"], printed))
    assert label("rx.clinic.line", lang) in block


@pytest.mark.asyncio
async def test_quick_picks_leave_out_notes_of_clinic_rows(client: AsyncClient, db_session: AsyncSession) -> None:
    _c, _u, patient, bridge, headers = await _setup(db_session)
    glide = await _exercise(db_session, "PA glide", "BLOCKED")
    await _save(client, headers, patient.id, [
        {"exercise_id": glide, "note": "Grade 2 mobilisation"},
        {"exercise_id": str(bridge.id), "note": "Stop if pain increases"},
    ])
    r = await client.get(f"{API}/prescriptions/note-suggestions", headers=headers)
    assert r.json()["data"]["notes"] == ["Stop if pain increases"]
