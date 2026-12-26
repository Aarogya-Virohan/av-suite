"""Lane MAIL-b: the 72 hour life of a mailed temporary password at sign-in."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event

from app.core.config import settings
from app.core.database import AsyncSessionLocal, engine, get_db
from app.core.security import get_password_hash
from app.enums.user import UserRole
from app.main import app
from app.models.clinic import Clinic
from app.models.marketplace_store import LoginInvite
from app.models.membership import Membership
from app.models.user import User

pytestmark = pytest.mark.asyncio

API = settings.API_V1_PREFIX
TEMP = "Mailed-Pass-42"
EXPIRED = {
    "code": "TEMP_PASSWORD_EXPIRED",
    "message": 'This temporary password has expired. Use "Forgot password?" on the CRM sign-in page, '
    "or contact AV support.",
}


@pytest.fixture
async def client(client):
    app.dependency_overrides.pop(get_db, None)  # the real one: a session per request
    yield client


async def person(*, hours: float | None = None, **extra) -> User:
    """`hours` until the mailed password ends; None = no invite row."""
    async with AsyncSessionLocal() as db, db.begin():
        clinic = Clinic(name=f"Invite Clinic {uuid.uuid4().hex[:6]}")
        db.add(clinic)
        await db.flush()
        user = User(**{
            "clinic_id": clinic.id, "email": f"invite-{uuid.uuid4().hex[:10]}@physio-mail.in",
            "password_hash": get_password_hash(TEMP), "role": UserRole.ADMIN, "first_name": "In",
            "last_name": "Vite", "must_change_password": True, **extra,
        })
        db.add(user)
        await db.flush()
        db.add(Membership(user_id=user.id, clinic_id=clinic.id, role=UserRole.ADMIN))
        if hours is not None:
            db.add(LoginInvite(
                user_id=user.id, expires_at=datetime.now(timezone.utc) + timedelta(hours=hours)))
    return user


async def login(client, user, password=TEMP):
    return await client.post(f"{API}/auth/login", json={"email": user.email, "password": password})


async def test_before_and_after_the_end(client):
    fresh = await login(client, await person(hours=0.01))
    assert fresh.status_code == 200 and fresh.json()["data"]["must_change_password"] is True
    late = await login(client, await person(hours=-0.01))
    assert late.status_code == 400 and late.json()["detail"] == EXPIRED


async def test_a_wrong_password_or_a_switched_off_account_never_hears_of_it(client):
    wrong = await login(client, await person(hours=-1), "Not-The-Password")
    off = await login(client, await person(hours=-1, is_active=False))
    for answer in (wrong, off):
        assert answer.status_code == 401
        assert answer.json()["detail"] == "Incorrect email or password"


async def test_it_comes_before_two_step(client):
    late = await login(client, await person(hours=-1, mfa_enabled=True, mfa_secret="x"))
    assert late.json()["detail"] == EXPIRED
    fresh = await login(client, await person(hours=1, mfa_enabled=True, mfa_secret="x"))
    assert fresh.json()["detail"]["code"] == "TWO_STEP_CODE_REQUIRED"


async def test_users_without_an_invite_sign_in_as_before(client):
    for must_change in (True, False):
        answer = await login(client, await person(must_change_password=must_change))
        assert answer.status_code == 200
        assert answer.json()["data"]["must_change_password"] is must_change


async def test_own_password_means_no_end_and_no_extra_query(client):
    user = await person(hours=-1, must_change_password=False)
    seen: list[str] = []

    def note(conn, cursor, statement, *rest):
        seen.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", note)
    try:
        assert (await login(client, user)).status_code == 200
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", note)
    assert seen and not any("login_invites" in statement for statement in seen)
