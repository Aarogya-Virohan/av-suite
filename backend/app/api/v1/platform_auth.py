from __future__ import annotations

import secrets
import hashlib
from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.client_ip import trusted_client_ip
from app.core.dependencies import SessionDep, get_platform_operator_for_password_change
from app.core.platform_security import (
    create_platform_access_token, create_platform_challenge, decode_platform_challenge, _login_marker,
    decrypt_mfa_secret, encrypt_mfa_secret, new_totp_secret, matching_totp_step,
)
from app.core.platform_rbac import require_platform_permission
from app.core.security import get_password_hash, get_password_hash_async, verify_password_async
from app.exceptions import BaseAppException
from app.models.platform import PlatformOperator
from app.schemas.envelope import ResponseEnvelope
from app.services.platform_audit import record_platform_audit, record_platform_audit_isolated
from app.services.credentials import check_not_same_password, check_password_policy
from app.services.platform_operator_lifecycle import lock_operator_lifecycle, ensure_another_active_owner_remains
from app.services.platform_rate_limit import (
    consume_attempts, consume_limits, MAX_ACCOUNT_ATTEMPTS, MAX_IP_ATTEMPTS,
    MAX_MFA_ACCOUNT_ATTEMPTS, MAX_MFA_IP_ATTEMPTS,
)

router = APIRouter()

# Change-password asks for the current password and a code, so a stolen token
# could be used to guess them. Every call that passes the policy check counts:
# 6 per operator and 60 per IP in 10 minutes (same figures as the CRM).
PASSWORD_CHANGE_WINDOW = timedelta(minutes=10)
PASSWORD_CHANGE_ACCOUNT_LIMIT = 6
PASSWORD_CHANGE_IP_LIMIT = 60

class LoginRequest(BaseModel):
    email: EmailStr
    password: str

class MFARequest(BaseModel):
    challenge_token: str
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")

class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=1, max_length=1024)
    mfa_code: str | None = Field(default=None, max_length=16)

class OperatorPatch(BaseModel):
    role: str | None = None
    is_active: bool | None = None
    reason: str | None = None

def _unauthorized():
    return BaseAppException("Invalid email or password", "UNAUTHORIZED", 401)

def _operator_view(operator: PlatformOperator):
    return {"id": str(operator.id), "email": operator.email, "name": operator.name,
            "role": operator.role, "is_active": operator.is_active,
            "mfa_enabled": operator.mfa_enabled,
            "must_change_password": bool(operator.must_change_password),
            "last_login_at": operator.last_login_at.isoformat() if operator.last_login_at else None,
            "created_at": operator.created_at.isoformat() if operator.created_at else None,
            "updated_at": operator.updated_at.isoformat() if operator.updated_at else None}

@router.post("/auth/login", response_model=ResponseEnvelope[dict])
async def login(body: LoginRequest, request: Request, db: SessionDep):
    email = body.email.lower()
    if not await consume_attempts([
        ("login-account", email, MAX_ACCOUNT_ATTEMPTS),
        ("login-ip", request.client.host if request.client else "unknown", MAX_IP_ATTEMPTS),
    ]):
        raise BaseAppException("Too many authentication attempts", "RATE_LIMITED", 429)
    operator = await db.scalar(select(PlatformOperator).where(func.lower(PlatformOperator.email) == email))
    # Verify against a fixed dummy hash on unknown emails to reduce timing differences.
    ip = request.client.host if request.client else None
    if operator is None:
        await verify_password_async(body.password, "$2b$12$C6UzMDM.H6dfI/f/IKcEe.3F7fHR6hW3J7kO1Kzt3l2R8uXJkmz3e")
        await record_platform_audit_isolated(action="auth.login_failed", target_type="operator", ip=ip, user_agent=request.headers.get("user-agent"), details={"email": email, "reason": "unknown_account"})
        raise _unauthorized()
    if not operator.is_active or not await verify_password_async(body.password, operator.password_hash):
        await record_platform_audit_isolated(action="auth.login_failed", target_type="operator", target_id=operator.id, ip=ip, user_agent=request.headers.get("user-agent"), details={"email": email, "reason": "inactive" if not operator.is_active else "bad_password"})
        raise _unauthorized()

    enrollment_required = not operator.mfa_enabled
    if enrollment_required:
        secret = new_totp_secret()
        operator.mfa_secret = encrypt_mfa_secret(secret)
        operator.last_totp_step = None
        await db.flush()
        # The plaintext secret is returned only in the enrollment URI over the authenticated
        # password-verified challenge flow; it is never persisted or audited in plaintext.
        import urllib.parse
        uri = "otpauth://totp/AV%20Platform:" + urllib.parse.quote(operator.email) + "?" + urllib.parse.urlencode({"secret": secret, "issuer": "AV Platform", "algorithm": "SHA1", "digits": 6, "period": 30})
        record_platform_audit(db, action="auth.mfa_enrollment_started", target_type="operator", target_id=operator.id, ip=request.client.host if request.client else None, user_agent=request.headers.get("user-agent"))
    else:
        uri = None
    return {"data": {"challenge_token": create_platform_challenge(operator), "mfa_enrolment_required": enrollment_required, "otpauth_uri": uri}, "meta": {}}

