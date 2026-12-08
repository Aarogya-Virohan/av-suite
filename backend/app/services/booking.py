from __future__ import annotations

from datetime import date, datetime, time, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select

CLINIC_TZ = ZoneInfo("Asia/Kolkata")

from app.enums.appointment import AppointmentSource, AppointmentStatus
from app.enums.booking import AppointmentRequestStatus
from app.enums.patient import PatientStatus
from app.models.appointment import Appointment
from app.models.booking import AppointmentRequest
from app.models.membership import Membership
from app.models.user import User
from app.repositories.appointment import AppointmentRepository
from app.repositories.booking import AppointmentRequestRepository
from app.repositories.clinic import ClinicRepository
from app.repositories.patient import PatientRepository
from app.services.clinic_status import is_clinic_active
from app.services.patient_number import format_patient_id
from app.schemas.age_dob import AGE_OR_DOB_REQUIRED, MAX_AGE
from app.schemas.booking import (
    AppointmentRequestApprovePayload,
    AppointmentRequestCreate,
    AppointmentRequestResponse,
    AppointmentRequestUpdate,
    PublicClinicBrandingResponse,
)
from app.utils.whatsapp import build_whatsapp_link


class BookingValidationError(Exception):
    """Raised when validation fails for appointment requests or booking operations."""


