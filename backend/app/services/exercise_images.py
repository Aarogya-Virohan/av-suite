"""
Male and female library pictures (EL-7).

Which picture is shown, in this order: the patient's gender, then the other
one, then the older link in exercises.video_url, then none. With no patient,
or gender "other" or empty, male comes first (Onkar, 3 Dec 2026). A clinic's
own photos (EL-D-004) stay above all of these.
"""

from __future__ import annotations

import uuid
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.exercise_image import ExerciseImage

BUCKET = "exercise-library"


def public_url(row: ExerciseImage) -> str:
    base = settings.SUPABASE_URL.rstrip("/")
    # A file replaced at the same path gets a new address, so a long browser
    # cache never shows the old picture.
    version = int(row.updated_at.timestamp()) if row.updated_at else 0
    return f"{base}/storage/v1/object/public/{BUCKET}/{quote(row.storage_path)}?v={version}"


async def images_for(db: AsyncSession, exercise_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, str]]:
    """{exercise id: {gender: url}} for all the ids, in one query."""
    if not exercise_ids:
        return {}
    rows = await db.scalars(select(ExerciseImage).where(ExerciseImage.exercise_id.in_(exercise_ids)))
    out: dict[uuid.UUID, dict[str, str]] = {}
    for row in rows:
        out.setdefault(row.exercise_id, {})[row.gender] = public_url(row)
    return out


def gender_order(patient_gender) -> tuple[str, str]:
    value = str(getattr(patient_gender, "value", patient_gender) or "").lower()
    return ("female", "male") if value == "female" else ("male", "female")


def candidates(images: dict[str, str] | None, patient_gender, fallback: str | None) -> list[str]:
    """Picture addresses to try, best first."""
    images = images or {}
    found = [images[g] for g in gender_order(patient_gender) if images.get(g)]
    if fallback:
        found.append(fallback)
    return found
