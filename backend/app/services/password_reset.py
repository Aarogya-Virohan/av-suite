"""Forgot password by email link (lane MAIL-a).

- The link holds a random token; only its SHA-256 is stored (password_reset_tokens).
- A link works once, for 30 minutes, and a newer link ends the older ones.
- Lock order is always user row, then token rows, so a request and a confirm
  for the same person cannot block each other.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.core.security import get_password_hash_async
from app.models.user import User
from app.models.user_security import PasswordResetToken
from app.services.credentials import NO_STORE, add_audit, check_password_policy
from app.services.mail import build_message, mail_available, mail_config, send_mail
from app.services.platform_rate_limit import consume_limits
from app.services.two_step import member_clinic_ids

logger = logging.getLogger(__name__)

# 15 minutes is the longest window the shared limiter keeps.
LIMIT_WINDOW = timedelta(minutes=15)
REQUEST_EMAIL_LIMIT = 3
REQUEST_IP_LIMIT = 20
CONFIRM_IP_LIMIT = 20

LINK_MINUTES = 30
LINK_LIFETIME = timedelta(minutes=LINK_MINUTES)
MAX_AUDIT_CLINICS = 5
# ClinicGateMiddleware passes the answer on through a queue, so a background task
# can start just before the last byte is sent. This short, fixed pause (the same
# for every email) keeps the account lookup strictly after the answer.
AFTER_ANSWER_SECONDS = 0.1

# The same words for every email, known or not.
REQUEST_MESSAGE = (
    "If this email has an AV Suite account, we have sent a link to choose a new password. "
    f"The link works for {LINK_MINUTES} minutes."
)
CONFIRM_MESSAGE = "Your password has been changed. Please sign in with the new password."
MAIL_OFF_MESSAGE = (
    "Password reset by email is not available right now. Please ask your clinic admin for a new password."
)
LINK_INVALID_MESSAGE = "This link no longer works. Please ask for a new one."


def ensure_mail_on() -> None:
    if not mail_available():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "MAIL_OFF", "message": MAIL_OFF_MESSAGE},
            headers=NO_STORE,
        )


def _link_invalid() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail={"code": "RESET_LINK_INVALID", "message": LINK_INVALID_MESSAGE},
        headers=NO_STORE,
    )


async def _enforce(keys: list[tuple[str, str, int, timedelta]]) -> None:
    result = await consume_limits(keys)
    if result.allowed:
        return
    seconds = max(1, math.ceil(result.retry_after))
    minutes = math.ceil(seconds / 60)
    raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail={
            "code": "RATE_LIMITED",
            "message": f"Too many attempts. Please wait {minutes} minute{'' if minutes == 1 else 's'} and try again.",
        },
        headers={**NO_STORE, "Retry-After": str(seconds)},
    )


async def enforce_request_limit(email: str, ip: str) -> None:
    """Counts every request, whether or not the email has an account."""
    await _enforce(
        [
            ("crm-reset-email", email.strip().lower(), REQUEST_EMAIL_LIMIT, LIMIT_WINDOW),
            ("crm-reset-ip", ip, REQUEST_IP_LIMIT, LIMIT_WINDOW),
        ]
    )


async def enforce_confirm_limit(ip: str) -> None:
    await _enforce([("crm-reset-confirm-ip", ip, CONFIRM_IP_LIMIT, LIMIT_WINDOW)])


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()


async def _lock_user(db: AsyncSession, user_id: UUID) -> User | None:
    return await db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )


async def _end_links(db: AsyncSession, user_id: UUID, now: datetime) -> None:
    await db.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.user_id == user_id, PasswordResetToken.used_at.is_(None))
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    )


async def _create_link(typed_email: str) -> tuple[UUID, str, str] | None:
    """(row id, address, token) for an active account, else None. Own session,
    closed before the mail goes out, so a slow provider holds no connection."""
    async with AsyncSessionLocal() as db:
        # Same choice as sign-in (auth_service.login_user).
        user_id = await db.scalar(
            select(User.id)
            .where(func.lower(User.email) == typed_email.lower())
            .order_by((User.email == typed_email).desc(), User.created_at, User.id)
            .limit(1)
        )
        user = await _lock_user(db, user_id) if user_id else None
        if user is None or not user.is_active:
            return None
        now = datetime.now(timezone.utc)
        await _end_links(db, user.id, now)
        token = secrets.token_urlsafe(32)
        row_id = uuid4()
        db.add(
            PasswordResetToken(
                id=row_id, user_id=user.id, token_hash=_hash(token), expires_at=now + LINK_LIFETIME
            )
        )
        address = user.email
        await db.commit()
        return row_id, address, token


async def send_reset_link(email: str) -> None:
    """Runs after the response, so its time and result tell the caller nothing."""
    try:
        await asyncio.sleep(AFTER_ANSWER_SECONDS)
        config = mail_config()
        if config is None:
            return
        created = await _create_link(email.strip())
        if created is None:
            return
        row_id, address, token = created
        message = build_message(
            to=address,
            subject="Choose a new AV Suite password",
            title="Choose a new password",
            paragraphs=[
                "We received a request to change the password of your AV Suite account.",
                f"Use the button below to choose a new one. The link works once, for {LINK_MINUTES} minutes.",
            ],
            button=("Choose a new password", f"{config.app_url}/reset-password#token={token}"),
            after=["If you did not ask for this, you can ignore this email. Your password stays the same."],
        )
        await send_mail(message, idempotency_key=f"password-reset/{row_id}")
    except Exception as exc:  # noqa: BLE001 - type only: a database error repeats its values
        logger.error("Password reset request could not be completed: %s", type(exc).__name__)


async def confirm_reset(db: AsyncSession, *, token: str, new_password: str) -> None:
    """Set the new password with a link. One transaction; commits on success."""
    token_hash = _hash(token)
    user_id = await db.scalar(
        select(PasswordResetToken.user_id).where(PasswordResetToken.token_hash == token_hash)
    )
    if user_id is None:
        raise _link_invalid()
    user = await _lock_user(db, user_id)
    now = datetime.now(timezone.utc)
    # Read again under the lock: of two calls at once the second sees used_at set.
    live = await db.scalar(
        select(PasswordResetToken.id)
        .where(
            PasswordResetToken.token_hash == token_hash,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > now,
        )
        .with_for_update()
    )
    if live is None or user is None or not user.is_active:
        raise _link_invalid()

    # Before anything is written: a refused password leaves the link usable.
    try:
        check_password_policy(new_password=new_password, email=user.email)
    except HTTPException as exc:
        exc.headers = {**(exc.headers or {}), **NO_STORE}
        raise

    user.password_hash = await get_password_hash_async(new_password)
    user.must_change_password = False
    user.token_version = int(user.token_version or 0) + 1
    await _end_links(db, user.id, now)
    for clinic_id in (await member_clinic_ids(db, user.id))[:MAX_AUDIT_CLINICS]:
        add_audit(
            db,
            clinic_id=clinic_id,
            user_id=user.id,
            action="password_change",
            entity_id=user.id,
            details={"via": "email_link"},
        )
    await db.commit()
