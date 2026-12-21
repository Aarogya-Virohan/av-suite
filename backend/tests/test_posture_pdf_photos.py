"""
Posture PDF photos (L-POS issue 1, 10 Dec 2026).

Since POS-10 the PDF is made from the report saved in the database, and the
saved copy has no photographs (founders, 6a), so every PDF came out with
"Annotated image unavailable". The browser still holds the annotated photos of
a report it just made. POST /posture/report/pdf now takes an optional
"photos" object; each photo is accepted only if it is the exact photo the
server made, proved by the sha256 saved with the report (photoSha256, a hash,
not a photograph). Everything else on the PDF still comes from the database.
"""

from __future__ import annotations

import hashlib
import logging

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1 import posture as posture_api
from app.models.posture_session import PostureSession
from app.services.posture.pdf_service import build_report_html
from tests.test_posture_patient_link import BASE, _post_report, ctx  # noqa: F401  (fixture)

pytestmark = pytest.mark.asyncio

URL = f"{BASE}/report/pdf"
VIEWS = ("front", "side", "back")


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


@pytest.fixture
def rendered_html(monkeypatch) -> list[str]:
    """The HTML each PDF request renders, collected next to the real render."""
    seen: list[str] = []
    real = posture_api.generate_posture_pdf

    def spy(report, clinic=None, lang=None):
        seen.append(build_report_html(report, clinic, lang))
        return real(report, clinic, lang)

    monkeypatch.setattr(posture_api, "generate_posture_pdf", spy)
    return seen


async def _make(client, headers, patient) -> dict:
    response = await _post_report(client, headers, patient.id)
    assert response.status_code == 200, response.text
    return response.json()


def _photos(report: dict) -> dict[str, str]:
    return {v: report["views"][v]["photoUrl"] for v in VIEWS}


async def test_new_report_pdf_has_all_three_photos(client: AsyncClient, ctx, rendered_html):
    headers, _, patient = ctx
    report = await _make(client, headers, patient)
    photos = _photos(report)
    assert all(p.startswith("data:image/jpeg;base64,") for p in photos.values())

    response = await client.post(URL, headers=headers, json={"reportId": report["reportId"], "photos": photos})
    assert response.status_code == 200, response.text
    assert response.content[:4] == b"%PDF"
    html = rendered_html[-1]
    for photo in photos.values():
        assert photo in html
    assert "Annotated image unavailable" not in html


async def test_a_single_photo_is_enough(client: AsyncClient, ctx, rendered_html):
    headers, _, patient = ctx
    report = await _make(client, headers, patient)
    photos = _photos(report)
    response = await client.post(
        URL, headers=headers, json={"reportId": report["reportId"], "photos": {"side": photos["side"]}}
    )
    assert response.status_code == 200, response.text
    html = rendered_html[-1]
    assert photos["side"] in html
    assert photos["front"] not in html and photos["back"] not in html
    assert html.count("Annotated image unavailable") == 2


async def test_only_the_report_id_still_works_without_photos(client: AsyncClient, ctx, rendered_html):
    headers, _, patient = ctx
    report = await _make(client, headers, patient)
    response = await client.post(URL, headers=headers, json={"reportId": report["reportId"]})
    assert response.status_code == 200, response.text
    assert response.content[:4] == b"%PDF"
    html = rendered_html[-1]
    assert html.count("Annotated image unavailable") == 3
    assert "data:image/jpeg;base64," not in html


async def test_empty_photos_object_is_the_same_as_none(client: AsyncClient, ctx, rendered_html):
    headers, _, patient = ctx
    report = await _make(client, headers, patient)
    response = await client.post(URL, headers=headers, json={"reportId": report["reportId"], "photos": {}})
    assert response.status_code == 200, response.text
    assert rendered_html[-1].count("Annotated image unavailable") == 3