@router.post("/auth/mfa", response_model=ResponseEnvelope[dict])
async def complete_mfa(body: MFARequest, request: Request, db: SessionDep):
    client_ip = request.client.host if request.client else "unknown"
    try:
        claims = decode_platform_challenge(body.challenge_token)
        operator_id = UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError, KeyError, TypeError) as exc:
        if not await consume_attempts([("mfa-ip", client_ip, MAX_MFA_IP_ATTEMPTS)]):
            raise BaseAppException("Too many authentication attempts", "RATE_LIMITED", 429) from exc
        raise BaseAppException("Invalid or expired challenge", "UNAUTHORIZED", 401) from exc
    if not await consume_attempts([
        ("mfa-ip", client_ip, MAX_MFA_IP_ATTEMPTS),
        ("mfa-account", str(operator_id), MAX_MFA_ACCOUNT_ATTEMPTS),
    ]):
        raise BaseAppException("Too many authentication attempts", "RATE_LIMITED", 429)
    # Locking plus a version compare makes each challenge single-use, including concurrent submits.
    operator = await db.scalar(select(PlatformOperator).where(PlatformOperator.id == operator_id).with_for_update())
    if operator is None or not operator.is_active or claims["ver"] != operator.token_version or not operator.mfa_secret:
        raise BaseAppException("Invalid or expired challenge", "UNAUTHORIZED", 401)
    current_secret_marker = hashlib.sha256(operator.mfa_secret.encode()).hexdigest()
    if claims["ll"] != _login_marker(operator.last_login_at) or not secrets.compare_digest(claims["sv"], current_secret_marker):
        raise BaseAppException("Invalid or expired challenge", "UNAUTHORIZED", 401)
    try:
        secret = decrypt_mfa_secret(operator.mfa_secret)
    except ValueError as exc:
        raise BaseAppException("MFA configuration error", "UNAUTHORIZED", 401) from exc
    accepted_step = matching_totp_step(secret, body.code)
    if accepted_step is None or (
        operator.last_totp_step is not None and accepted_step <= operator.last_totp_step
    ):
        await record_platform_audit_isolated(action="auth.mfa_failed", target_type="operator", target_id=operator.id, ip=request.client.host if request.client else None, user_agent=request.headers.get("user-agent"), details={"email": operator.email})
        raise BaseAppException("Invalid verification code", "MFA_INVALID", 401)

    operator.mfa_enabled = True
    operator.last_totp_step = accepted_step
    # Updating this marker atomically consumes this and any concurrent login challenges,
    # without revoking already-issued access tokens.
    operator.last_login_at = datetime.now(timezone.utc)
    await db.flush()
    await db.refresh(operator)
    token = create_platform_access_token(operator)
    record_platform_audit(db, operator_id=operator.id, action="auth.mfa_verified", target_type="operator", target_id=operator.id, ip=request.client.host if request.client else None, user_agent=request.headers.get("user-agent"))
    return {"data": {"access_token": token, "token_type": "bearer", "expires_in": settings.PLATFORM_JWT_EXPIRE_MINUTES * 60, "operator": _operator_view(operator)}, "meta": {}}

