from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.enums.booking import AppointmentRequestStatus
from app.schemas.age_dob import AgeOrDob
from app.utils.phone import OptionalPhoneNumber, PhoneNumber


class AppointmentRequestBase(BaseModel):
    """Base schema for public booking appointment request data."""

    name: str = Field(..., min_length=1, max_length=255, description="Full name of requesting patient.")
    phone: PhoneNumber = Field(..., description="Contact phone number. Stored with the country code.")
    age: int | None = Field(default=None, ge=0, le=150, description="Patient age.")
    gender: str | None = Field(default=None, max_length=20, description="Patient gender.")
    chief_complaint: str | None = Field(default=None, max_length=2000, description="Chief medical complaint.")
    notes: str | None = Field(default=None, max_length=2000, description="Additional notes or preferences.")
    preferred_date: date | None = Field(default=None, description="Preferred appointment date.")
    preferred_slot: str | None = Field(default=None, max_length=50, description="Preferred time slot e.g. morning/afternoon.")


class AppointmentRequestCreate(AppointmentRequestBase):
    """Schema for submitting a public appointment request."""

    turnstile_token: str | None = Field(default=None, description="Optional Cloudflare Turnstile token.")


class AppointmentRequestUpdate(BaseModel):
    """Schema for updating an appointment request status or notes."""

    status: AppointmentRequestStatus | None = Field(default=None)
    notes: str | None = Field(default=None, max_length=2000)


class AppointmentRequestApprovePayload(AgeOrDob):
    """Payload for approving an appointment request and scheduling an appointment.

    `age` and `date_of_birth` are needed only when approving creates a new
    patient and the request has no age (same rule as creating a patient, #87;
    "required" is checked in the service). Their values follow AgeOrDob: not a
    future day in India, and no older than the patient age limit."""

    therapist_id: UUID | None = Field(default=None, description="Assigned therapist staff user UUID.")
    scheduled_date: date | None = Field(default=None, description="Confirmed appointment date.")
    start_time: str | None = Field(default=None, description="Confirmed start time (HH:MM:SS format).")
    notes: str | None = Field(default=None, max_length=2000, description="Staff notes.")


class AppointmentRequestResponse(AppointmentRequestBase):
    """Schema representing a complete appointment request record."""

    # Output is never re-validated: an old row the migration could not read
    # must still be listed as it was typed.
    phone: str
    id: UUID
    clinic_id: UUID
    status: AppointmentRequestStatus
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AppointmentRequestListResponse(BaseModel):
    """Schema representing a paginated list of appointment requests."""

    items: list[AppointmentRequestResponse]
    total: int
    offset: int
    limit: int


class PublicClinicBrandingResponse(BaseModel):
    """Schema for public unauthenticated clinic branding endpoint."""

    clinic_id: UUID
    name: str
    slug: str | None = None
    logo_url: str | None = None
    brand_color: str | None = None
