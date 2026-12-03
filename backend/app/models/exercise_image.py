"""
A library picture of a global exercise, one per gender (EL-7).

The file lives in the public bucket "exercise-library"; this row only holds
its path. Rows are written by scripts/import_exercise_images.py.
"""

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin

IMAGE_GENDERS = ("male", "female")


class ExerciseImage(Base, TimestampMixin):
    __tablename__ = "exercise_images"
    __table_args__ = (
        UniqueConstraint("exercise_id", "gender", name="uq_exercise_images_exercise_gender"),
        CheckConstraint("gender IN ('male', 'female')", name="ck_exercise_images_gender"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )
    exercise_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("exercises.id", ondelete="CASCADE"), nullable=False
    )
    gender: Mapped[str] = mapped_column(String(6), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(255), nullable=False)
