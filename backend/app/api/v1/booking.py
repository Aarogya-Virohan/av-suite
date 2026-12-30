from __future__ import annotations

import httpx
import logging
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.client_ip import trusted_client_ip
from app.core.config import settings
from app.core.dependencies import (
    PermissionContextDep,
    get_async_session,
    get_current_clinic,
    require_capability,
)
from app.core.upload_limits import MAX_DOCUMENT_BYTES, payload_too_large, read_capped
from app.enums.appointment import AppointmentRequestStatus
from app.enums.document import DocumentCategory
from app.enums.permission import CapabilityScope
from app.models.clinic import Clinic
from app.repositories.appointment import AppointmentRepository
from app.repositories.booking import AppointmentRequestRepository
from app.repositories.clinic import ClinicRepository
from app.repositories.patient import PatientRepository

from app.schemas.booking import (
    AppointmentRequestApprovePayload,
    MAX_FORM_DOCUMENTS,
    PATIENT_FORM_CATEGORIES,
    AppointmentRequestCreate,
    AppointmentRequestDetail,
    AppointmentRequestResponse,
    AppointmentRequestUpdate,
    PublicClinicBrandingResponse,
    PublicSubmissionResponse,
    RequestDocumentView,
)
from app.services import booking_documents as files
from app.services.audit import log_event_safely
from app.services.booking_guard import enforce_form_clinic_limit, enforce_form_ip_limit
from app.services.document_access import RESTRICTED_LABEL, can_open
from app.services.download_names import attachment_disposition
from app.services.booking import (
    FORM_UNAVAILABLE,
    BookingChoiceError,
    BookingNotFoundError,
    BookingStorageError,
    BookingService,
    BookingValidationError,
)

from app.schemas.envelope import ResponseEnvelope

router = APIRouter()
logger = logging.getLogger(__name__)


async def verify_turnstile_token(token: str | None, client_ip: str | None) -> bool:
    """Verify Cloudflare Turnstile token if TURNSTILE_SECRET_KEY is configured."""
    if not settings.TURNSTILE_SECRET_KEY:
        return True
    if not token:
        return False
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                "https://challenges.cloudflare.com/turnstile/v0/siteverify",
                data={
                    "secret": settings.TURNSTILE_SECRET_KEY,
                    "response": token,
                    "remoteip": client_ip,
                },
            )
            data = resp.json()
            return bool(data.get("success", False))
    except Exception as e:
        logger.error(f"Cloudflare Turnstile verification failed with error: {e}")
        return False


async def get_booking_service(
    session: AsyncSession = Depends(get_async_session),
) -> BookingService:
    """Inject BookingService with session-bound repositories."""

    return BookingService(
        request_repository=AppointmentRequestRepository(session),
        appointment_repository=AppointmentRepository(session),
        patient_repository=PatientRepository(session),
        clinic_repository=ClinicRepository(session),
    )


BookingServiceDep = Annotated[BookingService, Depends(get_booking_service)]
CurrentClinicDep = Annotated[Clinic, Depends(get_current_clinic)]


# --- Public Unauthenticated Booking Endpoints ---


@router.get(
    "/booking/branding/{clinic_slug}",
    response_model=ResponseEnvelope[PublicClinicBrandingResponse],
)
async def get_public_clinic_branding(
    clinic_slug: str,
    service: BookingServiceDep,
) -> ResponseEnvelope[PublicClinicBrandingResponse]:
    """Public unauthenticated endpoint returning clinic branding details."""

    try:
        result = await service.get_clinic_branding(clinic_slug)
        return ResponseEnvelope(data=result)
    except BookingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


_MAX_FORM_BYTES = MAX_FORM_DOCUMENTS * MAX_DOCUMENT_BYTES + 256 * 1024
_MAX_DATA_BYTES = 64 * 1024
_TOO_MANY_FILES = f"You can add up to {MAX_FORM_DOCUMENTS} files."


def _bad_request(message: str, code: int = status.HTTP_400_BAD_REQUEST) -> HTTPException:
    return HTTPException(status_code=code, detail=message)


