"""
Male and female library pictures (EL-7): which one is used, the API and the PDF.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.exercise import Exercise
from app.models.exercise_image import ExerciseImage
from app.models.patient import Patient
from app.services import exercise_images, prescription_pdf, prescription_service
from tests.test_exercise_photos import _clinic, _files, _jpeg, local_dir  # noqa: F401

pytestmark = pytest.mark.asyncio
API = settings.API_V1_PREFIX
OLD = "https://blogger.googleusercontent.com/img/old"


@pytest.mark.parametrize(
    "gender,first",
    [("male", "M"), ("female", "F"), ("other", "M"), (None, "M"), ("", "M")],
)
async def test_order_follows_patient_gender(gender, first) -> None:
    urls = exercise_images.candidates({"male": "M", "female": "F"}, gender, "V")
    assert urls[0] == first
    assert sorted(urls[:2]) == ["F", "M"] and urls[2] == "V"


async def test_fallbacks() -> None:
    assert exercise_images.candidates({"male": "M"}, "female", "V") == ["M", "V"]
    assert exercise_images.candidates({"female": "F"}, None, None) == ["F"]
    assert exercise_images.candidates(None, "female", "V") == ["V"]
    assert exercise_images.candidates({}, "male", None) == []


def _add_exercise(db, title, images=(), video=None) -> Exercise:
    ex = Exercise(clinic_id=None, title=title, body_part="Neck", is_free=True, video_url=video)
    db.add(ex)
    return ex


async def _with_images(db: AsyncSession, title, genders=(), video=None):
    ex = _add_exercise(db, title, video=video)
    await db.flush()
    for g in genders:
        db.add(ExerciseImage(exercise_id=ex.id, gender=g, storage_path=f"exercises/{ex.id}/{g}.webp"))
    await db.flush()
    return ex.id


async def test_list_and_detail_return_images_with_one_query(client: AsyncClient, db_session: AsyncSession) -> None:
    _c, _u, headers = await _clinic(db_session)
    both = await _with_images(db_session, "Img both", ("male", "female"))
    one = await _with_images(db_session, "Img one", ("female",))
    none = await _with_images(db_session, "Img none", video=OLD)
    await db_session.commit()

    statements: list[str] = []
    engine = db_session.bind.sync_engine if hasattr(db_session.bind, "sync_engine") else db_session.bind.engine

    def spy(conn, cursor, statement, *args):
        if "exercise_images" in statement:
            statements.append(statement)

    from sqlalchemy.engine import Engine

    event.listen(Engine, "before_cursor_execute", spy)
    try:
        resp = await client.get(f"{API}/exercises?search=Img&page_size=50", headers=headers)
    finally:
        event.remove(Engine, "before_cursor_execute", spy)
    assert resp.status_code == 200, resp.text
    assert len(statements) == 1
    by_id = {r["id"]: r for r in resp.json()["data"]}
    base = f"{settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/public/exercise-library/exercises/"
    assert by_id[str(both)]["images"]["male"].startswith(f"{base}{both}/male.webp?v=")
    assert by_id[str(both)]["images"]["female"].startswith(f"{base}{both}/female.webp?v=")
    assert by_id[str(one)]["images"]["male"] is None
    assert by_id[str(none)]["images"] == {"male": None, "female": None}
    assert by_id[str(none)]["image_url"] == OLD

    detail = await client.get(f"{API}/exercises/{one}", headers=headers)
    assert detail.json()["data"]["images"]["female"].startswith(f"{base}{one}/female.webp")


@pytest.mark.parametrize("gender,wanted", [("female", "female"), ("male", "male"), (None, "male"), ("other", "male")])
async def test_pdf_takes_the_patients_gender(
    client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, local_dir, gender, wanted
) -> None:
    monkeypatch.setattr(prescription_service, "_storage_client", lambda: None)
    asked: list[list[str]] = []

    async def fake_embed(urls, transport=None):
        asked.append(list(urls))
        return {u: "" for u in urls}

    monkeypatch.setattr(prescription_pdf, "embed_images", fake_embed)
    clinic, _u, headers = await _clinic(db_session)
    patient = Patient(clinic_id=clinic.id, display_number=1, first_name="Asha", last_name="Rao",
                      phone="9876543210", gender=gender)
    db_session.add(patient)
    ex = await _with_images(db_session, "Img rx", ("male", "female"), video=OLD)
    await db_session.flush()
    patient_id = patient.id
    await db_session.commit()
    rx = await client.post(f"{API}/prescriptions", headers=headers, json={
        "patient_id": str(patient_id),
        "items": [{"exercise_id": str(ex), "sets": 3, "reps": 10, "hold": 0, "frequency": "Once daily"}],
    })
    assert rx.status_code == 201, rx.text
    gen = await client.post(f"{API}/prescriptions/{rx.json()['data']['id']}/pdf", headers=headers)
    assert gen.status_code == 200, gen.text
    other = "male" if wanted == "female" else "female"
    # Every fetch fails here, so all three are tried, in order.
    assert [a[0].split("?")[0].rsplit("/", 1)[-1] for a in asked[:2]] == [f"{wanted}.webp", f"{other}.webp"]
    assert asked[2] == [OLD]


async def test_pdf_stops_at_the_first_picture_that_loads(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[list[str]] = []

    async def fake_embed(urls, transport=None):
        asked.append(list(urls))
        return {u: ("data:image/jpeg;base64,AA==" if u.endswith("two") else "") for u in urls}

    monkeypatch.setattr(prescription_pdf, "embed_images", fake_embed)
    monkeypatch.setattr(prescription_pdf, "_render", lambda h: b"%PDF")

    async def no_logo(*a, **k):
        return ""

    monkeypatch.setattr(prescription_pdf, "letterhead_logo", no_logo)
    monkeypatch.setattr(prescription_pdf, "build_prescription_html", lambda d: "")
    item = prescription_pdf.RxItem(title="t", body_part="b", instructions="", sets=1, reps=1, hold=0,
                                   frequency="d", note=None, image_url="https://x/one",
                                   alt_image_urls=["https://x/two", "https://x/three"])

    class Doc:
        items = [item]
        clinic_logo = logo_bg_mode = clinic_logo_render = clinic_logo_src = None

    await prescription_pdf.render_prescription_pdf(Doc())
    assert asked == [["https://x/one"], ["https://x/two"]]
    assert item.image_src.startswith("data:")


async def test_by_condition_returns_images_too(client: AsyncClient, db_session: AsyncSession) -> None:
    _c, _u, headers = await _clinic(db_session)
    ex = await _with_images(db_session, "Zzqx knee", ("female",))
    await db_session.commit()
    resp = await client.get(f"{API}/exercises/by-condition?condition=zzqx", headers=headers)
    assert resp.status_code == 200, resp.text
    rows = {r["id"]: r for r in resp.json()["data"]}
    assert rows[str(ex)]["images"]["female"]
