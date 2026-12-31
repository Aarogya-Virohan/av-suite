from __future__ import annotations

from datetime import date, timezone
from typing import Any
from uuid import UUID

from app.models.treatment import SoapAssessment, TreatmentSession
from app.repositories.appointment import AppointmentRepository
from app.repositories.patient import PatientRepository
from app.repositories.treatment import SoapAssessmentRepository, TreatmentSessionRepository
from app.repositories.user import UserRepository
from app.schemas.treatment import (
    SoapAssessmentCreate,
    SoapAssessmentUpdate,
    TreatmentSessionCreate,
    TreatmentSessionUpdate,
)


# Shown to clinic staff as they are: no ids.
PATIENT_GONE = "This patient is no longer in your patient list. Nothing was saved."
THERAPIST_GONE = "This therapist is not in your clinic. Nothing was saved."
VISIT_GONE = "This visit was not found. Nothing was saved."


class TreatmentValidationError(Exception):
    """Raised when validation fails for treatment or assessment operations."""


class NotAuthorError(Exception):
    """Raised when somebody else than the author changes a draft."""


class ChangedElsewhereError(Exception):
    """Raised when the note was saved elsewhere after this page read it."""


# Key of soap_assessments.form_data that only the server writes: the admin who
# finished the note of an author who left.
FINISHED_BY = "finished_by"


def _without_server_keys(form_data: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in form_data.items() if k != FINISHED_BY}


def _already_stored(assessment: SoapAssessment, payload: SoapAssessmentUpdate) -> bool:
    """The same save sent again (its first answer was lost): nothing is left to do."""

    sent = payload.model_dump(exclude_unset=True, exclude={"therapist_id", "expected_updated_at"})
    if sent.get("form_data") is not None:
        sent["form_data"] = _without_server_keys(sent["form_data"])
    stored = {key: getattr(assessment, key) for key in sent}
    if stored.get("form_data") is not None:
        stored["form_data"] = _without_server_keys(stored["form_data"])
    return bool(sent) and sent == stored


def finished_by(assessment: SoapAssessment) -> UUID | None:
    """The admin who finished the note for its author, if any."""

    try:
        return UUID(str((assessment.form_data or {})[FINISHED_BY]))
    except (KeyError, TypeError, ValueError):
        return None


class TreatmentNotFoundError(Exception):
    """Raised when a treatment session or assessment record is not found."""


