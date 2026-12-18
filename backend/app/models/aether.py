from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class AetherRuntimeControl(Base):
    __tablename__ = "aether_runtime_control"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_aether_runtime_control_singleton"),
        CheckConstraint(
            "daily_token_budget > 0 AND global_concurrency_limit > 0 AND active_conversation_limit > 0 AND conversation_idle_seconds > 0",
            name="ck_aether_runtime_control_limits_positive",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    daily_token_budget: Mapped[int] = mapped_column(
        Integer, nullable=False, default=100000, server_default="100000"
    )
    global_concurrency_limit: Mapped[int] = mapped_column(
        Integer, nullable=False, default=8, server_default="8"
    )
    active_conversation_limit: Mapped[int] = mapped_column(
        Integer, nullable=False, default=5, server_default="5"
    )
    conversation_idle_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1800, server_default="1800"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("platform_operators.id", ondelete="SET NULL"),
        nullable=True,
    )


class AetherTokenReservation(Base):
    __tablename__ = "aether_token_reservations"
    __table_args__ = (
        UniqueConstraint(
            "clinic_id",
            "user_id",
            "idempotency_key",
            "call_index",
            name="uq_aether_reservation_request_call",
        ),
        CheckConstraint(
            "call_index BETWEEN 0 AND 2", name="ck_aether_reservation_call_index"
        ),
        CheckConstraint(
            "(state = 'refused' AND reserved_tokens = 0) OR (state != 'refused' AND reserved_tokens > 0)",
            name="ck_aether_reservation_tokens_positive",
        ),
        CheckConstraint(
            "state IN ('reserved', 'settled', 'released', 'uncertain', 'refused')",
            name="ck_aether_reservation_state",
        ),
        CheckConstraint(
            "actual_input_tokens IS NULL OR actual_input_tokens >= 0",
            name="ck_aether_input_tokens_nonnegative",
        ),
        CheckConstraint(
            "actual_output_tokens IS NULL OR actual_output_tokens >= 0",
            name="ck_aether_output_tokens_nonnegative",
        ),
        CheckConstraint(
            "state != 'settled' OR (actual_input_tokens IS NOT NULL AND actual_output_tokens IS NOT NULL)",
            name="ck_aether_settled_usage_present",
        ),
        Index(
            "ix_aether_reservations_clinic_day_state",
            "clinic_id",
            "budget_day",
            "state",
        ),
        Index("ix_aether_reservations_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Accounting must survive ordinary user/clinic cleanup; hard deletes are blocked
    # while retained ledger rows reference the identity.
    clinic_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("clinics.id", ondelete="RESTRICT"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    idempotency_key: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False
    )
    call_index: Mapped[int] = mapped_column(Integer, nullable=False)
    budget_day: Mapped[date] = mapped_column(Date, nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    reserved_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    actual_input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actual_output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    state: Mapped[str] = mapped_column(
        String(12), nullable=False, default="reserved", server_default="reserved"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    settled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class AetherConversation(Base):
    __tablename__ = "aether_conversations"
    __table_args__ = (
        UniqueConstraint(
            "clinic_id",
            "user_id",
            "conversation_id",
            name="uq_aether_conversation_identity",
        ),
        CheckConstraint(
            "(turn_lease_id IS NULL) = (turn_lease_expires_at IS NULL)",
            name="ck_aether_conversation_turn_lease_pair",
        ),
        Index(
            "ix_aether_conversations_user_expiry", "clinic_id", "user_id", "expires_at"
        ),
        Index("ix_aether_conversations_expiry", "expires_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    clinic_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("clinics.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    turn_lease_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), nullable=True
    )
    turn_lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class AetherProviderLease(Base):
    __tablename__ = "aether_provider_leases"
    __table_args__ = (
        Index("ix_aether_provider_leases_expiry", "expires_at"),
        CheckConstraint(
            "expires_at > acquired_at",
            name="ck_aether_provider_lease_positive_lifetime",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    request_key: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    acquired_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