@router.get("/operators")
async def list_operators(
    db: SessionDep,
    operator: PlatformOperator = Depends(require_platform_permission("platform.operators.manage")),
):
    # This endpoint exists only for S2 lifecycle safety tests; S3 owns the full list contract.
    rows = (await db.scalars(select(PlatformOperator).order_by(PlatformOperator.created_at))).all()
    return {"data": [_operator_view(row) for row in rows], "meta": {}}

@router.patch("/operators/{operator_id}")
async def update_operator(
    operator_id: UUID,
    body: OperatorPatch,
    request: Request,
    db: SessionDep,
    actor: PlatformOperator = Depends(require_platform_permission("platform.operators.manage")),
):
    if body.role is not None:
        raise BaseAppException("Role changes via CLI only", "FORBIDDEN", 403)
    if body.is_active is None:
        raise BaseAppException("No supported operator change supplied", "VALIDATION_ERROR", 422)
    if not body.reason or not body.reason.strip():
        raise BaseAppException("Reason is required", "VALIDATION_ERROR", 422)
    await lock_operator_lifecycle(db)
    expected_token_version = request.state.platform_operator_token_version
    actor = await db.scalar(
        select(PlatformOperator).where(PlatformOperator.id == actor.id).with_for_update()
        .execution_options(populate_existing=True)
    )
    if actor is None or not actor.is_active or actor.token_version != expected_token_version:
        raise BaseAppException("Unauthorized", "UNAUTHORIZED", 401)
    if actor.role != "owner":
        raise BaseAppException("Forbidden", "FORBIDDEN", 403)
    target = await db.scalar(select(PlatformOperator).where(PlatformOperator.id == operator_id).with_for_update())
    if target is None:
        raise BaseAppException("Operator not found", "NOT_FOUND", 404)
    if target.is_active and not body.is_active and target.role == "owner":
        owners = (await db.scalars(select(PlatformOperator).where(PlatformOperator.role == "owner", PlatformOperator.is_active.is_(True)).order_by(PlatformOperator.id).with_for_update())).all()
        ensure_another_active_owner_remains(len(owners))
    if actor.id == target.id and body.is_active is False:
        raise BaseAppException("Operators cannot deactivate themselves", "VALIDATION_ERROR", 422)
    if target.role == "owner" and body.is_active is True:
        raise BaseAppException("Owner reactivation via CLI only", "FORBIDDEN", 403)
    before = {"is_active": target.is_active, "role": target.role}
    target.is_active = body.is_active
    if before["is_active"] != target.is_active:
        target.token_version += 1
    await db.flush()
    await db.refresh(target)
    record_platform_audit(db, operator_id=actor.id, action="operator.deactivated" if not body.is_active else "operator.reactivated", target_type="operator", target_id=target.id, reason=body.reason.strip(), ip=request.client.host if request.client else None, user_agent=request.headers.get("user-agent"), details={"before": before, "after": {"is_active": target.is_active, "role": target.role}})
    return {"data": _operator_view(target), "meta": {}}


def _policy_failure(exc: HTTPException) -> BaseAppException:
    detail = exc.detail if isinstance(exc.detail, dict) else {}
    return BaseAppException(detail.get("message") or "Choose a different password.", "PASSWORD_POLICY", 422)

