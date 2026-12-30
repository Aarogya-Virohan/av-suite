"""LIVE-D3: a cancelled visit is not one of today's visits (bug fixing lane 5-LEADS)."""

from __future__ import annotations

from datetime import datetime

import pytest
from httpx import AsyncClient

from app.core.config import settings
from app.core.timezone import CLINIC_TZ
from tests.test_l2_security import register

API = settings.API_V1_PREFIX


@pytest.mark.asyncio
async def test_cancelled_visits_leave_today_and_stay_in_their_own_number(client: AsyncClient):
    _, headers, _ = await register(client)
    me = (await client.get(f"{API}/auth/me", headers=headers)).json()["data"]
    my_id = me.get("user", me)["id"]
    patient = await client.post(
        f"{API}/patients", json={"first_name": "Asha", "last_name": "Rao", "phone": "9811111111", "age": 40}, headers=headers
    )
    noon = datetime.now(CLINIC_TZ).replace(hour=12, minute=0, second=0, microsecond=0)
    for hour, status in ((9, None), (11, "cancelled"), (13, "no_show"), (15, "completed")):
        made = await client.post(
            f"{API}/appointments",
            json={
                "patient_id": patient.json()["data"]["id"],
                "therapist_id": my_id,
                "scheduled_at": noon.replace(hour=hour).isoformat(),
                "duration_minutes": 30,
            },
            headers=headers,
        )
        assert made.status_code in (200, 201), made.text
        if status:
            visit = made.json().get("data") or made.json()
            changed = await client.patch(f"{API}/appointments/{visit['id']}", json={"status": status}, headers=headers)
            assert changed.status_code == 200, changed.text

    clinic = (await client.get(f"{API}/analytics/overview", params={"period": "today"}, headers=headers)).json()["data"]["appointments"]
    assert clinic["today_appointments"] == 3
    assert clinic["this_week_appointments"] == 3
    assert clinic["appointments_in_period"] == 4
    assert (clinic["completed_appointments"], clinic["cancelled_appointments"], clinic["no_show_appointments"]) == (1, 1, 1)

    mine = (await client.get(f"{API}/analytics/my-performance", params={"period": "today"}, headers=headers)).json()["data"]
    assert mine["today_appointments"] == 3
    assert mine["appointments_in_period"] == 4
    assert mine["cancelled_appointments_in_period"] == 1
    assert mine["completed_appointments_in_period"] == 1
