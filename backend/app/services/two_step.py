"""Two-step sign-in for clinic users (lane AUTH-b).

Uses the same authenticator code check as Control Center operators
(matching_totp_step) but its own key (CLINIC_MFA_KEY), its own challenge
token audience and its own limiter scopes. Operator sign-in is not changed.

Never log or return a secret, a code or a hash from here.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Iterable
from urllib.parse import quote

import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.platform_security import matching_totp_step, new_totp_secret  # noqa: F401  (re-used by routes)
from app.core.two_step_settings import clinic_mfa_key
from app.enums.user import UserRole
from app.exceptions import BaseAppException
from app.models.clinic import Clinic
from app.models.membership import Membership
from app.models.user import User
from app.models.user_security import UserRecoveryCode
from app.core.database import AsyncSessionLocal
from app.services.audit import log_event_safely
from app.services.credentials import add_audit
from app.services.platform_rate_limit import consume_limits

CHALLENGE_AUDIENCE = "av-clinic-login-challenge"
CHALLENGE_TYPE = "login_challenge"
CHALLENGE_LIFETIME = timedelta(minutes=5)
STAGE_CODE = "code"          # password was right, a code is still needed
STAGE_VERIFIED = "verified"  # code was right, only a workspace is still needed

POLICIES = ("optional", "admins", "everyone")
RECOVERY_CODE_COUNT = 8
_RECOVERY_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L

LIMIT_WINDOW = timedelta(minutes=5)  # under the limiter's 15 minute prune
USER_LIMIT = 8
IP_LIMIT = 80

ISSUER = "AV Suite"

CODE_REQUIRED_MESSAGE = "Enter the 6-digit code from your authenticator app."
WRONG_CODE_MESSAGE = "That code did not work. Please check it and try again."
UNAVAILABLE_MESSAGE = "Two-step sign-in is not available right now. Please contact AV support."
SETUP_OFF_MESSAGE = "Two-step sign-in cannot be turned on yet. Please contact AV support."
TOO_MANY_MESSAGE = "Too many tries. Please wait a few minutes and try again."
START_AGAIN_MESSAGE = "Please sign in again."


class TwoStepSetupRequiredError(BaseAppException):
    """The clinic asks this person to use two-step sign-in and it is not on yet."""

    def __init__(self):
        super().__init__(
            message="Please set up two-step sign-in to continue.",
            code="TWO_STEP_SETUP_REQUIRED",
            status_code=403,
        )


def _fail(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


# -------------------------------------------------------------- key and secret


def key_available() -> bool:
    return clinic_mfa_key() is not None


def _fernet() -> Fernet:
    key = clinic_mfa_key()
    if key is None:
        raise _fail(503, "TWO_STEP_UNAVAILABLE", UNAVAILABLE_MESSAGE)
    return Fernet(key.encode("ascii"))


def encrypt_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def decrypt_secret(stored: str) -> str:
    try:
        return _fernet().decrypt(stored.encode()).decode()
    except InvalidToken as exc:
        raise _fail(503, "TWO_STEP_UNAVAILABLE", UNAVAILABLE_MESSAGE) from exc


def new_secret() -> str:
    return new_totp_secret()


def otpauth_uri(secret: str, email: str) -> str:
    label = quote(f"{ISSUER}:{email}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER)}&algorithm=SHA1&digits=6&period=30"


def clean_code(code: str | None) -> str:
    return "".join(ch for ch in (code or "") if ch.isdigit())


def accept_code(user: User, code: str | None, *, secret: str | None = None) -> int | None:
    """The step of a valid, not yet used code, or None. Caller holds the row lock."""
    stored = secret if secret is not None else (decrypt_secret(user.mfa_secret) if user.mfa_secret else None)
    if not stored:
        return None
    step = matching_totp_step(stored, clean_code(code))
    if step is None:
        return None
    if user.mfa_last_step is not None and step <= int(user.mfa_last_step):
        return None
    return step


# -------------------------------------------------------------- recovery codes


def _normal_recovery(code: str) -> str:
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


def recovery_hash(user_id: uuid.UUID, code: str) -> str:
    return hashlib.sha256(f"{user_id}:{_normal_recovery(code)}".encode()).hexdigest()


def _new_recovery_code() -> str:
    raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(10))
    return f"{raw[:5]}-{raw[5:]}"


async def replace_recovery_codes(db: AsyncSession, user: User) -> list[str]:
    """Delete every old code and add 8 new ones. The plain codes are returned once."""
    await db.execute(delete(UserRecoveryCode).where(UserRecoveryCode.user_id == user.id))
    codes = [_new_recovery_code() for _ in range(RECOVERY_CODE_COUNT)]
    for code in codes:
        db.add(UserRecoveryCode(user_id=user.id, code_hash=recovery_hash(user.id, code)))
    await db.flush()
    return codes


async def use_recovery_code(db: AsyncSession, user: User, code: str | None) -> bool:
    if not _normal_recovery(code or ""):
        return False
    row = await db.scalar(
        select(UserRecoveryCode)
        .where(
            UserRecoveryCode.user_id == user.id,
            UserRecoveryCode.code_hash == recovery_hash(user.id, code or ""),
            UserRecoveryCode.used_at.is_(None),
        )
        .with_for_update()
    )
    if row is None:
        return False
    row.used_at = datetime.now(timezone.utc)
    await db.flush()
    return True


async def recovery_codes_left(db: AsyncSession, user_id: uuid.UUID) -> int:
    return int(
        await db.scalar(
            select(func.count(UserRecoveryCode.id)).where(
                UserRecoveryCode.user_id == user_id, UserRecoveryCode.used_at.is_(None)
            )
        )
        or 0
    )


def switch_off(user: User) -> None:
    """All four columns in the same flush, so one UPDATE (the CHECK needs that)."""
    user.mfa_enabled = False
    user.mfa_secret = None
    user.mfa_last_step = None
    user.mfa_enabled_at = None


async def end_sessions_and_switch_off(db: AsyncSession, user: User) -> None:
    switch_off(user)
    user.token_version = int(user.token_version or 0) + 1
    await db.execute(delete(UserRecoveryCode).where(UserRecoveryCode.user_id == user.id))
    await db.flush()


# -------------------------------------------------------------- policy


def policy_requires(policy: str | None, role: UserRole | str | None) -> bool:
    value = role.value if isinstance(role, UserRole) else role
    if policy == "everyone":
        return value != UserRole.PATIENT.value
    if policy == "admins":
        return value == UserRole.ADMIN.value
    return False


def reminder_due(user: User, clinic: Clinic, role: UserRole | str | None) -> bool:
    """Reminder mode: offer setup after sign-in, never block. Not when it is on,
    not when this clinic requires it of this person, and never without a key."""
    if user.mfa_enabled or role in (UserRole.PATIENT, UserRole.PATIENT.value):
        return False
    if policy_requires(getattr(clinic, "mfa_policy", "optional"), role):
        return False
    return key_available()


def setup_required(user: User, clinic: Clinic, role: UserRole | str | None) -> bool:
    """True when this clinic asks for two-step and it is not on. Never enforced
    without a key: nobody could set it up then."""
    if user.mfa_enabled or not policy_requires(getattr(clinic, "mfa_policy", "optional"), role):
        return False
    return key_available()


# -------------------------------------------------------------- challenge token


def make_challenge(user: User, stage: str, *, step: int | None = None) -> str:
    now = datetime.now(timezone.utc)
    claims = {
        "sub": str(user.id),
        "aud": CHALLENGE_AUDIENCE,
        "typ": CHALLENGE_TYPE,
        "stage": stage,
        "tv": int(user.token_version or 0),
        "iat": int(now.timestamp()),
        "exp": int((now + CHALLENGE_LIFETIME).timestamp()),
        "jti": secrets.token_hex(8),
    }
    if stage == STAGE_VERIFIED:
        claims["ls"] = int(step) if step is not None else -1
    return jwt.encode(claims, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def read_challenge(token: str) -> dict:
    try:
        claims = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            audience=CHALLENGE_AUDIENCE,
        )
        if claims.get("typ") != CHALLENGE_TYPE or claims.get("stage") not in (STAGE_CODE, STAGE_VERIFIED):
            raise ValueError("not a challenge")
        uuid.UUID(str(claims["sub"]))
        return claims
    except (jwt.PyJWTError, ValueError, KeyError, TypeError) as exc:
        raise _fail(401, "SIGN_IN_AGAIN", START_AGAIN_MESSAGE) from exc


def challenge_still_valid(claims: dict, user: User | None) -> bool:
    if user is None or not user.is_active:
        return False
    if int(claims.get("tv", -1)) != int(user.token_version or 0):
        return False
    if claims["stage"] == STAGE_VERIFIED:
        # Bound to the code that was used: a later code or a switch-off ends it.
        current = int(user.mfa_last_step) if user.mfa_last_step is not None else -1
        return bool(user.mfa_enabled) and int(claims.get("ls", -2)) == current
    return bool(user.mfa_enabled)


# -------------------------------------------------------------- limits and audit


async def enforce_limit(user_id: uuid.UUID, ip: str) -> None:
    result = await consume_limits(
        [
            ("crm-2step-user", str(user_id), USER_LIMIT, LIMIT_WINDOW),
            ("crm-2step-ip", ip, IP_LIMIT, LIMIT_WINDOW),
        ]
    )
    if not result.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"code": "TOO_MANY_ATTEMPTS", "message": TOO_MANY_MESSAGE},
            headers={"Retry-After": str(max(1, int(result.retry_after)))},
        )


async def member_clinic_ids(db: AsyncSession, user_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        (
            await db.scalars(
                select(Membership.clinic_id)
                .where(Membership.user_id == user_id)
                .order_by(Membership.created_at, Membership.clinic_id)
            )
        ).all()
    )


async def audit_everywhere(
    db: AsyncSession,
    user_id: uuid.UUID,
    action: str,
    *,
    actor_id: uuid.UUID | None,
    details: dict | None = None,
    clinic_ids: Iterable[uuid.UUID] | None = None,
) -> None:
    """One audit row per workspace of the person (max 5), in the caller's transaction."""
    ids = list(clinic_ids) if clinic_ids is not None else await member_clinic_ids(db, user_id)
    for clinic_id in ids[:5]:
        add_audit(db, clinic_id=clinic_id, user_id=actor_id, action=action, entity_id=user_id, details=details or {})


