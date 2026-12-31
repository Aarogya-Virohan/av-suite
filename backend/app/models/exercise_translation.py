"""Translated texts of the library exercises, one row per exercise and language (EL-D-023).

Rows come only from app/scripts/load_exercise_translations.py. The prescription
PDF reads them; a row counts only while source_hash fits the English text.
"""

import uuid
from typing import Optional

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDMixin


class ExerciseTranslation(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "exercise_translations"
    __table_args__ = (UniqueConstraint("exercise_id", "lang", name="uq_exercise_translations_exercise_lang"),)

    exercise_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("exercises.id", name="fk_exercise_translations_exercise_id", ondelete="CASCADE"), nullable=False
    )
    lang: Mapped[str] = mapped_column(String(8), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