async def test_extra_report_fields_in_the_body_are_ignored(client: AsyncClient, ctx, rendered_html):
    headers, _, patient = ctx
    report = await _make(client, headers, patient)
    body = {
        "reportId": report["reportId"],
        "photos": _photos(report),
        "patient": {"name": "Forged Person", "age": 99, "clinician": "Forged Doctor"},
        "reportNumber": "FORGED-POS-999999",
        "signature": {"regions": [{"name": "Forged region"}]},
        "views": {"side": {"measurements": [{"name": "Forged measure", "value": 1}], "photoUrl": "data:image/jpeg;base64,FORGED"}},
        "branding": {"clinicName": "Forged Clinic"},
    }
    response = await client.post(URL, headers=headers, json=body)
    assert response.status_code == 200, response.text
    html = rendered_html[-1]
    assert "Asha Rao" in html
    assert report["reportNumber"] in html
    for forged in ("Forged Person", "Forged Doctor", "FORGED-POS-999999", "Forged region", "Forged measure", "FORGED", "Forged Clinic"):
        assert forged not in html, forged


async def test_a_photo_that_is_not_the_one_the_server_made_is_422(client: AsyncClient, ctx):
    headers, _, patient = ctx
    report = await _make(client, headers, patient)
    photos = _photos(report)
    other = (await _make(client, headers, patient))["views"]["front"]["photoUrl"]
    # Same size and format, different image: hash mismatch.
    swapped = other if other != photos["side"] else photos["side"][:-4] + "AAAA"
    assert _sha(swapped) != _sha(photos["side"])
    response = await client.post(URL, headers=headers, json={"reportId": report["reportId"], "photos": {"side": swapped}})
    assert response.status_code == 422
    assert response.json() == {"detail": posture_api.PDF_BAD_PAYLOAD}


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.replace("data:image/jpeg;base64,", "data:image/png;base64,", 1),
        lambda p: "https://evil.test/x.jpg",
        lambda p: p.replace("data:image/jpeg;base64,", "", 1),
        lambda p: "data:image/jpeg;base64," + "A" * 3_000_001,
        lambda p: 12345,
        lambda p: None,
        lambda p: ["x"],
        lambda p: "",
    ],
    ids=["png-mime", "http-url", "no-prefix", "too-long", "number", "null", "list", "empty"],
)
async def test_bad_photo_value_is_422_with_the_fixed_message(client: AsyncClient, ctx, mutate):
    headers, _, patient = ctx
    report = await _make(client, headers, patient)
    photos = _photos(report)
    response = await client.post(
        URL, headers=headers, json={"reportId": report["reportId"], "photos": {"front": mutate(photos["front"])}}
    )
    assert response.status_code == 422
    assert response.json() == {"detail": posture_api.PDF_BAD_PAYLOAD}


@pytest.mark.parametrize("photos", ["abc", ["x"], 5])
async def test_photos_that_is_not_an_object_is_422(client: AsyncClient, ctx, photos):
    headers, _, patient = ctx
    report = await _make(client, headers, patient)
    response = await client.post(URL, headers=headers, json={"reportId": report["reportId"], "photos": photos})
    assert response.status_code == 422
    assert response.json() == {"detail": posture_api.PDF_BAD_PAYLOAD}


async def test_an_unknown_view_name_in_photos_is_422(client: AsyncClient, ctx):
    headers, _, patient = ctx
    report = await _make(client, headers, patient)
    photo = _photos(report)["front"]
    response = await client.post(
        URL, headers=headers, json={"reportId": report["reportId"], "photos": {"top": photo}}
    )
    assert response.status_code == 422
    assert response.json() == {"detail": posture_api.PDF_BAD_PAYLOAD}


async def test_a_report_saved_before_the_hash_cannot_take_photos(
    client: AsyncClient, db_session: AsyncSession, ctx
):
    """Reports from 24 Nov to now have no photoSha256: a photo sent for one is 422."""
    headers, _, patient = ctx
    report = await _make(client, headers, patient)
    row = (await db_session.execute(select(PostureSession).where(PostureSession.report_id == report["reportId"]))).scalar_one()
    old = {k: v for k, v in row.report_json.items()}
    old["views"] = {
        name: {k: v for k, v in view.items() if k != "photoSha256"} for name, view in row.report_json["views"].items()
    }
    row.report_json = old
    await db_session.commit()

    photos = _photos(report)
    response = await client.post(URL, headers=headers, json={"reportId": report["reportId"], "photos": {"front": photos["front"]}})
    assert response.status_code == 422
    assert response.json() == {"detail": posture_api.PDF_BAD_PAYLOAD}
    # And without photos the old report still prints, as before.
    plain = await client.post(URL, headers=headers, json={"reportId": report["reportId"]})
    assert plain.status_code == 200


