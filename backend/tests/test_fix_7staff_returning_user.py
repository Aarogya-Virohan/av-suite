"""BT-C1: a removed staff member can be added again in the same clinic.

The old account comes back with a new temporary password and the role and access
chosen now. Nothing old comes back: no access row, no session, no reset link.
"""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.core.database import get_db
from app.enums.organization import OrganizationRole
from app.enums.permission import CapabilityScope
from app.enums.user import UserRole
from app.main import app
from app.models.audit import AuditLog
from app.models.clinic import Clinic
from app.models.membership import Membership
from app.models.organization import OrganizationMembership
from app.models.user import User
from app.models.user_permission import UserPermission
from app.models.user_security import PasswordResetToken
from tests.test_l2_security import API, register

OLD = "OldPassword123!"
NEW = "BackAgain-2026"


async def add(client, headers, email, *, role="therapist", password=OLD, first="Ravi", last="Kumar", **extra):
    return await client.post(f"{API}/users", headers=headers, json={
        "email": email, "password": password, "first_name": first, "last_name": last, "role": role, **extra,
    })


async def login(client, email, password):
    return await client.post(f"{API}/auth/login", json={"email": email, "password": password})


async def removed(client, headers, **extra) -> tuple[str, str]:
    email = f"back-{uuid.uuid4().hex}@avtest.com"
    res = await add(client, headers, email, **extra)
    assert res.status_code == 201, res.text
    uid = res.json()["data"]["id"]
    assert res.json()["data"]["returned"] is False
    assert (await client.delete(f"{API}/users/{uid}", headers=headers)).status_code == 200
    return email, uid


