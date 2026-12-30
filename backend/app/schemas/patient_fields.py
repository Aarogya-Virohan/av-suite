"""The details a person is asked for about themselves, defined once.

Two things are built on this base: the staff "Add Patient" schema
(app/schemas/patient.py) and the public patient form
(app/schemas/booking.py). A field added here reaches both, and
tests/test_patient_form.py fails when Add Patient gets a field the public form
does not ask for.

Everything here is for input. What the API sends back (PatientRead) is not built
on this base, so a stored row stays readable whatever it contains.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Optional

from pydantic import BaseModel, ValidationInfo, field_validator

from app.core.timezone import clinic_today
from app.enums.shared import Gender
from app.utils.phone import OptionalPhoneNumber

NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .'-]{0,99}$")
NAME_MESSAGE = "Name may only contain letters, spaces, hyphens, apostrophes, and periods"


REFERRAL_SOURCE_MAX = 255  # patients.referral_source


def clean_referral_source(value: Optional[str]) -> Optional[str]:
    """Trimmed, blank as null, and never longer than the column."""
    value = (value or "").strip()
    if len(value) > REFERRAL_SOURCE_MAX:
        raise ValueError(f"Referral source can have at most {REFERRAL_SOURCE_MAX} characters")
    return value or None


def clean_chief_complaint(value: Optional[str]) -> Optional[str]:
    """Trimmed; only spaces is refused. Left out, null or "" stays allowed: the
    Exercise Library adds patients without a complaint."""
    if not value:
        return value
    value = value.strip()
    if not value:
        raise ValueError("Chief complaint is required")
    return value


def check_age_range(value: Optional[int]) -> Optional[int]:
    if value is not None and (value < 0 or value > 130):
        raise ValueError("Age must be between 0 and 130")
    return value


class PatientFields(BaseModel):
    first_name: str
    last_name: str
    date_of_birth: Optional[date] = None
    phone: OptionalPhoneNumber = None
    gender: Optional[Gender] = None
    chief_complaint: Optional[str] = None
    referral_source: Optional[str] = None
    age: Optional[int] = None

    @field_validator("first_name", "last_name")
    @classmethod
    def validate_name(cls, v: str, info: ValidationInfo) -> str:
        v = v.strip()
        if not v:
            if info.field_name == "last_name":
                return v
            raise ValueError("First name cannot be empty")
        if not NAME_PATTERN.match(v):
            raise ValueError(NAME_MESSAGE)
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
