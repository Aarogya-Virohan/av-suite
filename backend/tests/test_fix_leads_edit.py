"""Leads: opening and editing (bug fixing lane 5-LEADS)."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.core.config import settings
from tests.test_fix_leads_convert import _convert, _lead, _message
from tests.test_l2_security import register

API = settings.API_V1_PREFIX

# --- LIVE-C1: editing -------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_edit_saves_only_what_was_sent(client: AsyncClient):
    _, headers, _ = await register(client)
    lead = await _lead(client, headers, email="a@b.in", notes="old", source="referral")
    res = await client.patch(
        f"{API}/leads/{lead['id']}", json={"notes": "new", "expected_updated_at": lead["updated_at"]}, headers=headers
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["notes"], body["email"], body["source"], body["name"]) == ("new", "a@b.in", "referral", "Lead Person")
    # The value of the answer is good for the next save.
    again = await client.patch(
        f"{API}/leads/{lead['id']}", json={"email": None, "expected_updated_at": body["updated_at"]}, headers=headers
    )
    assert again.status_code == 200 and again.json()["email"] is None


@pytest.mark.asyncio
async def test_a_change_made_elsewhere_is_not_overwritten(client: AsyncClient):
    _, headers, _ = await register(client)
    lead = await _lead(client, headers, notes="old")
    url = f"{API}/leads/{lead['id']}"
    assert (await client.patch(url, json={"notes": "tab one"}, headers=headers)).status_code == 200
    res = await client.patch(url, json={"notes": "tab two", "expected_updated_at": lead["updated_at"]}, headers=headers)
    assert res.status_code == 409
    assert res.json()["detail"]["code"] == "CHANGED_ELSEWHERE"
    assert (await client.get(url, headers=headers)).json()["notes"] == "tab one"
    # A page that does not send the time works as before.
    assert (await client.patch(url, json={"notes": "old page"}, headers=headers)).status_code == 200


@pytest.mark.asyncio
async def test_a_converted_lead_is_read_only(client: AsyncClient):
    _, headers, _ = await register(client)
    lead = await _lead(client, headers, notes="keep")
    await _convert(client, headers, lead["id"])
    url = f"{API}/leads/{lead['id']}"
    for change in ({"notes": "x"}, {"stage": "new"}):
        res = await client.patch(url, json=change, headers=headers)
        assert res.status_code == 400
        assert "already a patient" in _message(res)
    kept = (await client.get(url, headers=headers)).json()
    assert (kept["notes"], kept["stage"]) == ("keep", "converted")


@pytest.mark.asyncio
async def test_another_clinic_cannot_open_edit_or_convert(client: AsyncClient):
    _, headers, _ = await register(client)
    lead = await _lead(client, headers)
    _, other, _ = await register(client)
    url = f"{API}/leads/{lead['id']}"
    assert (await client.get(url, headers=other)).status_code == 404
    assert (await client.patch(url, json={"notes": "x"}, headers=other)).status_code == 404
    assert (await _convert(client, other, lead["id"])).status_code == 404
