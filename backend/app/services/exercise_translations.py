"""Translated names and instructions of library exercises for the prescription PDF (EL-D-023).

A translation is given back only when it fits today's English text and has
instructions whenever the English has them. Everything else prints in English.
"""

from __future__ import annotations

import logging
import uuid
from typing import Iterable, NamedTuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.exercise import Exercise
from app.models.exercise_translation import ExerciseTranslation
from app.services.exercise_text_hash import source_hash

logger = logging.getLogger(__name__)


class Translation(NamedTuple):
    title: str
    instructions: str


def _usable(exercise: Exercise, row) -> Translation | None:
    title, description = (row.title or "").strip(), (row.description or "").strip()
    has_english = bool((exercise.description or "").strip())
    if not title or row.source_hash != source_hash(exercise.title, exercise.description):
        return None
    if has_english and not description:
        return None
    return Translation(title, description if has_english else "")


async def translations_for(
    db: AsyncSession, exercises: Iterable[Exercise], lang: str
) -> dict[uuid.UUID, Translation]:
    """{exercise id: translation} for the global exercises among these, in one query.

    A clinic's own exercise is never looked up. An error here never stops the
    PDF: the savepoint keeps the caller's transaction usable and English prints.
    """
    wanted = {ex.id: ex for ex in exercises if ex.clinic_id is None}
    if not wanted:
        return {}
    try:
        async with db.begin_nested():
            result = await db.execute(
                select(
                    ExerciseTranslation.exercise_id,
                    ExerciseTranslation.title,
                    ExerciseTranslation.description,
                    ExerciseTranslation.source_hash,
                ).where(ExerciseTranslation.exercise_id.in_(list(wanted)), ExerciseTranslation.lang == lang)
            )
            rows = result.all()
        found = {row.exercise_id: _usable(wanted[row.exercise_id], row) for row in rows}
    except Exception as exc:  # only the kind of error: its text can hold query values
        logger.warning("Exercise translations not loaded, English is printed: %s", type(exc).__name__)
        return {}
    return {key: value for key, value in found.items() if value}
