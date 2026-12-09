"""Age or date of birth, the one rule for every way a patient is created or
edited (#87 patient create, CRM batch 2 lead convert and booking approve, and
L-FORM issue 8: the two must agree).

Posture reports need the patient's age, so a new patient record never starts
without either an age or a date of birth. When both are given, the age worked
out from the date of birth may differ from the age given by one year at most.

Every screen and report shows one age, from `current_age`: the date of birth
when there is one, else the stored age."""

from __future__ import annotations

from datetime import date
from typing import Optional

from pydantic import BaseModel, field_validator, model_validator

from app.core.timezone import clinic_today

AGE_OR_DOB_REQUIRED = "Age or date of birth is required"
AGE_DOB_MISMATCH = "Age and date of birth do not match."
DOB_NOT_READABLE = "Enter a valid date of birth"
MAX_AGE = 130
# A person who is 19 may be 18 or 20 by the date of birth (a birthday just
# passed or just ahead, a rounded age). More than this is a wrong entry.
MAX_AGE_DIFFERENCE = 1


def age_from_dob(dob: date, today: date | None = None) -> int | None:
    """Whole years on `today` (the clinic's today by default); None for a date in the future."""
    today = today or clinic_today()
    years = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    return years if years >= 0 else None


def current_age(age: int | None, dob: date | None, today: date | None = None) -> int | None:
    """The age to show anywhere: from the date of birth when there is one, else the stored age."""
    if dob is not None:
        computed = age_from_dob(dob, today)
        if computed is not None:
            return computed
    return age


def dob_matches_age(age: int | None, dob: date | None, today: date | None = None) -> bool:
    """True unless both are given and the date of birth gives an age more than a year away."""
    if age is None or dob is None:
        return True
    computed = age_from_dob(dob, today)
    return computed is None or abs(computed - age) <= MAX_AGE_DIFFERENCE


def check_age_matches_dob(age: int | None, dob: date | None) -> None:
    """Raise ValueError(AGE_DOB_MISMATCH) for a mismatch. For the places that
    combine a stored value with a new one (edit, accepting a request)."""
    if not dob_matches_age(age, dob):
        raise ValueError(AGE_DOB_MISMATCH)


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

    @model_validator(mode="after")
    def _age_agrees_with_dob(self):
        check_age_matches_dob(self.age, self.date_of_birth)
        return self


class RequiredAgeOrDob(AgeOrDob):
    """The same, and at least one of the two must be given."""

    @model_validator(mode="after")
    def _one_of_them(self):
        if self.age is None and self.date_of_birth is None:
            raise ValueError(AGE_OR_DOB_REQUIRED)
        return self
