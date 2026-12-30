from __future__ import annotations

from typing import Annotated
from uuid import UUID

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status, UploadFile, File, Form
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import (
    PermissionContext,
    PermissionContextDep,
    get_async_session,
    get_current_clinic,
    get_current_user,
    require_capability,
)
from app.enums.document import DocumentCategory
from app.enums.permission import CapabilityScope
from app.enums.user import UserRole
from app.models.clinic import Clinic
from app.models.user import User
from app.repositories.document import PatientDocumentRepository
from app.repositories.patient import PatientRepository
from app.repositories.treatment import TreatmentSessionRepository
from app.schemas.document import (
    PatientDocumentCreate,
    PatientDocumentListResponse,
    PatientDocumentResponse,
    PatientDocumentUpdate,
)
from app.services.document import (
    DocumentNotFoundError,
    DocumentService,
    DocumentValidationError,
)
from app.core.upload_limits import MAX_DOCUMENT_BYTES, read_capped, reject_oversized_request
from app.services.audit import log_event_safely
from app.services.document_access import (
    can_open,
    can_remove,
    has_clinical_records,
    is_clinical,
    present,
    uploader_names,
)
from app.services.download_names import attachment_disposition


def check_documents_enabled(clinic: Clinic = Depends(get_current_clinic)) -> None:
    if not clinic.is_documents_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Documents are not switched on for this clinic.",
        )


router = APIRouter(dependencies=[Depends(check_documents_enabled)])


async def get_document_service(
    session: AsyncSession = Depends(get_async_session),
) -> DocumentService:
    """Inject DocumentService with session-bound repositories."""

    return DocumentService(
        document_repository=PatientDocumentRepository(session),
        patient_repository=PatientRepository(session),
        treatment_repository=TreatmentSessionRepository(session),
    )


DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]
CurrentClinicDep = Annotated[Clinic, Depends(get_current_clinic)]
CurrentUserDep = Annotated[User, Depends(get_current_user)]

_CLINICAL_DOCUMENT = {
    "code": "CLINICAL_DOCUMENT",
    "message": "This is a clinical document. A therapist or admin can open it.",
}
_CANNOT_REMOVE = {
    "code": "DOCUMENT_REMOVE_NOT_ALLOWED",
    "message": "You can remove your own upload within 24 hours. Ask your admin to remove this one.",
}
_USE_UPLOAD = {
    "code": "USE_FILE_UPLOAD",
    "message": "Please add the document by uploading the file.",
}


async def _present_one(service: DocumentService, perm_ctx: PermissionContext, document) -> PatientDocumentResponse:
    names = await uploader_names(service.document_repository.session, [document.uploaded_by])
    return present(perm_ctx, document, names)


async def _present_list(
    service: DocumentService,
    perm_ctx: PermissionContext,
    clinic_id: UUID,
    *,
    patient_id: UUID | None,
    treatment_id: UUID | None,
    category: DocumentCategory | None,
    offset: int,
    limit: int,
) -> PatientDocumentListResponse:
    # Filtering by a clinical kind (or by treatment) would tell a viewer without
    # Clinical records what a restricted document is.
    clinical = has_clinical_records(perm_ctx)
    if not clinical and ((category is not None and is_clinical(category)) or treatment_id is not None):
        return PatientDocumentListResponse(items=[], total=0, offset=offset, limit=limit)
    documents = await service.list_documents(
        clinic_id, patient_id=patient_id, treatment_id=treatment_id,
        category=category, offset=offset, limit=limit,
    )
    total = await service.document_repository.count_documents(
        clinic_id=clinic_id, patient_id=patient_id, treatment_id=treatment_id, category=category
    )
    names = await uploader_names(service.document_repository.session, [d.uploaded_by for d in documents])
    return PatientDocumentListResponse(
        items=[present(perm_ctx, d, names) for d in documents],
        total=total, offset=offset, limit=limit,
    )


# --- Patient Document Endpoints ---


