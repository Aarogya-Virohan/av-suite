"""Ready lists for the Exercise Library (EL-D-021). Read only.

The same lists for every clinic. An exercise that is HIDDEN (EL-D-017) can not
go on a prescription, so it is left out here and counted.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.av_condition import AvCondition
from app.models.exercise import Exercise
from app.models.exercise_template import ExerciseTemplate, ExerciseTemplateItem
from app.schemas.condition_list import ConditionListSummary, PhaseSummary
from app.services.exercise_structure import RX_HIDDEN


async def list_conditions(db: AsyncSession) -> list[ConditionListSummary]:
    """Active conditions with their phases, in two small queries however many there are."""
    conditions = (
        await db.execute(
            select(AvCondition.id, AvCondition.key, AvCondition.name, AvCondition.specialty)
            .where(AvCondition.is_active.is_(True))
            .order_by(AvCondition.sort_order, AvCondition.name)
        )
    ).all()
    if not conditions:
        return []
    phases = await db.execute(
        select(
            ExerciseTemplate.condition_id,
            ExerciseTemplate.phase_order,
            ExerciseTemplate.phase_name,
            ExerciseTemplate.timing,
            func.count(Exercise.id).label("exercises"),
        )
        .outerjoin(ExerciseTemplateItem, ExerciseTemplateItem.template_id == ExerciseTemplate.id)
        .outerjoin(
            Exercise, and_(Exercise.id == ExerciseTemplateItem.exercise_id, Exercise.rx_mode != RX_HIDDEN)
        )
        .where(ExerciseTemplate.condition_id.in_([c.id for c in conditions]))
        .group_by(ExerciseTemplate.id)
        .order_by(ExerciseTemplate.phase_order)
    )
    by_condition: dict = {c.id: [] for c in conditions}
    for p in phases:
        by_condition[p.condition_id].append(
            PhaseSummary(order=p.phase_order, name=p.phase_name, timing=p.timing, exercise_count=p.exercises)
        )
    return [
        ConditionListSummary(key=c.key, name=c.name, specialty=c.specialty, phases=by_condition[c.id])
        for c in conditions
    ]


async def get_condition(db: AsyncSession, key: str) -> Optional[AvCondition]:
    """One active condition with its phases, their items and exercises loaded."""
    return await db.scalar(
        select(AvCondition)
        .where(AvCondition.key == key, AvCondition.is_active.is_(True))
        .options(selectinload(AvCondition.phases))
    )


def offered(phase: ExerciseTemplate) -> list[ExerciseTemplateItem]:
    """The items of a phase a clinic can put on a prescription, in order."""
    return [i for i in phase.items if i.exercise and i.exercise.rx_mode != RX_HIDDEN]
