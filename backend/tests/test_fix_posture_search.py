"""LIVE-B1 and BT-D8: the patient search of the posture tool follows the CRM's rules."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums.user import UserRole
from tests.test_posture_auth import make_user
from tests.test_posture_patient_link import BASE, _clinic_for, _patient

pytestmark = pytest.mark.asyncio


async def _find(client: AsyncClient, headers: dict, term: str) -> list[str]:
    r = await client.get(f"{BASE}/patients", headers=headers, params={"search": term})
    assert r.status_code == 200, r.text
    return sorted(p["name"] for p in r.json()["patients"])


@pytest.fixture
async def headers(db_session: AsyncSession):
    h = await make_user(db_session, role=UserRole.ADMIN)
    clinic = await _clinic_for(db_session, h)
    for number, first, last, phone in [
        (1, "Aarav", "Patel", "+919811100001"),
        (2, "Rohan", "Verma", None),
        (10, "Sunita", "Devi", "+919000000001"),
        (11, "Old", "Row", "98765 43210"),
        (123, "A_b", "5% Fit", "+919811100123"),
    ]:
        p = await _patient(db_session, clinic, number=number, first=first, last=last)
        p.phone = phone
    await db_session.commit()
    # Same phone in another clinic: must never show.
    other = await make_user(db_session, role=UserRole.ADMIN)
    foreign = await _patient(db_session, await _clinic_for(db_session, other), number=10, first="Foreign", last="Person")
    foreign.phone = "+919000000001"
    await db_session.commit()
    return h


@pytest.mark.parametrize("term", [
    "90000 00001", "9000000001", "+91 90000 00001", "09000000001", "919000000001", "90000-00001", "(90000) 00001",
])
async def test_phone_in_any_form_finds_only_that_patient(client, headers, term):
    assert await _find(client, headers, term) == ["Sunita Devi"]


async def test_unknown_phone_finds_nobody(client, headers):
    assert await _find(client, headers, "90000 00002") == []
    assert await _find(client, headers, "9000000002") == []


@pytest.mark.parametrize("term, name", [
    ("SPC-000010", "Sunita Devi"), ("ASC2-000010", "Sunita Devi"), ("asc2 10", "Sunita Devi"), ("spc10", "Sunita Devi"),
    ("#10", "Sunita Devi"), ("10", "Sunita Devi"), ("000010", "Sunita Devi"), ("  spc - 10 ", "Sunita Devi"),
    ("sunita d", "Sunita Devi"), ("DEVI", "Sunita Devi"),
])
async def test_real_id_forms_and_names_still_work(client, headers, term, name):
    assert await _find(client, headers, term) == [name]


async def test_clinic_whose_code_is_only_digits_finds_by_its_shown_id(client, db_session):
    h = await make_user(db_session, role=UserRole.ADMIN)
    clinic = await _clinic_for(db_session, h)
    free_again = clinic.code
    clinic.code = "90731"
    await _patient(db_session, clinic, number=10)
    try:
        assert await _find(client, h, "90731-000010") == ["Asha Rao"]
        assert await _find(client, h, "90732-000010") == []
    finally:
        clinic.code = free_again  # codes are unique; free it for the next run
        await db_session.commit()


@pytest.mark.parametrize("term, names", [
    ("%", ["A_b 5% Fit"]), ("_", ["A_b 5% Fit"]), ("5%", ["A_b 5% Fit"]), ("%%", []), ("S_nita", []), ("\\", []),
])
async def test_percent_and_underscore_are_plain_letters(client, headers, term, names):
    assert await _find(client, headers, term) == names


async def test_empty_and_odd_terms_do_not_fail(client, headers):
    assert len(await _find(client, headers, "   ")) == 5
    for term in ("+", "-", "9" * 40, "#" + "9" * 40, "()", "'"):
        assert await _find(client, headers, term) == []
