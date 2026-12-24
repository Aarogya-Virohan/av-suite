"""Sign-in details by mail for a new buyer (lane MAIL-b).

A login_invites row means: this person was created by a payment and has not yet
chosen their own password. It is removed with every other new password
(credentials.end_old_sign_in).

deliver() is the one way to send. Each send makes a new temporary password, so
the newest mail is always the one that works, and the plain password lives only
in memory and in the mail. Lock order: user, then invite.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.core.security import get_password_hash_async
from app.models.marketplace_store import LoginInvite
from app.models.platform import PlatformAuditLog
from app.models.user import User
from app.services.credentials import end_reset_links, generate_temp_password
from app.services.mail import MailMessage, build_message, mail_available, mail_config, send_mail
from app.services.platform_audit import record_platform_audit

logger = logging.getLogger(__name__)

LIFE_HOURS = 72
LIFE = timedelta(hours=LIFE_HOURS)
# One mail takes at most about 21 seconds (two tries), so a send that is older
# than this and still SENDING was cut off.
SEND_WINDOW = timedelta(seconds=60)
RETRY_AFTER = timedelta(minutes=2)
MAX_RETRY_ATTEMPTS = 5  # retries by themselves stop here
MAX_ATTEMPTS = 10  # "Send again" stops here

# last_error
MAIL_OFF = "MAIL_OFF"
SENDING = "SENDING"
NOT_SENT = "NOT_SENT"

# What the buyer's page is told.
STATE_SENT = "sent"
STATE_SENDING = "sending"
STATE_NOT_SENT = "not_sent"
STATE_DONE = "done"  # no longer needed

NOT_SENT_ACTION = "login_mail.not_sent"


@dataclass(frozen=True)
class LoginMail:
    email: str
    state: str
    attempts: int


def _now() -> datetime:
    return datetime.now(timezone.utc)


def add_invite(db: AsyncSession, user_id: UUID) -> None:
    """For a user created in the caller's transaction."""
    db.add(LoginInvite(user_id=user_id, expires_at=_now() + LIFE, attempts=0))


def _needed(user: User | None, invite: LoginInvite | None) -> bool:
    return bool(
        user is not None and user.is_active and user.must_change_password and invite is not None
    )


def _fresh(invite: LoginInvite) -> bool:
    return _now() - invite.updated_at < SEND_WINDOW


def _state(invite: LoginInvite) -> str:
    if invite.sent_at is not None:
        return STATE_SENT
    # No error yet: the account was made a moment ago and its first mail is next.
    if invite.last_error in (None, SENDING) and _fresh(invite):
        return STATE_SENDING
    return STATE_NOT_SENT


async def look(user_id: UUID | None) -> LoginMail | None:
    """The state for the buyer's page. None when the user does not exist."""
    if user_id is None:
        return None
    async with AsyncSessionLocal() as db:
        user = await db.get(User, user_id)
        invite = await db.get(LoginInvite, user_id)
    if user is None:
        return None
    if not _needed(user, invite):
        return LoginMail(user.email, STATE_DONE, invite.attempts if invite else 0)
    return LoginMail(user.email, _state(invite), invite.attempts)


async def _lock(db: AsyncSession, user_id: UUID) -> tuple[User | None, LoginInvite | None]:
    user = await db.scalar(
        select(User).where(User.id == user_id).with_for_update(key_share=True)
    )
    return user, await _lock_invite(db, user_id)


async def _lock_invite(db: AsyncSession, user_id: UUID) -> LoginInvite | None:
    return await db.scalar(
        select(LoginInvite).where(LoginInvite.user_id == user_id).with_for_update()
    )


async def _note_failure(
    db: AsyncSession, invite: LoginInvite, clinic_id: UUID | None, code: str
) -> None:
    """Save why no mail went out; one audit row for the first time only. The
    caller holds the lock on the invite."""
    invite.last_error = code
    if await db.scalar(
        select(PlatformAuditLog.id)
        .where(
            PlatformAuditLog.action == NOT_SENT_ACTION,
            PlatformAuditLog.target_id == str(invite.user_id),
        )
        .limit(1)
    ):
        return
    record_platform_audit(
        db,
        action=NOT_SENT_ACTION,
        target_type="user",
        target_id=invite.user_id,
        clinic_id=clinic_id,
        details={"reason": code},
    )