def _parse_form_data(raw: str | bytes) -> AppointmentRequestCreate:
    if len(raw) > _MAX_DATA_BYTES:
        raise payload_too_large("The form", _MAX_DATA_BYTES)
    try:
        return AppointmentRequestCreate.model_validate_json(raw)
    except ValidationError as exc:
        # The same 422 shape as any other body, without echoing what was typed.
        raise RequestValidationError(
            [
                {"type": e["type"], "loc": ("body", *e["loc"]), "msg": e["msg"]}
                for e in exc.errors(include_url=False, include_context=False, include_input=False)
            ]
        ) from exc


async def _read_submission(request: Request) -> tuple[AppointmentRequestCreate, list[files.FormFile]]:
    """A JSON body (no files), or multipart with `data` (the same JSON), `files`
    and one `categories` value per file, in the same order.

    The size is checked before anything is read, and this runs before the first
    database query, so a slow upload holds no connection."""

    declared = request.headers.get("content-length", "")
    if not declared.isdigit():
        raise _bad_request("Please send the form again.", status.HTTP_411_LENGTH_REQUIRED)
    if int(declared) > _MAX_FORM_BYTES:
        raise payload_too_large("The files together", MAX_FORM_DOCUMENTS * MAX_DOCUMENT_BYTES)

    if not request.headers.get("content-type", "").startswith("multipart/form-data"):
        if int(declared) > _MAX_DATA_BYTES:
            raise payload_too_large("The form", _MAX_DATA_BYTES)
        return _parse_form_data(await request.body()), []

    try:
        form = await request.form(max_files=MAX_FORM_DOCUMENTS, max_fields=MAX_FORM_DOCUMENTS + 2)
    except StarletteHTTPException as exc:
        raise _bad_request(_TOO_MANY_FILES) from exc
    try:
        data = form.get("data")
        if not isinstance(data, str):
            raise _bad_request("Please send the form again.")
        payload = _parse_form_data(data)
        uploads = [item for item in form.getlist("files") if isinstance(item, UploadFile)]
        categories = form.getlist("categories")
        if len(uploads) > MAX_FORM_DOCUMENTS:
            raise _bad_request(_TOO_MANY_FILES)
        if len(uploads) != len(categories):
            raise _bad_request("Please choose a type for every file.")
        allowed = {c.value: c for c in PATIENT_FORM_CATEGORIES}
        documents: list[files.FormFile] = []
        for upload, category in zip(uploads, categories):
            if category not in allowed:
                raise _bad_request("Please choose a type for every file.")
            content = await read_capped(upload, MAX_DOCUMENT_BYTES, "The file")
            if not content:
                raise _bad_request(files.EMPTY_FILE)
            kind = files.sniff(content)
            if kind is None:
                raise _bad_request(files.UNSUPPORTED_FILE, status.HTTP_415_UNSUPPORTED_MEDIA_TYPE)
            documents.append(
                files.FormFile(
                    data=content,
                    category=allowed[category],
                    filename=files.display_name(upload.filename),
                    file_type=kind[0],
                    extension=kind[1],
                )
            )
        return payload, documents
    finally:
        await form.close()


