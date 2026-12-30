from __future__ import annotations

from datetime import date, datetime, time, timezone
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

CLINIC_TZ = ZoneInfo("Asia/Kolkata")

from app.core.storage import StorageUnavailableError
from app.core.timezone import clinic_today
from app.enums.appointment import AppointmentSource, AppointmentStatus
from app.enums.booking import AppointmentRequestStatus
from app.enums.patient import PatientStatus
from app.models.appointment import Appointment
from app.models.booking import AppointmentRequest, RequestDocument
from app.models.clinic import Clinic
from app.models.document import PatientDocument
from app.models.membership import Membership
from app.models.patient import Patient
from app.models.user import User
from app.repositories.appointment import AppointmentRepository
from app.repositories.booking import AppointmentRequestRepository
from app.repositories.clinic import ClinicRepository
from app.repositories.patient import PatientRepository
from app.services import booking_documents as files
from app.services.audit import log_event_safely
from app.services.clinic_status import is_clinic_active
from app.services.patient_number import format_patient_id
from app.services.usage_events import record_usage
from app.schemas.age_dob import AGE_DOB_MISMATCH, AGE_OR_DOB_REQUIRED, MAX_AGE, current_age, dob_matches_age
from app.schemas.booking import (
    CHOOSE_PATIENT,
    AppointmentRequestApprovePayload,
    AppointmentRequestCreate,
    AppointmentRequestResponse,
    AppointmentRequestUpdate,
    PatientMatch,
    PublicClinicBrandingResponse,
)
from app.utils.whatsapp import build_whatsapp_link

FORM_UNAVAILABLE = "This form is not available right now."
ALREADY_DONE = "This request has already been handled. Please refresh the list."
NOT_FOUND = "This request could not be found. Please refresh the list."
FILES_NOT_SAVED = "We could not save your documents. Please try again."
FILES_NOT_MOVED = "The documents could not be moved right now. Please try again."
FILES_NOT_REMOVED = "The documents could not be removed right now. Please try again."


class BookingValidationError(Exception):
    """Raised when validation fails for appointment requests or booking operations."""


class BookingNotFoundError(Exception):
    """Raised when an appointment request or clinic resource is not found."""


class BookingChoiceError(Exception):
    """Raised when staff have not said, or wrongly said, which patient this is."""


class BookingStorageError(Exception):
    """Raised when form documents cannot be saved, moved or removed."""


def _age_of(patient: Patient) -> int | None:
    return current_age(patient.age, patient.date_of_birth)


def _name_parts(req: AppointmentRequest) -> tuple[str, str]:
    first = (getattr(req, "first_name", None) or "").strip()
    if first:
        return first, (getattr(req, "last_name", None) or "").strip()
    parts = (req.name or "").strip().split(" ", 1)
    return parts[0], parts[1].strip() if len(parts) > 1 else ""


def _request_age(req: AppointmentRequest) -> int | None:
    age = req.age
    return age if age is not None and 0 <= age <= MAX_AGE else None