def same_digest(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)


async def record_failed_two_step(user_id: uuid.UUID, clinic_ids: list[uuid.UUID]) -> None:
    """Audit a wrong code in its own session (the request is rolled back)."""
    try:
        async with AsyncSessionLocal() as session:
            for clinic_id in clinic_ids[:5]:
                await log_event_safely(
                    session, clinic_id, user_id, "two_step_code_failed", "user", user_id, {}
                )
    except Exception:  # noqa: BLE001  never let auditing change the answer
        pass



# -------------------------------------------------------------- remembered computer

REMEMBER_AUDIENCE = "av-clinic-remember-computer"
REMEMBER_TYPE = "remember_computer"
REMEMBER_LIFETIME = timedelta(days=30)


def _enabled_at_mark(user: User) -> str:
    at = user.mfa_enabled_at
    return at.astimezone(timezone.utc).isoformat() if at else ""


def make_remember_token(user: User) -> tuple[str, datetime]:
    """30 days, this person only. A password change (token_version), a reset or
    a new phone (mfa_enabled_at) ends it."""
    now = datetime.now(timezone.utc)
    until = now + REMEMBER_LIFETIME
    claims = {
        "sub": str(user.id),
        "aud": REMEMBER_AUDIENCE,
        "typ": REMEMBER_TYPE,
        "tv": int(user.token_version or 0),
        "ea": _enabled_at_mark(user),
        "iat": int(now.timestamp()),
        "exp": int(until.timestamp()),
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(claims, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM), until


def remember_token_valid(token: str | None, user: User) -> bool:
    """True only for this person's own, current token. Anything else is simply
    False: the caller falls back to the code step, never an error."""
    if not token or not user.mfa_enabled or not key_available():
        return False
    try:
        claims = jwt.decode(
            token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM], audience=REMEMBER_AUDIENCE
        )
    except jwt.PyJWTError:
        return False
    return (
        claims.get("typ") == REMEMBER_TYPE
        and str(claims.get("sub")) == str(user.id)
        and claims.get("tv") == int(user.token_version or 0)
        and bool(claims.get("ea"))
        and claims.get("ea") == _enabled_at_mark(user)
    )


