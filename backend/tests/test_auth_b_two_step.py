"""Lane AUTH-b: two-step sign-in for clinic users.

Codes are made for explicit steps (now-1, now, now+1) so no test depends on the
30 second boundary.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import logging
import struct
import time
import uuid

import jwt
import pytest
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text

from app.core.config import settings
from app.core.database import get_db
from app.core.platform_security import create_platform_access_token
from app.core.security import create_access_token, get_password_hash
from app.enums.organization import OrganizationRole
from app.enums.user import UserRole
from app.main import app
from app.models.audit import AuditLog
from app.models.clinic import Clinic
from app.models.membership import Membership
from app.models.organization import OrganizationMembership
from app.models.platform import PlatformAuditLog, PlatformOperator
from app.models.user import User
from app.models.user_security import UserRecoveryCode
from app.services import two_step

pytestmark = pytest.mark.asyncio

API = settings.API_V1_PREFIX
PASSWORD = "Passw0rd!two-step"


@pytest.fixture(autouse=True)
def clinic_key(monkeypatch):
    monkeypatch.setenv("CLINIC_MFA_KEY", Fernet.generate_key().decode())


def code_at(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * ((8 - len(secret) % 8) % 8))
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 15
    value = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1_000_000
    return f"{value:06d}"


def now_step() -> int:
    return int(time.time()) // 30


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def make_clinic(db, policy: str = "optional") -> Clinic:
    clinic = Clinic(name=f"Two Step Clinic {uuid.uuid4().hex[:6]}", mfa_policy=policy)
    db.add(clinic)
    await db.flush()
    return clinic


async def make_person(db, *, role=UserRole.ADMIN, clinic=None, policy="optional", on=False, extra_clinics=()):
    clinic = clinic or await make_clinic(db, policy)
    secret = two_step.new_secret()
    user = User(
        id=uuid.uuid4(), clinic_id=None, email=f"ts-{uuid.uuid4().hex[:10]}@avtest.com",
        password_hash=get_password_hash(PASSWORD), role=role, first_name="Two", last_name="Step", is_active=True,
    )
    if on:
        user.mfa_enabled = True
        user.mfa_secret = two_step.encrypt_secret(secret)
    db.add(user)
    await db.flush()
    db.add(Membership(user_id=user.id, clinic_id=clinic.id, role=role))
    for other in extra_clinics:
        db.add(Membership(user_id=user.id, clinic_id=other.id, role=role))
    await db.commit()
    return user, clinic, secret


def token_for(user, clinic, role=UserRole.ADMIN):
    return create_access_token(subject=user.id, clinic_id=str(clinic.id), role=role.value,
                               token_version=user.token_version)


async def login(client, user, **extra):
    return await client.post(f"{API}/auth/login", json={"email": user.email, "password": PASSWORD, **extra})


async def challenge_for(client, user) -> str:
    r = await login(client, user)
    assert r.status_code == 400, r.text
    return r.json()["detail"]["challenge_token"]


async def send_code(client, challenge, **body):
    return await client.post(f"{API}/auth/login/code", json={"challenge_token": challenge, **body})


async def fresh(db, user) -> User:
    await db.refresh(user)
    return user


async def actions(db, user_id) -> list[str]:
    rows = (await db.scalars(select(AuditLog.action).where(AuditLog.entity_id == user_id))).all()
    return list(rows)


# ------------------------------------------------------------------ login


async def test_login_without_two_step_is_unchanged(client, db_session):
    user, _, _ = await make_person(db_session)
    r = await login(client, user)
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["access_token"] and data["must_change_password"] is False
    assert data["two_step_setup_required"] is False


async def test_two_step_on_gives_a_challenge_not_a_token_or_workspace_list(client, db_session):
    other = await make_clinic(db_session)
    user, _, _ = await make_person(db_session, on=True, extra_clinics=[other])
    r = await login(client, user)
    assert r.status_code == 400
    detail = r.json()["detail"]
    assert detail["code"] == "TWO_STEP_CODE_REQUIRED"
    assert "workspaces" not in detail and "access_token" not in r.text
    assert "two-step" in detail["message"].lower()
    claims = jwt.decode(detail["challenge_token"], options={"verify_signature": False})
    assert claims["aud"] == two_step.CHALLENGE_AUDIENCE and claims["typ"] == "login_challenge"
    assert claims["exp"] - claims["iat"] == 300


async def test_wrong_password_with_two_step_on_says_nothing_about_it(client, db_session):
    user, _, _ = await make_person(db_session, on=True)
    r = await client.post(f"{API}/auth/login", json={"email": user.email, "password": "wrong-password-1"})
    assert r.status_code == 401 and "challenge" not in r.text


async def test_inactive_account_gets_no_challenge(client, db_session):
    user, _, _ = await make_person(db_session, on=True)
    user.is_active = False
    await db_session.commit()
    r = await login(client, user)
    assert r.status_code == 401 and "challenge" not in r.text


async def test_code_gives_a_working_token(client, db_session):
    user, _, secret = await make_person(db_session, on=True)
    challenge = await challenge_for(client, user)
    r = await send_code(client, challenge, code=code_at(secret, now_step()))
    assert r.status_code == 200, r.text
    token = r.json()["data"]["access_token"]
    me = await client.get(f"{API}/auth/me", headers=bearer(token))
    assert me.status_code == 200
    assert (await fresh(db_session, user)).mfa_last_step == now_step()


@pytest.mark.parametrize("bad", ["000000", "123", "12345678", "abcdef", ""])
async def test_wrong_partial_or_garbage_code_is_refused(client, db_session, bad):
    user, _, secret = await make_person(db_session, on=True)
    if bad == "000000" and code_at(secret, now_step()) == "000000":
        bad = "000001"
    challenge = await challenge_for(client, user)
    r = await send_code(client, challenge, code=bad)
    assert r.status_code in (400, 422)
    if r.status_code == 400:
        assert r.json()["detail"]["code"] == "TWO_STEP_CODE_INCORRECT"
    assert "access_token" not in r.text


async def test_wrong_code_is_audited(client, db_session):
    user, _, secret = await make_person(db_session, on=True)
    challenge = await challenge_for(client, user)
    wrong = "111111" if code_at(secret, now_step()) != "111111" else "222222"
    await send_code(client, challenge, code=wrong)
    assert "two_step_code_failed" in await actions(db_session, user.id)


async def test_a_code_works_only_once(client, db_session):
    user, _, secret = await make_person(db_session, on=True)
    code = code_at(secret, now_step())
    assert (await send_code(client, await challenge_for(client, user), code=code)).status_code == 200
    again = await send_code(client, await challenge_for(client, user), code=code)
    assert again.status_code == 400
    # an older step than the last one used is refused too
    older = await send_code(client, await challenge_for(client, user), code=code_at(secret, now_step() - 1))
    assert older.status_code == 400


async def test_two_requests_with_the_same_code_at_once_only_one_wins(client, db_session):
    user, _, secret = await make_person(db_session, on=True)
    challenge = await challenge_for(client, user)
    code = code_at(secret, now_step())
    saved = app.dependency_overrides.pop(get_db)
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as real:
            results = await asyncio.gather(*(send_code(real, challenge, code=code) for _ in range(2)))
    finally:
        app.dependency_overrides[get_db] = saved
    assert sorted(r.status_code for r in results) == [200, 400]


async def test_challenge_is_not_an_access_token(client, db_session):
    user, _, _ = await make_person(db_session, on=True)
    challenge = await challenge_for(client, user)
    for path in ("/auth/me", "/patients", "/two-step"):
        r = await client.get(f"{API}{path}", headers=bearer(challenge))
        assert r.status_code == 401, path


async def test_access_token_is_not_a_challenge(client, db_session):
    user, clinic, secret = await make_person(db_session, on=True)
    r = await send_code(client, token_for(user, clinic), code=code_at(secret, now_step()))
    assert r.status_code == 401


async def test_challenge_ends_with_password_change_or_switch_off(client, db_session):
    user, _, secret = await make_person(db_session, on=True)
    challenge = await challenge_for(client, user)
    user.token_version += 1
    await db_session.commit()
    assert (await send_code(client, challenge, code=code_at(secret, now_step()))).status_code == 401

    challenge = await challenge_for(client, user)
    user.is_active = False
    await db_session.commit()
    assert (await send_code(client, challenge, code=code_at(secret, now_step()))).status_code == 401


async def test_several_workspaces_choose_after_the_code_without_typing_it_again(client, db_session):
    other = await make_clinic(db_session)
    user, clinic, secret = await make_person(db_session, on=True, extra_clinics=[other])
    r = await send_code(client, await challenge_for(client, user), code=code_at(secret, now_step()))
    assert r.status_code == 400
    detail = r.json()["detail"]
    assert detail["code"] == "WORKSPACE_SELECTION_REQUIRED" and len(detail["workspaces"]) == 2
    verified = detail["challenge_token"]
    picked = await send_code(client, verified, clinic_id=str(other.id))
    assert picked.status_code == 200, picked.text
    # a later code ends the earlier "code done" challenge
    await send_code(client, await challenge_for(client, user), code=code_at(secret, now_step() + 1))
    assert (await send_code(client, verified, clinic_id=str(clinic.id))).status_code == 401


async def test_recovery_code_works_once(client, db_session):
    user, clinic, secret = await make_person(db_session, on=True)
    codes = await two_step.replace_recovery_codes(db_session, user)
    await db_session.commit()
    r = await send_code(client, await challenge_for(client, user), recovery_code=codes[0].lower())
    assert r.status_code == 200, r.text
    again = await send_code(client, await challenge_for(client, user), recovery_code=codes[0])
    assert again.status_code == 400
    assert "two_step_recovery_code_used" in await actions(db_session, user.id)
    stored = (await db_session.scalars(select(UserRecoveryCode.code_hash).where(UserRecoveryCode.user_id == user.id))).all()
    assert len(stored) == 8 and not any(c.replace("-", "") in h.upper() for c in codes for h in stored)


async def test_too_many_codes_are_limited(client, db_session):
    user, _, secret = await make_person(db_session, on=True)
    challenge = await challenge_for(client, user)
    wrong = "333333" if code_at(secret, now_step()) != "333333" else "444444"
    answers = [ (await send_code(client, challenge, code=wrong)).status_code for _ in range(9) ]
    assert answers[:8] == [400] * 8 and answers[8] == 429


# ------------------------------------------------------------------ key missing


async def test_without_a_key_nobody_with_two_step_gets_in_without_a_code(client, db_session, monkeypatch):
    user, _, secret = await make_person(db_session, on=True)
    plain, _, _ = await make_person(db_session)
    monkeypatch.delenv("CLINIC_MFA_KEY")
    challenge = await challenge_for(client, user)
    r = await send_code(client, challenge, code=code_at(secret, now_step()))
    assert r.status_code == 503 and "access_token" not in r.text
    assert (await login(client, plain)).status_code == 200
    plain_token = (await login(client, plain)).json()["data"]["access_token"]
    setup = await client.post(f"{API}/two-step/setup", json={"password": PASSWORD}, headers=bearer(plain_token))
    assert setup.status_code == 503


async def test_without_a_key_a_policy_is_not_enforced(client, db_session, monkeypatch):
    user, _, _ = await make_person(db_session, role=UserRole.FRONT_DESK, policy="everyone")
    monkeypatch.delenv("CLINIC_MFA_KEY")
    r = await login(client, user)
    assert r.json()["data"]["two_step_setup_required"] is False


# ------------------------------------------------------------------ own account


async def _turn_on(client, user, clinic, secret_holder=None):
    token = (await login(client, user)).json()["data"]["access_token"]
    setup = await client.post(f"{API}/two-step/setup", json={"password": PASSWORD}, headers=bearer(token))
    assert setup.status_code == 200, setup.text
    assert setup.headers["cache-control"] == "no-store"
    key = setup.json()["data"]["key"]
    assert setup.json()["data"]["qr_text"].startswith("otpauth://totp/")
    enable = await client.post(f"{API}/two-step/enable", json={"code": code_at(key, now_step())}, headers=bearer(token))
    assert enable.status_code == 200, enable.text
    assert enable.headers["cache-control"] == "no-store"
    return token, key, enable.json()["data"]


async def test_setup_needs_the_password_and_a_right_first_code(client, db_session):
    user, clinic, _ = await make_person(db_session)
    token = (await login(client, user)).json()["data"]["access_token"]
    bad = await client.post(f"{API}/two-step/setup", json={"password": "nope-nope-1"}, headers=bearer(token))
    assert bad.status_code == 400
    setup = await client.post(f"{API}/two-step/setup", json={"password": PASSWORD}, headers=bearer(token))
    key = setup.json()["data"]["key"]
    wrong = "555555" if code_at(key, now_step()) != "555555" else "666666"
    r = await client.post(f"{API}/two-step/enable", json={"code": wrong}, headers=bearer(token))
    assert r.status_code == 400
    assert (await fresh(db_session, user)).mfa_enabled is False


async def test_turning_on_ends_other_sessions_and_gives_eight_codes(client, db_session):
    user, clinic, _ = await make_person(db_session)
    other_session = (await login(client, user)).json()["data"]["access_token"]
    old_token, key, data = await _turn_on(client, user, clinic)
    assert len(data["recovery_codes"]) == 8 and len(set(data["recovery_codes"])) == 8
    assert (await client.get(f"{API}/auth/me", headers=bearer(other_session))).status_code == 401
    assert (await client.get(f"{API}/auth/me", headers=bearer(old_token))).status_code == 401
    assert (await client.get(f"{API}/auth/me", headers=bearer(data["access_token"]))).status_code == 200
    status = (await client.get(f"{API}/two-step", headers=bearer(data["access_token"]))).json()["data"]
    assert status["on"] is True and status["recovery_codes_low"] is False
    assert "recovery_codes_left" not in status  # never the number
    assert "two_step_on" in await actions(db_session, user.id)
    # the stored secret is encrypted
    stored = (await fresh(db_session, user)).mfa_secret
    assert key not in stored


async def test_new_recovery_codes_replace_the_old(client, db_session):
    user, clinic, _ = await make_person(db_session)
    _, key, data = await _turn_on(client, user, clinic)
    r = await client.post(f"{API}/two-step/recovery-codes",
                          json={"password": PASSWORD, "code": code_at(key, now_step() + 1)},
                          headers=bearer(data["access_token"]))
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    old = data["recovery_codes"][0]
    assert (await send_code(client, await challenge_for(client, user), recovery_code=old)).status_code == 400
    new = r.json()["data"]["recovery_codes"][0]
    assert (await send_code(client, await challenge_for(client, user), recovery_code=new)).status_code == 200


# ------------------------------------------------------------------ policy


async def test_required_but_not_on_only_reaches_setup(client, db_session):
    desk, clinic, _ = await make_person(db_session, role=UserRole.FRONT_DESK, policy="everyone")
    r = await login(client, desk)
    assert r.status_code == 200 and r.json()["data"]["two_step_setup_required"] is True
    token = r.json()["data"]["access_token"]
    blocked = await client.get(f"{API}/patients", headers=bearer(token))
    assert blocked.status_code == 403 and "TWO_STEP_SETUP_REQUIRED" in blocked.text
    assert (await client.get(f"{API}/auth/me", headers=bearer(token))).status_code == 200
    assert (await client.get(f"{API}/two-step", headers=bearer(token))).status_code == 200
    _, _, data = await _turn_on(client, desk, clinic)
    after = await client.get(f"{API}/patients", headers=bearer(data["access_token"]))
    assert "TWO_STEP_SETUP_REQUIRED" not in after.text


async def test_admins_policy_leaves_front_desk_alone(client, db_session):
    desk, _, _ = await make_person(db_session, role=UserRole.FRONT_DESK, policy="admins")
    assert (await login(client, desk)).json()["data"]["two_step_setup_required"] is False


async def test_switch_workspace_into_a_clinic_that_requires_it(client, db_session):
    strict = await make_clinic(db_session, "everyone")
    user, home, _ = await make_person(db_session, role=UserRole.THERAPIST, extra_clinics=[strict])
    token = token_for(user, home, UserRole.THERAPIST)
    r = await client.post(f"{API}/auth/switch-workspace", json={"clinic_id": str(strict.id)}, headers=bearer(token))
    assert r.status_code == 200 and r.json()["data"]["two_step_setup_required"] is True
    new = r.json()["data"]["access_token"]
    assert (await client.get(f"{API}/patients", headers=bearer(new))).status_code == 403


# ------------------------------------------------------------------ resets


async def test_admin_reset_follows_the_password_reset_rules(client, db_session):
    admin, clinic, _ = await make_person(db_session)
    therapist, _, _ = await make_person(db_session, role=UserRole.THERAPIST, clinic=clinic, on=True)
    stranger, _, _ = await make_person(db_session, on=True)
    other = await make_clinic(db_session)
    multi, _, _ = await make_person(db_session, role=UserRole.THERAPIST, clinic=clinic, on=True, extra_clinics=[other])
    token = token_for(admin, clinic)
    url = lambda u: f"{API}/two-step/users/{u.id}/reset"  # noqa: E731

    assert (await client.post(url(admin), headers=bearer(token))).status_code == 400
    assert (await client.post(url(stranger), headers=bearer(token))).status_code == 404
    assert (await client.post(url(multi), headers=bearer(token))).status_code == 409

    session_token = token_for(therapist, clinic, UserRole.THERAPIST)
    r = await client.post(url(therapist), headers=bearer(token))
    assert r.status_code == 200 and r.json()["data"]["was_on"] is True
    t = await fresh(db_session, therapist)
    assert t.mfa_enabled is False and t.mfa_secret is None
    assert (await client.get(f"{API}/auth/me", headers=bearer(session_token))).status_code == 401
    assert "two_step_reset" in await actions(db_session, therapist.id)

    desk, _, _ = await make_person(db_session, role=UserRole.FRONT_DESK, clinic=clinic)
    r = await client.post(url(therapist), headers=bearer(token_for(desk, clinic, UserRole.FRONT_DESK)))
    assert r.status_code == 403


async def test_owner_reset_is_only_for_av_support(client, db_session):
    admin, clinic, _ = await make_person(db_session)
    owner, _, _ = await make_person(db_session, clinic=clinic, on=True)
    db_session.add(OrganizationMembership(user_id=owner.id, organization_id=clinic.organization_id,
                                          role=OrganizationRole.ORG_OWNER))
    await db_session.commit()
    r = await client.post(f"{API}/two-step/users/{owner.id}/reset", headers=bearer(token_for(admin, clinic)))
    assert r.status_code == 403 and r.json()["detail"]["code"] == "OWNER_RESET_PLATFORM_ONLY"


async def test_password_reset_does_not_turn_two_step_off(client, db_session):
    admin, clinic, _ = await make_person(db_session)
    therapist, _, _ = await make_person(db_session, role=UserRole.THERAPIST, clinic=clinic, on=True)
    r = await client.post(f"{API}/users/{therapist.id}/reset-password", headers=bearer(token_for(admin, clinic)))
    assert r.status_code == 200, r.text
    assert (await fresh(db_session, therapist)).mfa_enabled is True


async def test_av_support_reset_needs_a_reason_and_is_audited(client, db_session):
    user, clinic, _ = await make_person(db_session, on=True)
    operator = PlatformOperator(email=f"op-{uuid.uuid4().hex[:8]}@example.com", password_hash="x",
                                name="Support", role="owner", mfa_enabled=False)
    db_session.add(operator)
    await db_session.commit()
    headers = bearer(create_platform_access_token(operator))
    url = f"{API}/platform/clinics/{clinic.id}/users/{user.id}/two-step/reset"
    assert (await client.post(url, json={}, headers=headers)).status_code == 422
    other = await make_clinic(db_session)
    wrong = f"{API}/platform/clinics/{other.id}/users/{user.id}/two-step/reset"
    assert (await client.post(wrong, json={"reason": "lost phone"}, headers=headers)).status_code == 404
    clinic_token = token_for(user, clinic)
    assert (await client.post(url, json={"reason": "x"}, headers=bearer(clinic_token))).status_code in (401, 403)
    r = await client.post(url, json={"reason": "Lost phone, called in"}, headers=headers)
    assert r.status_code == 200, r.text
    assert (await fresh(db_session, user)).mfa_enabled is False
    rows = (await db_session.scalars(select(PlatformAuditLog).where(PlatformAuditLog.action == "clinic.user_two_step_reset",
                                                                    PlatformAuditLog.clinic_id == clinic.id))).all()
    assert rows and rows[0].reason == "Lost phone, called in"
    listing = await client.get(f"{API}/platform/clinics/{clinic.id}/two-step", headers=headers)
    assert listing.status_code == 200 and "secret" not in listing.text


# ------------------------------------------------------------------ nothing leaks


async def test_no_secret_code_or_hash_in_answers_or_logs(client, db_session, caplog):
    caplog.set_level(logging.DEBUG)
    user, clinic, _ = await make_person(db_session)
    _, key, data = await _turn_on(client, user, clinic)
    code = code_at(key, now_step() + 1)
    challenge = await challenge_for(client, user)
    r = await send_code(client, challenge, code=code)
    assert r.status_code == 200
    stored = (await fresh(db_session, user)).mfa_secret
    hashes = (await db_session.scalars(select(UserRecoveryCode.code_hash).where(UserRecoveryCode.user_id == user.id))).all()
    status = await client.get(f"{API}/two-step", headers=bearer(r.json()["data"]["access_token"]))
    me = await client.get(f"{API}/auth/me", headers=bearer(r.json()["data"]["access_token"]))
    for body in (status.text, me.text, r.text):
        assert key not in body and stored not in body and not any(h in body for h in hashes)
        assert "mfa_" not in body
    logs = caplog.text
    assert key not in logs and code not in logs and not any(c in logs for c in data["recovery_codes"])


# ------------------------------------------------------------------ operators untouched


async def test_operator_login_still_ignores_the_clinic_key(client, db_session, monkeypatch):
    monkeypatch.delenv("CLINIC_MFA_KEY")
    r = await client.post(f"{API}/platform/auth/login", json={"email": "nobody@example.com", "password": "x" * 12})
    assert r.status_code == 401


# ------------------------------------------------------------------ AV support never sees patients


async def _operator_headers(db):
    operator = PlatformOperator(email=f"op-{uuid.uuid4().hex[:8]}@example.com", password_hash="x",
                                name="Support", role="owner", mfa_enabled=False)
    db.add(operator)
    await db.commit()
    return bearer(create_platform_access_token(operator))


async def test_av_support_list_and_reset_never_include_patients(client, db_session):
    staff, clinic, _ = await make_person(db_session, on=True)
    patient, _, _ = await make_person(db_session, role=UserRole.PATIENT, clinic=clinic, on=True)
    headers = await _operator_headers(db_session)
    listing = await client.get(f"{API}/platform/clinics/{clinic.id}/two-step", headers=headers)
    assert listing.status_code == 200
    ids = {p["id"] for p in listing.json()["data"]["people"]}
    assert str(staff.id) in ids and str(patient.id) not in ids
    assert patient.email not in listing.text
    r = await client.post(f"{API}/platform/clinics/{clinic.id}/users/{patient.id}/two-step/reset",
                          json={"reason": "Lost phone"}, headers=headers)
    assert r.status_code == 404
    assert (await fresh(db_session, patient)).mfa_enabled is True


async def test_av_support_reason_of_spaces_is_refused(client, db_session):
    user, clinic, _ = await make_person(db_session, on=True)
    headers = await _operator_headers(db_session)
    url = f"{API}/platform/clinics/{clinic.id}/users/{user.id}/two-step/reset"
    for reason in ("     ", "  a  "):
        assert (await client.post(url, json={"reason": reason}, headers=headers)).status_code == 422
    assert (await fresh(db_session, user)).mfa_enabled is True


# ================================================================== round 2 (17 Dec rules)

from datetime import datetime, timedelta, timezone  # noqa: E402


async def _on_with_codes(db):
    """A person with two-step on (with an enabled date) and fresh recovery codes."""
    user, clinic, secret = await make_person(db, on=True)
    user.mfa_enabled_at = datetime.now(timezone.utc) - timedelta(days=1)
    codes = await two_step.replace_recovery_codes(db, user)
    await db.commit()
    return user, clinic, secret, codes


async def _remember(client, user, secret, step_offset=0, **extra):
    r = await send_code(client, await challenge_for(client, user), code=code_at(secret, now_step() + step_offset),
                        remember=True, **extra)
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["remember_token"] and data["remember_until"]
    return data["remember_token"]


async def _login_with(client, user, token, **extra):
    return await client.post(f"{API}/auth/login",
                             json={"email": user.email, "password": PASSWORD, "remember_token": token, **extra})


def _is_code_step(r) -> bool:
    return r.status_code == 400 and r.json()["detail"]["code"] == "TWO_STEP_CODE_REQUIRED"


async def test_removed_clinic_routes_are_gone(client, db_session):
    user, clinic, _, _ = await _on_with_codes(db_session)
    token = token_for(user, clinic)
    assert (await client.post(f"{API}/two-step/disable", json={"password": PASSWORD}, headers=bearer(token))).status_code in (404, 405)
    assert (await client.put(f"{API}/two-step/policy", json={"policy": "optional"}, headers=bearer(token))).status_code in (404, 405)


async def test_new_clinics_start_as_required_old_rows_stay_reminder(client, db_session):
    clinic = Clinic(name=f"New {uuid.uuid4().hex[:6]}")
    db_session.add(clinic)
    await db_session.flush()
    assert clinic.mfa_policy == "everyone"
    # The database default (old rows, raw inserts) is still the Reminder.
    default = await db_session.scalar(text(
        "SELECT column_default FROM information_schema.columns "
        "WHERE table_name = 'clinics' AND column_name = 'mfa_policy'"))
    assert "optional" in default
    await db_session.rollback()


async def test_av_created_clinic_is_required(client, db_session):
    headers = await _operator_headers(db_session)
    org = (await client.post(f"{API}/platform/organizations", json={"name": f"Org {uuid.uuid4().hex[:6]}", "slug": f"org-{uuid.uuid4().hex[:8]}",
                                   "type": "clinic", "reason": "test clinic"},
                             headers=headers))
    assert org.status_code in (200, 201), org.text
    org_id = org.json()["data"]["id"]
    r = await client.post(f"{API}/platform/organizations/{org_id}/clinics",
                          json={"name": "Fresh Clinic", "slug": f"fresh-{uuid.uuid4().hex[:8]}", "type": "clinic",
                                "reason": "test clinic"},
                          headers=headers)
    assert r.status_code in (200, 201), r.text
    cid = r.json()["data"]["id"]
    assert await db_session.scalar(text("SELECT mfa_policy FROM clinics WHERE id = :i"), {"i": cid}) == "everyone"


# ------------------------------------------------------------------ status: reminder, low codes


async def test_status_reminder_and_required(client, db_session, monkeypatch):
    reminder_user, reminder_clinic, _ = await make_person(db_session, role=UserRole.FRONT_DESK, policy="optional")
    required_user, required_clinic, _ = await make_person(db_session, role=UserRole.FRONT_DESK, policy="everyone")
    r = (await client.get(f"{API}/two-step", headers=bearer(token_for(reminder_user, reminder_clinic, UserRole.FRONT_DESK)))).json()["data"]
    assert (r["reminder"], r["setup_required"]) == (True, False)
    r = (await client.get(f"{API}/two-step", headers=bearer(token_for(required_user, required_clinic, UserRole.FRONT_DESK)))).json()["data"]
    assert (r["reminder"], r["setup_required"]) == (False, True)
    on_user, on_clinic, _, _ = await _on_with_codes(db_session)
    r = (await client.get(f"{API}/two-step", headers=bearer(token_for(on_user, on_clinic)))).json()["data"]
    assert (r["reminder"], r["setup_required"]) == (False, False)
    monkeypatch.delenv("CLINIC_MFA_KEY")
    r = (await client.get(f"{API}/two-step", headers=bearer(token_for(reminder_user, reminder_clinic, UserRole.FRONT_DESK)))).json()["data"]
    assert (r["reminder"], r["setup_required"], r["available"]) == (False, False, False)


async def test_low_recovery_codes_is_a_yes_no_never_a_number(client, db_session):
    user, clinic, _, codes = await _on_with_codes(db_session)
    url, headers = f"{API}/two-step", bearer(token_for(user, clinic))
    assert (await client.get(url, headers=headers)).json()["data"]["recovery_codes_low"] is False
    for code in codes[:5]:
        assert await two_step.use_recovery_code(db_session, user, code)
    await db_session.commit()
    body = (await client.get(url, headers=headers)).json()["data"]
    assert body["recovery_codes_low"] is False  # 3 left
    assert await two_step.use_recovery_code(db_session, user, codes[5])
    await db_session.commit()
    body = (await client.get(url, headers=headers)).json()["data"]
    assert body["recovery_codes_low"] is True  # 2 left
    assert not any(isinstance(v, int) and not isinstance(v, bool) for v in body.values())


async def test_person_in_two_clinics_with_different_modes(client, db_session):
    required = await make_clinic(db_session, "everyone")
    user, reminder_clinic, _ = await make_person(db_session, role=UserRole.THERAPIST, policy="optional", extra_clinics=[required])
    token = token_for(user, reminder_clinic, UserRole.THERAPIST)
    assert (await client.get(f"{API}/two-step", headers=bearer(token))).json()["data"]["reminder"] is True
    assert "TWO_STEP_SETUP_REQUIRED" not in (await client.get(f"{API}/patients", headers=bearer(token))).text
    r = await client.post(f"{API}/auth/switch-workspace", json={"clinic_id": str(required.id)}, headers=bearer(token))
    assert r.json()["data"]["two_step_setup_required"] is True
    assert "TWO_STEP_SETUP_REQUIRED" in (await client.get(f"{API}/patients", headers=bearer(r.json()["data"]["access_token"]))).text


# ------------------------------------------------------------------ remember this computer


async def test_remembered_computer_skips_only_the_code(client, db_session):
    user, _, secret, _ = await _on_with_codes(db_session)
    token = await _remember(client, user, secret)
    r = await _login_with(client, user, token)
    assert r.status_code == 200 and r.json()["data"]["access_token"]
    assert r.json()["data"].get("remember_token") is None  # nothing new is handed out here
    # the password is always asked
    wrong = await client.post(f"{API}/auth/login", json={"email": user.email, "password": "wrong-password-9", "remember_token": token})
    assert wrong.status_code == 401
    assert "two_step_computer_remembered" in await actions(db_session, user.id)


async def test_not_ticked_gives_no_remember_token(client, db_session):
    user, _, secret, _ = await _on_with_codes(db_session)
    r = await send_code(client, await challenge_for(client, user), code=code_at(secret, now_step()))
    assert r.status_code == 200 and r.json()["data"].get("remember_token") is None


async def test_recovery_code_never_remembers(client, db_session):
    user, _, _, codes = await _on_with_codes(db_session)
    r = await send_code(client, await challenge_for(client, user), recovery_code=codes[0], remember=True)
    assert r.status_code == 200 and r.json()["data"].get("remember_token") is None


async def test_another_persons_or_broken_or_old_token_means_the_code_step(client, db_session):
    alice, _, alice_secret, _ = await _on_with_codes(db_session)
    bob, _, _, _ = await _on_with_codes(db_session)
    alice_token = await _remember(client, alice, alice_secret)
    assert _is_code_step(await _login_with(client, bob, alice_token))
    head, body, sig = alice_token.split(".")
    tampered = f"{head}.{body}.{sig[:-2]}{'AA' if sig[-2:] != 'AA' else 'BB'}"
    assert _is_code_step(await _login_with(client, alice, tampered))
    assert _is_code_step(await _login_with(client, alice, "not-a-token"))
    # 30 days and one second later
    old = jwt.encode(
        {**jwt.decode(alice_token, options={"verify_signature": False}),
         "exp": int((datetime.now(timezone.utc) - timedelta(seconds=1)).timestamp())},
        settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM,
    )
    assert _is_code_step(await _login_with(client, alice, old))
    # the right claims under another audience (an access token or a challenge) never count
    challenge = await challenge_for(client, alice)
    assert _is_code_step(await _login_with(client, alice, challenge))
    access = (await send_code(client, challenge, code=code_at(alice_secret, now_step() + 1))).json()["data"]["access_token"]
    assert _is_code_step(await _login_with(client, alice, access))


async def test_remember_token_is_not_an_access_or_challenge_token(client, db_session):
    user, _, secret, _ = await _on_with_codes(db_session)
    token = await _remember(client, user, secret)
    assert (await client.get(f"{API}/auth/me", headers=bearer(token))).status_code == 401
    assert (await client.get(f"{API}/two-step", headers=bearer(token))).status_code == 401
    assert (await send_code(client, token, code=code_at(secret, now_step() + 1))).status_code == 401


async def test_password_change_ends_remembered_computers(client, db_session):
    user, clinic, secret, _ = await _on_with_codes(db_session)
    token = await _remember(client, user, secret)
    access = token_for(user, clinic)
    r = await client.post(f"{API}/auth/change-password",
                          json={"current_password": PASSWORD, "new_password": PASSWORD + "x"}, headers=bearer(access))
    assert r.status_code == 200, r.text
    r = await client.post(f"{API}/auth/login", json={"email": user.email, "password": PASSWORD + "x", "remember_token": token})
    assert _is_code_step(r)


async def test_reset_ends_remembered_computers_even_after_turning_on_again(client, db_session):
    admin, clinic, _ = await make_person(db_session)
    user, _, secret, _ = await _on_with_codes(db_session)
    db_session.add(Membership(user_id=user.id, clinic_id=clinic.id, role=UserRole.THERAPIST))
    await db_session.execute(text("DELETE FROM memberships WHERE user_id = :u AND clinic_id != :c"), {"u": user.id, "c": clinic.id})
    await db_session.commit()
    token = await _remember(client, user, secret)
    assert (await client.post(f"{API}/two-step/users/{user.id}/reset", headers=bearer(token_for(admin, clinic)))).status_code == 200
    # turned on again with a new phone and a new date: the old remember token is still refused
    await db_session.refresh(user)
    user.mfa_enabled, user.mfa_secret = True, two_step.encrypt_secret(secret)
    user.mfa_enabled_at = datetime.now(timezone.utc)
    await db_session.commit()
    assert _is_code_step(await _login_with(client, user, token))


async def test_without_a_key_the_remember_token_is_ignored(client, db_session, monkeypatch):
    user, _, secret, _ = await _on_with_codes(db_session)
    token = await _remember(client, user, secret)
    monkeypatch.delenv("CLINIC_MFA_KEY")
    r = await _login_with(client, user, token)
    assert _is_code_step(r)


async def test_remember_with_several_clinics(client, db_session):
    other = await make_clinic(db_session)
    user, clinic, secret = await make_person(db_session, on=True, extra_clinics=[other])
    user.mfa_enabled_at = datetime.now(timezone.utc)
    await db_session.commit()
    r = await send_code(client, await challenge_for(client, user), code=code_at(secret, now_step()), remember=True)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "WORKSPACE_SELECTION_REQUIRED"
    token = r.json()["detail"]["remember_token"]
    picked = await _login_with(client, user, token, clinic_id=str(other.id))
    assert picked.status_code == 200, picked.text


async def test_remember_token_does_not_help_inactive_people_or_suspended_clinics(client, db_session):
    user, clinic, secret, _ = await _on_with_codes(db_session)
    token = await _remember(client, user, secret)
    clinic.status = "suspended"
    await db_session.commit()
    r = await _login_with(client, user, token)
    assert r.status_code >= 400 and "access_token" not in r.text
    clinic.status = "active"
    user.is_active = False
    await db_session.commit()
    r = await _login_with(client, user, token)
    assert r.status_code == 401 and "access_token" not in r.text


async def test_remember_token_never_in_logs(client, db_session, caplog):
    caplog.set_level(logging.DEBUG)
    user, _, secret, _ = await _on_with_codes(db_session)
    token = await _remember(client, user, secret)
    await _login_with(client, user, token)
    assert token not in caplog.text


# ------------------------------------------------------------------ new phone


async def _start_new_phone(client, token, **proof):
    r = await client.post(f"{API}/two-step/new-phone/start", json={"password": PASSWORD, **proof}, headers=bearer(token))
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return r.json()["data"]


async def test_new_phone_old_phone_works_until_the_new_code(client, db_session):
    user, clinic, old_secret, old_codes = await _on_with_codes(db_session)
    access = token_for(user, clinic)
    remembered = await _remember(client, user, old_secret)
    stored_before = (await fresh(db_session, user)).mfa_secret

    no_proof = await client.post(f"{API}/two-step/new-phone/start", json={"password": PASSWORD}, headers=bearer(access))
    assert no_proof.status_code == 400
    data = await _start_new_phone(client, access, code=code_at(old_secret, now_step() + 1))
    new_key, setup = data["key"], data["setup_token"]
    assert new_key not in setup  # only the encrypted secret travels
    assert (await fresh(db_session, user)).mfa_secret == stored_before

    wrong = "000000" if code_at(new_key, now_step()) != "000000" else "999999"
    r = await client.post(f"{API}/two-step/new-phone/finish", json={"setup_token": setup, "code": wrong}, headers=bearer(access))
    assert r.status_code == 400
    assert (await fresh(db_session, user)).mfa_secret == stored_before
    # The old phone keeps working: its secret is still the stored one (checked above).

    # The new phone's first code. Its step may be lower than the old phone's last step: still accepted.
    r = await client.post(f"{API}/two-step/new-phone/finish",
                          json={"setup_token": setup, "code": code_at(new_key, now_step() - 1)}, headers=bearer(access))
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    finished = r.json()["data"]
    assert len(finished["recovery_codes"]) == 8
    assert (await client.get(f"{API}/auth/me", headers=bearer(access))).status_code == 401  # other sessions end
    assert (await client.get(f"{API}/auth/me", headers=bearer(finished["access_token"]))).status_code == 200
    assert _is_code_step(await _login_with(client, user, remembered))  # remembered computers end
    old = await send_code(client, await challenge_for(client, user), code=code_at(old_secret, now_step() + 1))
    assert old.status_code == 400  # the old phone stops
    assert (await send_code(client, await challenge_for(client, user), recovery_code=old_codes[0])).status_code == 400
    new = await send_code(client, await challenge_for(client, user), code=code_at(new_key, now_step() + 1))
    assert new.status_code == 200
    assert "two_step_new_phone" in await actions(db_session, user.id)


async def test_new_phone_with_a_recovery_code(client, db_session):
    user, clinic, _, codes = await _on_with_codes(db_session)
    data = await _start_new_phone(client, token_for(user, clinic), recovery_code=codes[0])
    assert data["key"] and data["setup_token"]


async def test_setup_token_twice_other_person_or_after_reset(client, db_session):
    admin, clinic, _ = await make_person(db_session)
    user, _, secret, _ = await _on_with_codes(db_session)
    db_session.add(Membership(user_id=user.id, clinic_id=clinic.id, role=UserRole.THERAPIST))
    await db_session.commit()
    other, other_clinic, other_secret, _ = await _on_with_codes(db_session)
    access = token_for(user, clinic, UserRole.THERAPIST)

    data = await _start_new_phone(client, access, code=code_at(secret, now_step()))
    finish = {"setup_token": data["setup_token"], "code": code_at(data["key"], now_step())}
    # another person cannot use it
    r = await client.post(f"{API}/two-step/new-phone/finish", json=finish, headers=bearer(token_for(other, other_clinic)))
    assert r.status_code == 409
    first = await client.post(f"{API}/two-step/new-phone/finish", json=finish, headers=bearer(access))
    assert first.status_code == 200
    new_access = first.json()["data"]["access_token"]
    again = await client.post(f"{API}/two-step/new-phone/finish", json=finish, headers=bearer(new_access))
    assert again.status_code == 409  # used once already

    data = await _start_new_phone(client, new_access, code=code_at(data["key"], now_step() + 1))
    await db_session.execute(text("DELETE FROM memberships WHERE user_id = :u AND clinic_id != :c"), {"u": user.id, "c": clinic.id})
    await db_session.commit()
    assert (await client.post(f"{API}/two-step/users/{user.id}/reset", headers=bearer(token_for(admin, clinic)))).status_code == 200
    await db_session.refresh(user)
    late = await client.post(f"{API}/two-step/new-phone/finish",
                             json={"setup_token": data["setup_token"], "code": code_at(data["key"], now_step())},
                             headers=bearer(token_for(user, clinic, UserRole.THERAPIST)))
    assert late.status_code in (401, 409)
    assert (await fresh(db_session, user)).mfa_enabled is False


async def test_two_finishes_at_once_only_one_wins(client, db_session):
    user, clinic, secret, _ = await _on_with_codes(db_session)
    access = token_for(user, clinic)
    data = await _start_new_phone(client, access, code=code_at(secret, now_step()))
    body = {"setup_token": data["setup_token"], "code": code_at(data["key"], now_step())}
    saved = app.dependency_overrides.pop(get_db)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as real:
            results = await asyncio.gather(*(real.post(f"{API}/two-step/new-phone/finish", json=body, headers=bearer(access))
                                             for _ in range(2)))
    finally:
        app.dependency_overrides[get_db] = saved
    assert sorted(r.status_code for r in results)[0] == 200
    assert sorted(r.status_code for r in results)[1] in (401, 409)


async def test_setup_token_with_a_changed_signature_or_old(client, db_session):
    user, clinic, secret, _ = await _on_with_codes(db_session)
    access = token_for(user, clinic)
    data = await _start_new_phone(client, access, code=code_at(secret, now_step()))
    claims = jwt.decode(data["setup_token"], options={"verify_signature": False})
    forged = jwt.encode(claims, "another-key-another-key-another-key-123", algorithm=settings.JWT_ALGORITHM)
    expired = jwt.encode({**claims, "exp": int(time.time()) - 1}, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    for bad in (forged, expired):
        r = await client.post(f"{API}/two-step/new-phone/finish",
                              json={"setup_token": bad, "code": code_at(data["key"], now_step())}, headers=bearer(access))
        assert r.status_code == 409
    # and it is not an access token or a challenge
    assert (await client.get(f"{API}/auth/me", headers=bearer(data["setup_token"]))).status_code == 401
    assert (await send_code(client, data["setup_token"], code=code_at(secret, now_step() + 1))).status_code == 401


# ------------------------------------------------------------------ AV sets the mode


async def test_av_sets_reminder_or_required_with_a_reason(client, db_session):
    user, clinic, _, _ = await _on_with_codes(db_session)
    await make_person(db_session, role=UserRole.FRONT_DESK, clinic=clinic)
    await make_person(db_session, role=UserRole.PATIENT, clinic=clinic)
    headers = await _operator_headers(db_session)
    url = f"{API}/platform/clinics/{clinic.id}/two-step"
    listing = (await client.get(url, headers=headers)).json()["data"]
    assert (listing["mode"], listing["done"], listing["total"]) == ("reminder", 1, 2)
    assert (await client.put(url, json={"mode": "everyone", "reason": "   "}, headers=headers)).status_code == 422
    assert (await client.put(url, json={"mode": "admins", "reason": "clinic asked"}, headers=headers)).status_code == 422
    assert (await client.put(url, json={"mode": "everyone", "reason": "x"}, headers=bearer(token_for(user, clinic)))).status_code in (401, 403)
    r = await client.put(url, json={"mode": "everyone", "reason": "Clinic asked on the call"}, headers=headers)
    assert r.status_code == 200 and r.json()["data"]["mode"] == "required"
    await db_session.refresh(clinic)
    assert clinic.mfa_policy == "everyone"
    rows = (await db_session.scalars(select(PlatformAuditLog).where(PlatformAuditLog.action == "clinic.two_step_mode",
                                                                    PlatformAuditLog.clinic_id == clinic.id))).all()
    assert rows and rows[0].reason == "Clinic asked on the call"
    clinic_rows = (await db_session.scalars(select(AuditLog.action).where(AuditLog.clinic_id == clinic.id,
                                                                          AuditLog.action == "two_step_mode"))).all()
    assert clinic_rows
    other = await make_clinic(db_session)
    missing = f"{API}/platform/clinics/{uuid.uuid4()}/two-step"
    assert (await client.put(missing, json={"mode": "everyone", "reason": "abc"}, headers=headers)).status_code == 404
    assert other.mfa_policy == "optional"
