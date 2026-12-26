"""Temporary passwords, the password policy and the shared reset step (D-045).

A temporary password is made here with the `secrets` module, handed to the
caller once in the response of the request that made it, and never stored in
plain: only its bcrypt hash reaches the database. It is never logged or written
to an audit row. The person who receives it must replace it at first sign-in
(users.must_change_password).
"""

from __future__ import annotations

import secrets

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import (
    MAX_PASSWORD_BYTES,
    get_password_hash_async,
)
from app.models.audit import AuditLog
from app.models.marketplace_store import LoginInvite
from app.models.user import User
from app.models.user_security import PasswordResetToken
from app.services.audit import serialize_audit_value

TEMP_PASSWORD_LENGTH = 14
# No 0 O o 1 l I i: a password read from a screen or a phone must not be ambiguous.
_UPPER = "ABCDEFGHJKLMNPQRSTUVWXYZ"
_LOWER = "abcdefghjkmnpqrstuvwxyz"
_DIGITS = "23456789"
_ALPHABET = _UPPER + _LOWER + _DIGITS

MIN_PASSWORD_LENGTH = 10

NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}


def generate_temp_password() -> str:
    """14 letters and digits without look-alike characters, with at least one
    capital, one small letter and one digit."""
    while True:
        candidate = "".join(secrets.choice(_ALPHABET) for _ in range(TEMP_PASSWORD_LENGTH))
        if (
            any(c in _UPPER for c in candidate)
            and any(c in _LOWER for c in candidate)
            and any(c in _DIGITS for c in candidate)
        ):
            return candidate


def _policy_error(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail={"code": "PASSWORD_POLICY", "message": message},
    )


def check_password_policy(*, new_password: str, email: str) -> None:
    """Raise 422 PASSWORD_POLICY unless new_password is acceptable on its own.

    Rules: at least 10 characters, at most 72 bytes (bcrypt), not blank, not the
    account's email. Cheap and local, so it runs before any rate limiting: a
    person fixing a rejected password is not penalised for it.
    """
    if len(new_password) < MIN_PASSWORD_LENGTH:
        raise _policy_error(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
    if len(new_password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise _policy_error(
            f"Use at most {MAX_PASSWORD_BYTES} bytes (72 English characters; fewer with other scripts or emoji)."
        )
    if not new_password.strip():
        raise _policy_error("The password cannot be only spaces.")
    if new_password.strip().lower() == (email or "").strip().lower():
        raise _policy_error("The password cannot be your email address.")


def check_not_same_password(*, new_password: str, current_password: str) -> None:
    """Raise 422 PASSWORD_POLICY when the new password is the one being replaced
    (at first sign-in that is the temporary password). Call it only after the
    current password was verified, so the two strings are the stored password."""
    if new_password == current_password:
        raise _policy_error("Choose a password different from your current one.")


async def end_reset_links(db: AsyncSession, user_id: UUID) -> None:
    """End every open "Forgot password" link of this person. No commit. The
    caller holds the lock on the user row."""
    await db.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.user_id == user_id, PasswordResetToken.used_at.is_(None))
        .values(used_at=datetime.now(timezone.utc))
        .execution_options(synchronize_session=False)
    )


async def end_old_sign_in(db: AsyncSession, user_id: UUID) -> None:
    """For every new password that is not a mailed one: end the open reset links
    and remove the 72 hour limit, which belonged to the mailed password only.

    No commit. Lock order: user (held by the caller), tokens, invite.
    """
    await end_reset_links(db, user_id)
    await db.execute(
        delete(LoginInvite)
        .where(LoginInvite.user_id == user_id)
        .execution_options(synchronize_session=False)
    )


async def apply_temp_password(db: AsyncSession, user: User) -> str:
    """Give `user` a fresh temporary password and return it (plain, once).

    Sets must_change_password and raises token_version so every session of the
    account ends, and ends open reset links. The caller holds the lock on the
    user row, commits, and must put the returned value only in the response of
    this request, with Cache-Control: no-store.
    """
    temp = generate_temp_password()
    user.password_hash = await get_password_hash_async(temp)
    user.must_change_password = True
    user.token_version = int(user.token_version or 0) + 1
    await end_old_sign_in(db, user.id)
    return temp


def add_audit(
    db: AsyncSession,
    *,
    clinic_id: UUID,
    user_id: UUID | None,
    action: str,
    entity_id: UUID | None,
    details: dict[str, Any] | None = None,
    entity_type: str = "user",
) -> None:
    """Add a clinic audit row to the CALLER'S transaction (no commit).

    Unlike log_event_safely, which commits on its own, this makes the audit row
    and the credential change one atomic unit: both are saved or neither.
    serialize_audit_value drops keys that look like secrets as a second guard;
    callers never pass a password in the first place.
    """
    db.add(
        AuditLog(
            clinic_id=clinic_id,
            user_id=user_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=serialize_audit_value(details) if details else {},
        )
    )
