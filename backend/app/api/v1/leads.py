from __future__ import annotations

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import (
    get_async_session,
    get_current_clinic,
    get_current_user,
    require_capability,
)
from app.enums.permission import CapabilityScope
from app.enums.lead import LeadStage
from app.enums.user import UserRole
from app.models.clinic import Clinic
from app.models.user import User
from app.repositories.lead import LeadRepository
from app.repositories.patient import PatientRepository
from app.repositories.user import UserRepository
from app.schemas.lead import (
    LeadConvertRequest,
    LeadConvertResponse,
    LeadCreate,
    LeadExportLog,
    LeadListResponse,
    LeadResponse,
    LeadUpdate,
)
from app.services.audit import changed_fields, log_event_safely, serialize_audit_value

from app.services.lead import (
    LeadAlreadyConvertedError,
    LeadChangedElsewhereError,
    LeadNotFoundError,
    LeadPayloadValidationError,
    LeadService,
    LeadValidationError,
)

router = APIRouter()


async def get_lead_service(
    session: AsyncSession = Depends(get_async_session),
) -> LeadService:
    """Inject LeadService with session-bound repositories."""

    return LeadService(
        lead_repository=LeadRepository(session),
        patient_repository=PatientRepository(session),
        user_repository=UserRepository(session),
    )


LeadServiceDep = Annotated[LeadService, Depends(get_lead_service)]
CurrentClinicDep = Annotated[Clinic, Depends(get_current_clinic)]
CurrentUserDep = Annotated[User, Depends(get_current_user)]


# --- Lead Endpoints ---


@router.post("", response_model=LeadResponse, status_code=status.HTTP_201_CREATED)
async def create_lead(
    payload: LeadCreate,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: LeadServiceDep,
    scope: CapabilityScope = Depends(require_capability("leads.create")),
) -> LeadResponse:
    """Create a new sales lead for the authenticated clinic."""

    # Auto-fill assigned_to from the authenticated user when not provided
    if payload.assigned_to is None:
        payload.assigned_to = user.id

    try:
        lead = await service.create_lead(clinic.id, payload)
        await log_event_safely(service.lead_repository.session, clinic.id, user.id, "create", "lead", lead.id,
                               {"stage": lead.stage.value if lead.stage else None})
        return LeadResponse.model_validate(lead)
    except LeadPayloadValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except LeadValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.get("", response_model=LeadListResponse)
