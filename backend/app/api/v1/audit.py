from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from app.core.dependencies import require_capability

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_async_session, get_current_clinic, require_admin
from app.models.clinic import Clinic
from app.repositories.audit import AuditLogRepository
from app.schemas.audit import AuditExportRequest, AuditLogResponse
from app.services.audit import AuditLogService
from app.schemas.envelope import ResponseEnvelope
from app.services.audit import log_event_safely
from app.services.audit_views import build_contexts, key_actions_clause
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


@router.get("/audit-logs", response_model=ResponseEnvelope[list[AuditLogResponse]])
async def list_audit_logs(
    clinic: CurrentClinicDep,
    service: AuditLogServiceDep,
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
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> ResponseEnvelope[list[AuditLogResponse]]:
    """List clinic-scoped audit logs with pagination and optional text search."""

    session = service.audit_repository.session
    condition = await key_actions_clause(session, clinic.id) if view == "key" else None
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
        condition=condition,
    )
    contexts = await build_contexts(session, clinic, logs)
    items = [
        AuditLogResponse.model_validate(log).model_copy(update={"context": contexts.get(log.id)})
        for log in logs
    ]
    return ResponseEnvelope(
        data=items, meta={"total": total, "offset": offset, "limit": limit}
    )


@router.get("/audit/{id}", response_model=ResponseEnvelope[AuditLogResponse])
async def get_audit(
    id: UUID,
    clinic: CurrentClinicDep,
    service: AuditLogServiceDep,
) -> ResponseEnvelope[AuditLogResponse]:
    """Get a single clinic-scoped audit log by ID."""

    log = await service.get_log(clinic.id, id)
    if log is None:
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