def _message(address: str, password: str, app_url: str) -> MailMessage:
    return build_message(
        to=address,
        subject="Your AV Suite sign-in details",
        title="Your AV Suite account is ready",
        paragraphs=[
            "We have received your payment and your account is ready.",
            f"Sign-in email: {address}",
            f"Temporary password: {password}",
            f"The temporary password works for {LIFE_HOURS} hours. When you sign in for the first time,"
            " you choose your own password.",
        ],
        button=("Sign in to AV Suite", f"{app_url}/login"),
        after=[
            "If you got more than one of these emails, please use the newest one.",
            'If the password has expired, use "Forgot password?" on the sign-in page.',
        ],
    )


async def deliver(user_id: UUID) -> str:
    """Send the sign-in details and return the state. Never raises: a mail
    problem must not change the result of a payment."""
    try:
        return await _deliver(user_id)
    except Exception as exc:  # noqa: BLE001 - type only: a database error repeats its values
        logger.error("Sign-in details could not be sent: %s", type(exc).__name__)
        return STATE_NOT_SENT


async def _deliver(user_id: UUID) -> str:
    config = mail_config()
    if config is None:
        return await _mail_is_off(user_id)

    password = generate_temp_password()
    password_hash = await get_password_hash_async(password)
    async with AsyncSessionLocal() as db, db.begin():
        user, invite = await _lock(db, user_id)
        if not _needed(user, invite):
            return STATE_DONE
        # A send that started or finished a moment ago: its password stays.
        if invite.attempts > 0 and invite.last_error != MAIL_OFF and _fresh(invite):
            return _state(invite)
        user.password_hash = password_hash
        user.token_version = int(user.token_version or 0) + 1
        await end_reset_links(db, user_id)
        invite.expires_at = _now() + LIFE
        invite.attempts += 1
        invite.sent_at = None
        invite.last_error = SENDING
        attempt, address, clinic_id = invite.attempts, user.email, user.clinic_id

    # No transaction is open here: a slow provider holds no lock and no connection.
    sent = await send_mail(
        _message(address, password, config.app_url),
        idempotency_key=f"login-details/{user_id}/{attempt}",
    )

    async with AsyncSessionLocal() as db, db.begin():
        invite = await _lock_invite(db, user_id)
        if invite is None:
            return STATE_DONE
        if invite.attempts == attempt:
            if sent:
                invite.sent_at = _now()
                invite.last_error = None
            else:
                await _note_failure(db, invite, clinic_id, NOT_SENT)
        return _state(invite)


async def _mail_is_off(user_id: UUID) -> str:
    """Nothing is sent, so the password stays and no attempt is counted."""
    async with AsyncSessionLocal() as db, db.begin():
        user, invite = await _lock(db, user_id)
        if not _needed(user, invite):
            return STATE_DONE
        state = _state(invite)
        if state == STATE_SENT or (state == STATE_SENDING and invite.attempts > 0):
            return state
        if invite.last_error != MAIL_OFF:
            await _note_failure(db, invite, user.clinic_id, MAIL_OFF)
        return STATE_NOT_SENT


async def _unsent(limit: int | None) -> list[UUID]:
    """Invites whose mail never went out, the least tried first."""
    async with AsyncSessionLocal() as db:
        return list(
            (
                await db.scalars(
                    select(LoginInvite.user_id)
                    .join(User, User.id == LoginInvite.user_id)
                    .where(
                        LoginInvite.sent_at.is_(None),
                        LoginInvite.attempts < MAX_RETRY_ATTEMPTS,
                        LoginInvite.updated_at < _now() - RETRY_AFTER,
                        User.is_active.is_(True),
                        User.must_change_password.is_(True),
                    )
                    .order_by(LoginInvite.attempts, LoginInvite.updated_at)
                    .limit(limit)
                )
            ).all()
        )


async def send_unsent(limit: int | None = None, *, apply: bool = True) -> dict[str, int]:
    """Send what is still unsent. Counts only; changes nothing while mail is off."""
    found = await _unsent(limit)
    counts = {"unsent": len(found), "sent": 0, "not_sent": 0}
    if apply and mail_available():
        for user_id in found:
            state = await deliver(user_id)
            if state in (STATE_SENT, STATE_NOT_SENT):
                counts[state] += 1
    return counts