async def list_leads(
    clinic: CurrentClinicDep,
    service: LeadServiceDep,
    scope: CapabilityScope = Depends(require_capability("leads.view")),
    stage: Annotated[LeadStage | None, Query(alias="stage")] = None,
    assigned_to: Annotated[UUID | None, Query(alias="assigned_to")] = None,
    source: Annotated[str | None, Query(alias="source")] = None,
    search: Annotated[str | None, Query(alias="search")] = None,
    start_date: Annotated[date | None, Query(description="Created on or after (India day)")] = None,
    end_date: Annotated[date | None, Query(description="Created on or before (India day)")] = None,
    sort: Annotated[str | None, Query(max_length=30, description="created, modified, name, stage, source, assignee")] = None,
    order: Annotated[Literal["asc", "desc"] | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> LeadListResponse:
    """List leads for the authenticated clinic with stage, assignee, source, and search filters."""

    leads = await service.list_leads(
        clinic.id,
        stage=stage,
        assigned_to=assigned_to,
        source=source,
        search=search,
        start_date=start_date,
        end_date=end_date,
        sort=sort,
        order=order,
        offset=offset,
        limit=limit,
    )
    items = [LeadResponse.model_validate(ld) for ld in leads]
    total = await service.lead_repository.count_leads(
        clinic_id=clinic.id, stage=stage, assigned_to=assigned_to, source=source, search=search,
        start_date=start_date, end_date=end_date,
    )
    return LeadListResponse(items=items, total=total, offset=offset, limit=limit)


@router.post("/export-log", response_model=dict[str, bool])
async def log_lead_export(
    payload: LeadExportLog,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: LeadServiceDep,
    scope: CapabilityScope = Depends(require_capability("leads.export")),
) -> dict[str, bool]:
    """Record in the clinic audit log that leads were downloaded as CSV."""

    filters = payload.model_dump(mode="json", exclude={"row_count"}, exclude_none=True)
    search = filters.pop("search", "").strip()
    if search:
        filters = {"search": search, **filters}
    await log_event_safely(
        service.lead_repository.session,
        clinic.id,
        user.id,
        "export",
        "lead",
        details={"row_count": payload.row_count, "filters": filters},
    )
    return {"logged": True}


@router.get("/{id}", response_model=LeadResponse)
async def get_lead(
    id: UUID,
    clinic: CurrentClinicDep,
    service: LeadServiceDep,
    scope: CapabilityScope = Depends(require_capability("leads.view")),
) -> LeadResponse:
    """Retrieve details for a single lead by ID."""

    try:
        lead = await service.get_lead(clinic.id, id)
        return LeadResponse.model_validate(lead)
    except LeadNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


@router.patch("/{id}", response_model=LeadResponse)
async def update_lead(
    id: UUID,
    payload: LeadUpdate,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: LeadServiceDep,
    scope: CapabilityScope = Depends(require_capability("leads.edit")),
) -> LeadResponse:
    """Update lead stage, assignment, notes, or contact info."""

    try:
        previous = await service.get_lead(clinic.id, id, lock=True)
        lead_fields = (
            "name", "phone", "email", "source", "stage", "assigned_to",
            "notes", "lost_reason", "lost_remark",
        )
        before = {key: getattr(previous, key) for key in lead_fields}
        old_stage = previous.stage
        lead = await service.update_lead(clinic.id, id, payload)
        after = {key: getattr(lead, key) for key in before}
        details = {
            "lost_reason": serialize_audit_value(lead.lost_reason),
            "changes": changed_fields(before, after),
        }

        if old_stage != lead.stage:
            details.update({
                "old_stage": old_stage.value,
                "new_stage": lead.stage.value,
            })
        await log_event_safely(service.lead_repository.session, clinic.id, user.id, "update", "lead", lead.id, details)
        return LeadResponse.model_validate(lead)
    except LeadNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except LeadChangedElsewhereError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail={"code": exc.code, "message": exc.message}
        ) from exc
    except LeadPayloadValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except LeadValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.post(
    "/{id}/convert", response_model=LeadConvertResponse, status_code=status.HTTP_200_OK
)
async def convert_lead(
    id: UUID,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: LeadServiceDep,
    payload: LeadConvertRequest,
    scope: CapabilityScope = Depends(require_capability("leads.convert")),
) -> LeadConvertResponse:
    """Convert a lead into an active patient record. The body carries the
    patient's age or date of birth (one of them is required) and, optionally,
    the first and last name when they differ from the lead's name."""

    try:
        updated_lead, patient = await service.convert_lead_to_patient(
            clinic.id,
            id,
            age=payload.age,
            date_of_birth=payload.date_of_birth,
            first_name=payload.first_name,
            last_name=payload.last_name,
        )
        await log_event_safely(service.lead_repository.session, clinic.id, user.id, "convert", "lead", id,
                               {"patient_id": str(patient.id)})
        return LeadConvertResponse(
            lead=LeadResponse.model_validate(updated_lead),
            patient_id=patient.id,
        )
    except LeadNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except LeadAlreadyConvertedError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": exc.code,
                "message": str(exc),
                "patient_id": str(exc.patient_id) if exc.patient_id else None,
            },
        ) from exc
    except LeadValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
async def delete_lead(
    id: UUID,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: LeadServiceDep,
    scope: CapabilityScope = Depends(require_capability("leads.delete")),
) -> None:
    """Delete a lead record for the clinic."""

    try:
        await service.delete_lead(clinic.id, id, deleted_by=user.id)
        await log_event_safely(service.lead_repository.session, clinic.id, user.id, "delete", "lead", id)
    except LeadNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
