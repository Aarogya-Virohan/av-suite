"""Editing a fee in two tabs: the second save is told, nothing is overwritten."""

from __future__ import annotations

import asyncio
from uuid import UUID

from sqlalchemy import select

from app.core.security import create_access_token
from app.enums.user import UserRole
from app.models.membership import Membership
from tests.test_be_fixes import audit_rows, make_clinic
from tests.test_fix_money_payments import API, own_sessions  # noqa: F401

FEE = {"name": "Consultation", "category": "consultation", "default_price": "500"}


async def test_fee_changed_elsewhere(client, db_session):
    clinic, admin, headers, *_ = await make_clinic(db_session)
    _o, _a2, other_headers, *_ = await make_clinic(db_session)
    made = (await client.post(f"{API}/settings/fee-items", headers=headers, json=FEE)).json()
    listed = (await client.get(f"{API}/settings/fee-items", headers=headers)).json()
    assert made["updated_at"] and listed[0]["updated_at"] == made["updated_at"]

    async def edit(h=headers, **body):
        return await client.patch(f"{API}/settings/fee-items/{made['id']}", headers=h, json=body)

    first = await edit(default_price="600", expected_updated_at=made["updated_at"])
    assert first.status_code == 200 and first.json()["updated_at"] != made["updated_at"], first.text
    late = await edit(name="Visit", expected_updated_at=made["updated_at"])
    assert late.status_code == 409, late.text
    assert late.json()["detail"] == {
        "code": "CHANGED_ELSEWHERE", "message": "Someone else changed this in the meantime. Reload to see the new version."}
    now = (await client.get(f"{API}/settings/fee-items", headers=headers)).json()[0]
    assert (now["name"], now["default_price"]) == ("Consultation", "600.00")
    # The person who saved goes on with the value of the answer.
    assert (await edit(name="Visit", expected_updated_at=first.json()["updated_at"])).status_code == 200
    # A page from before this check sends no version, and is not checked.
    assert (await edit(name="First visit", category="consultation", default_price="600.00", price_editable=True)).status_code == 200

    assert (await edit(h=other_headers, name="x", expected_updated_at=made["updated_at"])).status_code == 404
    # Only an admin changes the fee list, as before.
    member = await db_session.scalar(select(Membership).where(Membership.user_id == admin.id))
    for role in (UserRole.THERAPIST, UserRole.FRONT_DESK):
        member.role = role
        await db_session.commit()
        staff = {"Authorization": f"Bearer {create_access_token(subject=admin.id, clinic_id=clinic.id, role=role.value)}"}
        assert (await edit(h=staff, name="x")).status_code == 403, role
    member.role = UserRole.ADMIN
    await db_session.commit()
    assert (await edit(expected_updated_at="yesterday", name="x")).status_code == 422
    rows = await audit_rows(db_session, clinic.id, "fee_item", "update")
    assert [r.details["changes"] for r in rows] == [
        {"default_price": ["500.00", "600.00"]}, {"name": ["Consultation", "Visit"]}, {"name": ["Visit", "First visit"]}]
    assert {r.entity_id for r in rows} == {UUID(made["id"])}


async def test_two_saves_at_the_same_moment(own_sessions, db_session):  # noqa: F811
    _c, _a, headers, *_ = await make_clinic(db_session)
    made = (await own_sessions.post(f"{API}/settings/fee-items", headers=headers, json=FEE)).json()
    answers = await asyncio.gather(*(
        own_sessions.patch(f"{API}/settings/fee-items/{made['id']}", headers=headers,
                           json={"default_price": str(600 + i), "expected_updated_at": made["updated_at"]})
        for i in range(5)))
    assert sorted(a.status_code for a in answers) == [200, 409, 409, 409, 409]
    won = next(a.json()["default_price"] for a in answers if a.status_code == 200)
    assert (await own_sessions.get(f"{API}/settings/fee-items", headers=headers)).json()[0]["default_price"] == won
