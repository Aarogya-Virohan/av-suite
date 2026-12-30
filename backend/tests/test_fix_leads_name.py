"""Leads: the name of a lead (bug fixing lane 5-LEADS)."""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import update

from app.core.config import settings
from app.models.lead import Lead
from tests.test_fix_leads_convert import _lead, _message
from tests.test_l2_security import register

API = settings.API_V1_PREFIX

# --- LIVE-D6, BT-D7: the lead name ------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("name,says", [("", "Enter a name"), ("   ", "Enter a name"), ("x" * 256, "at most 255 letters")])
async def test_lead_name_rules(client: AsyncClient, name, says):
    _, headers, _ = await register(client)
    created = await client.post(f"{API}/leads", json={"name": name, "phone": "9811111111"}, headers=headers)
    assert created.status_code == 422 and says in _message(created)
    lead = await _lead(client, headers, name="  Asha Rao ")
    assert lead["name"] == "Asha Rao"
    changed = await client.patch(f"{API}/leads/{lead['id']}", json={"name": name}, headers=headers)
    assert changed.status_code == 422 and says in _message(changed)


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["name", "phone", "stage"])
async def test_a_required_field_cannot_be_emptied(client: AsyncClient, field):
    _, headers, _ = await register(client)
    lead = await _lead(client, headers)
    res = await client.patch(f"{API}/leads/{lead['id']}", json={field: None}, headers=headers)
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_old_leads_stay_readable(client: AsyncClient, db_session):
    _, headers, _ = await register(client)
    lead = await _lead(client, headers)
    await db_session.execute(
        update(Lead).where(Lead.id == uuid.UUID(lead["id"])).values(name="  ", phone="14416", notes="n" * 3000)
    )
    await db_session.commit()
    assert (await client.get(f"{API}/leads", headers=headers)).status_code == 200
    res = await client.patch(f"{API}/leads/{lead['id']}", json={"source": "website"}, headers=headers)
    assert res.status_code == 200, res.text
