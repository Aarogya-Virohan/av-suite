"""BT-B11: the stored prescription PDF is made again after a printed change."""

from __future__ import annotations

import io

import pytest
from httpx import AsyncClient
from pypdf import PdfReader
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.exercise import Exercise
from app.services import prescription_service
from tests.test_prescription_pdf import _create_rx, _FakeStorage, _setup

pytestmark = pytest.mark.asyncio
RX = f"{settings.API_V1_PREFIX}/prescriptions"


def _text(content: bytes) -> str:
    return " ".join("\n".join(p.extract_text() for p in PdfReader(io.BytesIO(content)).pages).split())


@pytest.fixture(params=["bucket", "disk"])
def storage(request, monkeypatch, tmp_path):
    fake = _FakeStorage() if request.param == "bucket" else None
    monkeypatch.setattr(prescription_service, "_storage_client", lambda: fake)
    monkeypatch.setattr(prescription_service, "PDF_LOCAL_DIR", str(tmp_path))
    return fake


async def test_download_after_a_change_has_the_new_text(
    client: AsyncClient, db_session: AsyncSession, storage
) -> None:
    clinic, _user, patient, bridge, headers = await _setup(db_session)
    squat = Exercise(clinic_id=clinic.id, title="Wall squat", body_part="Knee", is_free=True)
    db_session.add(squat)
    await db_session.commit()
    squat_id = str(squat.id)
    rx = await _create_rx(client, headers, patient, bridge)

    async def download() -> str:
        res = await client.get(f"{RX}/{rx}/pdf/download", headers=headers)
        assert res.status_code == 200, res.text
        return _text(res.content)

    assert (await client.post(f"{RX}/{rx}/pdf", headers=headers)).status_code == 200
    assert "Bridge" in await download()

    # Notes only.
    res = await client.patch(f"{RX}/{rx}", headers=headers, json={"physio_notes": "Rest on Sunday"})
    assert res.status_code == 200, res.text
    text = await download()
    assert "Rest on Sunday" in text and "Bridge" in text

    # Exercises only.
    res = await client.patch(
        f"{RX}/{rx}", headers=headers, json={"items": [{"exercise_id": squat_id, "sets": 2, "reps": 8}]}
    )
    assert res.status_code == 200, res.text
    text = await download()
    assert "Wall squat" in text and "Bridge" not in text and "Rest on Sunday" in text

    # Cleared notes.
    assert (await client.patch(f"{RX}/{rx}", headers=headers, json={"physio_notes": ""})).status_code == 200
    assert "Rest on Sunday" not in await download()


async def test_a_change_that_is_not_printed_keeps_the_file(
    client: AsyncClient, db_session: AsyncSession, storage, monkeypatch
) -> None:
    _clinic, _user, patient, bridge, headers = await _setup(db_session)
    rx = await _create_rx(client, headers, patient, bridge)
    assert (await client.post(f"{RX}/{rx}/pdf", headers=headers)).status_code == 200

    async def no_render(*_a, **_k):
        raise AssertionError("rendered again")

    monkeypatch.setattr(prescription_service, "render_prescription_pdf", no_render)
    assert (await client.patch(f"{RX}/{rx}", headers=headers, json={"status": "completed"})).status_code == 200
    assert (await client.get(f"{RX}/{rx}/pdf/download", headers=headers)).status_code == 200


async def test_never_made_is_still_not_found_after_a_change(
    client: AsyncClient, db_session: AsyncSession, storage
) -> None:
    _clinic, _user, patient, bridge, headers = await _setup(db_session)
    rx = await _create_rx(client, headers, patient, bridge)
    assert (await client.patch(f"{RX}/{rx}", headers=headers, json={"physio_notes": "New"})).status_code == 200
    assert (await client.get(f"{RX}/{rx}/pdf/download", headers=headers)).status_code == 404


async def test_changed_pdf_stays_inside_the_clinic(
    client: AsyncClient, db_session: AsyncSession, storage
) -> None:
    _clinic, _user, patient, bridge, headers = await _setup(db_session)
    rx = await _create_rx(client, headers, patient, bridge)
    assert (await client.post(f"{RX}/{rx}/pdf", headers=headers)).status_code == 200
    assert (await client.patch(f"{RX}/{rx}", headers=headers, json={"physio_notes": "New"})).status_code == 200
    *_rest, other = await _setup(db_session)
    assert (await client.get(f"{RX}/{rx}/pdf/download", headers=other)).status_code == 404
