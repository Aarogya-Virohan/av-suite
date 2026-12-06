"""Age or date of birth, the one rule for every way a patient gets created
(#87 patient create, CRM batch 2 lead convert and booking approve).

Posture reports need the patient's age, so a new patient record never starts
without either an age or a date of birth."""

from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel, field_validator, model_validator

from app.core.timezone import clinic_today

AGE_OR_DOB_REQUIRED = "Age or date of birth is required"
DOB_NOT_READABLE = "Enter a valid date of birth"
MAX_AGE = 130


class AgeOrDob(BaseModel):
    """Optional age and date of birth with the same checks as PatientBase."""

    age: Optional[int] = None
    date_of_birth: Optional[date] = None

    @field_validator("age")
    @classmethod
    def _age_range(cls, v: Optional[int]) -> Optional[int]:
        if v is not None and (v < 0 or v > MAX_AGE):
            raise ValueError("Age must be between 0 and 130")
        return v

    @field_validator("date_of_birth", mode="before")
    @classmethod
    def _dob_range(cls, v):
        if v is None or v == "":
            return None
        # A day that does not exist (30 February) or text that is not a date
        # gets a plain sentence, not the parser's own wording.
        if isinstance(v, str):
            try:
                v = date.fromisoformat(v)
            except ValueError:
                raise ValueError(DOB_NOT_READABLE) from None
        if not isinstance(v, date):
            raise ValueError(DOB_NOT_READABLE)
        if v > clinic_today():
            raise ValueError("Date of birth cannot be in the future")
        if v.year < clinic_today().year - MAX_AGE:
            raise ValueError("Date of birth is not valid")
        return v


class RequiredAgeOrDob(AgeOrDob):
    """The same, and at least one of the two must be given."""

    @model_validator(mode="after")
    def _one_of_them(self):
        if self.age is None and self.date_of_birth is None:
            raise ValueError(AGE_OR_DOB_REQUIRED)
        return self
