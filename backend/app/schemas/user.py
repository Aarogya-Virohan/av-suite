from __future__ import annotations

from datetime import datetime
from typing import ClassVar, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.core.security import check_password_byte_length
from app.enums.user import UserRole, normalize_user_role
from app.utils.phone import OptionalPhoneNumber, PhoneNumber


class UserBase(BaseModel):
    """Shared user fields for CRM API contracts."""

    name: str = Field(min_length=1, max_length=255)
    email: EmailStr
    phone: OptionalPhoneNumber = None
    role: UserRole
    is_active: bool = True

    @field_validator("role", mode="before")
    @classmethod
    def normalize_role(cls, value: object) -> UserRole:
        """Normalize SRS and AV Suite role values to the canonical CRM enum."""

        if not isinstance(value, (str, UserRole)):
            raise ValueError("Unsupported user role")

        return normalize_user_role(value)


class UserCreate(UserBase):
    """User creation payload with AV Suite first/last name compatibility."""

    name: str = Field(default="", max_length=255)
    password: str = Field(min_length=8, max_length=128)
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    # BE-1: tool checkboxes to switch on for the new user. None / [] = none.
    # Keys: "psycho-social-screening", "exercise-library", "posture-tool".
    tools: list[str] | None = None
    # L-PERM: access items to switch away from the role standard (needs permissions.edit).
    access: dict[str, bool] | None = None

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, value: str) -> str:
        return check_password_byte_length(value)

    @model_validator(mode="after")
    def apply_name_compatibility(self) -> Self:
        """Populate the SRS name field from AV Suite first/last fields when provided."""

        canonical_name = self.name.strip()
        if canonical_name:
            self.name = canonical_name
            return self

        name_parts = [name_part.strip() for name_part in (self.first_name, self.last_name) if name_part]
        if not name_parts:
            raise ValueError("name or first_name/last_name is required")

        self.name = " ".join(name_parts)
        return self


class UserUpdate(BaseModel):
    """User update payload."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    email: EmailStr | None = None
    phone: OptionalPhoneNumber = None
    role: UserRole | None = None
    is_active: bool | None = None

    @field_validator("role", mode="before")
    @classmethod
    def normalize_role(cls, value: object) -> UserRole | None:
        """Normalize optional SRS and AV Suite role values."""

        if value is None:
            return None

        if not isinstance(value, (str, UserRole)):
            raise ValueError("Unsupported user role")

        return normalize_user_role(value)


class UserRead(UserBase):
    """User response payload."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    # Output is never re-validated (an old row stays readable as typed).
    phone: str | None = None
    id: UUID
    clinic_id: UUID
    first_name: str | None = None
    last_name: str | None = None
    # BE-1: tool checkbox state per tool key (effective, role template included).
    tools: dict[str, bool] | None = None
    # D-045: true until the person has replaced the temporary password.
    must_change_password: bool = False
    # The clinic owner (services/clinic_owner.clinic_owner_id).
    is_owner: bool = False
    # POST /users only: the email belonged to someone removed from this clinic
    # earlier, and that account is back (name and earlier records unchanged).
    returned: bool = False
    created_at: datetime
    updated_at: datetime


class UserToolsUpdate(BaseModel):
    """BE-1: PUT /users/{id}/tools. Exactly these tools end up on; others off."""

    tools: list[str]


class UserToolsRead(BaseModel):
    """BE-1: checkbox state for one user plus what the clinic plan allows."""

    user_id: UUID
    role: UserRole
    tools: dict[str, bool]
    available: dict[str, bool]
    labels: dict[str, str]


class AccessItemRead(BaseModel):
    """L-PERM: one access area or additional permission of a user."""

    key: str
    label: str
    description: str
    state: str  # on | off | partial
    available: bool
    note: str | None = None
    standard: bool
    # Whether the person asking may switch this item on (S-D-044). Off stays possible.
    can_change: bool = True


class AccessOptionsRead(BaseModel):
    """L-PERM: the standard of a role, used while adding a user."""

    role: UserRole
    areas: list[AccessItemRead]
    additional: list[AccessItemRead]


class UserAccessRead(AccessOptionsRead):
    user_id: UUID
    name: str
    tools: dict[str, bool]
    tools_available: dict[str, bool]
    # This user is the clinic owner (services/clinic_owner.clinic_owner_id).
    is_owner: bool = False


class UserAccessUpdate(BaseModel):
    """L-PERM: PUT /users/{id}/access. Only the named items change.
    `tools` (optional) = the full list of tools that should be on."""

    access: dict[str, bool] = Field(default_factory=dict)
    tools: list[str] | None = None


class AccessChangeRead(BaseModel):
    label: str
    before: str
    after: str


class StandardAccessRead(BaseModel):
    changes: list[AccessChangeRead]
