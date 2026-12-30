from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.enums.lead import LeadStage, LeadSource, LeadLostReason
from pydantic import model_validator

from app.schemas.age_dob import RequiredAgeOrDob
from app.utils.phone import INVALID_PHONE_MESSAGE, OptionalPhoneNumber, PhoneNumber


LEAD_NAME_MAX = 255
NAME_MISSING = "Enter a name"
NAME_TOO_LONG = f"The name can have at most {LEAD_NAME_MAX} letters"


def check_lead_name(value: object) -> object:
    """Typed lead name: outer spaces removed, not empty, not longer than the column."""

    if not isinstance(value, str):
        return value
    value = value.strip()
    if not value:
        raise ValueError(NAME_MISSING)
    if len(value) > LEAD_NAME_MAX:
        raise ValueError(NAME_TOO_LONG)
    return value


class LeadBase(BaseModel):
    """Base schema for lead payload data."""

    name: str = Field(..., min_length=1, max_length=LEAD_NAME_MAX, description="Full name of prospective patient lead.")
    phone: PhoneNumber = Field(..., description="Contact phone number. Stored with the country code.")
    email: EmailStr | str | None = Field(default=None, max_length=255, description="Contact email address.")
    source: LeadSource | None = Field(default=None, description="Lead acquisition source.")
    stage: LeadStage = Field(default=LeadStage.NEW, description="Lifecycle stage of lead.")
    notes: str | None = Field(default=None, max_length=2000, description="Internal notes regarding lead.")
    lost_reason: LeadLostReason | None = None
    lost_remark: str | None = Field(default=None, max_length=500)


class LeadCreate(LeadBase):
    """Schema for creating a new lead."""

    assigned_to: UUID | None = Field(default=None, description="Assigned staff member user UUID.")

    _check_name = field_validator("name", mode="before")(check_lead_name)

    # The rules live on the input schema only. LeadResponse also extends
    # LeadBase, and leads marked lost before reasons existed have none; a
    # rule there made GET /leads fail for the whole clinic.
    @model_validator(mode="after")
    def validate_lost_reason_remark(self):
        if self.stage == LeadStage.LOST and self.lost_reason is None:
            raise ValueError("lost_reason is required when stage is 'lost'")
        if (
            self.stage == LeadStage.LOST
            and self.lost_reason == LeadLostReason.OTHER
            and not self.lost_remark
        ):
            raise ValueError("lost_remark is required when lost_reason is 'other'")
        return self


class LeadUpdate(BaseModel):
    """Schema for updating an existing lead."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    phone: PhoneNumber | None = Field(default=None)
    email: EmailStr | str | None = Field(default=None, max_length=255)
    source: LeadSource | None = Field(default=None)
    stage: LeadStage | None = Field(default=None)
    assigned_to: UUID | None = Field(default=None)
    notes: str | None = Field(default=None, max_length=2000)
    lost_reason: LeadLostReason | None = None
    lost_remark: str | None = Field(default=None, max_length=500)
    expected_updated_at: datetime | None = Field(
        default=None,
        description="updated_at of the version the change was made on. When it is no longer current, nothing is saved (409).",
    )

    _check_name = field_validator("name", mode="before")(check_lead_name)

    @field_validator("name", "phone", "stage", mode="before")
    @classmethod
    def required_fields_stay_filled(cls, v, info):
        # These columns cannot be empty. Leaving a field out keeps it as it is.
        if v is None:
            raise ValueError(
                {"name": NAME_MISSING, "phone": INVALID_PHONE_MESSAGE, "stage": "Choose a stage"}[info.field_name]
            )
        return v

    @model_validator(mode="after")
    def validate_lost_fields_require_transition(self):
        if (
            self.stage is not None
            and self.stage != LeadStage.LOST
            and (self.lost_reason is not None or self.lost_remark is not None)
        ):
            raise ValueError("lost fields can only be updated while stage is 'lost'")
        return self


class LeadResponse(LeadBase):
    """Schema representing full details of a lead."""

    # Output is never re-validated (an old row stays readable as typed).
    name: str
    phone: str
    email: str | None = None
    notes: str | None = None
    lost_remark: str | None = None
    id: UUID
    clinic_id: UUID
    assigned_to: UUID | None
    converted_patient_id: UUID | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LeadListResponse(BaseModel):
    """Schema representing a paginated list of leads."""

    items: list[LeadResponse]
    total: int
    offset: int
    limit: int


class LeadConvertRequest(RequiredAgeOrDob):
    """Body of POST /leads/{id}/convert. A lead has no age, so converting asks
    for it: age or date of birth, the same rule as creating a patient (#87).

    The names are optional: without them the lead's name is split at the first
    space, as always. Either way the service checks them with the patient rule."""

    first_name: str | None = Field(default=None, description="Patient's first name. Left out: taken from the lead.")
    last_name: str | None = Field(default=None, description="Patient's last name. Left out: taken from the lead.")


class LeadConvertResponse(BaseModel):
    """Response schema returned after converting a lead into a patient."""

    lead: LeadResponse
    patient_id: UUID


class LeadExportLog(BaseModel):
    """What a finished leads CSV download contained. The file is built in the
    browser, so the screen reports it."""

    model_config = ConfigDict(extra="forbid")

    row_count: int = Field(ge=0, le=100000)
    search: str | None = Field(default=None, max_length=200, description="Search text the rows were filtered by.")
    stage: LeadStage | None = Field(default=None, description="Stage filter, if one was on.")
    source: LeadSource | None = Field(default=None, description="Source filter, if one was on.")
    assigned_to: UUID | None = Field(default=None, description="Assigned-to filter, if one was on.")
    start_date: date | None = Field(default=None, description="Created on or after (India day).")
    end_date: date | None = Field(default=None, description="Created on or before (India day).")