class TreatmentSessionService:
    """Service managing treatment session operations and clinic validation."""

    repository: TreatmentSessionRepository
    patient_repository: PatientRepository
    appointment_repository: AppointmentRepository
    user_repository: UserRepository

    def __init__(
        self,
        repository: TreatmentSessionRepository,
        patient_repository: PatientRepository,
        appointment_repository: AppointmentRepository,
        user_repository: UserRepository,
    ) -> None:
        """Inject repository dependencies."""

        self.repository = repository
        self.patient_repository = patient_repository
        self.appointment_repository = appointment_repository
        self.user_repository = user_repository

    async def create_session(self, clinic_id: UUID, payload: TreatmentSessionCreate) -> TreatmentSession:
        """Validate dependencies and create a clinic-scoped treatment session."""

        if payload.pain_score is not None and not (0 <= payload.pain_score <= 10):
            raise TreatmentValidationError("Pain score must be from 0 to 10.")

        patient = await self.patient_repository.get_by_patient_id(payload.patient_id, clinic_id=clinic_id)
        if patient is None:
            raise TreatmentValidationError(PATIENT_GONE)

        if not await self.user_repository.is_active_member(payload.therapist_id, clinic_id):
            raise TreatmentValidationError(THERAPIST_GONE)

        if payload.appointment_id is not None:
            appointment = await self.appointment_repository.get_by_id(payload.appointment_id, clinic_id=clinic_id)
            if appointment is None:
                raise TreatmentValidationError(VISIT_GONE)

        obj_in = payload.model_dump()
        obj_in["clinic_id"] = clinic_id
        result = await self.repository.create(obj_in)
        await self.repository.session.commit()
        return result

    async def get_session(self, clinic_id: UUID, session_id: UUID) -> TreatmentSession:
        """Retrieve a treatment session ensuring clinic scoping."""

        session = await self.repository.get_by_id(session_id, clinic_id=clinic_id)
        if session is None:
            raise TreatmentNotFoundError("This treatment session was not found.")

        return session

    async def list_sessions(
        self,
        clinic_id: UUID,
        *,
        patient_id: UUID | None = None,
        appointment_id: UUID | None = None,
        therapist_id: UUID | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[TreatmentSession]:
        """List treatment sessions for a clinic with optional filters."""

        return await self.repository.list_sessions(
            clinic_id=clinic_id,
            patient_id=patient_id,
            appointment_id=appointment_id,
            therapist_id=therapist_id,
            start_date=start_date,
            end_date=end_date,
            offset=offset,
            limit=limit,
        )

    async def update_session(
        self, clinic_id: UUID, session_id: UUID, payload: TreatmentSessionUpdate
    ) -> TreatmentSession:
        """Update a clinic-scoped treatment session (only if not finalized)."""

        session = await self.get_session(clinic_id, session_id)
        if session.finalized:
            raise TreatmentValidationError("Finalized treatment session cannot be edited.")

        update_data = payload.model_dump(exclude_unset=True)

        if payload.pain_score is not None and not (0 <= payload.pain_score <= 10):
            raise TreatmentValidationError("Pain score must be from 0 to 10.")

        # Only a new choice is checked: the session of a colleague who left stays editable.
        if payload.therapist_id is not None and payload.therapist_id != session.therapist_id:
            if not await self.user_repository.is_active_member(payload.therapist_id, clinic_id):
                raise TreatmentValidationError(THERAPIST_GONE)

        if payload.appointment_id is not None:
            appointment = await self.appointment_repository.get_by_id(payload.appointment_id, clinic_id=clinic_id)
            if appointment is None:
                raise TreatmentValidationError(VISIT_GONE)

        if not update_data:
            return session

        result = await self.repository.update(session, update_data)
        await self.repository.session.commit()
        return result

    async def delete_session(self, clinic_id: UUID, session_id: UUID) -> None:
        """Delete a treatment session ensuring clinic scoping."""

        session = await self.get_session(clinic_id, session_id)
        await self.repository.delete(session)
        await self.repository.session.commit()


class SoapAssessmentService:
    """Service managing SOAP assessment operations and clinic validation."""

    repository: SoapAssessmentRepository
    patient_repository: PatientRepository
    appointment_repository: AppointmentRepository
    user_repository: UserRepository | None

    def __init__(
        self,
        repository: SoapAssessmentRepository,
        patient_repository: PatientRepository,
        appointment_repository: AppointmentRepository,
        user_repository: UserRepository | None = None,
    ) -> None:
        """Inject repository dependencies."""

        self.repository = repository
        self.patient_repository = patient_repository
        self.appointment_repository = appointment_repository
        self.user_repository = user_repository

    async def create_assessment(
        self, clinic_id: UUID, payload: SoapAssessmentCreate, *, author_id: UUID
    ) -> SoapAssessment:
        """Create a clinic-scoped SOAP assessment. Its author is the person who writes it."""

        patient = await self.patient_repository.get_by_patient_id(payload.patient_id, clinic_id=clinic_id)
        if patient is None:
            raise TreatmentValidationError(PATIENT_GONE)

        if payload.appointment_id is not None:
            appointment = await self.appointment_repository.get_by_id(payload.appointment_id, clinic_id=clinic_id)
            if appointment is None:
                raise TreatmentValidationError(VISIT_GONE)

        obj_in = payload.model_dump()
        obj_in["clinic_id"] = clinic_id
        obj_in["therapist_id"] = author_id
        obj_in["form_data"] = _without_server_keys(obj_in["form_data"])
        result = await self.repository.create(obj_in)
        await self.repository.session.commit()
        return result

    async def get_assessment(self, clinic_id: UUID, assessment_id: UUID) -> SoapAssessment:
        """Retrieve a SOAP assessment ensuring clinic scoping."""

        assessment = await self.repository.get_by_id(assessment_id, clinic_id=clinic_id)
        if assessment is None:
            raise TreatmentNotFoundError("This note was not found.")

        return assessment

    async def list_assessments(
        self,
        clinic_id: UUID,
        *,
        patient_id: UUID | None = None,
        appointment_id: UUID | None = None,
        therapist_id: UUID | None = None,
        specialty: str | None = None,
        is_reassessment: bool | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[SoapAssessment]:
        """List SOAP assessments for a clinic with optional filters."""

        return await self.repository.list_assessments(
            clinic_id=clinic_id,
            patient_id=patient_id,
            appointment_id=appointment_id,
            therapist_id=therapist_id,
            specialty=specialty,
            is_reassessment=is_reassessment,
            offset=offset,
            limit=limit,
        )

    async def update_assessment(
        self,
        clinic_id: UUID,
        assessment_id: UUID,
        payload: SoapAssessmentUpdate,
        *,
        user_id: UUID,
        is_admin: bool,
    ) -> SoapAssessment:
        """Save a draft, or finish it.

        Only the author changes a draft. When the author no longer works in the
        clinic an admin may finish it; the note then shows both names. A
        finished note never changes.
        """

        assessment = await self.repository.get_for_update(assessment_id, clinic_id=clinic_id)
        if assessment is None:
            raise TreatmentNotFoundError("This note was not found.")

        expected = payload.expected_updated_at
        if expected is not None:
            if expected.tzinfo is None:
                expected = expected.replace(tzinfo=timezone.utc)
            if expected != assessment.updated_at:
                if user_id in (assessment.therapist_id, finished_by(assessment)) and _already_stored(assessment, payload):
                    return assessment
                raise ChangedElsewhereError()
        if assessment.finalized:
            raise TreatmentValidationError("Finalized SOAP assessment cannot be edited.")

        finishes_for_author = False
        if assessment.therapist_id != user_id:
            people = await self.repository.people([assessment.therapist_id], clinic_id=clinic_id)
            author_works_here = people.get(assessment.therapist_id, ("", False))[1]
            if author_works_here or not is_admin:
                raise NotAuthorError("Only the author can change this draft. You can read it, or write a new note.")
            if not payload.finalized:
                raise NotAuthorError("The author no longer works here. You can finish this note, but not save it as a draft.")
            finishes_for_author = True

        update_data = payload.model_dump(exclude_unset=True, exclude={"therapist_id", "expected_updated_at"})
        if update_data.get("form_data") is None:
            update_data.pop("form_data", None)
        else:
            update_data["form_data"] = _without_server_keys(update_data["form_data"])
        if finishes_for_author:
            stored = update_data.get("form_data", assessment.form_data) or {}
            update_data["form_data"] = {**_without_server_keys(stored), FINISHED_BY: str(user_id)}

        if payload.appointment_id is not None:
            appointment = await self.appointment_repository.get_by_id(payload.appointment_id, clinic_id=clinic_id)
            if appointment is None:
                raise TreatmentValidationError(VISIT_GONE)

        if not update_data:
            return assessment

        result = await self.repository.update(assessment, update_data)
        await self.repository.session.commit()
        return result