# -------------------------------------------------------------- new phone

NEW_PHONE_AUDIENCE = "av-clinic-new-phone"
NEW_PHONE_TYPE = "new_phone"
NEW_PHONE_LIFETIME = timedelta(minutes=10)


def make_new_phone_token(user: User, encrypted_secret: str) -> str:
    """Carries the new (encrypted) secret until its first code is accepted; the
    stored secret is not touched before that."""
    now = datetime.now(timezone.utc)
    claims = {
        "sub": str(user.id),
        "aud": NEW_PHONE_AUDIENCE,
        "typ": NEW_PHONE_TYPE,
        "tv": int(user.token_version or 0),
        "ea": _enabled_at_mark(user),
        "sec": encrypted_secret,
        "iat": int(now.timestamp()),
        "exp": int((now + NEW_PHONE_LIFETIME).timestamp()),
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(claims, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def read_new_phone_token(token: str, user: User) -> str:
    """The new secret (plain) when the token is this person's and still current."""
    try:
        claims = jwt.decode(
            token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM], audience=NEW_PHONE_AUDIENCE
        )
        ok = (
            claims.get("typ") == NEW_PHONE_TYPE
            and str(claims.get("sub")) == str(user.id)
            and claims.get("tv") == int(user.token_version or 0)
            and claims.get("ea") == _enabled_at_mark(user)
            and bool(user.mfa_enabled)
            and isinstance(claims.get("sec"), str)
        )
    except jwt.PyJWTError:
        ok = False
    if not ok:
        raise _fail(409, "NEW_PHONE_START_AGAIN", "Please start again.")
    return decrypt_secret(claims["sec"])
