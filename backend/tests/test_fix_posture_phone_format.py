"""LIVE-E6: the clinic phone on the posture report is written as everywhere else."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.services.posture.clinic_letterhead import clinic_letterhead, web_branding


@pytest.mark.asyncio
@pytest.mark.parametrize("stored, shown", [
    ("+919876543210", "+91 98765 43210"),
    ("98765 43210", "+91 98765 43210"),
    ("ext 12 front office", "ext 12 front office"),  # an old row that is no number stays as it is
    (None, ""),
])
async def test_phone_in_the_house_format(stored, shown):
    clinic = SimpleNamespace(name="Spine Care", phone=stored)
    assert web_branding(clinic).get("phone", "") == shown
    assert (await clinic_letterhead(clinic))["brand"].phone == shown
