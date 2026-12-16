"""Two-step login recovery codes and password reset links (lane AUTH-a).

Tables only: nothing reads or writes them yet (AUTH-b / AUTH-c).

- Only hashes are stored (SHA-256 / HMAC hex, 64 characters), never the code or
  the link token itself.
- Both rows belong to a user and go with the user (ON DELETE CASCADE).
- Row level security is switched on in the migration, without policies.
- Never put these columns in an API answer.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDMixin


class UserRecoveryCode(UUIDMixin, Base):
    """One single-use recovery code for a user who lost the authenticator app."""

    __tablename__ = "user_recovery_codes"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_user_recovery_codes"),
        UniqueConstraint("user_id", "code_hash", name="uq_user_recovery_codes_user_id_code_hash"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE", name="fk_user_recovery_codes_user_id"),
        nullable=False,
    )
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PasswordResetToken(UUIDMixin, Base):
    """One forgot-password link: single use, short life."""

    __tablename__ = "password_reset_tokens"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_password_reset_tokens"),
        UniqueConstraint("token_hash", name="uq_password_reset_tokens_token_hash"),
        Index("ix_password_reset_tokens_user_id", "user_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE", name="fk_password_reset_tokens_user_id"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
