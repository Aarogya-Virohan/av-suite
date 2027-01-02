"""BT-D12 and LIVE-D12: saved posture reports of a removed patient, and the words of the answer."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums.user import UserRole
from tests.test_posture_auth import make_user
from tests.test_posture_patient_link import BASE, _clinic_for, _patient, _post_report

pytestmark = pytest.mark.asyncio


async def test_report_is_404_while_the_patient_is_removed_and_back_after_restore(
    client: AsyncClient, db_session: AsyncSession
):
    headers = await make_user(db_session, role=UserRole.ADMIN)
    clinic = await _clinic_for(db_session, headers)
    patient = await _patient(db_session, clinic, number=1)
    made = (await _post_report(client, headers, patient.id)).json()
    rid = made["reportId"]

    async def codes() -> list[int]:
        return [
            (await client.get(f"{BASE}/reports/{rid}", headers=headers)).status_code,
            (await client.get(f"{BASE}/reports/{rid}/pdf", headers=headers)).status_code,
            (await client.post(f"{BASE}/report/pdf", headers=headers, json={"reportId": rid})).status_code,
        ]

    assert await codes() == [200, 200, 200]
    patient.deleted_at = datetime.now(timezone.utc)
    await db_session.commit()
    assert await codes() == [404, 404, 404]
    assert "Asha" not in (await client.get(f"{BASE}/reports/{rid}", headers=headers)).text

    # Nothing was deleted: a restored patient has the same report, and the
    # next report takes the next number.
    patient.deleted_at = None
    await db_session.commit()
    assert await codes() == [200, 200, 200]
    again = (await client.get(f"{BASE}/reports/{rid}", headers=headers)).json()
    assert again["reportNumber"] == made["reportNumber"]
    second = (await _post_report(client, headers, patient.id)).json()
    assert int(second["reportNumber"].rsplit("-", 1)[1]) == int(made["reportNumber"].rsplit("-", 1)[1]) + 1


async def test_not_found_is_said_in_plain_words(client: AsyncClient, db_session: AsyncSession):
    headers = await make_user(db_session, role=UserRole.ADMIN)
    r = await client.get(f"{BASE}/patients/00000000-0000-4000-8000-000000000000", headers=headers)
    assert r.status_code == 404
    assert r.json()["detail"] == "This patient was not found in your clinic."
