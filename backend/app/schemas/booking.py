from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.timezone import clinic_today
from app.enums.booking import AppointmentRequestStatus
from app.enums.document import DocumentCategory
from app.schemas.age_dob import AGE_OR_DOB_REQUIRED, AgeOrDob, check_age_matches_dob
from app.schemas.patient_fields import PatientFields, check_age_range
from app.utils.phone import PhoneNumber

CONSENT_REQUIRED = "Please agree so the clinic can use these details for your care."
CHOOSE_PATIENT = "Choose the patient or create a new one."
# The categories a patient can pick on the form. consent_form and other are for staff.
PATIENT_FORM_CATEGORIES: tuple[DocumentCategory, ...] = (
    DocumentCategory.MEDICAL_REPORT,
    DocumentCategory.X_RAY_SCAN,
    DocumentCategory.LAB_RESULT,
    DocumentCategory.PRESCRIPTION,
    DocumentCategory.ID_PROOF,
)
MAX_FORM_DOCUMENTS = 5
_CLOCK_TIME = re.compile(r"^(\d{1,2}):(\d{2})(?::00)?$")
MAX_PREFERRED_DAYS_AHEAD = 366


class AppointmentRequestCreate(PatientFields):
    """The public patient form: the Add Patient details (PatientFields) plus
    what only a patient sends: a preferred time, a language and consent.

    Required fields match the staff form (first and last name, phone, chief
    complaint, and age or date of birth)."""

    phone: PhoneNumber = Field(..., description="Contact phone number. Stored with the country code.")
    chief_complaint: str = Field(..., max_length=2000)
    referral_source: Optional[str] = Field(default=None, max_length=255)

    preferred_date: Optional[date] = None
    # The exact time picked on the clock, "HH:MM" (24 hour). Only meaningful with a date.
    preferred_time: Optional[time] = None
    notes: Optional[str] = Field(default=None, max_length=2000)
    # A new language needs only a dictionary file in the CRM, no change here.
    preferred_language: str = Field(default="en", pattern=r"^[a-z]{2,3}$")
    consent: bool = False
    # Honeypot: people never see this field, so a value means a script filled it.
    website: Optional[str] = Field(default=None, max_length=2000)
    turnstile_token: Optional[str] = Field(default=None, max_length=4096)

    @field_validator("last_name")
    @classmethod
    def _last_name_required(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Last name is required")
        return v

    @field_validator("chief_complaint")
    @classmethod
    def _complaint_required(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Chief complaint is required")
        return v

    @field_validator("referral_source", "notes")
    @classmethod
    def _blank_is_none(cls, v: Optional[str]) -> Optional[str]:
        v = (v or "").strip()
        return v or None

    @field_validator("age")
    @classmethod
    def _age(cls, v: Optional[int]) -> Optional[int]:
        return check_age_range(v)

    @field_validator("preferred_time", mode="before")
    @classmethod
    def _clock_time(cls, v):
        if v is None or v == "":
            return None
        if isinstance(v, time):
            return v.replace(second=0, microsecond=0)
        match = _CLOCK_TIME.match(v.strip()) if isinstance(v, str) else None
        if not match or int(match.group(1)) > 23 or int(match.group(2)) > 59:
            raise ValueError("Choose a valid time")
        return time(int(match.group(1)), int(match.group(2)))

    @field_validator("preferred_date", mode="before")
    @classmethod
    def _blank_date(cls, v):
        return None if v == "" else v

    @field_validator("preferred_date")
    @classmethod
    def _date_range(cls, v: Optional[date]) -> Optional[date]:
        if v is None:
            return v
        today = clinic_today()
        if v < today or v > today + timedelta(days=MAX_PREFERRED_DAYS_AHEAD):
            raise ValueError("Choose a date from today onwards")
        return v

    @model_validator(mode="after")
    def _rules(self):
        if self.age is None and self.date_of_birth is None:
            raise ValueError(AGE_OR_DOB_REQUIRED)
        check_age_matches_dob(self.age, self.date_of_birth)
        if not self.consent:
            raise ValueError(CONSENT_REQUIRED)
        if self.preferred_date is None:
            self.preferred_time = None
        return self


class PublicSubmissionResponse(BaseModel):
    """What the person who sent the form gets back: none of what they typed."""

    id: UUID
    clinic_id: UUID
    has_preferred_date: bool


class AppointmentRequestUpdate(BaseModel):
    """Staff notes on a request. The status changes only through accept or decline."""

    status: AppointmentRequestStatus | None = Field(default=None)
    notes: str | None = Field(default=None, max_length=2000)


class AppointmentRequestApprovePayload(AgeOrDob):
    """Accepting a request. Staff always say who the person is: an existing
    patient (`patient_id`) or a new one (`create_new`).

    `book_appointment=false` adds the patient only (no therapist, no visit).
    `age` and `date_of_birth` are needed only when a new patient is created from
    an older request that has neither."""

    patient_id: UUID | None = None
    create_new: bool = False
    book_appointment: bool = True
    therapist_id: UUID | None = Field(default=None, description="Assigned therapist staff user UUID.")
    scheduled_date: date | None = Field(default=None, description="Confirmed appointment date.")
    start_time: str | None = Field(default=None, description="Confirmed start time (HH:MM:SS format).")
    notes: str | None = Field(default=None, max_length=2000, description="Staff notes.")


class AppointmentRequestResponse(BaseModel):
    """An appointment request as staff see it. Output is never re-validated: an
    old row must still be listed as it was typed."""

    id: UUID
    clinic_id: UUID
    name: str
    first_name: str | None = None
    last_name: str | None = None
    phone: str
    age: int | None = None
    date_of_birth: date | None = None
    gender: str | None = None
    chief_complaint: str | None = None
    referral_source: str | None = None
    notes: str | None = None
    preferred_date: date | None = None
    preferred_time: time | None = None
    preferred_language: str | None = None
    consent_at: datetime | None = None
    status: AppointmentRequestStatus
    created_at: datetime
    updated_at: datetime
    document_count: int = 0

    model_config = ConfigDict(from_attributes=True)


class RequestDocumentView(BaseModel):
    """One form document as this viewer may see it (services/document_access.py)."""

    id: UUID
    created_at: datetime
    restricted: bool = False
    can_open: bool = True
    label: str
    category: DocumentCategory | None = None
    file_type: str = ""
    file_size: int | None = None


class PatientMatch(BaseModel):
    """A patient of this clinic with the same phone number."""

    id: UUID
    name: str
    age: int | None = None
    patient_number: str


class AppointmentRequestDetail(AppointmentRequestResponse):
    documents: list[RequestDocumentView] = Field(default_factory=list)
    matches: list[PatientMatch] = Field(default_factory=list)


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
    documents_enabled: bool = True
