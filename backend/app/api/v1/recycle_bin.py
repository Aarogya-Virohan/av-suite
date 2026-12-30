from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from app.core.dependencies import PermissionContextDep, require_capability

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_async_session, get_current_clinic
from app.models.clinic import Clinic
from app.repositories.appointment import AppointmentRepository
from app.repositories.billing import InvoiceRepository
from app.repositories.document import PatientDocumentRepository
from app.repositories.lead import LeadRepository
from app.repositories.patient import PatientRepository
from app.schemas.recycle_bin import (
    RecycleBinListResponse,
    RecycleBinRestoreResponse,
)
from app.services.document_access import has_clinical_records
from app.services.recycle_bin import (
    RecycleBinError,
    RecycleBinNotFoundError,
    RecycleBinService,
)

router = APIRouter()


async def get_recycle_bin_service(
    session: AsyncSession = Depends(get_async_session),
) -> RecycleBinService:
    """Inject RecycleBinService bound to async session."""

    return RecycleBinService(
        patient_repository=PatientRepository(session),
        lead_repository=LeadRepository(session),
        appointment_repository=AppointmentRepository(session),
        invoice_repository=InvoiceRepository(session),
        document_repository=PatientDocumentRepository(session),
    )


RecycleBinServiceDep = Annotated[RecycleBinService, Depends(get_recycle_bin_service)]
CurrentClinicDep = Annotated[Clinic, Depends(get_current_clinic)]


@router.get("/recycle-bin", response_model=RecycleBinListResponse)
async def list_recycle_bin_items(
    clinic: CurrentClinicDep,
    service: RecycleBinServiceDep,
    _: None = Depends(require_capability("recyclebin.view")),
    resource_type: Annotated[str | None, Query(alias="resource_type")] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int | None, Query(ge=1, le=500)] = None,
    *,
    perm_ctx: PermissionContextDep,
) -> RecycleBinListResponse:
    """List soft-deleted resources for the authenticated clinic."""

    try:
        items = await service.list_deleted(
            clinic.id,
            resource_type=resource_type,
            show_clinical=has_clinical_records(perm_ctx),
            offset=offset,
            limit=limit,
        )
        total = await service.count_deleted(clinic.id, resource_type=resource_type)
        return RecycleBinListResponse(items=items, total=total)
    except RecycleBinError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.post(
    "/recycle-bin/{resource}/{id}/restore", response_model=RecycleBinRestoreResponse
)
async def restore_recycle_bin_item(
    resource: str,
    id: UUID,
    clinic: CurrentClinicDep,
    service: RecycleBinServiceDep,
    _: None = Depends(require_capability("recyclebin.restore")),
) -> RecycleBinRestoreResponse:
    """Restore a soft-deleted resource belonging to the authenticated clinic."""

    try:
        return await service.restore_resource(clinic.id, resource, id)
    except RecycleBinNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except RecycleBinError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
