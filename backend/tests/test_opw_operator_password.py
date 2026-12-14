"""L-OPW: Control Center operator change-password and the forced first change.

Covers the happy path, wrong current password, password policy, MFA, the block
on every other platform API while the first change is pending, the end of the
operator's other sessions, the rate limit and that no password or hash ever
reaches an audit row.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import struct
import time
import uuid
from types import SimpleNamespace

import jwt
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.platform_security import (
    create_platform_access_token,
    create_platform_challenge,
    decrypt_mfa_secret,
    encrypt_mfa_secret,
    new_totp_secret,
)
from app.core.security import get_password_hash, verify_password
from app.models.platform import PlatformAuditLog, PlatformOperator

CHANGE_URL = "/api/v1/platform/auth/change-password"
OLD_PASSWORD = "OldPassw0rd!x"
NEW_PASSWORD = "NewPassw0rd!y"


def code_at(secret: str, counter: int) -> str:
    key = base64.b32decode(secret + "=" * ((8 - len(secret) % 8) % 8))
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 15
    value = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1_000_000
    return f"{value:06d}"


def now_step() -> int:
    return int(time.time()) // 30


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def make_operator(db_session, *, email=None, role="owner", must_change=False, mfa=True):
    email = email or f"chpw-{uuid.uuid4().hex[:10]}@example.com"
    secret = new_totp_secret()
    operator = PlatformOperator(
        email=email,
        password_hash=get_password_hash(OLD_PASSWORD),
        name="Change Password",
        role=role,
        mfa_enabled=mfa,
        mfa_secret=encrypt_mfa_secret(secret) if mfa else None,
        must_change_password=must_change,
    )
    db_session.add(operator)
    await db_session.commit()
    return operator, secret


def change_body(secret, **overrides):
    body = {
        "current_password": OLD_PASSWORD,
        "new_password": NEW_PASSWORD,
        "mfa_code": code_at(secret, now_step()),
    }
    body.update(overrides)
    return body


async def audit_rows(db_session, operator_id):
    await db_session.flush()
    return (
        await db_session.scalars(
            select(PlatformAuditLog)
            .where(PlatformAuditLog.target_id == str(operator_id))
            .order_by(PlatformAuditLog.created_at)
        )
    ).all()


def audit_text(rows) -> str:
    return " ".join(
        str({"a": r.action, "reason": r.reason, "details": r.details, "ua": r.user_agent, "ip": r.ip})
        for r in rows
    )


@pytest.mark.asyncio
async def test_change_password_happy_path(client, db_session):
    operator, secret = await make_operator(db_session)
    old_token = create_platform_access_token(operator)
    old_hash = operator.password_hash

    response = await client.post(CHANGE_URL, headers=bearer(old_token), json=change_body(secret))

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["operator"]["must_change_password"] is False
    assert not ({"password_hash", "mfa_secret", "password"} & data["operator"].keys())
    claims = jwt.decode(data["access_token"], settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM], audience="av-platform")
    assert claims["ver"] == 1 and "scp" not in claims

    await db_session.refresh(operator)
    assert operator.password_hash != old_hash
    assert verify_password(NEW_PASSWORD, operator.password_hash)
    assert not verify_password(OLD_PASSWORD, operator.password_hash)
    # The code was made in one 30 s step; the clock may move to the next one before this line.
    current = now_step()
    assert operator.last_totp_step in (current, current - 1)

    # The new token works, and the password change left an audit row without secrets.
    assert (await client.get("/api/v1/platform/operators", headers=bearer(data["access_token"]))).status_code == 200
    rows = [r for r in await audit_rows(db_session, operator.id) if r.action == "operator.password_changed"]
    assert len(rows) == 1
    assert rows[0].operator_id == operator.id
    assert rows[0].details == {"forced_first_change": False, "other_sessions_ended": True}
    text = audit_text(rows)
    for secret_value in (OLD_PASSWORD, NEW_PASSWORD, old_hash, operator.password_hash, data["access_token"]):
        assert secret_value not in text


@pytest.mark.asyncio
async def test_wrong_current_password_is_refused_and_audited_without_secrets(client, db_session):
    operator, secret = await make_operator(db_session)
    token = create_platform_access_token(operator)
    old_hash = operator.password_hash

    response = await client.post(
        CHANGE_URL, headers=bearer(token), json=change_body(secret, current_password="NotThePassword1!")
    )

    assert response.status_code == 400
    assert response.json()["meta"]["error"]["code"] == "CURRENT_PASSWORD_INCORRECT"
    await db_session.refresh(operator)
    assert operator.password_hash == old_hash and operator.token_version == 0
    # A wrong password does not sign the operator out of this session.
    assert (await client.get("/api/v1/platform/operators", headers=bearer(token))).status_code == 200
    rows = [r for r in await audit_rows(db_session, operator.id) if r.action == "operator.password_change_failed"]
    assert len(rows) == 1 and rows[0].details == {"reason": "bad_current_password"}
    text = audit_text(rows)
    assert "NotThePassword1!" not in text and NEW_PASSWORD not in text and OLD_PASSWORD not in text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "new_password",
    ["Short1!", "   " + " " * 12, "EMAIL", "x" * 80, OLD_PASSWORD],
    ids=["too-short", "only-spaces", "same-as-email", "too-long", "same-as-current"],
)
async def test_password_policy_failures(client, db_session, new_password):
    operator, secret = await make_operator(db_session)
    token = create_platform_access_token(operator)
    old_hash = operator.password_hash
    if new_password == "EMAIL":
        new_password = operator.email

    response = await client.post(CHANGE_URL, headers=bearer(token), json=change_body(secret, new_password=new_password))

    assert response.status_code == 422
    assert response.json()["meta"]["error"]["code"] == "PASSWORD_POLICY"
    await db_session.refresh(operator)
    assert operator.password_hash == old_hash and operator.token_version == 0 and operator.last_totp_step is None


@pytest.mark.asyncio
async def test_policy_failures_do_not_use_up_the_rate_limit(client, db_session):
    operator, secret = await make_operator(db_session)
    token = create_platform_access_token(operator)
    for _ in range(10):
        refused = await client.post(CHANGE_URL, headers=bearer(token), json=change_body(secret, new_password="short"))
        assert refused.status_code == 422
    ok = await client.post(CHANGE_URL, headers=bearer(token), json=change_body(secret))
    assert ok.status_code == 200


@pytest.mark.asyncio
async def test_mfa_code_is_required_and_checked(client, db_session):
    operator, secret = await make_operator(db_session)
    token = create_platform_access_token(operator)
    old_hash = operator.password_hash

    missing = await client.post(CHANGE_URL, headers=bearer(token), json=change_body(secret, mfa_code=None))
    blank = await client.post(CHANGE_URL, headers=bearer(token), json=change_body(secret, mfa_code="  "))
    assert missing.status_code == blank.status_code == 422
    assert missing.json()["meta"]["error"]["code"] == "MFA_REQUIRED"
    assert blank.json()["meta"]["error"]["code"] == "MFA_REQUIRED"

    wrong = await client.post(CHANGE_URL, headers=bearer(token), json=change_body(secret, mfa_code="000000"))
    assert wrong.status_code == 400
    assert wrong.json()["meta"]["error"]["code"] == "MFA_INVALID"

    # A code that was already used (for example at sign-in) is not accepted again.
    operator.last_totp_step = now_step()
    await db_session.commit()
    replay = await client.post(CHANGE_URL, headers=bearer(token), json=change_body(secret))
    assert replay.status_code == 400
    assert replay.json()["meta"]["error"]["code"] == "MFA_INVALID"

    await db_session.refresh(operator)
    assert operator.password_hash == old_hash and operator.token_version == 0
    reasons = [r.details.get("reason") for r in await audit_rows(db_session, operator.id) if r.action == "operator.password_change_failed"]
    assert reasons == ["mfa_invalid", "mfa_invalid"]

    # The next code works.
    fresh = await client.post(CHANGE_URL, headers=bearer(token), json=change_body(secret, mfa_code=code_at(secret, now_step() + 1)))
    assert fresh.status_code == 200


@pytest.mark.asyncio
async def test_forced_first_change_blocks_every_other_api(client, db_session):
    operator, secret = await make_operator(db_session, must_change=True)
    login = await client.post("/api/v1/platform/auth/login", json={"email": operator.email, "password": OLD_PASSWORD})
    assert login.status_code == 200
    mfa = await client.post(
        "/api/v1/platform/auth/mfa",
        json={"challenge_token": login.json()["data"]["challenge_token"], "code": code_at(secret, now_step())},
    )
    assert mfa.status_code == 200
    forced = mfa.json()["data"]
    assert forced["operator"]["must_change_password"] is True
    forced_token = forced["access_token"]
    claims = jwt.decode(forced_token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM], audience="av-platform")
    assert claims["scp"] == "password_change"

    org_id = "00000000-0000-0000-0000-000000000001"
    blocked = [
        await client.get("/api/v1/platform/overview", headers=bearer(forced_token)),
        await client.get("/api/v1/platform/products", headers=bearer(forced_token)),
        await client.get("/api/v1/platform/organizations", headers=bearer(forced_token)),
        await client.get(f"/api/v1/platform/organizations/{org_id}", headers=bearer(forced_token)),
        await client.get("/api/v1/platform/usage", headers=bearer(forced_token)),
        await client.get("/api/v1/platform/audit-logs", headers=bearer(forced_token)),
        await client.get("/api/v1/platform/operators", headers=bearer(forced_token)),
        await client.patch(f"/api/v1/platform/operators/{operator.id}", headers=bearer(forced_token), json={"is_active": True, "reason": "x"}),
        await client.post(f"/api/v1/platform/organizations/{org_id}/suspend", headers=bearer(forced_token), json={"reason": "x"}),
        await client.post("/api/v1/platform/clinics", headers=bearer(forced_token), json={}),
    ]
    for response in blocked:
        assert response.status_code == 403, response.text
        assert response.json()["meta"]["error"]["code"] == "PASSWORD_CHANGE_REQUIRED"
        assert "password" in response.json()["meta"]["error"]["message"].lower()

    # The same token is accepted by change-password (the next code, as sign-in used this one).
    changed = await client.post(
        CHANGE_URL, headers=bearer(forced_token), json=change_body(secret, mfa_code=code_at(secret, now_step() + 1))
    )
    assert changed.status_code == 200, changed.text
    new_token = changed.json()["data"]["access_token"]
    assert changed.json()["data"]["operator"]["must_change_password"] is False

    await db_session.refresh(operator)
    assert operator.must_change_password is False
    assert (await client.get("/api/v1/platform/operators", headers=bearer(new_token))).status_code == 200
    # The forced token is finished: the password change ended it.
    assert (await client.get("/api/v1/platform/operators", headers=bearer(forced_token))).status_code == 401
    rows = [r for r in await audit_rows(db_session, operator.id) if r.action == "operator.password_changed"]
    assert rows[0].details["forced_first_change"] is True


@pytest.mark.asyncio
async def test_flag_raised_after_token_was_issued_also_blocks(client, db_session):
    operator, _ = await make_operator(db_session)
    token = create_platform_access_token(operator)
    assert (await client.get("/api/v1/platform/operators", headers=bearer(token))).status_code == 200
    operator.must_change_password = True
    await db_session.commit()
    blocked = await client.get("/api/v1/platform/operators", headers=bearer(token))
    assert blocked.status_code == 403
    assert blocked.json()["meta"]["error"]["code"] == "PASSWORD_CHANGE_REQUIRED"


@pytest.mark.asyncio
async def test_other_sessions_and_challenges_end_after_change(client, db_session):
    operator, secret = await make_operator(db_session)
    this_session = create_platform_access_token(operator)
    other_session = create_platform_access_token(operator)
    pending_challenge = create_platform_challenge(operator)
    assert (await client.get("/api/v1/platform/operators", headers=bearer(other_session))).status_code == 200

    changed = await client.post(CHANGE_URL, headers=bearer(this_session), json=change_body(secret))
    assert changed.status_code == 200

    assert (await client.get("/api/v1/platform/operators", headers=bearer(other_session))).status_code == 401
    assert (await client.get("/api/v1/platform/operators", headers=bearer(this_session))).status_code == 401
    assert (await client.get("/api/v1/platform/operators", headers=bearer(changed.json()["data"]["access_token"]))).status_code == 200
    stale = await client.post(
        "/api/v1/platform/auth/mfa", json={"challenge_token": pending_challenge, "code": code_at(secret, now_step() + 1)}
    )
    assert stale.status_code == 401
    # The old password no longer signs in, the new one does.
    old_login = await client.post("/api/v1/platform/auth/login", json={"email": operator.email, "password": OLD_PASSWORD})
    new_login = await client.post("/api/v1/platform/auth/login", json={"email": operator.email, "password": NEW_PASSWORD})
    assert old_login.status_code == 401 and new_login.status_code == 200


@pytest.mark.asyncio
async def test_change_password_is_rate_limited(client, db_session):
    operator, secret = await make_operator(db_session)
    token = create_platform_access_token(operator)
    wrong = change_body(secret, current_password="NotThePassword1!")
    for _ in range(6):
        assert (await client.post(CHANGE_URL, headers=bearer(token), json=wrong)).status_code == 400
    limited = await client.post(CHANGE_URL, headers=bearer(token), json=wrong)
    assert limited.status_code == 429
    assert limited.json()["meta"]["error"]["code"] == "RATE_LIMITED"
    # Even the right password waits until the window ends.
    right = await client.post(CHANGE_URL, headers=bearer(token), json=change_body(secret))
    assert right.status_code == 429
    await db_session.refresh(operator)
    assert verify_password(OLD_PASSWORD, operator.password_hash)


@pytest.mark.asyncio
async def test_change_password_needs_a_platform_token(client, db_session):
    operator, secret = await make_operator(db_session)
    body = change_body(secret)
    assert (await client.post(CHANGE_URL, json=body)).status_code == 401
    assert (await client.post(CHANGE_URL, headers=bearer("not-a-token"), json=body)).status_code == 401
    # A clinic token never works here.
    clinic_token = jwt.encode(
        {"sub": str(operator.id), "clinic_id": "x", "exp": int(time.time()) + 600},
        settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM,
    )
    assert (await client.post(CHANGE_URL, headers=bearer(clinic_token), json=body)).status_code == 401
    # An operator who was deactivated cannot change anything.
    token = create_platform_access_token(operator)
    operator.is_active = False
    await db_session.commit()
    assert (await client.post(CHANGE_URL, headers=bearer(token), json=body)).status_code == 401


@pytest.mark.asyncio
async def test_cli_create_sets_must_change_and_existing_operators_are_untouched(client, db_session, sessionmaker, monkeypatch):
    from app.scripts import create_platform_operator as cli

    fresh_email = f"fresh-{uuid.uuid4().hex[:8]}@example.com"
    existing, _ = await make_operator(db_session, email=f"existing-{uuid.uuid4().hex[:8]}@example.com")
    monkeypatch.setattr(cli, "AsyncSessionLocal", sessionmaker)
    monkeypatch.setattr(cli.getpass, "getpass", lambda _: "CliInitial0!pw")
    await cli.run(SimpleNamespace(command="create", email=fresh_email, name="Fresh", role="support"))

    fresh = await db_session.scalar(select(PlatformOperator).where(PlatformOperator.email == fresh_email))
    await db_session.refresh(existing)
    assert fresh.must_change_password is True
    assert existing.must_change_password is False
    rows = await audit_rows(db_session, fresh.id)
    assert "CliInitial0!pw" not in audit_text(rows) and fresh.password_hash not in audit_text(rows)

    # Role change, MFA reset and reactivation do not set the flag again.
    await cli.run(SimpleNamespace(command="change-role", operator_id=str(fresh.id), role="owner"))
    fresh.must_change_password = False
    await db_session.commit()
    await cli.run(SimpleNamespace(command="reset-mfa", operator_id=str(fresh.id)))
    await db_session.refresh(fresh)
    assert fresh.must_change_password is False


def _depends_on(dependant, target) -> bool:
    return any(d.call is target or _depends_on(d, target) for d in dependant.dependencies)


def test_every_platform_route_is_behind_the_forced_change_gate():
    """A new platform route that forgets the gate would let an operator with a
    temporary password use it. Only sign-in, the MFA step and change-password
    itself may skip it. (All three platform routers are mounted under /platform.)"""
    from fastapi.routing import APIRoute

    from app.api.v1 import platform_api, platform_auth, platform_clinic_admin
    from app.core.dependencies import get_platform_operator, get_platform_operator_for_password_change

    open_paths = {"/auth/login", "/auth/mfa"}
    checked = 0
    for module in (platform_api, platform_auth, platform_clinic_admin):
        for route in module.router.routes:
            if not isinstance(route, APIRoute):
                continue
            checked += 1
            if route.path == "/auth/change-password":
                assert _depends_on(route.dependant, get_platform_operator_for_password_change)
                assert not _depends_on(route.dependant, get_platform_operator)
            elif route.path in open_paths:
                assert not _depends_on(route.dependant, get_platform_operator)
            else:
                assert _depends_on(route.dependant, get_platform_operator), f"{route.methods} {route.path} is not gated"
    assert checked >= 20
    # The change-password route is reachable at its public URL.
    assert CHANGE_URL.endswith("/platform/auth/change-password")