@router.post(
    "/patients/{patient_id}/documents",
    response_model=PatientDocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_patient_document(
    request: Request,
    patient_id: UUID,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: DocumentServiceDep,
    label: Annotated[str, Form(min_length=1, max_length=255)],
    category: Annotated[DocumentCategory, Form()],
    notes: Annotated[str | None, Form(max_length=2000)] = None,
    treatment_id: Annotated[UUID | None, Form()] = None,
    file: UploadFile = File(...),
    scope: CapabilityScope = Depends(require_capability("documents.upload")),
    *,
    perm_ctx: PermissionContextDep,
) -> PatientDocumentResponse:
    """Upload and register a document for a specific patient."""

    # Checked before the file is stored, so a refused label leaves no file behind.
    label = label.strip()
    if not label:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Document label is required"
        )
    try:
        from app.core.storage import StorageUnavailableError, storage_client
        import uuid

        reject_oversized_request(request, MAX_DOCUMENT_BYTES, "The file")
        file_bytes = await read_capped(file, MAX_DOCUMENT_BYTES, "The file")
        file_ext = (
            file.filename.split(".")[-1]
            if file.filename and "." in file.filename
            else "bin"
        )
        path = f"{clinic.id}/{patient_id}/{uuid.uuid4()}.{file_ext}"

        # Blocking Supabase client: run it in a thread, not on the event loop.
        await asyncio.to_thread(
            storage_client.upload_file,
            path, file_bytes, file.content_type or "application/octet-stream",
        )

        payload = PatientDocumentCreate(
            patient_id=patient_id,
            label=label,
            category=category,
            notes=notes,
            treatment_id=treatment_id,
            file_url=path,
            file_type=file.content_type or "application/octet-stream",
            file_size=len(file_bytes),
            uploaded_by=user.id,
        )

        document = await service.create_document(clinic.id, payload)
        # Ids, category and size only: never the label, notes or file content.
        await log_event_safely(
            service.document_repository.session, clinic.id, user.id,
            "upload", "document", document.id,
            {
                "patient_id": str(patient_id),
                "category": category.value,
                "file_type": payload.file_type,
                "file_size": payload.file_size,
            },
        )
        return await _present_one(service, perm_ctx, document)
    except DocumentValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    except StorageUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document storage is temporarily unavailable.",
        ) from exc


@router.post(
    "/documents",
    response_model=PatientDocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_document(
    payload: PatientDocumentCreate,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: DocumentServiceDep,
    perm_ctx: PermissionContextDep,
    scope: CapabilityScope = Depends(require_capability("documents.upload")),
) -> PatientDocumentResponse:
    """Register document metadata."""

    # A registered path is later served by download, so it must never point at
    # somebody else's file: front desk uploads the file itself, and a stored
    # path has to sit under this clinic and patient.
    if perm_ctx.membership.role == UserRole.FRONT_DESK:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=_USE_UPLOAD)
    own_folder = f"{clinic.id}/{payload.patient_id}/"
    if not payload.file_url.startswith("http") and (
        not payload.file_url.startswith(own_folder) or ".." in payload.file_url
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=_USE_UPLOAD)
    payload = payload.model_copy(update={"uploaded_by": user.id})

    try:
        document = await service.create_document(clinic.id, payload)
        await log_event_safely(
            service.document_repository.session, clinic.id, user.id,
            "upload", "document", document.id,
            {
                "patient_id": str(payload.patient_id),
                "category": payload.category.value,
                "file_type": payload.file_type,
                "file_size": payload.file_size,
            },
        )
        return await _present_one(service, perm_ctx, document)
    except DocumentValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.get(
    "/patients/{patient_id}/documents",
    response_model=PatientDocumentListResponse,
)
async def list_patient_documents_by_patient(
    patient_id: UUID,
    clinic: CurrentClinicDep,
    service: DocumentServiceDep,
    treatment_id: Annotated[UUID | None, Query(alias="treatment_id")] = None,
    category: Annotated[DocumentCategory | None, Query(alias="category")] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    scope: CapabilityScope = Depends(require_capability("documents.view")),
    *,
    perm_ctx: PermissionContextDep,
) -> PatientDocumentListResponse:
    """List documents for a specific patient with optional filtering."""

    return await _present_list(
        service, perm_ctx, clinic.id, patient_id=patient_id, treatment_id=treatment_id,
        category=category, offset=offset, limit=limit,
    )


