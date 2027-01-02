from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from app.core.dependencies import require_capability

from sqlalchemy import and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import (
    PermissionContextDep,
    get_async_session,
    get_current_clinic,
    require_admin,
)
from app.core.rbac import CapabilityScope
from app.models.clinic import Clinic
from app.repositories.audit import AuditLogRepository
from app.schemas.audit import AuditExportRequest, AuditLogResponse, AuditPerson
from app.services.audit import AuditLogService
from app.schemas.envelope import ResponseEnvelope
from app.services.audit import log_event_safely
from app.services.audit_views import (
    SCREENING_PREFIX,
    AuditArea,
    area_clause,
    build_contexts,
    key_actions_clause,
    list_people,
    not_opened_clause,
    patient_clause,
    visible_clause,
)
from app.models.user import User

router = APIRouter(dependencies=[Depends(require_capability("audit.view"))])


async def get_audit_log_service(
    session: AsyncSession = Depends(get_async_session),
) -> AuditLogService:
    """Inject AuditLogService bound to async session."""

    return AuditLogService(audit_repository=AuditLogRepository(session))


AuditLogServiceDep = Annotated[AuditLogService, Depends(get_audit_log_service)]
CurrentClinicDep = Annotated[Clinic, Depends(get_current_clinic)]
AdminUserDep = Annotated[User, Depends(require_admin)]


def _can_see_screening(perm_ctx: PermissionContextDep) -> bool:
    """D-051: screening rows are only for people with screening.view.

    Not require_capability: that also refuses when the clinic no longer has the
    Screening tool, and then its owner could not open the log at all."""

    return perm_ctx.effective_scope("screening.view") != CapabilityScope.NONE


ScreeningRightDep = Annotated[bool, Depends(_can_see_screening)]


@router.get("/audit-logs", response_model=ResponseEnvelope[list[AuditLogResponse]])
async def list_audit_logs(
    clinic: CurrentClinicDep,
    service: AuditLogServiceDep,
    can_see_screening: ScreeningRightDep,
    entity_type: Annotated[str | None, Query(alias="entity_type")] = None,
    action: Annotated[str | None, Query(alias="action")] = None,
    user_id: Annotated[UUID | None, Query(alias="user_id")] = None,
    start_date: Annotated[datetime | None, Query(alias="start_date")] = None,
    end_date: Annotated[datetime | None, Query(alias="end_date")] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> ResponseEnvelope[list[AuditLogResponse]]:
    """List clinic-scoped audit logs with filtering and pagination."""

    logs = await service.list_logs(
        clinic.id,
        entity_type=entity_type,
        action=action,
        user_id=user_id,
        start_date=start_date,
        end_date=end_date,
        offset=offset,
        limit=limit,
        condition=visible_clause(can_see_screening),
    )
    items = [AuditLogResponse.model_validate(log) for log in logs]
    return ResponseEnvelope(
        data=items,
        meta={
            "total": len(logs) if len(logs) < limit else len(items) + offset,
            "offset": offset,
            "limit": limit,
        },
    )


@router.get("/audit", response_model=ResponseEnvelope[list[AuditLogResponse]])
async def list_audit(
    clinic: CurrentClinicDep,
    service: AuditLogServiceDep,
    can_see_screening: ScreeningRightDep,
    entity_type: Annotated[str | None, Query(alias="entity_type")] = None,
    action: Annotated[str | None, Query(alias="action")] = None,
    user_id: Annotated[UUID | None, Query(alias="user_id")] = None,
    start_date: Annotated[datetime | None, Query(alias="start_date")] = None,
    end_date: Annotated[datetime | None, Query(alias="end_date")] = None,
    search: Annotated[str | None, Query(alias="search")] = None,
    sort: Annotated[str | None, Query(max_length=30, description="created, action, entity")] = None,
    order: Annotated[Literal["asc", "desc"] | None, Query()] = None,
    view: Annotated[
        Literal["all", "key"],
        Query(description="key = only passwords, discounts, deletes, voids, downloads, exports, shared reports and access changes"),
    ] = "all",
    area: Annotated[
        AuditArea | None, Query(description="One part of the log, as in the What filter of the screen")
    ] = None,
    patient_id: Annotated[UUID | None, Query(description="Every row about this patient")] = None,
    include_opened: Annotated[
        bool, Query(description="false leaves out rows that only say a record was opened")
    ] = True,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> ResponseEnvelope[list[AuditLogResponse]]:
    """List clinic-scoped audit logs with pagination and optional text search."""

    session = service.audit_repository.session
    conditions = [visible_clause(can_see_screening)]
    if view == "key":
        conditions.append(await key_actions_clause(session, clinic.id))
    if area is not None:
        conditions.append(area_clause(area))
    if not include_opened and area != "opened":
        conditions.append(not_opened_clause())
    meta: dict[str, object] = {}
    if patient_id is not None:
        about_patient, meta["patient"] = await patient_clause(session, clinic, patient_id)
        conditions.append(about_patient)
    logs, total = await service.list_logs_paginated(
        clinic.id,
        entity_type=entity_type,
        action=action,
        user_id=user_id,
        start_date=start_date,
        end_date=end_date,
        search=search,
        sort=sort,
        order=order,
        offset=offset,
        limit=limit,
        condition=and_(*conditions),
    )
    contexts = await build_contexts(session, clinic, logs)
    items = [
        AuditLogResponse.model_validate(log).model_copy(update={"context": contexts.get(log.id)})
        for log in logs
    ]
    return ResponseEnvelope(
        data=items, meta={"total": total, "offset": offset, "limit": limit, **meta}
    )


# Before /audit/{id}, or "people" would be read as an id.
@router.get("/audit/people", response_model=ResponseEnvelope[list[AuditPerson]])
async def list_audit_people(
    clinic: CurrentClinicDep,
    service: AuditLogServiceDep,
    can_see_screening: ScreeningRightDep,
) -> ResponseEnvelope[list[AuditPerson]]:
    """Everybody who did something in this clinic, also those who have left."""

    people = await list_people(service.audit_repository.session, clinic.id, can_see_screening)
    return ResponseEnvelope(data=people, meta={"total": len(people)})


@router.get("/audit/{id}", response_model=ResponseEnvelope[AuditLogResponse])
async def get_audit(
    id: UUID,
    clinic: CurrentClinicDep,
    service: AuditLogServiceDep,
    can_see_screening: ScreeningRightDep,
) -> ResponseEnvelope[AuditLogResponse]:
    """Get a single clinic-scoped audit log by ID."""

    log = await service.get_log(clinic.id, id)
    if log is None or (log.action.startswith(SCREENING_PREFIX) and not can_see_screening):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Audit log not found"
        )

    return ResponseEnvelope(data=AuditLogResponse.model_validate(log))


@router.post("/audit/export", response_model=ResponseEnvelope[dict[str, bool]])
async def log_audit_export(
    payload: AuditExportRequest,
    clinic: CurrentClinicDep,
    user: AdminUserDep,
    service: AuditLogServiceDep,
) -> ResponseEnvelope[dict[str, bool]]:
    """Record metadata for a completed client-side export."""

    await log_event_safely(
        service.audit_repository.session,
        clinic.id,
        user.id,
        "export",
        payload.entity_type,
        details={"entity_type": payload.entity_type, "row_count": payload.row_count},
    )
    return ResponseEnvelope(data={"logged": True})
