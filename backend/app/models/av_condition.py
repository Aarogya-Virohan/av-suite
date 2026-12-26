"""Conditions of the ready lists (EL-D-021).

A ready list is one condition with its phases. Each phase is an
ExerciseTemplate with condition_id set (clinic_id is then always NULL). Rows
come only from app/scripts/load_condition_lists.py; clinics read them.
"""

from typing import Any, Optional

from sqlalchemy import Boolean, CheckConstraint, Integer, JSON, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDMixin


class AvCondition(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "av_conditions"
    __table_args__ = (
        UniqueConstraint("key", name="uq_av_conditions_key"),
        CheckConstraint("version >= 1", name="ck_av_conditions_version_min"),
    )

    key: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    specialty: Mapped[str] = mapped_column(String(80), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # One point per line, as in the goals and precautions of a phase.
    red_flags: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # [{title, organisation, year, url}]
    sources: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list, server_default=text("'[]'")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))

    phases = relationship(
        "ExerciseTemplate",
        back_populates="condition",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ExerciseTemplate.phase_order",
    )
