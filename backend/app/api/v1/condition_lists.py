"""Ready lists: conditions with phases of exercises (EL-D-021).

Read only, with exercises.view. The lists are the same for every clinic; the
photos on the exercises are the caller's clinic's own. There is no write route:
lists come from app/scripts/load_condition_lists.py.
"""

import uuid
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.exercises import _with_photos
from app.core.database import get_db
from app.core.dependencies import require_capability
from app.schemas.condition_list import ConditionListRead, ConditionListSummary, PhaseRead
from app.schemas.envelope import ResponseEnvelope
from app.schemas.exercise_template import TemplateItemRead
from app.services import condition_list_service as svc

router = APIRouter()


@router.get("", response_model=ResponseEnvelope[List[ConditionListSummary]])
async def list_condition_lists(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_capability("exercises.view")),
):
    return ResponseEnvelope(data=await svc.list_conditions(db))


@router.get("/{key}", response_model=ResponseEnvelope[ConditionListRead])
async def get_condition_list(
    request: Request,
    key: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_capability("exercises.view")),
):
    condition = await svc.get_condition(db, key)
    if not condition:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="List not found")

    offered = [(phase, svc.offered(phase)) for phase in condition.phases]
    exercises = {i.exercise.id: i.exercise for _phase, items in offered for i in items}
    clinic_id = uuid.UUID(str(request.state.clinic_id))
    enriched = {e.id: e for e in await _with_photos(db, clinic_id, list(exercises.values()))}

    phases = []
    for phase, items in offered:
        rows = []
        for item in items:
            row = TemplateItemRead.model_validate(item)
            row.exercise = enriched[item.exercise_id]
            rows.append(row)
        phases.append(
            PhaseRead(
                order=phase.phase_order,
                name=phase.phase_name,
                timing=phase.timing,
                goals=phase.goals,
                start_when=phase.start_when,
                move_on_when=phase.move_on_when,
                precautions=phase.precautions,
                items=rows,
                left_out=len(phase.items) - len(rows),
            )
        )
    return ResponseEnvelope(
        data=ConditionListRead(
            key=condition.key,
            name=condition.name,
            specialty=condition.specialty,
            version=condition.version,
            summary=condition.summary,
            red_flags=condition.red_flags,
            sources=condition.sources,
            phases=phases,
        )
    )
