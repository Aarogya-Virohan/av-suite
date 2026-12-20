"""Two-step sign-in for clinic users: own account, clinic policy, admin reset (lane AUTH-b).

Mounted at /two-step (not under /auth, which clinic_gate treats as public), and
every route also depends on the signed-in context.

Answers never hold a mfa_* column, a stored secret or a hash. The new secret
(setup) and the recovery codes are returned once, with no-store headers.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.core.dependencies import (
    AuthenticatedContextDep,
    PermissionContextDep,
    SessionDep,
    require_capability,
)
from app.core.security import create_access_token, verify_password_async
from app.enums.organization import OrganizationRole
from app.enums.permission import CapabilityScope
from app.enums.user import UserRole
from app.models.membership import Membership
from app.models.organization import OrganizationMembership
from app.models.user import User
from app.schemas.envelope import ResponseEnvelope
from app.services import two_step
from app.services.credentials import NO_STORE, add_audit
from app.services.login_guard import client_ip
from fastapi import Depends

router = APIRouter()

LOW_RECOVERY_CODES = 2


class PasswordBody(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class CodeBody(BaseModel):
    code: str = Field(min_length=1, max_length=12)


class NewPhoneFinishBody(BaseModel):
    setup_token: str = Field(min_length=10, max_length=4096)
    code: str = Field(min_length=1, max_length=12)


class PasswordAndCodeBody(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    code: Optional[str] = Field(default=None, max_length=12)
    recovery_code: Optional[str] = Field(default=None, max_length=20)


def _fail(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


async def _locked_self(db, auth_context) -> User:
    user = await db.scalar(
        select(User)
        .where(User.id == auth_context.user.id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    if user is None or not user.is_active:
        raise _fail(401, "SIGN_IN_AGAIN", two_step.START_AGAIN_MESSAGE)
    return user


async def _check_password(user: User, password: str) -> None:
    if not await verify_password_async(password, user.password_hash):
        raise _fail(400, "PASSWORD_INCORRECT", "The password is not correct.")


async def _check_code_or_recovery(db, user: User, code: str | None, recovery_code: str | None) -> None:
    if code:
        step = two_step.accept_code(user, code)
        if step is not None:
            user.mfa_last_step = step
            return
    elif recovery_code and await two_step.use_recovery_code(db, user, recovery_code):
        return
    raise _fail(400, "TWO_STEP_CODE_INCORRECT", two_step.WRONG_CODE_MESSAGE)


def _fresh_token(user: User, auth_context) -> str:
    return create_access_token(
        subject=user.id,
        clinic_id=str(auth_context.clinic.id),
        role=auth_context.membership.role.value,
        token_version=user.token_version,
    )


@router.get("", response_model=ResponseEnvelope[dict])
async def two_step_status(auth_context: AuthenticatedContextDep, db: SessionDep):
    user, clinic, role = auth_context.user, auth_context.clinic, auth_context.membership.role
    left = await two_step.recovery_codes_left(db, user.id) if user.mfa_enabled else 0
    return ResponseEnvelope(
        data={
            "on": bool(user.mfa_enabled),
            "on_since": user.mfa_enabled_at if user.mfa_enabled else None,
            # Only whether to suggest a new set, never the number.
            "recovery_codes_low": bool(user.mfa_enabled) and left <= LOW_RECOVERY_CODES,
            "available": two_step.key_available(),
            "setup_required": two_step.setup_required(user, clinic, role),
            "reminder": two_step.reminder_due(user, clinic, role),
        }
    )


@router.post("/setup", response_model=ResponseEnvelope[dict])
async def start_setup(
    body: PasswordBody, request: Request, response: Response,
    auth_context: AuthenticatedContextDep, db: SessionDep,
):
    """Step 1: password, then a new key to add to the authenticator app.
    Nothing is on until /enable gets a right code."""
    if not two_step.key_available():
        raise _fail(503, "TWO_STEP_SETUP_OFF", two_step.SETUP_OFF_MESSAGE)
    await two_step.enforce_limit(auth_context.user.id, client_ip(request))
    user = await _locked_self(db, auth_context)
    if user.mfa_enabled:
        raise _fail(409, "TWO_STEP_ALREADY_ON", "Two-step sign-in is already on.")
    await _check_password(user, body.password)

    secret = two_step.new_secret()
    user.mfa_secret = two_step.encrypt_secret(secret)  # kept off until /enable
    user.mfa_last_step = None
    await db.commit()

    response.headers.update(NO_STORE)
    return ResponseEnvelope(
        data={"key": secret, "qr_text": two_step.otpauth_uri(secret, user.email), "account": user.email}
    )


@router.post("/enable", response_model=ResponseEnvelope[dict])
async def enable(
    body: CodeBody, request: Request, response: Response,
    auth_context: AuthenticatedContextDep, db: SessionDep,
):
    """Step 2: the first right code switches it on. Recovery codes are shown
    once; every other session ends and this one gets a new token."""
    if not two_step.key_available():
        raise _fail(503, "TWO_STEP_SETUP_OFF", two_step.SETUP_OFF_MESSAGE)
    await two_step.enforce_limit(auth_context.user.id, client_ip(request))
    user = await _locked_self(db, auth_context)
    if user.mfa_enabled:
        raise _fail(409, "TWO_STEP_ALREADY_ON", "Two-step sign-in is already on.")
    if not user.mfa_secret:
        raise _fail(409, "TWO_STEP_START_AGAIN", "Please start the setup again.")
    step = two_step.accept_code(user, body.code)
    if step is None:
        raise _fail(400, "TWO_STEP_CODE_INCORRECT", two_step.WRONG_CODE_MESSAGE)

    user.mfa_enabled = True
    user.mfa_enabled_at = datetime.now(timezone.utc)
    user.mfa_last_step = step
    user.token_version = int(user.token_version or 0) + 1
    codes = await two_step.replace_recovery_codes(db, user)
    await two_step.audit_everywhere(db, user.id, "two_step_on", actor_id=user.id)
    await db.commit()

    response.headers.update(NO_STORE)
    return ResponseEnvelope(data={"access_token": _fresh_token(user, auth_context), "recovery_codes": codes})


@router.post("/recovery-codes", response_model=ResponseEnvelope[dict])
async def new_recovery_codes(
    body: PasswordAndCodeBody, request: Request, response: Response,
    auth_context: AuthenticatedContextDep, db: SessionDep,
):
    """Password and a code: 8 new recovery codes, the old ones stop working."""
    await two_step.enforce_limit(auth_context.user.id, client_ip(request))
    user = await _locked_self(db, auth_context)
    if not user.mfa_enabled:
        raise _fail(409, "TWO_STEP_ALREADY_OFF", "Two-step sign-in is off.")
    if not two_step.key_available():
        raise _fail(503, "TWO_STEP_UNAVAILABLE", two_step.UNAVAILABLE_MESSAGE)
    await _check_password(user, body.password)
    await _check_code_or_recovery(db, user, body.code, None)

    codes = await two_step.replace_recovery_codes(db, user)
    await two_step.audit_everywhere(db, user.id, "two_step_recovery_codes_new", actor_id=user.id)
    await db.commit()

    response.headers.update(NO_STORE)
    return ResponseEnvelope(data={"recovery_codes": codes})


@router.post("/new-phone/start", response_model=ResponseEnvelope[dict])
async def new_phone_start(
    body: PasswordAndCodeBody, request: Request, response: Response,
    auth_context: AuthenticatedContextDep, db: SessionDep,
):
    """Moving to a new phone, step 1: password plus a current code (or a
    recovery code). Answers a new key and a 10 minute setup token that carries
    it, encrypted. The old phone keeps working until step 2 accepts a code."""
    await two_step.enforce_limit(auth_context.user.id, client_ip(request))
    user = await _locked_self(db, auth_context)
    if not user.mfa_enabled:
        raise _fail(409, "TWO_STEP_OFF", "Two-step sign-in is not on for this account.")
    if not two_step.key_available():
        raise _fail(503, "TWO_STEP_UNAVAILABLE", two_step.UNAVAILABLE_MESSAGE)
    await _check_password(user, body.password)
    await _check_code_or_recovery(db, user, body.code, body.recovery_code)
    await db.commit()  # the used code (or recovery code) stays used

    secret = two_step.new_secret()
    response.headers.update(NO_STORE)
    return ResponseEnvelope(
        data={
            "key": secret,
            "qr_text": two_step.otpauth_uri(secret, user.email),
            "setup_token": two_step.make_new_phone_token(user, two_step.encrypt_secret(secret)),
        }
    )


@router.post("/new-phone/finish", response_model=ResponseEnvelope[dict])
async def new_phone_finish(
    body: NewPhoneFinishBody, request: Request, response: Response,
    auth_context: AuthenticatedContextDep, db: SessionDep,
):
    """Step 2: the first code from the new phone. Only now the new secret
    replaces the old one. New recovery codes, every other session and every
    remembered computer end (token_version and mfa_enabled_at change)."""
    if not two_step.key_available():
        raise _fail(503, "TWO_STEP_UNAVAILABLE", two_step.UNAVAILABLE_MESSAGE)
    await two_step.enforce_limit(auth_context.user.id, client_ip(request))
    user = await _locked_self(db, auth_context)
    secret = two_step.read_new_phone_token(body.setup_token, user)
    # Checked against the new secret alone: the old phone's last step does not apply.
    step = two_step.matching_totp_step(secret, two_step.clean_code(body.code))
    if step is None:
        raise _fail(400, "TWO_STEP_CODE_INCORRECT", two_step.WRONG_CODE_MESSAGE)

    user.mfa_secret = two_step.encrypt_secret(secret)
    user.mfa_last_step = step
    user.mfa_enabled_at = datetime.now(timezone.utc)
    user.token_version = int(user.token_version or 0) + 1
    codes = await two_step.replace_recovery_codes(db, user)
    await two_step.audit_everywhere(db, user.id, "two_step_new_phone", actor_id=user.id)
    await db.commit()

    response.headers.update(NO_STORE)
    return ResponseEnvelope(data={"access_token": _fresh_token(user, auth_context), "recovery_codes": codes})


@router.post("/users/{user_id}/reset", response_model=ResponseEnvelope[dict])
async def reset_for_colleague(
    user_id: UUID,
    auth_context: AuthenticatedContextDep,
    db: SessionDep,
    scope: CapabilityScope = Depends(require_capability("users.edit")),
    *,
    perm_ctx: PermissionContextDep,
):
    """A colleague lost their phone: switch two-step off for them. Same rules as
    the admin password reset (users.py reset_user_password). Their sessions
    end; they sign in with the password and can set it up again."""
    clinic, actor = auth_context.clinic, auth_context.user
    if user_id == actor.id:
        raise _fail(400, "USE_MY_ACCOUNT", "To change your own two-step sign-in use My account.")

    target_role = await db.scalar(
        select(Membership.role).where(Membership.user_id == user_id, Membership.clinic_id == clinic.id)
    )
    if target_role is None or target_role == UserRole.PATIENT:
        raise HTTPException(status_code=404, detail="User not found")

    if perm_ctx.membership.role != UserRole.ADMIN:
        if perm_ctx.effective_scope("permissions.edit") == CapabilityScope.NONE:
            raise HTTPException(status_code=403, detail="Missing required capability: permissions.edit")
        if target_role == UserRole.ADMIN:
            raise _fail(403, "ADMIN_PASSWORD", "Only an admin can reset another admin's two-step sign-in.")

    other_workspaces = await db.scalar(
        select(func.count(Membership.id)).where(Membership.user_id == user_id, Membership.clinic_id != clinic.id)
    )
    if other_workspaces:
        raise _fail(
            409, "MULTI_WORKSPACE_USER",
            "This account also works in another workspace. Ask AV support to reset it.",
        )

    async def _is_org_owner(candidate: UUID) -> bool:
        return bool(
            await db.scalar(
                select(OrganizationMembership.id).where(
                    OrganizationMembership.user_id == candidate,
                    OrganizationMembership.organization_id == clinic.organization_id,
                    OrganizationMembership.role == OrganizationRole.ORG_OWNER,
                )
            )
        )

    if await _is_org_owner(user_id) and not await _is_org_owner(actor.id):
        raise _fail(403, "OWNER_RESET_PLATFORM_ONLY", "The owner's two-step sign-in can only be reset by AV support.")
    # The owner by the fallback rule is protected the same way (lane OWNER-ACCESS).
    from app.services.clinic_owner import clinic_owner_id

    if await clinic_owner_id(db, clinic) == user_id:
        raise _fail(403, "OWNER_RESET_PLATFORM_ONLY", "The owner's two-step sign-in can only be reset by AV support.")

    target = await db.scalar(
        select(User).where(User.id == user_id).with_for_update(key_share=True).execution_options(populate_existing=True)
    )
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    was_on = bool(target.mfa_enabled or target.mfa_secret)
    if not was_on:
        return ResponseEnvelope(data={"user_id": str(target.id), "was_on": False})
    await two_step.end_sessions_and_switch_off(db, target)
    add_audit(
        db, clinic_id=clinic.id, user_id=actor.id, action="two_step_reset", entity_id=target.id,
        details={"target_email": target.email, "target_role": target_role.value, "was_on": was_on},
    )
    await db.commit()
    return ResponseEnvelope(data={"user_id": str(target.id), "was_on": was_on})