class BookingService:
    """Service managing public appointment requests, approval flows, and clinic branding."""

    request_repository: AppointmentRequestRepository
    appointment_repository: AppointmentRepository
    patient_repository: PatientRepository
    clinic_repository: ClinicRepository

    def __init__(
        self,
        request_repository: AppointmentRequestRepository,
        appointment_repository: AppointmentRepository,
        patient_repository: PatientRepository,
        clinic_repository: ClinicRepository,
    ) -> None:
        """Inject repositories required for booking operations."""

        self.request_repository = request_repository
        self.appointment_repository = appointment_repository
        self.patient_repository = patient_repository
        self.clinic_repository = clinic_repository

    async def get_open_clinic(
        self, clinic_slug: str | None = None, clinic_id: UUID | None = None
    ) -> Clinic:
        """The clinic a public form belongs to. An unknown clinic and a paused
        one answer the same way."""

        clinic = (
            await self.clinic_repository.get_by_slug_or_id(clinic_slug)
            if clinic_slug is not None
            else await self.clinic_repository.get_by_id(clinic_id)
        )
        if clinic is None or not await is_clinic_active(self.clinic_repository.session, clinic):
            raise BookingNotFoundError(FORM_UNAVAILABLE)
        return clinic

    async def get_clinic_branding(
        self, clinic_slug_or_id: str
    ) -> PublicClinicBrandingResponse:
        """Retrieve public branding details for a clinic without exposing patient or internal data."""

        clinic = await self.get_open_clinic(clinic_slug=clinic_slug_or_id)
        return PublicClinicBrandingResponse(
            clinic_id=clinic.id,
            name=clinic.name,
            slug=clinic.slug,
            logo_url=clinic.branding_logo_url,
            brand_color=clinic.branding_color,
            documents_enabled=clinic.is_documents_enabled,
        )

    async def create_request(
        self,
        clinic_id: UUID,
        payload: AppointmentRequestCreate,
        documents: list[files.FormFile] | None = None,
    ) -> AppointmentRequest:
        """Save one public form and its files. Either all of it is saved or none."""

        documents = documents or []
        session = self.request_repository.session
        # Give the connection back while files travel to storage.
        await session.commit()

        request_id = uuid4()
        rows: list[RequestDocument] = []
        try:
            for item in documents:
                key = files.request_key(clinic_id, request_id, item.extension)
                await files.store(key, item.data, item.file_type)
                rows.append(
                    RequestDocument(
                        clinic_id=clinic_id,
                        request_id=request_id,
                        category=item.category,
                        storage_key=key,
                        original_filename=item.filename,
                        file_type=item.file_type,
                        file_size=len(item.data),
                    )
                )
        except StorageUnavailableError as exc:
            await files.delete_quietly([row.storage_key for row in rows])
            raise BookingStorageError(FILES_NOT_SAVED) from exc

        data = payload.model_dump(exclude={"turnstile_token", "website", "consent"})
        data.update(
            {
                "id": request_id,
                "clinic_id": clinic_id,
                "name": f"{payload.first_name} {payload.last_name}".strip(),
                "status": AppointmentRequestStatus.PENDING,
                "consent_at": datetime.now(timezone.utc),
            }
        )
        try:
            req = await self.request_repository.create(data)
            session.add_all(rows)
            await session.commit()
        except Exception:
            await session.rollback()
            await files.delete_quietly([row.storage_key for row in rows])
            raise

        await log_event_safely(
            session, clinic_id, None, "form_received", "appointment_request", request_id,
            {"language": payload.preferred_language, "documents": len(rows),
             "visit_date": payload.preferred_date},
        )
        return req

    async def request_documents(self, clinic_id: UUID, request_id: UUID) -> list[RequestDocument]:
        statement = (
            select(RequestDocument)
            .where(RequestDocument.clinic_id == clinic_id, RequestDocument.request_id == request_id)
            .order_by(RequestDocument.created_at, RequestDocument.id)
        )
        return list((await self.request_repository.session.scalars(statement)).all())

    async def document_counts(self, clinic_id: UUID, request_ids: list[UUID]) -> dict[UUID, int]:
        if not request_ids:
            return {}
        statement = (
            select(RequestDocument.request_id, func.count(RequestDocument.id))
            .where(RequestDocument.clinic_id == clinic_id, RequestDocument.request_id.in_(request_ids))
            .group_by(RequestDocument.request_id)
        )
        return dict((await self.request_repository.session.execute(statement)).all())

    async def _same_phone(self, clinic_id: UUID, phone: str) -> list[Patient]:
        found = await self.patient_repository.find_by_phone(phone, clinic_id=clinic_id)
        return [p for p in found if getattr(p, "deleted_at", None) is None]

    async def matching_patients(self, clinic_id: UUID, req: AppointmentRequest) -> list[PatientMatch]:
        """Every patient with this phone number. A household often shares one,
        so staff choose; nothing is linked automatically."""

        patients = await self._same_phone(clinic_id, req.phone)
        clinic = await self.clinic_repository.get_by_id(clinic_id)
        return [
            PatientMatch(
                id=p.id,
                name=p.full_name,
                age=_age_of(p),
                patient_number=format_patient_id(clinic.code if clinic else None, p.display_number),
            )
            for p in patients
        ]

    async def get_request(
        self, clinic_id: UUID, request_id: UUID
    ) -> AppointmentRequest:
        """Retrieve an appointment request ensuring clinic scoping."""

        req = await self.request_repository.get_by_id(request_id, clinic_id=clinic_id)
        if req is None:
            raise BookingNotFoundError(NOT_FOUND)
        return req

    async def _get_pending(self, clinic_id: UUID, request_id: UUID) -> AppointmentRequest:
        """The request, row locked until commit, so two clicks cannot both act on it."""

        req = await self.request_repository.get_for_update(clinic_id, request_id)
        if req is None:
            raise BookingNotFoundError(NOT_FOUND)
        if req.status != AppointmentRequestStatus.PENDING:
            raise BookingValidationError(ALREADY_DONE)
        return req

    async def list_requests(
        self,
        clinic_id: UUID,
        *,
        status: AppointmentRequestStatus | None = None,
        search: str | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[AppointmentRequest]:
        """List appointment requests for a clinic with optional status and search filters."""

        return await self.request_repository.list_requests(
            clinic_id=clinic_id,
            status=status,
            search=search,
            offset=offset,
            limit=limit,
        )

    async def count_requests(
        self,
        clinic_id: UUID,
        *,
        status: AppointmentRequestStatus | None = None,
        search: str | None = None,
    ) -> int:
        """How many requests match the filters, over all pages."""

        return await self.request_repository.count_requests(clinic_id=clinic_id, status=status, search=search)

    @staticmethod
    def _build_approval_message(
        patient_name: str, scheduled_at: datetime, patient_id: str = ""
    ) -> str:
        """Format the WhatsApp confirmation message for an approved appointment."""

        id_line = f"Patient ID: {patient_id}\n\n" if patient_id else ""
        return (
            f"Hello {patient_name},\n\n"
            f"{id_line}"
            "Your appointment has been confirmed.\n\n"
            f"Date: {scheduled_at.strftime('%d %b %Y')}\n"
            f"Time: {scheduled_at.strftime('%I:%M %p')}\n\n"
            "Thank you."
        )

    async def _require_therapist(self, clinic_id: UUID, therapist_id: UUID | None) -> UUID:
        # AUD-06: an appointment needs a real therapist of this clinic.
        if therapist_id is None:
            raise BookingValidationError("Select a therapist to book the visit.")
        is_member = await self.request_repository.session.scalar(
            select(Membership.id)
            .join(User, User.id == Membership.user_id)
            .where(
                Membership.user_id == therapist_id,
                Membership.clinic_id == clinic_id,
                User.is_active.is_(True),
            )
        )
        if is_member is None:
            raise BookingValidationError("Selected therapist is not an active member of this clinic.")
        return therapist_id

    async def _create_patient(
        self, clinic_id: UUID, req: AppointmentRequest, payload: AppointmentRequestApprovePayload
    ) -> Patient:
        # A new patient needs an age or a date of birth (#87 rule). What staff
        # type now wins over what the request holds.
        age = payload.age if payload.age is not None else _request_age(req)
        born = payload.date_of_birth or getattr(req, "date_of_birth", None)
        if age is None and born is None:
            raise BookingValidationError(AGE_OR_DOB_REQUIRED)
        # Staff may add a date of birth next to the request's age (or the reverse).
        if not dob_matches_age(age, born):
            raise BookingValidationError(AGE_DOB_MISMATCH)
        first, last = _name_parts(req)
        return await self.patient_repository.create(
            {
                "clinic_id": clinic_id,
                "first_name": first[:100],
                "last_name": last[:100],
                "phone": req.phone,
                "age": age,
                "date_of_birth": born,
                "gender": req.gender,
                "chief_complaint": req.chief_complaint,
                "referral_source": getattr(req, "referral_source", None),
                "preferred_language": getattr(req, "preferred_language", None),
                "status": PatientStatus.ACTIVE,
            }
        )

    async def _fill_blanks(
        self, patient: Patient, req: AppointmentRequest, payload: AppointmentRequestApprovePayload
    ) -> None:
        """An existing record is never overwritten: only empty fields are filled.
        The language too: a link fills it only when it is empty, so a language
        that staff set on the patient is kept."""

        changes: dict[str, object] = {}
        _, last = _name_parts(req)
        offered = {
            "last_name": last[:100],
            "gender": req.gender,
            "chief_complaint": req.chief_complaint,
            "referral_source": getattr(req, "referral_source", None),
            "date_of_birth": payload.date_of_birth or getattr(req, "date_of_birth", None),
        }
        for field, value in offered.items():
            if field == "date_of_birth" and not dob_matches_age(patient.age, value):
                continue  # it would contradict the age already on the record
            current = getattr(patient, field, None)
            if value and (current is None or (isinstance(current, str) and not current.strip())):
                changes[field] = value
        # An age next to a recorded date of birth could contradict it.
        age = payload.age if payload.age is not None else _request_age(req)
        if age is not None and patient.age is None and patient.date_of_birth is None:
            changes["age"] = age
        language = getattr(req, "preferred_language", None)
        if language and not (patient.preferred_language or "").strip():
            changes["preferred_language"] = language
        if changes:
            await self.patient_repository.update(patient, changes)

    async def approve_request(
        self,
        clinic_id: UUID,
        request_id: UUID,
        payload: AppointmentRequestApprovePayload,
        user_id: UUID | None = None,
    ) -> dict[str, object]:
        """Accept a request: add or link the patient that staff chose, move the
        documents to that patient and, unless asked not to, book the visit."""

        req = await self._get_pending(clinic_id, request_id)

        chosen_id = getattr(payload, "patient_id", None)
        create_new = bool(getattr(payload, "create_new", False))
        # Exactly one of the two, even when no patient has this number.
        if (chosen_id is None) == (not create_new):
            raise BookingChoiceError(CHOOSE_PATIENT)

        # Check everything before the first write, so a refusal leaves nothing behind.
        book = bool(getattr(payload, "book_appointment", True))
        therapist_id = await self._require_therapist(clinic_id, payload.therapist_id) if book else None
        patient: Patient | None = None
        if chosen_id is not None:
            matches = await self._same_phone(clinic_id, req.phone)
            patient = next((p for p in matches if p.id == chosen_id), None)
            if patient is None:
                raise BookingChoiceError(CHOOSE_PATIENT)

        session = self.request_repository.session
        pending_files = await self.request_documents(clinic_id, request_id)
        clinic = await self.clinic_repository.get_by_id(clinic_id)
        copied: list[str] = []
        try:
            if patient is None:
                patient = await self._create_patient(clinic_id, req, payload)
                if clinic is not None:
                    await record_usage(session, clinic, user_id, "platform", "patient_created")
            else:
                await self._fill_blanks(patient, req, payload)

            added: list[PatientDocument] = []
            for item in pending_files:
                key = files.patient_key(clinic_id, patient.id, item.storage_key)
                await files.copy(item.storage_key, key)
                copied.append(key)
                document = PatientDocument(
                    clinic_id=clinic_id,
                    patient_id=patient.id,
                    uploaded_by=user_id,
                    file_url=key,
                    file_type=item.file_type,
                    file_size=item.file_size,
                    label=files.label_for(item.original_filename, item.category),
                    category=item.category,
                )
                session.add(document)
                added.append(document)
                await session.delete(item)

            appointment = None
            if book:
                appointment = await self.appointment_repository.create(
                    {
                        "clinic_id": clinic_id,
                        "patient_id": patient.id,
                        "therapist_id": therapist_id,
                        "scheduled_at": self._start_time(req, payload),
                        "duration_minutes": 30,
                        "status": AppointmentStatus.SCHEDULED,
                        "source": AppointmentSource.PUBLIC_BOOKING,
                    }
                )

            updated_req = await self.request_repository.update(
                req, {"status": AppointmentRequestStatus.APPROVED}
            )
            await session.flush()
            document_audit = [(d.id, d.category) for d in added]
            patient_uuid = patient.id
            patient_name = getattr(patient, "full_name", req.name)
            patient_number = getattr(patient, "display_number", None)
            response_request = AppointmentRequestResponse.model_validate(updated_req).model_dump(mode="json")
            appointment_id = appointment.id if appointment else None
            scheduled_at = appointment.scheduled_at if appointment else None
            phone = req.phone
            waiting = [item.storage_key for item in pending_files]
            await session.commit()
        except StorageUnavailableError as exc:
            await session.rollback()
            await files.delete_quietly(copied)
            raise BookingStorageError(FILES_NOT_MOVED) from exc
        except Exception:
            await session.rollback()
            await files.delete_quietly(copied)
            raise

        # The patient now has the files; the waiting copies go.
        await files.delete_quietly(waiting)

        await log_event_safely(
            session, clinic_id, user_id,
            "form_patient_added" if create_new else "form_linked",
            "appointment_request", request_id, {"patient_id": patient_uuid},
        )
        for document_id, category in document_audit:
            await log_event_safely(
                session, clinic_id, user_id, "form_document_added", "document", document_id,
                {"patient_id": patient_uuid, "category": category},
            )

        whatsapp_link = None
        if scheduled_at is not None:
            whatsapp_link = build_whatsapp_link(
                phone,
                self._build_approval_message(
                    patient_name,
                    scheduled_at.astimezone(CLINIC_TZ),
                    format_patient_id(clinic.code if clinic else None, patient_number),
                ),
            )

        return {
            "request": response_request,
            "appointment_id": str(appointment_id) if appointment_id else None,
            "patient_id": str(patient_uuid),
            "message": "Appointment request approved successfully."
            if appointment_id
            else "Patient added.",
            "whatsapp_link": whatsapp_link,
        }

    @staticmethod
    def _start_time(req: AppointmentRequest, payload: AppointmentRequestApprovePayload) -> datetime:
        # Clinic wall-clock time is IST: the default and any start_time the
        # staff type are IST, stored as an aware datetime.
        day = payload.scheduled_date or req.preferred_date or datetime.now(CLINIC_TZ).date()
        # What staff type wins; else the time the patient picked; else 9:00.
        start = getattr(req, "preferred_time", None) or time(hour=9, minute=0)
        if payload.start_time:
            try:
                parts = [int(p) for p in payload.start_time.split(":")]
                start = time(hour=parts[0], minute=parts[1], second=parts[2] if len(parts) > 2 else 0)
            except (ValueError, IndexError):
                start = getattr(req, "preferred_time", None) or time(hour=9, minute=0)
        return datetime.combine(day, start, tzinfo=CLINIC_TZ)

    async def _remove_documents(self, clinic_id: UUID, request_id: UUID) -> int:
        """Storage first: if a file cannot be removed, nothing else changes and
        staff are asked to try again, so "declined" always means "deleted"."""

        documents = await self.request_documents(clinic_id, request_id)
        try:
            await files.delete_strict([d.storage_key for d in documents])
        except StorageUnavailableError as exc:
            await self.request_repository.session.rollback()
            raise BookingStorageError(FILES_NOT_REMOVED) from exc
        for document in documents:
            await self.request_repository.session.delete(document)
        await self.request_repository.session.flush()
        return len(documents)

    async def reject_request(
        self,
        clinic_id: UUID,
        request_id: UUID,
        notes: str | None = None,
        user_id: UUID | None = None,
    ) -> AppointmentRequest:
        """Decline a request. The record stays; its documents are deleted."""

        req = await self._get_pending(clinic_id, request_id)
        removed = await self._remove_documents(clinic_id, request_id)
        update_data: dict[str, object] = {"status": AppointmentRequestStatus.REJECTED}
        if notes:
            update_data["notes"] = (
                f"{req.notes or ''}\nRejection notes: {notes}".strip()
            )

        updated = await self.request_repository.update(req, update_data)
        await self.request_repository.session.commit()
        await log_event_safely(
            self.request_repository.session, clinic_id, user_id,
            "form_declined", "appointment_request", request_id, {"documents_removed": removed},
        )
        return updated

    async def update_request(
        self,
        clinic_id: UUID,
        request_id: UUID,
        payload: AppointmentRequestUpdate,
    ) -> AppointmentRequest:
        """Update staff notes. A status change here would skip the patient check."""

        request_obj = await self.get_request(clinic_id, request_id)
        update_data = payload.model_dump(exclude_unset=True, exclude_none=True)
        if update_data.get("status", request_obj.status) != request_obj.status:
            raise BookingValidationError("Open the request to add the patient or to decline it.")
        update_data.pop("status", None)
        if not update_data:
            return request_obj

        updated = await self.request_repository.update_request_by_id(
            clinic_id=clinic_id,
            request_id=request_id,
            update_data=update_data,
        )
        if updated is None:
            raise BookingNotFoundError(NOT_FOUND)

        await self.request_repository.session.commit()
        return updated

    async def delete_request(self, clinic_id: UUID, request_id: UUID) -> None:
        """Delete appointment request for the clinic, with any waiting documents."""

        request_obj = await self.get_request(clinic_id, request_id)
        await self._remove_documents(clinic_id, request_id)
        await self.request_repository.delete_request(request_obj)
        await self.request_repository.session.commit()