async def test_same_account_returns_with_only_the_new_access(client: AsyncClient, db_session):
    clinic_id, admin, _ = await register(client)
    email = f"back-{uuid.uuid4().hex}@avtest.com"
    uid = (await add(client, admin, email, access={"billing": True, "remove_records": True}, phone="9811111111")).json()["data"]["id"]
    old_token = {"Authorization": f"Bearer {(await login(client, email, OLD)).json()['data']['access_token']}"}
    link = PasswordResetToken(
        user_id=uuid.UUID(uid), token_hash=hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    db_session.add(link)
    await db_session.commit()
    assert (await client.delete(f"{API}/users/{uid}", headers=admin)).status_code == 200
    # A row left over from the first time must not come back either.
    db_session.add(UserPermission(
        clinic_id=clinic_id, user_id=uuid.UUID(uid), capability_key="payments.delete", scope=CapabilityScope.ALL,
    ))
    await db_session.commit()

    # Another capitalisation and another typed name: still the same account, under its own name.
    res = await add(client, admin, email.upper(), role="front_desk", password=NEW, first="Someone", last="Else",
                    access={"cancel_payment": False})
    assert res.status_code == 201, res.text
    data = res.json()["data"]
    assert data["id"] == uid and data["returned"] is True
    assert data["name"] == "Ravi Kumar" and data["role"] == "front_desk"
    assert "password" not in res.text.lower().replace("must_change_password", "")

    # exactly what a brand new front desk user with the same choice gets
    fresh = (await add(client, admin, f"new-{uuid.uuid4().hex}@avtest.com", role="front_desk", access={"cancel_payment": False})).json()["data"]["id"]

    async def rows(user_id):
        found = await db_session.execute(
            select(UserPermission.capability_key, UserPermission.scope).where(UserPermission.user_id == uuid.UUID(user_id))
        )
        return {k: CapabilityScope(v) for k, v in found.all()}

    assert await rows(uid) == await rows(fresh)
    assert (await rows(uid))["payments.delete"] == CapabilityScope.NONE

    # old session, old password and old reset link are dead; the new password works and must be replaced
    assert (await client.get(f"{API}/auth/me", headers=old_token)).status_code == 401
    assert (await login(client, email, OLD)).status_code == 401
    signed_in = await login(client, email, NEW)
    assert signed_in.status_code == 200 and signed_in.json()["data"]["must_change_password"] is True
    await db_session.refresh(link)
    assert link.used_at is not None

    user = await db_session.scalar(select(User).where(User.id == uuid.UUID(uid)).execution_options(populate_existing=True))
    assert user.role == UserRole.FRONT_DESK and user.phone == "+919811111111"
    log = await db_session.scalar(
        select(AuditLog).where(AuditLog.entity_id == uuid.UUID(uid), AuditLog.action == "create")
        .order_by(AuditLog.created_at.desc()).limit(1)
    )
    assert log.details["returned"] is True and log.details["role"] == "front_desk"
    assert NEW not in str(log.details)
    listed = (await client.get(f"{API}/users", headers=admin)).json()["data"]
    assert [u["id"] for u in listed].count(uid) == 1


async def test_refusals_stay(client: AsyncClient, db_session):
    (_, admin, _), (_, other, _) = await register(client), await register(client)
    email, uid = await removed(client, admin)

    # another clinic: same refusal as always, and the account is untouched
    before = await db_session.scalar(select(User.token_version).where(User.id == uuid.UUID(uid)))
    res = await add(client, other, email, password=NEW)
    assert res.status_code == 409 and res.json()["detail"]["code"] == "EMAIL_TAKEN"
    assert before == await db_session.scalar(select(User.token_version).where(User.id == uuid.UUID(uid)))

    # still active here: refused; after the return, a second add is refused too
    assert (await add(client, admin, email, password=NEW)).status_code == 201
    again = await add(client, admin, email, password="Another-Pass-1")
    assert again.status_code == 409 and again.json()["detail"]["code"] == "EMAIL_TAKEN"
    assert (await login(client, email, NEW)).status_code == 200


async def test_refused_while_working_elsewhere_or_with_an_organization_role(client: AsyncClient, db_session):
    clinic_id, admin, _ = await register(client)
    other_clinic_id, _, _ = await register(client)
    email, uid = await removed(client, admin)
    member = Membership(user_id=uuid.UUID(uid), clinic_id=other_clinic_id, role=UserRole.THERAPIST)
    db_session.add(member)
    await db_session.commit()
    assert (await add(client, admin, email, password=NEW)).status_code == 409
    await db_session.delete(member)
    organization_id = await db_session.scalar(select(Clinic.organization_id).where(Clinic.id == clinic_id))
    role = OrganizationMembership(user_id=uuid.UUID(uid), organization_id=organization_id, role=OrganizationRole.ORG_OWNER)
    db_session.add(role)
    await db_session.commit()
    # coming back as admin would make this person the clinic owner again
    assert (await add(client, admin, email, role="admin", password=NEW)).status_code == 409


async def test_a_bad_request_changes_nothing(client: AsyncClient, db_session):
    _, admin, _ = await register(client)
    email, uid = await removed(client, admin)
    res = await add(client, admin, email, password=NEW, tools=["posture-tool"])  # not in the plan
    assert res.status_code == 400
    assert await db_session.scalar(select(func.count(Membership.id)).where(Membership.user_id == uuid.UUID(uid))) == 0
    assert (await login(client, email, NEW)).status_code == 401


async def test_two_step_stays_on_and_owner_stays_owner(client: AsyncClient, db_session):
    _, admin, _ = await register(client)
    email, uid = await removed(client, admin, role="admin")
    user = await db_session.scalar(select(User).where(User.id == uuid.UUID(uid)))
    user.mfa_secret, user.mfa_enabled = "x", True
    await db_session.commit()
    assert (await add(client, admin, email, role="admin", password=NEW)).status_code == 201
    await db_session.refresh(user)
    assert user.mfa_enabled is True
    # the password alone does not sign in
    signed_in = (await login(client, email, NEW)).json()
    assert not (signed_in.get("data") or {}).get("access_token")
    owners = [u["id"] for u in (await client.get(f"{API}/users", headers=admin)).json()["data"] if u["is_owner"]]
    assert len(owners) == 1 and owners != [uid]


async def test_two_people_add_the_same_email_at_once(client: AsyncClient, sessionmaker, db_session):
    _, admin, _ = await register(client)
    email, uid = await removed(client, admin)

    async def own_session():
        async with sessionmaker() as session:
            yield session

    app.dependency_overrides[get_db] = own_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        answers = await asyncio.gather(*(add(c, admin, email, password=NEW) for _ in range(4)))
    assert sorted(a.status_code for a in answers) == [201, 409, 409, 409]
    assert await db_session.scalar(select(func.count(Membership.id)).where(Membership.user_id == uuid.UUID(uid))) == 1
