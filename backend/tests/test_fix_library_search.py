"""BT-D8: "%", "_" and backslash are ordinary letters in exercise and prescription search."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.exercise import Exercise
from app.models.prescription import Prescription
from tests.test_exercise_library_ux import _clinic
from tests.test_prescription_pdf import _setup

pytestmark = pytest.mark.asyncio
API = settings.API_V1_PREFIX


async def _titles(client: AsyncClient, headers, search: str) -> set[str]:
    res = await client.get(f"{API}/exercises", headers=headers, params={"search": search, "page_size": 100})
    assert res.status_code == 200, res.text
    rows = res.json()["data"]
    assert res.json()["meta"]["total"] == len(rows)
    return {r["title"] for r in rows}


async def test_exercise_search(client: AsyncClient, db_session: AsyncSession) -> None:
    clinic, _user, headers = await _clinic(db_session)
    names = ("Push up 50% load", "Push up 50 load", "Zz_step", "Zzxstep", r"Zz\step", "Zz/step")
    db_session.add_all([Exercise(clinic_id=clinic.id, title=n, is_free=True) for n in names])
    await db_session.commit()

    assert await _titles(client, headers, "50%") == {"Push up 50% load"}
    assert await _titles(client, headers, "Zz_s") == {"Zz_step"}
    assert await _titles(client, headers, "Zz\\s") == {r"Zz\step"}
    assert await _titles(client, headers, "zZ/S") == {"Zz/step"}
    assert await _titles(client, headers, "PUSH UP 50") == {"Push up 50% load", "Push up 50 load"}

    async def by_condition(text: str) -> set[str]:
        res = await client.get(f"{API}/exercises/by-condition", headers=headers, params={"condition": text})
        assert res.status_code == 200, res.text
        return {r["title"] for r in res.json()["data"]}

    assert await by_condition("%") == {"Push up 50% load"}
    assert await by_condition("zz_step") == {"Zz_step"}


async def test_prescription_search(client: AsyncClient, db_session: AsyncSession) -> None:
    clinic, user, patient, _bridge, headers = await _setup(db_session)
    notes = ("Load at 60% only", "Walk daily", "Code a_b")
    rows = [Prescription(clinic_id=clinic.id, physio_id=user.id, patient_id=patient.id, physio_notes=n) for n in notes]
    db_session.add_all(rows)
    await db_session.commit()

    async def found(text: str) -> set[str]:
        res = await client.get(f"{API}/prescriptions", headers=headers, params={"search": text})
        assert res.status_code == 200, res.text
        assert res.json()["meta"]["total"] == len(res.json()["data"])
        return {r["physio_notes"] for r in res.json()["data"]}

    assert await found("%") == {"Load at 60% only"}
    assert await found("_") == {"Code a_b"}
    assert await found(" walk ") == {"Walk daily"}
    assert await found("priya sharma") == set(notes)
    assert await found(str(rows[1].id)[:13].upper()) == {"Walk daily"}