@router.post(
    "/booking/request",
    response_model=ResponseEnvelope[PublicSubmissionResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_public_appointment_request(
    service: BookingServiceDep,
    request: Request,
    clinic_slug: Annotated[str | None, Query(alias="clinic_slug", max_length=200)] = None,
    clinic_id: Annotated[UUID | None, Query(alias="clinic_id")] = None,
) -> ResponseEnvelope[PublicSubmissionResponse]:
    """Public patient form. A preferred date makes it a visit request; without
    one it asks the clinic to get in touch."""

    ip = trusted_client_ip(request)
    await enforce_form_ip_limit(ip)
    if clinic_slug is None and clinic_id is None:
        raise _bad_request("clinic_slug or clinic_id query parameter is required for public booking request.")

    payload, documents = await _read_submission(request)

    if settings.TURNSTILE_SECRET_KEY:
        if not await verify_turnstile_token(payload.turnstile_token, ip):
            raise _bad_request("Please complete the security check and try again.")

    try:
        clinic = await service.get_open_clinic(clinic_slug=clinic_slug, clinic_id=clinic_id)
    except BookingNotFoundError as exc:
        raise _bad_request(str(exc), status.HTTP_404_NOT_FOUND) from exc

    has_date = payload.preferred_date is not None
    if payload.website:
        # A script filled the hidden field: answer as usual and keep nothing.
        return ResponseEnvelope(
            data=PublicSubmissionResponse(id=uuid4(), clinic_id=clinic.id, has_preferred_date=has_date)
        )

    await enforce_form_clinic_limit(clinic.id)
    if documents and not clinic.is_documents_enabled:
        raise _bad_request(FORM_UNAVAILABLE)
    try:
        record = await service.create_request(clinic.id, payload, documents)
    except BookingStorageError as exc:
        raise _bad_request(str(exc), status.HTTP_503_SERVICE_UNAVAILABLE) from exc
    return ResponseEnvelope(
        data=PublicSubmissionResponse(id=record.id, clinic_id=record.clinic_id, has_preferred_date=has_date)
    )


@router.put(
    "/booking/{id}",
    response_model=ResponseEnvelope[AppointmentRequestResponse],
    dependencies=[Depends(require_capability("booking.edit"))],
)
async def update_booking_request(
    id: UUID,
    payload: AppointmentRequestUpdate,
    clinic: CurrentClinicDep,
    service: BookingServiceDep,
) -> ResponseEnvelope[AppointmentRequestResponse]:
    """Update an appointment request for the authenticated clinic."""

    try:
        req = await service.update_request(clinic.id, id, payload)
        return ResponseEnvelope(data=AppointmentRequestResponse.model_validate(req))
    except BookingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except BookingValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.delete(
    "/booking/{id}",
    response_model=ResponseEnvelope[dict[str, str]],
    dependencies=[Depends(require_capability("booking.delete"))],
)
async def delete_booking_request(
    id: UUID,
    clinic: CurrentClinicDep,
    service: BookingServiceDep,
) -> ResponseEnvelope[dict[str, str]]:
    """Delete an appointment request for the authenticated clinic."""

    try:
        await service.delete_request(clinic.id, id)
        return ResponseEnvelope(
            data={"message": "Appointment request deleted successfully."}
        )
    except BookingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except BookingStorageError as exc:
        raise _bad_request(str(exc), status.HTTP_503_SERVICE_UNAVAILABLE) from exc


# --- Authenticated Staff Appointment Request Queue Endpoints ---


@router.get(
    "/appointment-requests",
    response_model=ResponseEnvelope[list[AppointmentRequestResponse]],
    dependencies=[Depends(require_capability("booking.view"))],
)
async def list_appointment_requests(
    clinic: CurrentClinicDep,
    service: BookingServiceDep,
    status_filter: Annotated[
        AppointmentRequestStatus | None, Query(alias="status")
    ] = None,
    search: Annotated[str | None, Query(alias="search")] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> ResponseEnvelope[list[AppointmentRequestResponse]]:
    """Authenticated staff endpoint listing appointment requests for the clinic."""

    requests = await service.list_requests(
        clinic.id,
        status=status_filter,
        search=search,
        offset=offset,
        limit=limit,
    )
    total = await service.count_requests(clinic.id, status=status_filter, search=search)
    counts = await service.document_counts(clinic.id, [req.id for req in requests])
    items = [
        AppointmentRequestResponse.model_validate(req).model_copy(
            update={"document_count": counts.get(req.id, 0)}
        )
        for req in requests
    ]
    return ResponseEnvelope(
        data=items,
        meta={
            "total": total,
            "offset": offset,
            "limit": limit,
        },
    )


def _document_view(perm_ctx, document, may_open_documents: bool) -> RequestDocumentView:
    """The same rule as patient documents: without Clinical records, a clinical
    file shows no name, kind or size, only that it is there."""

    if not can_open(perm_ctx, document):
        return RequestDocumentView(
            id=document.id, created_at=document.created_at,
            restricted=True, can_open=False, label=RESTRICTED_LABEL,
        )
    return RequestDocumentView(
        id=document.id,
        created_at=document.created_at,
        can_open=may_open_documents,
        label=document.original_filename,
        category=document.category,
        file_type=document.file_type,
        file_size=document.file_size,
    )


def _may_open_documents(perm_ctx) -> bool:
    return perm_ctx.effective_scope("documents.view") != CapabilityScope.NONE


@router.get(
    "/appointment-requests/{id}",
    response_model=ResponseEnvelope[AppointmentRequestDetail],
    dependencies=[Depends(require_capability("booking.view"))],
)
async def get_appointment_request(
    id: UUID,
    clinic: CurrentClinicDep,
    service: BookingServiceDep,
    perm_ctx: PermissionContextDep,
) -> ResponseEnvelope[AppointmentRequestDetail]:
    """One request with its documents and the patients who share its number."""

    try:
        req = await service.get_request(clinic.id, id)
    except BookingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    documents = await service.request_documents(clinic.id, id)
    matches = await service.matching_patients(clinic.id, req)
    base = AppointmentRequestResponse.model_validate(req).model_dump()
    base["document_count"] = len(documents)
    return ResponseEnvelope(
        data=AppointmentRequestDetail(
            **base,
            documents=[_document_view(perm_ctx, d, _may_open_documents(perm_ctx)) for d in documents],
            matches=matches,
        )
    )


@router.get(
    "/appointment-requests/{id}/documents/{document_id}/download",
    dependencies=[Depends(require_capability("booking.view"))],
)
async def download_request_document(
    id: UUID,
    document_id: UUID,
    clinic: CurrentClinicDep,
    service: BookingServiceDep,
    perm_ctx: PermissionContextDep,
) -> Response:
    from app.core.storage import StorageUnavailableError

    documents = await service.request_documents(clinic.id, id)
    document = next((d for d in documents if d.id == document_id), None)
    if document is None:
        raise _bad_request("This document could not be found.", status.HTTP_404_NOT_FOUND)
    if not (_may_open_documents(perm_ctx) and can_open(perm_ctx, document)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "CLINICAL_DOCUMENT",
                "message": "This is a clinical document. A therapist or admin can open it.",
            },
        )
    try:
        content = await files.download(document.storage_key)
    except StorageUnavailableError as exc:
        raise _bad_request(
            "Document storage is temporarily unavailable.", status.HTTP_503_SERVICE_UNAVAILABLE
        ) from exc
    await log_event_safely(
        service.request_repository.session, clinic.id, perm_ctx.user.id,
        "download", "appointment_request", id, {"category": document.category},
    )
    extension = document.storage_key.rsplit(".", 1)[-1]
    return Response(
        content=content,
        media_type=document.file_type,
        headers={
            "Content-Disposition": attachment_disposition(
                files.label_for(document.original_filename, document.category), extension
            ),
            "Cache-Control": "no-store",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.post(
    "/appointment-requests/{id}/approve",
    response_model=ResponseEnvelope[dict[str, object]],
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_capability("booking.approve"))],
)
async def approve_appointment_request(
    id: UUID,
    payload: AppointmentRequestApprovePayload,
    clinic: CurrentClinicDep,
    service: BookingServiceDep,
    perm_ctx: PermissionContextDep,
) -> ResponseEnvelope[dict[str, object]]:
    """Add or link the chosen patient, then book the visit unless asked not to."""

    try:
        response = await service.approve_request(clinic.id, id, payload, user_id=perm_ctx.user.id)
        return ResponseEnvelope(data=response)
    except BookingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except BookingValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    except BookingChoiceError as exc:
        raise _bad_request(str(exc), status.HTTP_422_UNPROCESSABLE_ENTITY) from exc
    except BookingStorageError as exc:
        raise _bad_request(str(exc), status.HTTP_503_SERVICE_UNAVAILABLE) from exc


@router.post(
    "/appointment-requests/{id}/reject",
    response_model=ResponseEnvelope[AppointmentRequestResponse],
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_capability("booking.approve"))],
)
async def reject_appointment_request(
    id: UUID,
    clinic: CurrentClinicDep,
    service: BookingServiceDep,
    perm_ctx: PermissionContextDep,
    notes: Annotated[str | None, Query(alias="notes", max_length=500)] = None,
) -> ResponseEnvelope[AppointmentRequestResponse]:
    """Authenticated staff endpoint rejecting an appointment request."""

    try:
        rejected_req = await service.reject_request(clinic.id, id, notes=notes, user_id=perm_ctx.user.id)
        return ResponseEnvelope(
            data=AppointmentRequestResponse.model_validate(rejected_req)
        )
    except BookingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except BookingValidationError as exc:
        raise _bad_request(str(exc)) from exc
    except BookingStorageError as exc:
        raise _bad_request(str(exc), status.HTTP_503_SERVICE_UNAVAILABLE) from exc
