"""Leads: searching (bug fixing lane 5-LEADS)."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.core.config import settings
from tests.test_fix_leads_convert import _lead
from tests.test_l2_security import register

API = settings.API_V1_PREFIX

# --- BT-D8: search ----------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_percent_and_underscore_are_ordinary_characters(client: AsyncClient):
    _, headers, _ = await register(client)
    await _lead(client, headers, name="Asha Rao")
    await _lead(client, headers, name="50% off", email="first_last@x.in")

    async def found(term):
        body = (await client.get(f"{API}/leads", params={"search": term}, headers=headers)).json()
        assert body["total"] == len(body["items"])
        return [row["name"] for row in body["items"]]

    assert await found("%") == ["50% off"]
    assert await found("_") == ["50% off"]
    assert await found("\\") == []
    assert await found("aSHA") == ["Asha Rao"]
    assert len(await found("98111 11111")) == 2
