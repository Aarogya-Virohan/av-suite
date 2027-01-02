"""BT-D7: text that does not fit the column gives a plain message, not a server error."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.exercise import Exercise
from tests.test_exercise_library_ux import _clinic
from tests.test_prescription_pdf import _setup

pytestmark = pytest.mark.asyncio
API = settings.API_V1_PREFIX

TOO_LONG = [
    ("title", 255, "The exercise name is too long. Please use at most 255 characters."),
    ("body_part", 100, "The body part is too long. Please use at most 100 characters."),
    ("video_url", 1024, "The video link is too long. Please use at most 1024 characters."),
]


def _message(res) -> str:
    assert res.status_code == 422, res.text
    return res.json()["detail"][0]["msg"]


async def test_exercise_text(client: AsyncClient, db_session: AsyncSession) -> None:
    clinic, _user, headers = await _clinic(db_session)
    own = Exercise(clinic_id=clinic.id, title="Own", body_part="Hip", is_free=True)
    db_session.add(own)
    await db_session.commit()
    url = f"{API}/exercises/{own.id}"

    for field, limit, message in TOO_LONG:
        long = {"title": "Ok", field: "a" * (limit + 1)}
        assert _message(await client.post(f"{API}/exercises", headers=headers, json=long)) == message
        assert _message(await client.put(url, headers=headers, json={field: "a" * (limit + 1)})) == message
        fits = {"title": "Ok", field: "é" * limit}
        res = await client.post(f"{API}/exercises", headers=headers, json=fits)
        assert res.status_code == 201 and res.json()["data"][field] == "é" * limit
        assert (await client.put(url, headers=headers, json={field: "b" * limit})).status_code == 200

    for blank in ("", "   "):
        assert "enter a name" in _message(await client.post(f"{API}/exercises", headers=headers, json={"title": blank}))
        assert "enter a name" in _message(await client.put(url, headers=headers, json={"title": blank}))
    assert "enter a name" in _message(await client.put(url, headers=headers, json={"title": None}))

    res = await client.post(f"{API}/exercises", headers=headers, json={"title": "  Heel raise ", "body_part": None})
    assert res.json()["data"]["title"] == "Heel raise"
    # A change without a title is still fine.
    assert (await client.put(url, headers=headers, json={"description": "x" * 5000})).status_code == 200


async def test_stored_blank_title_still_loads(client: AsyncClient, db_session: AsyncSession) -> None:
    clinic, _user, headers = await _clinic(db_session)
    db_session.add(Exercise(clinic_id=clinic.id, title="  ", is_free=True))
    await db_session.commit()
    old = await db_session.scalar(select(Exercise).where(Exercise.clinic_id == clinic.id))
    assert (await client.get(f"{API}/exercises/{old.id}", headers=headers)).json()["data"]["title"] == "  "
    assert (await client.put(f"{API}/exercises/{old.id}", headers=headers, json={"category_ids": []})).status_code == 200


async def test_prescription_text(client: AsyncClient, db_session: AsyncSession) -> None:
    _c, _user, patient, bridge, headers = await _setup(db_session)

    def body(**item):
        return {"patient_id": str(patient.id), "items": [{"exercise_id": str(bridge.id), **item}]}

    res = await client.post(f"{API}/prescriptions", headers=headers, json=body(frequency="f" * 101))
    assert _message(res) == "The frequency is too long. Please use at most 100 characters."
    _message(await client.post(f"{API}/prescriptions", headers=headers, json=body(hold_angle=10**12)))
    _message(await client.post(f"{API}/prescriptions", headers=headers, json={**body(), "status": "s" * 51}))
    res = await client.post(f"{API}/prescriptions", headers=headers, json=body(frequency="f" * 100, hold_angle=90))
    assert res.status_code == 201, res.text
    rx = res.json()["data"]["id"]
    _message(await client.patch(f"{API}/prescriptions/{rx}", headers=headers, json={"status": "s" * 51}))
