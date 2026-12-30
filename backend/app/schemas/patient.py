from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator, ValidationInfo
import uuid
from typing import Optional
from datetime import date, datetime

from app.core.timezone import clinic_today
from app.enums.shared import Gender
from app.schemas.age_dob import check_age_matches_dob, current_age
from app.schemas.patient_fields import (
    NAME_PATTERN,
    PatientFields,
    check_age_range,
    clean_chief_complaint,
    clean_referral_source,
)
from app.utils.phone import OptionalPhoneNumber


def check_preferred_language(value):
    """Staff-chosen language: "" or null -> null, else a code offered in this environment.

    Uses offered_codes() so a language that is not live yet in production is
    refused there (and accepted on staging), like the public pages.
    """
    from app.i18n import normalize_language, offered_codes

    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Preferred language is not valid")
    if not value.strip():
        return None
    code = normalize_language(value)
    if code is None or code not in offered_codes():
        raise ValueError("Preferred language is not available")
    return code


class PatientBase(PatientFields):
    status: Optional[str] = "active"

class PatientCreate(PatientBase):
    user_id: Optional[uuid.UUID] = None
    # Chosen by staff for a walk-in patient; empty means English.
    preferred_language: Optional[str] = None

    @field_validator("preferred_language", mode="before")
    @classmethod
    def validate_preferred_language(cls, v):
        return check_preferred_language(v)

    @field_validator("referral_source")
    @classmethod
    def validate_referral_source(cls, v: Optional[str]) -> Optional[str]:
        return clean_referral_source(v)

    @field_validator("chief_complaint")
    @classmethod
    def validate_chief_complaint(cls, v: Optional[str]) -> Optional[str]:
        return clean_chief_complaint(v)

    @field_validator("age")
    @classmethod
    def validate_age(cls, v: Optional[int]) -> Optional[int]:
        return check_age_range(v)

    @model_validator(mode="after")
    def require_age_or_dob(self) -> "PatientCreate":
        # Posture reports need the patient's age. Patients created before this
        # rule (no age, no date of birth) keep working; only new patients are
        # checked here (see PATCH /patients/{id} for edits).
        if self.age is None and self.date_of_birth is None:
            raise ValueError("Age or date of birth is required")
        # The two must agree (one year apart at most): see schemas/age_dob.py.
        check_age_matches_dob(self.age, self.date_of_birth)
        return self

class PatientUpdate(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    date_of_birth: Optional[date] = None
    phone: OptionalPhoneNumber = None
    user_id: Optional[uuid.UUID] = None
    gender: Optional[Gender] = None
    chief_complaint: Optional[str] = None
    referral_source: Optional[str] = None
    status: Optional[str] = None
    age: Optional[int] = None
    # null or "" clears it (the route keeps explicitly sent nulls).
    preferred_language: Optional[str] = None
    # The updated_at the page was showing. Not a patient field, so it is never
    # part of model_dump(); see patient_service.update_patient.
    expected_updated_at: Optional[datetime] = Field(default=None, exclude=True)

    @field_validator("referral_source")
    @classmethod
    def validate_referral_source(cls, v: Optional[str]) -> Optional[str]:
        return clean_referral_source(v)

    @field_validator("chief_complaint")
    @classmethod
    def validate_chief_complaint(cls, v: Optional[str]) -> Optional[str]:
        return clean_chief_complaint(v)

    @field_validator("preferred_language", mode="before")
    @classmethod
    def validate_preferred_language(cls, v):
        return check_preferred_language(v)

    @field_validator("age")
    @classmethod
    def validate_age(cls, v: Optional[int]) -> Optional[int]:
        if v is None:
            return v
        if v < 0 or v > 130:
            raise ValueError("Age must be between 0 and 130")
        return v

    @field_validator("first_name", "last_name")
    @classmethod
    def validate_name(cls, v: Optional[str], info: ValidationInfo) -> Optional[str]:
        if v is None:
            return v
        v = v.strip()
        if not v:
            if info.field_name == "last_name":
                return v
            raise ValueError("First name cannot be empty")
        if not NAME_PATTERN.match(v):
            raise ValueError(
                "Name may only contain letters, spaces, hyphens, apostrophes, and periods"
            )
        return v

    @field_validator("date_of_birth", mode="before")   
    @classmethod
    def validate_dob(cls, v):
        if v is None or v == "":
            return None
        if isinstance(v, str):
            v = date.fromisoformat(v)
        if v > clinic_today():
            raise ValueError("Date of birth cannot be in the future")
        if v.year < clinic_today().year - 130:
            raise ValueError("Date of birth is not valid")
        return v

    @model_validator(mode="after")
    def check_age_and_dob_agree(self) -> "PatientUpdate":
        # Both sent together. When only one is sent, the route compares it
        # with the stored other one.
        check_age_matches_dob(self.age, self.date_of_birth)
        return self


class PatientRead(BaseModel):
    # Written out, not built on PatientBase: that base checks input (names, date
    # of birth, phone), and one stored row that breaks a rule made the whole
    # list answer 500. Output is never re-validated.
    first_name: str
    last_name: str
    date_of_birth: Optional[date] = None
    phone: Optional[str] = None
    gender: Optional[Gender] = None
    chief_complaint: Optional[str] = None
    referral_source: Optional[str] = None
    age: Optional[int] = None
    status: Optional[str] = "active"
    id: uuid.UUID
    clinic_id: uuid.UUID
    display_number: int
    user_id: Optional[uuid.UUID]
    created_at: datetime
    updated_at: datetime
    # Set by the patient form or by staff in Add / Edit patient.
    preferred_language: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode="after")
    def show_the_one_age(self) -> "PatientRead":
        # The same age on every screen: from the date of birth when there is
        # one, else the stored age (schemas/age_dob.py).
        self.age = current_age(self.age, self.date_of_birth)
        return self
