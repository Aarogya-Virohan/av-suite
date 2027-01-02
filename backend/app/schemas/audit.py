from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AuditExportRequest(BaseModel):
    """Minimal context recorded when a client-side export completes."""

    entity_type: str = Field(min_length=1, max_length=100)
    row_count: int = Field(ge=0)

    model_config = ConfigDict(extra="forbid")

    @field_validator("entity_type")
    @classmethod
    def validate_entity_type(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("entity_type cannot be blank.")
        return value


class AuditLogCreate(BaseModel):
    """Schema for creating a new audit log entry."""

    user_id: UUID | None = Field(default=None, description="UUID of user executing action.")
    action: str = Field(..., min_length=1, max_length=100, description="Action performed (e.g. create, update, delete, payment).")
    entity_type: str = Field(..., min_length=1, max_length=100, description="Target entity type (e.g. patient, appointment, invoice).")
    entity_id: UUID | None = Field(default=None, description="Target entity UUID.")
    details: dict[str, Any] | None = Field(default=None, description="JSON metadata detailing action context.")


class AuditDiscount(BaseModel):
    """The discount an invoice was created with."""

    amount: str
    percent: str | None = None
    reason: str | None = None


class AuditContext(BaseModel):
    """Names and numbers behind an audit row, so the clinic screen never has to
    show a raw id. Filled by GET /audit only."""

    actor: str
    record: str | None = None
    patient: str | None = None
    target: str | None = None
    scheduled_at: datetime | None = None
    discount: AuditDiscount | None = None
    names: dict[str, str] = Field(default_factory=dict)


class AuditLogResponse(BaseModel):
    """Schema representing an audit log entry."""

    id: UUID
    clinic_id: UUID
    user_id: UUID | None
    action: str
    entity_type: str
    entity_id: UUID | None
    details: dict[str, Any] | None
    created_at: datetime
    context: AuditContext | None = None

    model_config = ConfigDict(from_attributes=True)


class AuditPerson(BaseModel):
    """One choice of the "Who" filter."""

    id: UUID
    name: str
    is_member: bool


class AuditLogListResponse(BaseModel):
    """Schema representing a paginated list of audit logs."""

    items: list[AuditLogResponse]
    total: int
    offset: int
    limit: int