async def test_saved_copy_has_the_hash_and_no_photograph(client: AsyncClient, db_session: AsyncSession, ctx):
    headers, _, patient = ctx
    report = await _make(client, headers, patient)
    row = (await db_session.execute(select(PostureSession).where(PostureSession.report_id == report["reportId"]))).scalar_one()
    for name in VIEWS:
        saved = row.report_json["views"][name]
        assert "photoUrl" not in saved
        assert saved["photoSha256"] == _sha(report["views"][name]["photoUrl"])
        assert len(saved["photoSha256"]) == 64
    # No photograph anywhere in the stored JSON.
    assert "data:image" not in str(row.report_json)


async def test_a_view_without_a_photo_gets_no_hash(client: AsyncClient, monkeypatch):
    from app.services.posture_report_store import report_for_storage

    saved = report_for_storage({"reportId": "x", "views": {"front": {"photoUrl": ""}, "side": {}, "back": {"photoUrl": "data:image/jpeg;base64,AA"}}})
    assert "photoSha256" not in saved["views"]["front"]
    assert "photoUrl" not in saved["views"]["front"]


async def test_photos_never_reach_the_database_or_the_log(
    client: AsyncClient, db_session: AsyncSession, ctx, caplog
):
    headers, _, patient = ctx
    report = await _make(client, headers, patient)
    photos = _photos(report)
    caplog.set_level(logging.DEBUG)
    response = await client.post(URL, headers=headers, json={"reportId": report["reportId"], "photos": photos})
    assert response.status_code == 200, response.text
    db_session.expire_all()
    row = (await db_session.execute(select(PostureSession).where(PostureSession.report_id == report["reportId"]))).scalar_one()
    assert "data:image" not in str(row.report_json)
    marker = photos["front"][40:120]
    assert marker not in caplog.text
    # A failed check does not put the photo in the log either.
    bad = await client.post(URL, headers=headers, json={"reportId": report["reportId"], "photos": {"front": photos["front"][:-4] + "AAAA"}})
    assert bad.status_code == 422
    assert marker not in caplog.text


async def test_another_clinics_report_id_is_404_even_with_photos(client: AsyncClient, db_session: AsyncSession, ctx):
    from app.enums.user import UserRole
    from tests.test_posture_auth import make_user

    headers, _, patient = ctx
    report = await _make(client, headers, patient)
    other = await make_user(db_session, role=UserRole.ADMIN)
    response = await client.post(URL, headers=other, json={"reportId": report["reportId"], "photos": _photos(report)})
    assert response.status_code == 404


async def test_saved_pdf_and_saved_report_stay_without_photos(client: AsyncClient, ctx, rendered_html):
    headers, _, patient = ctx
    report = await _make(client, headers, patient)
    rid = report["reportId"]
    pdf = await client.get(f"{BASE}/reports/{rid}/pdf", headers=headers)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert rendered_html[-1].count("Annotated image unavailable") == 3
    saved = (await client.get(f"{BASE}/reports/{rid}", headers=headers)).json()
    assert all("photoUrl" not in saved["views"][v] for v in VIEWS)


async def test_an_oversized_body_is_refused_early(client: AsyncClient, ctx):
    headers, _, patient = ctx
    report = await _make(client, headers, patient)
    huge = "data:image/jpeg;base64," + "A" * (11 * 1024 * 1024)
    response = await client.post(URL, headers=headers, json={"reportId": report["reportId"], "photos": {"front": huge}})
    assert response.status_code == 413


async def test_the_pdf_is_written_in_the_patients_preferred_language(
    client: AsyncClient, ctx, db_session: AsyncSession, monkeypatch
):
    """LANG-2b: the saved report's patient decides the language; an unknown one gives English."""
    headers, _, patient = ctx
    report = await _make(client, headers, patient)
    langs: list = []
    real = posture_api.generate_posture_pdf

    def spy(report, clinic=None, lang=None):
        langs.append(lang)
        return real(report, clinic, lang)

    monkeypatch.setattr(posture_api, "generate_posture_pdf", spy)
    for code in ("hi", "xx", None):
        patient.preferred_language = code
        await db_session.commit()
        response = await client.post(URL, headers=headers, json={"reportId": report["reportId"]})
        assert response.status_code == 200, response.text
        assert response.content[:4] == b"%PDF"
    assert langs == ["hi", "xx", None]