@router.post("/auth/change-password", response_model=ResponseEnvelope[dict])
async def change_password(
    body: ChangePasswordRequest,
    request: Request,
    db: SessionDep,
    me: PlatformOperator = Depends(get_platform_operator_for_password_change),
):
    """The signed-in operator replaces their own password.

    Needs the current password and, because every operator has MFA, a fresh code
    from the authenticator app. The new password follows the same policy as the
    CRM (at least 10 characters, not the email, not the old password). On success
    must_change_password is cleared, token_version is raised (every other session
    and token of this operator ends) and a new token for this session comes back.
    The password and its hash are never logged or written to the audit row.
    """
    ip = request.client.host if request.client else None
    ip_for_limit = trusted_client_ip(request)
    # Policy and missing-code errors first, without counting: fixing a rejected
    # password is not an attack, and neither check says anything about the secrets.
    try:
        check_password_policy(new_password=body.new_password, email=me.email)
    except HTTPException as exc:
        raise _policy_failure(exc) from exc
    mfa_code = (body.mfa_code or "").strip()
    if me.mfa_enabled and not mfa_code:
        raise BaseAppException("Enter the 6-digit code from your authenticator app.", "MFA_REQUIRED", 422)

    limit = await consume_limits([
        ("platform-chpw-account", str(me.id), PASSWORD_CHANGE_ACCOUNT_LIMIT, PASSWORD_CHANGE_WINDOW),
        ("platform-chpw-ip", ip_for_limit, PASSWORD_CHANGE_IP_LIMIT, PASSWORD_CHANGE_WINDOW),
    ])
    if not limit.allowed:
        minutes = max(1, -(-int(limit.retry_after) // 60))
        raise BaseAppException(
            f"Too many attempts. Please wait {minutes} {'minute' if minutes == 1 else 'minutes'} and try again.",
            "RATE_LIMITED", 429,
        )

    expected_token_version = request.state.platform_operator_token_version
    # Lock the row so two calls at once cannot both pass the checks below. The
    # failure audit rows are written from a second session and carry no
    # operator_id, so they never wait on this lock.
    operator = await db.scalar(
        select(PlatformOperator).where(PlatformOperator.id == me.id).with_for_update()
        .execution_options(populate_existing=True)
    )
    if operator is None or not operator.is_active or operator.token_version != expected_token_version:
        raise BaseAppException("Unauthorized", "UNAUTHORIZED", 401)

    async def _failed(reason: str) -> None:
        await record_platform_audit_isolated(
            action="operator.password_change_failed", target_type="operator", target_id=operator.id,
            ip=ip, user_agent=request.headers.get("user-agent"), details={"reason": reason},
        )

    if not await verify_password_async(body.current_password, operator.password_hash):
        await _failed("bad_current_password")
        raise BaseAppException("The current password is not correct.", "CURRENT_PASSWORD_INCORRECT", 400)

    accepted_step = None
    if operator.mfa_enabled:
        try:
            secret = decrypt_mfa_secret(operator.mfa_secret or "")
        except ValueError as exc:
            raise BaseAppException("Two-step verification needs attention. Please contact AV support.", "MFA_INVALID", 400) from exc
        accepted_step = matching_totp_step(secret, mfa_code)
        # A step already used (for example by the sign-in a moment ago) is not
        # accepted again, so the operator waits for the next code.
        if accepted_step is None or (operator.last_totp_step is not None and accepted_step <= operator.last_totp_step):
            await _failed("mfa_invalid")
            raise BaseAppException("That code did not work. Wait for a new code in your authenticator app and try again.", "MFA_INVALID", 400)

    try:
        check_not_same_password(new_password=body.new_password, current_password=body.current_password)
    except HTTPException as exc:
        raise _policy_failure(exc) from exc

    forced = bool(operator.must_change_password)
    operator.password_hash = await get_password_hash_async(body.new_password)
    operator.must_change_password = False
    operator.token_version += 1
    if accepted_step is not None:
        operator.last_totp_step = accepted_step
    await db.flush()
    await db.refresh(operator)
    record_platform_audit(
        db, operator_id=operator.id, action="operator.password_changed", target_type="operator",
        target_id=operator.id, ip=ip, user_agent=request.headers.get("user-agent"),
        details={"forced_first_change": forced, "other_sessions_ended": True},
    )
    token = create_platform_access_token(operator)
    return {"data": {"access_token": token, "token_type": "bearer", "expires_in": settings.PLATFORM_JWT_EXPIRE_MINUTES * 60, "operator": _operator_view(operator)}, "meta": {}}