class BookingNotFoundError(Exception):
    """Raised when an appointment request or clinic resource is not found."""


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

    async def get_clinic_branding(
        self, clinic_slug_or_id: str
    ) -> PublicClinicBrandingResponse:
        """Retrieve public branding details for a clinic without exposing patient or internal data."""

        clinic = await self.clinic_repository.get_by_slug_or_id(clinic_slug_or_id)
        if clinic is None:
            raise BookingNotFoundError(f"Clinic '{clinic_slug_or_id}' not found.")
        if not await is_clinic_active(self.clinic_repository.session, clinic):
            raise BookingNotFoundError(f"Clinic '{clinic_slug_or_id}' not found.")

        return PublicClinicBrandingResponse(
            clinic_id=clinic.id,
            name=clinic.name,
            slug=clinic.slug,
            logo_url=clinic.branding_logo_url,
            brand_color=clinic.branding_color,
        )

    async def create_request(
        self, clinic_id: UUID, payload: AppointmentRequestCreate
    ) -> AppointmentRequest:
        """Create a new public appointment request for a clinic."""

        clinic = await self.clinic_repository.get_by_id(clinic_id)
        if clinic is None:
            raise BookingNotFoundError(f"Clinic '{clinic_id}' does not exist.")
        if not await is_clinic_active(self.clinic_repository.session, clinic):
            raise BookingNotFoundError(f"Clinic '{clinic_id}' does not exist.")

        req_data = payload.model_dump(exclude={"turnstile_token"})
        req_data.update(
            {
                "clinic_id": clinic_id,
                "status": AppointmentRequestStatus.PENDING,
            }
        )
        req = await self.request_repository.create(req_data)
        await self.request_repository.session.commit()
        return req

    async def create_request_by_slug(
        self, clinic_slug: str, payload: AppointmentRequestCreate
    ) -> AppointmentRequest:
        """Create a new public appointment request using clinic slug."""

        clinic = await self.clinic_repository.get_by_slug_or_id(clinic_slug)
        if clinic is None:
            raise BookingNotFoundError(f"Clinic with slug '{clinic_slug}' not found.")
        if not await is_clinic_active(self.clinic_repository.session, clinic):
            raise BookingNotFoundError(f"Clinic with slug '{clinic_slug}' not found.")

        return await self.create_request(clinic.id, payload)


    async def get_request(
        self, clinic_id: UUID, request_id: UUID
    ) -> AppointmentRequest:
        """Retrieve an appointment request ensuring clinic scoping."""

        req = await self.request_repository.get_by_id(request_id, clinic_id=clinic_id)
        if req is None:
            raise BookingNotFoundError(
                f"Appointment request '{request_id}' not found for clinic '{clinic_id}'."
            )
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

    async def approve_request(
        self,
        clinic_id: UUID,
        request_id: UUID,
        payload: AppointmentRequestApprovePayload,
    ) -> dict[str, object]:
        """Approve an appointment request, ensuring or creating a patient, and scheduling an appointment."""

        req = await self.get_request(clinic_id, request_id)
        if req.status == AppointmentRequestStatus.APPROVED:
            raise BookingValidationError(
                f"Appointment request '{request_id}' has already been approved."
            )

        # AUD-06: an appointment needs a real therapist of this clinic. Check
        # before any write so a bad request leaves nothing behind (was: a
        # placeholder UUID and a FK error = 500).
        therapist_id = payload.therapist_id
        if therapist_id is None:
            raise BookingValidationError(
                "Select a therapist to approve this appointment request."
            )
        session = self.request_repository.session
        is_member = await session.scalar(
            select(Membership.id)
            .join(User, User.id == Membership.user_id)
            .where(
                Membership.user_id == therapist_id,
                Membership.clinic_id == clinic_id,
                User.is_active.is_(True),
            )
        )
        if is_member is None:
            raise BookingValidationError(
                "Selected therapist is not an active member of this clinic."
            )

        # Find or create patient record
        # Matched on the normalized number, so the same number in any format
        # finds the same patient.
        matching_patients = await self.patient_repository.find_by_phone(
            req.phone, clinic_id=clinic_id
        )
        if matching_patients:
            patient = matching_patients[0]
        else:
            # A new patient needs an age or a date of birth (#87 rule, CRM
            # batch 2): the request's own age, or the one staff type in now.
            # The public form takes ages above the patient limit, so such an
            # age counts as missing and staff are asked for it.
            request_age = req.age if req.age is not None and 0 <= req.age <= MAX_AGE else None
            age = payload.age if payload.age is not None else request_age
            if age is None and payload.date_of_birth is None:
                raise BookingValidationError(AGE_OR_DOB_REQUIRED)
            patient = await self.patient_repository.create(
                {
                    "clinic_id": clinic_id,
                    "full_name": req.name,
                    "phone": req.phone,
                    "age": age,
                    "date_of_birth": payload.date_of_birth,
                    "gender": req.gender,
                    "chief_complaint": req.chief_complaint,
                    "status": PatientStatus.ACTIVE,
                }
            )

        # Clinic wall-clock time is IST: the default slot and any start_time the
        # staff type are IST, stored as an aware datetime (was UTC: 09:00 showed
        # as 14:30).
        sched_date = (
            payload.scheduled_date
            or req.preferred_date
            or datetime.now(CLINIC_TZ).date()
        )
        start_t = time(hour=9, minute=0)
        if payload.start_time:
            try:
                parts = [int(p) for p in payload.start_time.split(":")]
                start_t = time(
                    hour=parts[0],
                    minute=parts[1],
                    second=parts[2] if len(parts) > 2 else 0,
                )
            except (ValueError, IndexError):
                start_t = time(hour=9, minute=0)

        start_dt = datetime.combine(sched_date, start_t, tzinfo=CLINIC_TZ)

        appointment_data = {
            "clinic_id": clinic_id,
            "patient_id": patient.id,
            "therapist_id": therapist_id,
            "scheduled_at": start_dt,
            "duration_minutes": 30,
            "status": AppointmentStatus.SCHEDULED,
            "source": AppointmentSource.PUBLIC_BOOKING,
        }
        appointment = await self.appointment_repository.create(appointment_data)

        updated_req = await self.request_repository.update(
            req,
            {"status": AppointmentRequestStatus.APPROVED},
        )
        await self.request_repository.session.commit()

        patient_name = getattr(patient, "full_name", req.name)
        clinic = await self.clinic_repository.get_by_id(clinic_id)
        patient_id = format_patient_id(
            clinic.code if clinic else None, getattr(patient, "display_number", None)
        )
        whatsapp_link = build_whatsapp_link(
            req.phone,
            self._build_approval_message(patient_name, appointment.scheduled_at, patient_id),
        )

        return {
            "request": AppointmentRequestResponse.model_validate(
                updated_req
            ).model_dump(mode="json"),
            "appointment_id": str(appointment.id),
            "patient_id": str(appointment.patient_id),
            "message": "Appointment request approved successfully.",
            "whatsapp_link": whatsapp_link,
        }

    async def reject_request(
        self, clinic_id: UUID, request_id: UUID, notes: str | None = None
    ) -> AppointmentRequest:
        """Reject an appointment request while preserving the request record."""

        req = await self.get_request(clinic_id, request_id)
        update_data: dict[str, object] = {"status": AppointmentRequestStatus.REJECTED}
        if notes:
            update_data["notes"] = (
                f"{req.notes or ''}\nRejection notes: {notes}".strip()
            )

        updated = await self.request_repository.update(req, update_data)
        await self.request_repository.session.commit()
        return updated

    async def update_request(
        self,
        clinic_id: UUID,
        request_id: UUID,
        payload: AppointmentRequestUpdate,
    ) -> AppointmentRequest:
        """Update appointment request fields for a clinic-scoped request."""

        request_obj = await self.get_request(clinic_id, request_id)
        update_data = payload.model_dump(exclude_unset=True, exclude_none=True)
        if not update_data:
            return request_obj

        updated = await self.request_repository.update_request_by_id(
            clinic_id=clinic_id,
            request_id=request_id,
            update_data=update_data,
        )
        if updated is None:
            raise BookingNotFoundError(
                f"Appointment request '{request_id}' not found for clinic '{clinic_id}'."
            )

        await self.request_repository.session.commit()
        return updated

    async def delete_request(self, clinic_id: UUID, request_id: UUID) -> None:
        """Delete appointment request for the clinic."""

        request_obj = await self.get_request(clinic_id, request_id)
        await self.request_repository.delete_request(request_obj)
        await self.request_repository.session.commit()