@router.get("/documents", response_model=PatientDocumentListResponse)
async def list_documents(
    clinic: CurrentClinicDep,
    service: DocumentServiceDep,
    patient_id: Annotated[UUID | None, Query(alias="patient_id")] = None,
    treatment_id: Annotated[UUID | None, Query(alias="treatment_id")] = None,
    category: Annotated[DocumentCategory | None, Query(alias="category")] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    scope: CapabilityScope = Depends(require_capability("documents.view")),
    *,
    perm_ctx: PermissionContextDep,
) -> PatientDocumentListResponse:
    """List documents for the authenticated clinic with optional filtering."""

    return await _present_list(
        service, perm_ctx, clinic.id, patient_id=patient_id, treatment_id=treatment_id,
        category=category, offset=offset, limit=limit,
    )


@router.get("/documents/{id}", response_model=PatientDocumentResponse)
async def get_document(
    id: UUID,
    clinic: CurrentClinicDep,
    service: DocumentServiceDep,
    scope: CapabilityScope = Depends(require_capability("documents.view")),
    *,
    perm_ctx: PermissionContextDep,
) -> PatientDocumentResponse:
    """Retrieve document metadata by ID."""

    try:
        document = await service.get_document(clinic.id, id)
        return await _present_one(service, perm_ctx, document)
    except DocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


@router.get("/documents/{id}/download")
async def download_document(
    id: UUID,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: DocumentServiceDep,
    scope: CapabilityScope = Depends(require_capability("documents.view")),
    *,
    perm_ctx: PermissionContextDep,
) -> Response:
    """Download or retrieve private document location (authenticated, clinic-scoped)."""

    from app.core.storage import StorageUnavailableError

    try:
        document = await service.get_document(clinic.id, id)
        if not can_open(perm_ctx, document):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=_CLINICAL_DOCUMENT)

        # Determine URL
        if document.file_url.startswith("http"):
            url = document.file_url
            headers = {"Location": url}
            await log_event_safely(
                service.document_repository.session, clinic.id, user.id,
                "download", "document", document.id,
            )
            return Response(
                status_code=status.HTTP_307_TEMPORARY_REDIRECT, headers=headers
            )
        else:
            from app.core.storage import storage_client

            file_bytes = await asyncio.to_thread(storage_client.download_file, document.file_url)

            await log_event_safely(
                service.document_repository.session, clinic.id, user.id,
                "download", "document", document.id,
            )

            headers = {
                "Content-Disposition": attachment_disposition(
                    document.label, document.file_url.rsplit(".", 1)[-1] if "." in document.file_url else None
                ),
                "Cache-Control": "no-store",
                "Access-Control-Expose-Headers": "Content-Disposition",
            }
            return Response(
                content=file_bytes,
                media_type=document.file_type or "application/octet-stream",
                headers=headers,
            )
    except DocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except StorageUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document storage is temporarily unavailable.",
        ) from exc


@router.patch("/documents/{id}", response_model=PatientDocumentResponse)
async def update_document(
    id: UUID,
    payload: PatientDocumentUpdate,
    clinic: CurrentClinicDep,
    service: DocumentServiceDep,
    scope: CapabilityScope = Depends(require_capability("documents.edit")),
    *,
    perm_ctx: PermissionContextDep,
) -> PatientDocumentResponse:
    """Update document metadata."""

    try:
        current = await service.get_document(clinic.id, id)
        if not can_open(perm_ctx, current):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=_CLINICAL_DOCUMENT)
        document = await service.update_document(clinic.id, id, payload)
        return await _present_one(service, perm_ctx, document)
    except DocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except DocumentValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.delete(
    "/documents/{id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None
)
async def delete_document(
    id: UUID,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: DocumentServiceDep,
    scope: CapabilityScope = Depends(require_capability("documents.view")),
    *,
    perm_ctx: PermissionContextDep,
) -> None:
    """Remove a patient document (rule 6, see services/document_access.py)."""

    try:
        document = await service.get_document(clinic.id, id)
        if not can_remove(perm_ctx, document):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=_CANNOT_REMOVE)
        details = {
            "patient_id": str(document.patient_id),
            "category": getattr(document.category, "value", str(document.category)),
        }
        await service.delete_document(clinic.id, id, deleted_by=user.id)
        await log_event_safely(
            service.document_repository.session, clinic.id, user.id,
            "delete", "document", id, details,
        )
    except DocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
