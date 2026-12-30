from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import (
    PermissionContextDep,
    get_async_session,
    get_current_clinic,
    get_current_user,
    require_capability,
)
from app.enums.permission import CapabilityScope
from app.enums.user import UserRole
from app.models.clinic import Clinic
from app.models.treatment import SoapAssessment
from app.models.user import User
from app.repositories.appointment import AppointmentRepository
from app.repositories.patient import PatientRepository
from app.repositories.treatment import SoapAssessmentRepository
from app.repositories.user import UserRepository
from app.services.audit import log_event_safely
from app.schemas.treatment import (
    SoapAssessmentCreate,
    SoapAssessmentListResponse,
    SoapAssessmentResponse,
    SoapAssessmentUpdate,
)
from app.services.treatment import (
    ChangedElsewhereError,
    NotAuthorError,
    SoapAssessmentService,
    TreatmentNotFoundError,
    TreatmentValidationError,
    finished_by,
)

router = APIRouter()


async def get_assessment_service(
    session: AsyncSession = Depends(get_async_session),
) -> SoapAssessmentService:
    """Inject SoapAssessmentService bound to active session."""

    return SoapAssessmentService(
        repository=SoapAssessmentRepository(session),
        patient_repository=PatientRepository(session),
        appointment_repository=AppointmentRepository(session),
        user_repository=UserRepository(session),
    )


AssessmentServiceDep = Annotated[SoapAssessmentService, Depends(get_assessment_service)]
CurrentClinicDep = Annotated[Clinic, Depends(get_current_clinic)]
CurrentUserDep = Annotated[User, Depends(get_current_user)]


async def _present(
    service: SoapAssessmentService, clinic: Clinic, notes: Sequence[SoapAssessment]
) -> list[SoapAssessmentResponse]:
    """The notes with the names of their author and of who finished them."""

    ids = [i for n in notes for i in (n.therapist_id, finished_by(n))]
    people = await service.repository.people(ids, clinic_id=clinic.id)
    nobody = (None, False)
    shown = []
    for note in notes:
        name, works_here = people.get(note.therapist_id, nobody)
        shown.append(
            SoapAssessmentResponse.model_validate(note).model_copy(update={
                "author_name": name or None,
                "author_works_here": works_here,
                "finished_by_name": people.get(finished_by(note), nobody)[0] or None,
            })
        )
    return shown


@router.post(
    "", response_model=SoapAssessmentResponse, status_code=status.HTTP_201_CREATED
)
async def create_soap_assessment(
    payload: SoapAssessmentCreate,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: AssessmentServiceDep,
    scope: CapabilityScope = Depends(require_capability("assessments.create")),
) -> SoapAssessmentResponse:
    """Create a new SOAP assessment for the authenticated clinic."""

    try:
        assessment = await service.create_assessment(clinic.id, payload, author_id=user.id)
        # Ids and flags only. Never diagnosis, form answers or any note text.
        await log_event_safely(
            service.repository.session, clinic.id, user.id, "create", "soap_assessment", assessment.id,
            {"patient_id": str(assessment.patient_id), "specialty": assessment.specialty,
             "is_reassessment": assessment.is_reassessment, "finalized": assessment.finalized},
        )
        return (await _present(service, clinic, [assessment]))[0]
    except TreatmentValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc


@router.get("", response_model=SoapAssessmentListResponse)
async def list_soap_assessments(
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: AssessmentServiceDep,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    patient_id: Annotated[UUID | None, Query(alias="patient_id")] = None,
    appointment_id: Annotated[UUID | None, Query(alias="appointment_id")] = None,
    therapist_id: Annotated[UUID | None, Query(alias="therapist_id")] = None,
    specialty: Annotated[str | None, Query()] = None,
    is_reassessment: Annotated[bool | None, Query()] = None,
    scope: CapabilityScope = Depends(require_capability("assessments.view")),
) -> SoapAssessmentListResponse:
    """List SOAP assessments for the authenticated clinic with optional filtering."""

    # Enforce OWN scope: therapist can only see their own assessments
    effective_therapist_id = therapist_id
    if scope == CapabilityScope.OWN:
        effective_therapist_id = user.id

    assessments = await service.list_assessments(
        clinic.id,
        patient_id=patient_id,
        appointment_id=appointment_id,
        therapist_id=effective_therapist_id,
        specialty=specialty,
        is_reassessment=is_reassessment,
        offset=offset,
        limit=limit,
    )

    items = await _present(service, clinic, assessments)
    total = await service.repository.count_assessments(
        clinic_id=clinic.id, patient_id=patient_id, appointment_id=appointment_id,
        therapist_id=effective_therapist_id, specialty=specialty,
        is_reassessment=is_reassessment,
    )
    return SoapAssessmentListResponse(
        items=items,
        total=total,
        offset=offset,
        limit=limit,
    )


@router.get("/{id}", response_model=SoapAssessmentResponse)
async def get_soap_assessment(
    id: UUID,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: AssessmentServiceDep,
    scope: CapabilityScope = Depends(require_capability("assessments.view")),
) -> SoapAssessmentResponse:
    """Retrieve a SOAP assessment by ID for the authenticated clinic."""

    try:
        assessment = await service.get_assessment(clinic.id, id)
        # Enforce OWN scope: therapist can only access their own assessments
        if scope == CapabilityScope.OWN and assessment.therapist_id != user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only access your own assessments.",
            )
        return (await _present(service, clinic, [assessment]))[0]
    except TreatmentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


@router.patch("/{id}", response_model=SoapAssessmentResponse)
async def update_soap_assessment(
    id: UUID,
    payload: SoapAssessmentUpdate,
    clinic: CurrentClinicDep,
    user: CurrentUserDep,
    service: AssessmentServiceDep,
    perm_ctx: PermissionContextDep,
    scope: CapabilityScope = Depends(require_capability("assessments.edit")),
) -> SoapAssessmentResponse:
    """Update a SOAP assessment for the authenticated clinic."""

    try:
        assessment = await service.get_assessment(clinic.id, id)
        # Enforce OWN scope: therapist can only edit their own assessments
        if scope == CapabilityScope.OWN and assessment.therapist_id != user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only edit your own assessments.",
            )
        was_finalized = assessment.finalized
        assessment = await service.update_assessment(
            clinic.id, id, payload,
            user_id=user.id, is_admin=perm_ctx.membership.role == UserRole.ADMIN,
        )
        # Field names (and the finalized flag) only, never the text itself.
        await log_event_safely(
            service.repository.session, clinic.id, user.id, "update", "soap_assessment", assessment.id,
            {"patient_id": str(assessment.patient_id),
             "fields": sorted(payload.model_dump(exclude_unset=True, exclude={"therapist_id", "expected_updated_at"})),
             "finalized": [was_finalized, assessment.finalized]},
        )
        return (await _present(service, clinic, [assessment]))[0]
    except TreatmentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except TreatmentValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    except NotAuthorError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "NOT_THE_AUTHOR", "message": str(exc)},
        ) from exc
    except ChangedElsewhereError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "CHANGED_ELSEWHERE",
                "message": "Someone else changed this in the meantime. Reload to see the new version.",
            },
        ) from exc
