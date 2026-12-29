from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.enums.document import DocumentCategory


def clean_label(value: str | None) -> str | None:
    """Trimmed; only spaces is refused."""
    if value is None:
        return None
    value = value.strip()
    if not value:
        raise ValueError("Document label is required")
    return value


def clean_notes(value: str | None) -> str | None:
    """Trimmed, blank as null."""
    return (value or "").strip() or None


class PatientDocumentBase(BaseModel):
    """Base schema for patient document payload validation."""

    label: str = Field(..., min_length=1, max_length=255, description="Human readable title or document label.")
    file_type: str = Field(..., min_length=1, max_length=100, description="MIME type or file extension.")
    category: DocumentCategory = Field(default=DocumentCategory.OTHER, description="Document classification category.")
    notes: str | None = Field(default=None, max_length=2000, description="Optional notes or observations.")


class PatientDocumentCreate(PatientDocumentBase):
    """Schema for registering a new patient document."""

    patient_id: UUID = Field(..., description="Target patient UUID.")
    treatment_id: UUID | None = Field(default=None, description="Optional linked treatment session UUID.")
    uploaded_by: UUID | None = Field(default=None, description="Optional uploader staff UUID.")
    file_url: str = Field(..., min_length=1, max_length=1024, description="Storage location URL or path.")
    file_size: int | None = Field(default=None, ge=0, description="File size in bytes.")

    _label = field_validator("label")(clean_label)
    _notes = field_validator("notes")(clean_notes)


class PatientDocumentUpdate(BaseModel):
    """Schema for updating an existing document metadata record."""

    label: str | None = Field(default=None, min_length=1, max_length=255)
    category: DocumentCategory | None = Field(default=None)
    notes: str | None = Field(default=None, max_length=2000)

    _label = field_validator("label")(clean_label)
    _notes = field_validator("notes")(clean_notes)


class PatientDocumentResponse(PatientDocumentBase):
    """Schema representing a full patient document record."""

    # A restricted document (L-PERM) is sent without its details.
    label: str
    file_type: str
    category: DocumentCategory | None
    # Stored text is never checked again when it is read.
    notes: str | None = None
    id: UUID
    clinic_id: UUID
    patient_id: UUID
    treatment_id: UUID | None
    uploaded_by: UUID | None
    file_url: str
    file_size: int | None
    created_at: datetime
    updated_at: datetime
    uploaded_by_name: str | None = None
    restricted: bool = False
    can_open: bool = True
    can_remove: bool = False

    model_config = ConfigDict(from_attributes=True)


class PatientDocumentListResponse(BaseModel):
    """Schema representing a paginated list of patient documents."""

    items: list[PatientDocumentResponse]
    total: int
    offset: int
    limit: int
