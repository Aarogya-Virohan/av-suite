"""D-045 / D-046 / D-047 (1 Dec 2026): owner creation with a temporary password,
forced password change, change / reset, session versions, clinic code rules,
real-IP login limiter.

Every test makes its own clinic through the Control Center route, so the seeded
users other tests sign in with are never touched.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from sqlalchemy import func, select
from starlette.requests import Request

from app.core import client_ip as client_ip_module
from app.core.config import settings
from app.core.platform_security import create_platform_access_token
from app.core.security import create_access_token, get_password_hash, verify_password
from app.models.audit import AuditLog
from app.models.clinic import Clinic
from app.models.document_numbering import DocumentCounter
from app.models.marketplace_store import LoginInvite
from app.models.membership import Membership
from app.models.organization import Organization, OrganizationMembership
from app.models.platform import PlatformAuditLog, PlatformOperator
from app.models.product import WorkspaceProduct
from app.models.user import User
from app.models.user_security import PasswordResetToken
from app.enums.user import UserRole
from app.services import login_guard
from app.services.credentials import generate_temp_password
from app.services.mail import mail_config

pytestmark = pytest.mark.asyncio
API = settings.API_V1_PREFIX
PLATFORM = f"{API}/platform"
GOOD_PASSWORD = "Sunrise-Physio-42"
TEMP_ALPHABET = re.compile(r"^[ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789]{14}$")


# ----------------------------------------------------------------- helpers


def _operator(role: str = "owner") -> PlatformOperator:
    return PlatformOperator(
        email=f"cred-{uuid.uuid4()}@example.com",
        password_hash=get_password_hash("CredTestPass123!"),
        name="Cred Test Operator",
        role=role,
        is_active=True,
        mfa_enabled=True,
        mfa_secret="encrypted-test-secret",
    )


async def _platform_headers(db_session, role: str = "owner") -> dict:
    operator = _operator(role)
    db_session.add(operator)
    await db_session.commit()
    return {"Authorization": f"Bearer {create_platform_access_token(operator)}"}


@pytest.fixture
async def platform(db_session):
    return await _platform_headers(db_session)


def _code() -> str:
    return "T" + uuid.uuid4().hex[:5].upper()


def _payload(code: str | None = None, email: str | None = None, **extra) -> dict:
    body = {
        "name": f"Cred Clinic {uuid.uuid4().hex[:6]}",
        "code": _code() if code is None else code,
        "type": "clinic",
        "tools": ["posture-tool"],
        "owner": {
            "first_name": "Asha",
            "last_name": "Rao",
            "email": email or f"owner-{uuid.uuid4().hex[:8]}@physio-cred.in",
            "phone": "9876500001",
        },
        "reason": "New clinic onboarding",
    }
    body.update(extra)
    return body


async def _new_clinic(client, platform, **kwargs) -> dict:
    res = await client.post(f"{PLATFORM}/clinics", json=_payload(**kwargs), headers=platform)
    assert res.status_code == 201, res.text
    data = res.json()["data"]
    return {
        "clinic_id": uuid.UUID(data["clinic"]["id"]),
        "owner_id": uuid.UUID(data["owner"]["id"]),
        "email": data["owner"]["email"],
        "temp": data["temp_password"],
        "data": data,
    }


async def _login(client, email: str, password: str):
    return await client.post(f"{API}/auth/login", json={"email": email, "password": password})


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def _owner_session(client, platform, **kwargs) -> dict:
    """New clinic, owner signs in with the temp password and sets their own."""
    clinic = await _new_clinic(client, platform, **kwargs)
    login = await _login(client, clinic["email"], clinic["temp"])
    assert login.status_code == 200, login.text
    changed = await client.post(
        f"{API}/auth/change-password",
        json={"current_password": clinic["temp"], "new_password": GOOD_PASSWORD},
        headers=_bearer(login.json()["data"]["access_token"]),
    )
    assert changed.status_code == 200, changed.text
    clinic["password"] = GOOD_PASSWORD
    clinic["token"] = changed.json()["data"]["access_token"]
    clinic["headers"] = _bearer(clinic["token"])
    return clinic


async def _add_staff(client, owner: dict, role: str = "therapist") -> dict:
    email = f"staff-{uuid.uuid4().hex[:8]}@physio-cred.in"
    res = await client.post(
        f"{API}/users",
        json={"email": email, "password": "StaffPass-12345", "first_name": "Sam", "last_name": "Staff",
              "role": role, "is_active": True},
        headers=owner["headers"],
    )
    assert res.status_code == 201, res.text
    return {"id": uuid.UUID(res.json()["data"]["id"]), "email": email, "password": "StaffPass-12345"}


def _error_code(res) -> str | None:
    body = res.json()
    detail = body.get("detail")
    if isinstance(detail, dict):
        return detail.get("code")
    return (body.get("meta") or {}).get("error", {}).get("code")


async def _fresh(db_session, model, pk):
    row = await db_session.get(model, pk)
    await db_session.refresh(row)
    return row


# ---------------------------------------------------- temp password format


def test_temp_password_format_and_randomness():
    seen = {generate_temp_password() for _ in range(200)}
    assert len(seen) == 200
    for value in seen:
        assert TEMP_ALPHABET.match(value), value
        assert any(c.isupper() for c in value) and any(c.islower() for c in value) and any(c.isdigit() for c in value)


# ------------------------------------------------------- create clinic (D-046)


async def test_create_clinic_with_owner_one_transaction(client, platform, db_session, caplog):
    caplog.set_level(logging.DEBUG)
    code = _code().lower()          # typed in lower case, stored upper
    payload = _payload(code=f" {code} ", tools=["posture-tool", "exercise-library", "posture-tool"])
    res = await client.post(f"{PLATFORM}/clinics", json=payload, headers=platform)
    assert res.status_code == 201, res.text
    assert res.headers["cache-control"] == "no-store"
    data = res.json()["data"]
    temp = data["temp_password"]
    assert TEMP_ALPHABET.match(temp)
    assert data["clinic"]["code"] == code.upper()
    assert data["clinic"]["client_type"] == "clinic"
    assert data["clinic"]["tools"] == ["crm", "posture-tool", "exercise-library"]
    assert data["owner"]["email"] == payload["owner"]["email"].lower()

    clinic = await db_session.get(Clinic, uuid.UUID(data["clinic"]["id"]))
    owner = await db_session.get(User, uuid.UUID(data["owner"]["id"]))
    assert clinic.code == code.upper() and clinic.status == "active"
    assert owner.must_change_password is True and owner.token_version == 0 and owner.role == UserRole.ADMIN
    assert owner.password_hash != temp and verify_password(temp, owner.password_hash)
    assert owner.first_name == "Asha" and owner.phone == "+919876500001"
    membership = await db_session.scalar(select(Membership).where(Membership.user_id == owner.id))
    assert membership.clinic_id == clinic.id and membership.role == UserRole.ADMIN
    org_role = await db_session.scalar(
        select(OrganizationMembership.role).where(OrganizationMembership.user_id == owner.id)
    )
    assert org_role == "org_owner"
    org = await db_session.get(Organization, clinic.organization_id)
    assert org is not None and org.status == "active"
    products = set(await db_session.scalars(select(WorkspaceProduct.product_id).where(
        WorkspaceProduct.clinic_id == clinic.id)))
    assert products == {"crm", "posture-tool", "exercise-library"}

    # Audit rows exist on both sides and hold no secret.
    platform_row = await db_session.scalar(select(PlatformAuditLog).where(
        PlatformAuditLog.action == "clinic.created_with_owner", PlatformAuditLog.clinic_id == clinic.id))
    clinic_row = await db_session.scalar(select(AuditLog).where(
        AuditLog.clinic_id == clinic.id, AuditLog.entity_type == "clinic", AuditLog.action == "create"))
    assert platform_row is not None and clinic_row is not None
    assert platform_row.reason == "New clinic onboarding"
    everything = json.dumps([platform_row.details, clinic_row.details], default=str)
    assert temp not in everything and owner.password_hash not in everything and "password" not in everything.lower()
    # The value is never logged either.
    assert temp not in caplog.text


async def test_create_clinic_uses_an_existing_organization(client, platform, db_session):
    first = await _new_clinic(client, platform)
    clinic = await db_session.get(Clinic, first["clinic_id"])
    second = await _new_clinic(client, platform, organization_id=str(clinic.organization_id))
    other = await db_session.get(Clinic, second["clinic_id"])
    assert other.organization_id == clinic.organization_id
    role = await db_session.scalar(select(OrganizationMembership.role).where(
        OrganizationMembership.user_id == second["owner_id"]))
    assert role == "org_admin"
    missing = await client.post(f"{PLATFORM}/clinics", json=_payload(organization_id=str(uuid.uuid4())),
                                headers=platform)
    assert missing.status_code == 404


async def test_create_clinic_conflicts_are_409_and_create_nothing(client, platform, db_session):
    first = await _new_clinic(client, platform)
    code = (await db_session.get(Clinic, first["clinic_id"])).code
    clinics_before = await db_session.scalar(select(func.count(Clinic.id)))
    users_before = await db_session.scalar(select(func.count(User.id)))

    dup_code = await client.post(f"{PLATFORM}/clinics", json=_payload(code=code.lower()), headers=platform)
    assert dup_code.status_code == 409 and _error_code(dup_code) == "CODE_TAKEN"

    dup_email = await client.post(
        f"{PLATFORM}/clinics", json=_payload(email=first["email"].upper()), headers=platform)
    assert dup_email.status_code == 409 and _error_code(dup_email) == "EMAIL_TAKEN"

    unknown_tool = await client.post(f"{PLATFORM}/clinics", json=_payload(tools=["nope"]), headers=platform)
    assert unknown_tool.status_code == 422
    hidden_tool = await client.post(
        f"{PLATFORM}/clinics", json=_payload(tools=["clinical-decision-support"]), headers=platform)
    assert hidden_tool.status_code == 422

    assert await db_session.scalar(select(func.count(Clinic.id))) == clinics_before
    assert await db_session.scalar(select(func.count(User.id))) == users_before


@pytest.mark.parametrize("bad_code", ["A", "ABCDEFG", "AB-1", "AB 1", "", "  "])
async def test_create_clinic_rejects_bad_codes(client, platform, bad_code):
    res = await client.post(f"{PLATFORM}/clinics", json=_payload(code=bad_code), headers=platform)
    assert res.status_code == 422, res.text


async def test_create_clinic_needs_reason_valid_type_and_permission(client, platform, db_session):
    assert (await client.post(f"{PLATFORM}/clinics", json=_payload(reason="  "), headers=platform)).status_code == 422
    assert (await client.post(f"{PLATFORM}/clinics", json=_payload(type="solo"), headers=platform)).status_code == 422
    bad_email = _payload()
    bad_email["owner"]["email"] = "not-an-email"
    assert (await client.post(f"{PLATFORM}/clinics", json=bad_email, headers=platform)).status_code == 422
    assert (await client.post(f"{PLATFORM}/clinics", json=_payload())).status_code == 401
    support = await _platform_headers(db_session, "support")
    assert (await client.post(f"{PLATFORM}/clinics", json=_payload(), headers=support)).status_code == 403


async def test_clinic_user_token_cannot_use_platform_routes(client, platform):
    owner = await _owner_session(client, platform)
    res = await client.post(f"{PLATFORM}/clinics", json=_payload(), headers=owner["headers"])
    assert res.status_code == 401
    res = await client.post(f"{PLATFORM}/clinics/{owner['clinic_id']}/owner/reset-password", headers=owner["headers"])
    assert res.status_code == 401


# --------------------------------------------- login, guard, change password


async def test_new_owner_must_change_password_before_anything_else(client, platform):
    clinic = await _new_clinic(client, platform)
    # The email is the login ID and any letter case works.
    login = await _login(client, clinic["email"].upper(), clinic["temp"])
    assert login.status_code == 200, login.text
    assert login.json()["data"]["must_change_password"] is True
    headers = _bearer(login.json()["data"]["access_token"])

    # Every ordinary CRM route is closed ...
    for method, path in [("get", "/patients"), ("get", "/users"), ("get", "/settings/clinic"),
                         ("get", "/appointments"), ("get", "/exercises"), ("get", "/invoices"),
                         ("post", "/auth/switch-workspace")]:
        res = await getattr(client, method)(f"{API}{path}", headers=headers, **({"json": {}} if method == "post" else {}))
        assert res.status_code == 403, (path, res.status_code)
        assert _error_code(res) == "PASSWORD_CHANGE_REQUIRED", (path, res.text)

    # ... except /auth/me and /me, which tell the app what to show.
    me = await client.get(f"{API}/auth/me", headers=headers)
    assert me.status_code == 200 and me.json()["data"]["user"]["must_change_password"] is True
    platform_me = await client.get(f"{API}/me", headers=headers)
    assert platform_me.status_code == 200 and platform_me.json()["data"]["user"]["must_change_password"] is True

    changed = await client.post(
        f"{API}/auth/change-password",
        json={"current_password": clinic["temp"], "new_password": GOOD_PASSWORD}, headers=headers)
    assert changed.status_code == 200, changed.text
    assert changed.json()["data"]["must_change_password"] is False
    new_headers = _bearer(changed.json()["data"]["access_token"])
    assert (await client.get(f"{API}/patients", headers=new_headers)).status_code == 200
    me = await client.get(f"{API}/auth/me", headers=new_headers)
    assert me.json()["data"]["user"]["must_change_password"] is False

    # Old password and the temp token are dead; the new password signs in with the flag off.
    assert (await _login(client, clinic["email"], clinic["temp"])).status_code == 401
    again = await _login(client, clinic["email"], GOOD_PASSWORD)
    assert again.status_code == 200 and again.json()["data"]["must_change_password"] is False
    assert (await client.get(f"{API}/patients", headers=headers)).status_code == 401


async def test_existing_users_are_not_locked_out(client, auth_headers, db_session):
    user = await db_session.scalar(select(User).where(User.email == "admin@avtest.com"))
    assert user.must_change_password is False and user.token_version == 0
    assert (await client.get(f"{API}/patients", headers=auth_headers)).status_code == 200
    # A token from before this release carries no "tv" claim and still works for version 0.
    membership = await db_session.scalar(select(Membership).where(Membership.user_id == user.id))
    old_style = jwt.encode(
        {"sub": str(user.id), "clinic_id": str(membership.clinic_id), "role": "admin",
         "exp": 4_000_000_000, "iat": 1_700_000_000},
        settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    assert (await client.get(f"{API}/patients", headers=_bearer(old_style))).status_code == 200
    # Case of the typed email does not matter for existing users either.
    assert (await _login(client, "Admin@AVTest.com", "Password123!")).status_code == 200


async def test_change_password_policy(client, platform, db_session):
    owner = await _owner_session(client, platform)
    url = f"{API}/auth/change-password"

    def body(new, current=GOOD_PASSWORD):
        return {"current_password": current, "new_password": new}

    cases = {
        "short": "Ab1!xyz",                 # 7 characters
        "nine": "Abcdefg-1",                # 9 characters
        "email": owner["email"],            # not the email (letter case ignored)
        "email_upper": owner["email"].upper(),
        "same": GOOD_PASSWORD,              # not the current password
        "spaces": " " * 12,
    }
    for name, new in cases.items():
        res = await client.post(url, json=body(new), headers=owner["headers"])
        assert res.status_code == 422, (name, res.text)
        assert res.json()["detail"]["code"] == "PASSWORD_POLICY", (name, res.text)
    too_long = await client.post(url, json=body("a1B" * 30), headers=owner["headers"])    # 90 bytes
    assert too_long.status_code == 422
    exactly_ten = await client.post(url, json=body("Abcdefg-12"), headers=owner["headers"])
    assert exactly_ten.status_code == 200, exactly_ten.text

    # The temporary password cannot be set again as the "new" one.
    clinic = await _new_clinic(client, platform)
    login = await _login(client, clinic["email"], clinic["temp"])
    same_as_temp = await client.post(
        url, json=body(clinic["temp"], current=clinic["temp"]),
        headers=_bearer(login.json()["data"]["access_token"]))
    assert same_as_temp.status_code == 422 and same_as_temp.json()["detail"]["code"] == "PASSWORD_POLICY"
    still = await _fresh(db_session, User, clinic["owner_id"])
    assert still.must_change_password is True and still.token_version == 0


async def test_change_password_wrong_current_is_400_audited_and_limited(client, platform, db_session):
    owner = await _owner_session(client, platform)
    url = f"{API}/auth/change-password"
    wrong = await client.post(
        url, json={"current_password": "Not-The-Password-1", "new_password": "Another-Pass-77"},
        headers=owner["headers"])
    assert wrong.status_code == 400 and wrong.json()["detail"]["code"] == "CURRENT_PASSWORD_INCORRECT"
    row = await db_session.scalar(select(AuditLog).where(
        AuditLog.clinic_id == owner["clinic_id"], AuditLog.action == "password_change_failed"))
    assert row is not None and row.details == {"reason": "bad_current_password"}
    # A failed change does not touch the session or the password.
    assert (await client.get(f"{API}/patients", headers=owner["headers"])).status_code == 200
    # Guessing the current password is rate limited per account.
    statuses = []
    for _ in range(login_guard.PASSWORD_CHANGE_ACCOUNT_LIMIT + 1):
        res = await client.post(
            url, json={"current_password": "Guess-Guess-1234", "new_password": "Another-Pass-77"},
            headers=owner["headers"])
        statuses.append(res.status_code)
    assert statuses[-1] == 429 and set(statuses[:-1]) <= {400, 429}


async def test_change_password_audit_has_no_secret_and_ends_other_sessions(client, platform, db_session):
    clinic = await _new_clinic(client, platform)
    first = await _login(client, clinic["email"], clinic["temp"])
    second = await _login(client, clinic["email"], clinic["temp"])
    token_a = first.json()["data"]["access_token"]
    token_b = second.json()["data"]["access_token"]
    assert (await client.get(f"{API}/auth/me", headers=_bearer(token_b))).status_code == 200

    changed = await client.post(
        f"{API}/auth/change-password",
        json={"current_password": clinic["temp"], "new_password": GOOD_PASSWORD}, headers=_bearer(token_a))
    assert changed.status_code == 200
    new_token = changed.json()["data"]["access_token"]
    assert jwt.decode(new_token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])["tv"] == 1

    # The other session AND the session that changed the password with the old token are out.
    assert (await client.get(f"{API}/auth/me", headers=_bearer(token_b))).status_code == 401
    assert (await client.get(f"{API}/auth/me", headers=_bearer(token_a))).status_code == 401
    assert (await client.get(f"{API}/auth/me", headers=_bearer(new_token))).status_code == 200

    user = await _fresh(db_session, User, clinic["owner_id"])
    assert user.token_version == 1 and user.must_change_password is False
    row = await db_session.scalar(select(AuditLog).where(
        AuditLog.clinic_id == clinic["clinic_id"], AuditLog.action == "password_change"))
    assert row.user_id == clinic["owner_id"] and row.details == {"forced_first_change": True}
    blob = json.dumps(row.details)
    assert GOOD_PASSWORD not in blob and clinic["temp"] not in blob


# --------------------------------------------- clinic admin reset (same clinic)


async def test_admin_resets_staff_password(client, platform, db_session):
    owner = await _owner_session(client, platform)
    staff = await _add_staff(client, owner)
    staff_login = await _login(client, staff["email"], staff["password"])
    old_token = staff_login.json()["data"]["access_token"]
    assert staff_login.json()["data"]["must_change_password"] is True  # D-049

    res = await client.post(f"{API}/users/{staff['id']}/reset-password", headers=owner["headers"])
    assert res.status_code == 200, res.text
    assert res.headers["cache-control"] == "no-store"
    temp = res.json()["data"]["temp_password"]
    assert TEMP_ALPHABET.match(temp)

    user = await _fresh(db_session, User, staff["id"])
    assert user.must_change_password is True and user.token_version == 1
    assert user.password_hash != temp and verify_password(temp, user.password_hash)
    assert (await client.get(f"{API}/auth/me", headers=_bearer(old_token))).status_code == 401
    assert (await _login(client, staff["email"], staff["password"])).status_code == 401
    relog = await _login(client, staff["email"], temp)
    assert relog.status_code == 200 and relog.json()["data"]["must_change_password"] is True
    assert (await client.get(f"{API}/patients", headers=_bearer(relog.json()["data"]["access_token"]))
            ).status_code == 403

    listing = await client.get(f"{API}/users", headers=owner["headers"])
    flags = {u["email"]: u["must_change_password"] for u in listing.json()["data"]}
    assert flags[staff["email"]] is True and flags[owner["email"]] is False

    row = await db_session.scalar(select(AuditLog).where(
        AuditLog.clinic_id == owner["clinic_id"], AuditLog.action == "password_reset"))
    assert row.user_id == owner["owner_id"] and row.entity_id == staff["id"]
    assert temp not in json.dumps(row.details) and "password" not in json.dumps(row.details).lower()


async def test_reset_is_same_clinic_only_and_admin_only(client, platform, db_session):
    owner_a = await _owner_session(client, platform)
    owner_b = await _owner_session(client, platform)
    staff_b = await _add_staff(client, owner_b)
    before = await _fresh(db_session, User, staff_b["id"])
    hash_before, version_before = before.password_hash, before.token_version

    # Another clinic's admin cannot reset (or even see) a user of clinic B.
    for target in (staff_b["id"], owner_b["owner_id"], uuid.uuid4()):
        res = await client.post(f"{API}/users/{target}/reset-password", headers=owner_a["headers"])
        assert res.status_code == 404, (target, res.text)
    after = await _fresh(db_session, User, staff_b["id"])
    assert after.password_hash == hash_before and after.token_version == version_before
    assert after.must_change_password is True  # unchanged by the refused reset (D-049)
    assert (await _login(client, staff_b["email"], staff_b["password"])).status_code == 200

    # A therapist (not an admin) cannot reset anybody, even a colleague.
    staff_a = await _add_staff(client, owner_a, "therapist")
    colleague = await _add_staff(client, owner_a, "front_desk")
    therapist_token = (await _login(client, staff_a["email"], staff_a["password"])).json()["data"]["access_token"]
    res = await client.post(f"{API}/users/{colleague['id']}/reset-password", headers=_bearer(therapist_token))
    assert res.status_code == 403


async def test_reset_refuses_self_multi_workspace_and_owner(client, platform, db_session):
    owner = await _owner_session(client, platform)
    other = await _owner_session(client, platform)

    own = await client.post(f"{API}/users/{owner['owner_id']}/reset-password", headers=owner["headers"])
    assert own.status_code == 400 and own.json()["detail"]["code"] == "USE_CHANGE_PASSWORD"

    # A login that also works in another workspace is not for this clinic to reset.
    shared = await _add_staff(client, owner)
    db_session.add(Membership(user_id=shared["id"], clinic_id=other["clinic_id"], role=UserRole.THERAPIST))
    await db_session.commit()
    res = await client.post(f"{API}/users/{shared['id']}/reset-password", headers=owner["headers"])
    assert res.status_code == 409 and res.json()["detail"]["code"] == "MULTI_WORKSPACE_USER"
    assert (await _fresh(db_session, User, shared["id"])).must_change_password is True  # unchanged (D-049)

    # A second admin cannot take over the organization owner's account.
    co_admin = await _add_staff(client, owner, "admin")
    co_login = (await _login(client, co_admin["email"], co_admin["password"])).json()["data"]["access_token"]
    co_changed = await client.post(
        f"{API}/auth/change-password",
        json={"current_password": co_admin["password"], "new_password": GOOD_PASSWORD},
        headers=_bearer(co_login),
    )
    assert co_changed.status_code == 200, co_changed.text
    co_token = co_changed.json()["data"]["access_token"]
    res = await client.post(f"{API}/users/{owner['owner_id']}/reset-password", headers=_bearer(co_token))
    assert res.status_code == 403 and res.json()["detail"]["code"] == "OWNER_RESET_PLATFORM_ONLY"
    # The owner can reset that admin.
    res = await client.post(f"{API}/users/{co_admin['id']}/reset-password", headers=owner["headers"])
    assert res.status_code == 200


# ------------------------------------------------ platform: reset owner password


async def test_platform_resets_owner_password(client, platform, db_session):
    owner = await _owner_session(client, platform)
    res = await client.post(f"{PLATFORM}/clinics/{owner['clinic_id']}/owner/reset-password", headers=platform)
    assert res.status_code == 200, res.text      # no body needed
    assert res.headers["cache-control"] == "no-store"
    data = res.json()["data"]
    temp = data["temp_password"]
    assert data["owner"] == {"id": str(owner["owner_id"]), "email": owner["email"]}

    user = await _fresh(db_session, User, owner["owner_id"])
    assert user.must_change_password is True and user.token_version == 2      # change + reset
    assert (await client.get(f"{API}/auth/me", headers=owner["headers"])).status_code == 401
    assert (await _login(client, owner["email"], owner["password"])).status_code == 401
    relog = await _login(client, owner["email"], temp)
    assert relog.status_code == 200 and relog.json()["data"]["must_change_password"] is True

    audit = await db_session.scalar(select(PlatformAuditLog).where(
        PlatformAuditLog.action == "clinic.owner_password_reset", PlatformAuditLog.clinic_id == owner["clinic_id"]))
    clinic_row = await db_session.scalar(select(AuditLog).where(
        AuditLog.clinic_id == owner["clinic_id"], AuditLog.action == "password_reset"))
    assert audit is not None and clinic_row is not None and clinic_row.user_id is None
    assert temp not in json.dumps([audit.details, clinic_row.details], default=str)

    with_reason = await client.post(f"{PLATFORM}/clinics/{owner['clinic_id']}/owner/reset-password",
                                    json={"reason": "Owner phone lost"}, headers=platform)
    assert with_reason.status_code == 200
    rows = (await db_session.scalars(select(PlatformAuditLog).where(
        PlatformAuditLog.action == "clinic.owner_password_reset", PlatformAuditLog.clinic_id == owner["clinic_id"]
    ))).all()
    assert len(rows) == 2 and {r.reason for r in rows} == {None, "Owner phone lost"}


async def test_platform_reset_owner_errors(client, platform, db_session):
    assert (await client.post(f"{PLATFORM}/clinics/{uuid.uuid4()}/owner/reset-password", headers=platform)
            ).status_code == 404
    owner = await _owner_session(client, platform)
    url = f"{PLATFORM}/clinics/{owner['clinic_id']}/owner/reset-password"
    assert (await client.post(url)).status_code == 401
    support = await _platform_headers(db_session, "support")
    assert (await client.post(url, headers=support)).status_code == 403
    assert (await client.post(url, headers=owner["headers"])).status_code == 401
    # Nothing changed by the refused calls.
    assert (await _fresh(db_session, User, owner["owner_id"])).must_change_password is False


# ------------------------------------------------------------ clinic code (D-047)


async def test_platform_changes_code_before_first_document(client, platform, db_session):
    one = await _new_clinic(client, platform)
    two = await _new_clinic(client, platform)
    taken = (await db_session.get(Clinic, two["clinic_id"])).code
    url = f"{PLATFORM}/clinics/{one['clinic_id']}/code"
    new_code = _code()

    res = await client.patch(url, json={"code": new_code.lower(), "reason": "Founder asked"}, headers=platform)
    assert res.status_code == 200, res.text
    assert res.json()["data"]["code"] == new_code
    assert (await _fresh(db_session, Clinic, one["clinic_id"])).code == new_code
    me = await client.get(f"{API}/auth/me", headers=_bearer(
        (await _login(client, one["email"], one["temp"])).json()["data"]["access_token"]))
    assert me.json()["data"]["clinic"]["code"] == new_code

    platform_row = await db_session.scalar(select(PlatformAuditLog).where(
        PlatformAuditLog.action == "clinic.code_changed", PlatformAuditLog.clinic_id == one["clinic_id"]))
    assert platform_row.details["after"]["code"] == new_code and platform_row.reason == "Founder asked"
    clinic_row = await db_session.scalar(select(AuditLog).where(
        AuditLog.clinic_id == one["clinic_id"], AuditLog.entity_type == "clinic", AuditLog.action == "update"))
    assert clinic_row.details["changes"]["code"][1] == new_code

    # Same code again is a quiet no-op (no second audit row).
    again = await client.patch(url, json={"code": new_code, "reason": "again"}, headers=platform)
    assert again.status_code == 200
    assert await db_session.scalar(select(func.count(PlatformAuditLog.id)).where(
        PlatformAuditLog.action == "clinic.code_changed", PlatformAuditLog.clinic_id == one["clinic_id"])) == 1

    # Another clinic's code is refused whatever the letter case; nothing changes.
    for attempt in (taken, taken.lower()):
        clash = await client.patch(url, json={"code": attempt, "reason": "x"}, headers=platform)
        assert clash.status_code == 409 and _error_code(clash) == "CODE_TAKEN"
    assert (await _fresh(db_session, Clinic, one["clinic_id"])).code == new_code


async def test_code_is_locked_once_a_document_exists(client, platform, db_session):
    clinic = await _owner_session(client, platform)
    code_before = (await db_session.get(Clinic, clinic["clinic_id"])).code
    url = f"{PLATFORM}/clinics/{clinic['clinic_id']}/code"

    patient = await client.post(f"{API}/patients", headers=clinic["headers"],
                                json={"first_name": "Isha", "last_name": "Verma", "phone": "9898765033", "age": 31})
    assert patient.status_code in (200, 201), patient.text
    # A patient alone does not lock the code (D-047 counts documents).
    free = await client.patch(url, json={"code": _code(), "reason": "before docs"}, headers=platform)
    assert free.status_code == 200, free.text
    code_now = free.json()["data"]["code"]

    invoice = await client.post(
        f"{API}/invoices", headers=clinic["headers"],
        json={"patient_id": patient.json()["data"]["id"], "issue_date": "2026-12-01T05:00:00Z",
              "due_date": "2026-12-10T05:00:00Z",
              "items": [{"description": "Session", "quantity": 1, "unit_price": "500.00"}]})
    assert invoice.status_code == 201, invoice.text

    locked = await client.patch(url, json={"code": _code(), "reason": "too late"}, headers=platform)
    assert locked.status_code == 409 and _error_code(locked) == "CODE_LOCKED"
    assert "INV" in locked.json()["meta"]["error"]["details"]["document_types"]
    assert (await _fresh(db_session, Clinic, clinic["clinic_id"])).code == code_now != code_before


async def test_code_is_locked_by_a_used_counter_even_without_rows(client, platform, db_session):
    clinic = await _new_clinic(client, platform)
    db_session.add(DocumentCounter(clinic_id=clinic["clinic_id"], doc_type="RX", period="", last_number=4))
    await db_session.commit()
    res = await client.patch(f"{PLATFORM}/clinics/{clinic['clinic_id']}/code",
                             json={"code": _code(), "reason": "x"}, headers=platform)
    assert res.status_code == 409 and _error_code(res) == "CODE_LOCKED"


async def test_code_change_validation_and_access(client, platform, db_session):
    clinic = await _new_clinic(client, platform)
    url = f"{PLATFORM}/clinics/{clinic['clinic_id']}/code"
    for bad in ("A", "TOOLONG1", "AB-1", ""):
        assert (await client.patch(url, json={"code": bad, "reason": "x"}, headers=platform)).status_code == 422
    assert (await client.patch(url, json={"code": _code(), "reason": " "}, headers=platform)).status_code == 422
    assert (await client.patch(f"{PLATFORM}/clinics/{uuid.uuid4()}/code",
                               json={"code": _code(), "reason": "x"}, headers=platform)).status_code == 404
    assert (await client.patch(url, json={"code": _code(), "reason": "x"})).status_code == 401
    support = await _platform_headers(db_session, "support")
    assert (await client.patch(url, json={"code": _code(), "reason": "x"}, headers=support)).status_code == 403


async def test_clinic_settings_cannot_change_the_code(client, platform, db_session):
    owner = await _owner_session(client, platform)
    current = (await db_session.get(Clinic, owner["clinic_id"])).code
    url = f"{API}/settings/clinic"

    refused = await client.patch(url, json={"code": "NEWCD"}, headers=owner["headers"])
    assert refused.status_code == 422
    assert refused.json()["detail"]["code"] == "CLINIC_CODE_READ_ONLY"
    assert (await _fresh(db_session, Clinic, owner["clinic_id"])).code == current
    # A form that sends the unchanged code back keeps working (any letter case).
    echo = await client.patch(url, json={"code": current.lower(), "city": "Noida"}, headers=owner["headers"])
    assert echo.status_code == 200 and echo.json()["code"] == current and echo.json()["city"] == "Noida"
    # The refused attempt did not save its other fields.
    mixed = await client.patch(url, json={"code": "NEWCD", "city": "Delhi"}, headers=owner["headers"])
    assert mixed.status_code == 422
    assert (await client.get(url, headers=owner["headers"])).json()["city"] == "Noida"


# -------------------------------------------------------- limiter and real IP


def _request(headers: dict[str, str], peer: str = "10.0.0.9") -> Request:
    return Request({
        "type": "http", "method": "POST", "path": "/", "query_string": b"",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": (peer, 5555), "server": ("test", 80), "scheme": "http",
    })


def test_client_ip_ignores_a_spoofed_forwarded_for_unless_trusted(monkeypatch):
    spoofed = _request({"X-Forwarded-For": "6.6.6.6, 203.0.113.7"})
    monkeypatch.setattr(settings, "TRUST_FORWARDED_FOR", False)
    assert client_ip_module.trusted_client_ip(spoofed) == "10.0.0.9"      # socket peer
    monkeypatch.setattr(settings, "TRUST_FORWARDED_FOR", True)
    assert client_ip_module.trusted_client_ip(spoofed) == "203.0.113.7"   # the proxy's own entry, not the client's
    assert client_ip_module.trusted_client_ip(_request({"X-Forwarded-For": "198.51.100.4"})) == "198.51.100.4"
    # Junk or missing: fall back safely.
    assert client_ip_module.trusted_client_ip(_request({"X-Forwarded-For": "not-an-ip"})) == "10.0.0.9"
    assert client_ip_module.trusted_client_ip(_request({})) == "10.0.0.9"
    monkeypatch.setattr(settings, "TRUSTED_PROXY_HOPS", 2)
    assert client_ip_module.trusted_client_ip(
        _request({"X-Forwarded-For": "6.6.6.6, 203.0.113.7, 100.64.0.1"})) == "203.0.113.7"
    assert client_ip_module.trusted_client_ip(_request({"X-Forwarded-For": "203.0.113.7"})) == "203.0.113.7"


def test_client_ip_header_wins_and_railway_trusts_forwarded_for(monkeypatch):
    monkeypatch.setattr(settings, "TRUST_FORWARDED_FOR", None)
    monkeypatch.delenv("RAILWAY_ENVIRONMENT_NAME", raising=False)
    monkeypatch.delenv("RAILWAY_ENVIRONMENT", raising=False)
    req = _request({"X-Real-IP": "192.0.2.50", "X-Forwarded-For": "6.6.6.6, 203.0.113.7"})
    assert client_ip_module.trusted_client_ip(req) == "10.0.0.9"           # nothing trusted off Railway
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "production")
    assert client_ip_module.trusted_client_ip(req) == "203.0.113.7"        # on Railway the proxy entry is read
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", "X-Real-IP")
    assert client_ip_module.trusted_client_ip(req) == "192.0.2.50"         # configured header first
    monkeypatch.setattr(settings, "CLIENT_IP_HEADER", None)
    monkeypatch.setattr(settings, "SCREENER_CLIENT_IP_HEADER", "X-Real-IP")
    assert client_ip_module.trusted_client_ip(req) == "192.0.2.50"


async def test_login_ip_limit_counts_the_real_ip_not_a_spoofed_header(client, monkeypatch):
    monkeypatch.setattr(login_guard, "LOGIN_IP_LIMIT", 3)
    monkeypatch.setattr(settings, "TRUST_FORWARDED_FOR", True)
    url = f"{API}/auth/login"
    # Same real address (the last entry), a different made-up first entry every time.
    for index in range(3):
        res = await client.post(url, json={"email": f"nobody{index}@avtest.com", "password": "x"},
                                headers={"X-Forwarded-For": f"9.9.9.{index}, 203.0.113.77"})
        assert res.status_code == 401
    blocked = await client.post(url, json={"email": "someone-else@avtest.com", "password": "x"},
                                headers={"X-Forwarded-For": "1.2.3.4, 203.0.113.77"})
    assert blocked.status_code == 429 and blocked.json()["detail"]["code"] == "RATE_LIMITED"
    # A different real address has its own allowance.
    other = await client.post(url, json={"email": "someone-else@avtest.com", "password": "x"},
                              headers={"X-Forwarded-For": "1.2.3.4, 203.0.113.78"})
    assert other.status_code == 401


async def test_login_account_limit_holds_across_ips(client, monkeypatch):
    monkeypatch.setattr(login_guard, "LOGIN_ACCOUNT_LIMIT", 3)
    monkeypatch.setattr(settings, "TRUST_FORWARDED_FOR", True)
    url = f"{API}/auth/login"
    for index in range(3):
        res = await client.post(url, json={"email": "frontdesk@avtest.com", "password": "wrong-pass"},
                                headers={"X-Forwarded-For": f"203.0.113.{100 + index}"})
        assert res.status_code == 401
    res = await client.post(url, json={"email": "FrontDesk@avtest.com", "password": "Password123!"},
                            headers={"X-Forwarded-For": "203.0.113.200"})
    assert res.status_code == 429


async def test_login_logs_the_resolved_ip_but_never_stores_it(client, monkeypatch, caplog, db_session):
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(settings, "TRUST_FORWARDED_FOR", True)
    secret = "Wrong-Password-For-Log-1"
    res = await client.post(f"{API}/auth/login", json={"email": "therapist@avtest.com", "password": secret},
                            headers={"X-Forwarded-For": "6.6.6.6, 203.0.113.5"})
    assert res.status_code == 401
    assert "client ip: 203.0.113.5" in caplog.text and secret not in caplog.text
    row = (await db_session.scalars(select(AuditLog).where(AuditLog.action == "login_failed")
                                    .order_by(AuditLog.created_at.desc()))).first()
    assert "203.0.113.5" not in json.dumps(row.details)


async def test_create_access_token_carries_the_version():
    token = create_access_token(subject="u", clinic_id="c", role="admin", token_version=3)
    assert jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])["tv"] == 3
    default = create_access_token(subject="u", clinic_id="c", role="admin")
    assert jwt.decode(default, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])["tv"] == 0


async def test_staff_created_by_admin_must_change_password(client, platform, db_session):
    """D-049: POST /users sets the flag; the admin-entered password still works to sign in."""
    owner = await _owner_session(client, platform)
    staff = await _add_staff(client, owner)
    row = await _fresh(db_session, User, staff["id"])
    assert row.must_change_password is True
    login = await _login(client, staff["email"], staff["password"])
    assert login.status_code == 200, login.text
    assert login.json()["data"]["must_change_password"] is True
    token = login.json()["data"]["access_token"]
    blocked = await client.get(f"{API}/patients", headers=_bearer(token))
    assert blocked.status_code == 403
    assert _error_code(blocked) == "PASSWORD_CHANGE_REQUIRED"
    changed = await client.post(
        f"{API}/auth/change-password",
        json={"current_password": staff["password"], "new_password": GOOD_PASSWORD},
        headers=_bearer(token),
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["data"]["must_change_password"] is False


# ------------------------- MAIL-b: old links and the 72 hour life end with a new password


@pytest.fixture
def mail_on(monkeypatch):
    """Only the confirm route needs it; nothing is sent in these tests."""
    for name, value in {
        "MAIL_ENABLED": "true", "MAIL_PROVIDER": "resend", "MAIL_API_KEY": "re_test_value_1234567890",
        "MAIL_FROM": "no-reply@physio-cred.in", "MAIL_REPLY_TO": "",
        "MAIL_APP_URL": "https://hub.physio-cred.in/crm", "MAIL_TEST_RECIPIENTS": "",
    }.items():
        monkeypatch.setenv(name, value)
    mail_config.cache_clear()
    yield
    mail_config.cache_clear()


async def _old_ways_in(db_session, user_id) -> list[str]:
    """Two open "Forgot password" links and a mailed password that ran out."""
    now = datetime.now(timezone.utc)
    tokens = [f"link-{uuid.uuid4().hex}" for _ in range(2)]
    db_session.add_all(
        [
            PasswordResetToken(
                user_id=user_id, token_hash=hashlib.sha256(token.encode()).hexdigest(),
                expires_at=now + timedelta(minutes=30),
            )
            for token in tokens
        ]
    )
    db_session.add(LoginInvite(user_id=user_id, expires_at=now - timedelta(hours=1), attempts=1))
    await db_session.commit()
    return tokens


async def _assert_ended(client, db_session, user_id, tokens) -> None:
    for token in tokens:
        res = await client.post(
            f"{API}/auth/password-reset/confirm", json={"token": token, "new_password": "Other-Sunrise-77"})
        assert res.status_code == 400 and _error_code(res) == "RESET_LINK_INVALID", res.text
    assert await db_session.scalar(
        select(func.count()).select_from(LoginInvite).where(LoginInvite.user_id == user_id)) == 0


async def test_change_password_ends_open_reset_links(client, platform, db_session, mail_on):
    clinic = await _new_clinic(client, platform)
    token = (await _login(client, clinic["email"], clinic["temp"])).json()["data"]["access_token"]
    links = await _old_ways_in(db_session, clinic["owner_id"])
    res = await client.post(
        f"{API}/auth/change-password",
        json={"current_password": clinic["temp"], "new_password": GOOD_PASSWORD}, headers=_bearer(token))
    assert res.status_code == 200, res.text
    await _assert_ended(client, db_session, clinic["owner_id"], links)
    assert (await _login(client, clinic["email"], GOOD_PASSWORD)).status_code == 200


async def test_admin_reset_ends_links_and_the_new_password_has_no_expiry(client, platform, db_session, mail_on):
    owner = await _owner_session(client, platform)
    staff = await _add_staff(client, owner)
    links = await _old_ways_in(db_session, staff["id"])
    res = await client.post(f"{API}/users/{staff['id']}/reset-password", headers=owner["headers"])
    assert res.status_code == 200, res.text
    await _assert_ended(client, db_session, staff["id"], links)
    login = await _login(client, staff["email"], res.json()["data"]["temp_password"])
    assert login.status_code == 200 and login.json()["data"]["must_change_password"] is True


async def test_av_support_reset_ends_links_and_the_new_password_has_no_expiry(
    client, platform, db_session, mail_on
):
    clinic = await _new_clinic(client, platform)
    links = await _old_ways_in(db_session, clinic["owner_id"])
    res = await client.post(f"{PLATFORM}/clinics/{clinic['clinic_id']}/owner/reset-password", headers=platform)
    assert res.status_code == 200, res.text
    await _assert_ended(client, db_session, clinic["owner_id"], links)
    login = await _login(client, clinic["email"], res.json()["data"]["temp_password"])
    assert login.status_code == 200 and login.json()["data"]["must_change_password"] is True


async def test_a_reset_touches_only_that_person(client, platform, db_session, mail_on):
    first, second = await _new_clinic(client, platform), await _new_clinic(client, platform)
    await _old_ways_in(db_session, first["owner_id"])
    [link, _] = await _old_ways_in(db_session, second["owner_id"])
    res = await client.post(f"{PLATFORM}/clinics/{first['clinic_id']}/owner/reset-password", headers=platform)
    assert res.status_code == 200
    assert await db_session.get(LoginInvite, second["owner_id"]) is not None
    res = await client.post(
        f"{API}/auth/password-reset/confirm", json={"token": link, "new_password": GOOD_PASSWORD})
    assert res.status_code == 200, res.text
