from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, ClassVar
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from app.enums.shared import Specialty


# --- Treatment Session Schemas ---


def _required_text(value: str | None) -> str:
    text = (value or "").strip()
    if not text:
        raise ValueError("Write what was done in this session.")
    return text


def _optional_text(value: str | None) -> str | None:
    return (value or "").strip() or None


# Only for what is sent in. Stored sessions are read as they are.
OptionalText = Annotated[str | None, AfterValidator(_optional_text)]


class TreatmentSessionBase(BaseModel):
    """Base fields for Treatment Session."""

    patient_id: UUID
    appointment_id: UUID | None = None
    therapist_id: UUID
    treatment_date: datetime
    pain_score: int | None = Field(default=None, ge=0, le=10)
    treatment: str
    home_advice: str | None = None
    notes: str | None = None
    finalized: bool = False


class TreatmentSessionCreate(TreatmentSessionBase):
    """Payload for creating a Treatment Session."""

    treatment: Annotated[str, AfterValidator(_required_text)]
    home_advice: OptionalText = None
    notes: OptionalText = None


class TreatmentSessionUpdate(BaseModel):
    """Payload for updating a Treatment Session."""

    appointment_id: UUID | None = None
    therapist_id: UUID | None = None
    treatment_date: datetime | None = None
    pain_score: int | None = Field(default=None, ge=0, le=10)
    # May be left out, but a session never loses its text.
    treatment: Annotated[str | None, AfterValidator(_required_text)] = None
    home_advice: OptionalText = None
    notes: OptionalText = None
    finalized: bool | None = None


class TreatmentSessionResponse(TreatmentSessionBase):
    """Response model for Treatment Session."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: UUID
    clinic_id: UUID
    created_at: datetime
    updated_at: datetime


class TreatmentSessionListResponse(BaseModel):
    """Paginated list response for Treatment Sessions."""

    items: list[TreatmentSessionResponse]
    total: int
    offset: int
    limit: int


# --- SOAP Assessment Schemas ---

class SoapAssessmentBase(BaseModel):
    """Base fields for SOAP Assessment."""

    patient_id: UUID
    appointment_id: UUID | None = None
    therapist_id: UUID | None = None
    specialty: Specialty
    diagnosis: str | None = None
    is_reassessment: bool = False
    finalized: bool = False
    form_data: dict[str, Any] = Field(default_factory=dict)


class SoapAssessmentCreate(SoapAssessmentBase):
    """Payload for creating a SOAP Assessment."""

    pass


class SoapAssessmentUpdate(BaseModel):
    """Payload for updating a SOAP Assessment."""

    appointment_id: UUID | None = None
    # Accepted from older pages and ignored: the author of a note never changes.
    therapist_id: UUID | None = None
    specialty: Specialty | None = None
    diagnosis: str | None = None
    is_reassessment: bool | None = None
    finalized: bool | None = None
    form_data: dict[str, Any] | None = None
    # The version the page was opened with. Left out: no check, as before.
    expected_updated_at: datetime | None = None


class SoapAssessmentResponse(SoapAssessmentBase):
    """Response model for SOAP Assessment."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: UUID
    clinic_id: UUID
    created_at: datetime
    updated_at: datetime
    # The author is therapist_id. finished_by_name: an admin who finished the
    # note of an author who no longer works in the clinic.
    author_name: str | None = None
    author_works_here: bool = False
    finished_by_name: str | None = None


class SoapAssessmentListResponse(BaseModel):
    """Paginated list response for SOAP Assessments."""

    items: list[SoapAssessmentResponse]
    total: int
    offset: int
    limit: int
