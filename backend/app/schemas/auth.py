from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.security import check_password_byte_length


class RegisterRequest(BaseModel):
    clinic_name: str = Field(min_length=1, max_length=255)
    email: EmailStr
    password: str
    first_name: str
    last_name: str

    @field_validator("clinic_name", mode="before")
    @classmethod
    def normalize_clinic_name(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, value: str) -> str:
        return check_password_byte_length(value)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    clinic_id: UUID | None = None
    # AUTH-b: "remember this computer". Only ever skips the code, never the
    # password. Missing, wrong or old: the normal code step, never an error.
    remember_token: Optional[str] = Field(default=None, max_length=2048)


class WorkspaceSwitchRequest(BaseModel):
    clinic_id: UUID


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str

    @field_validator("current_password", "new_password")
    @classmethod
    def fits_bcrypt(cls, value: str) -> str:
        # A 73+ byte value could never be a stored password; refuse it before bcrypt does.
        return check_password_byte_length(value)


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    # Plain strings: a wrong token answers RESET_LINK_INVALID and a weak or too
    # long password PASSWORD_POLICY, both from the service.
    token: str
    new_password: str


class PasswordResetAvailable(BaseModel):
    available: bool


class PasswordResetMessage(BaseModel):
    message: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    # D-045: true while the account still has a temporary password; the CRM then
    # shows the forced change screen and every other route answers 403.
    must_change_password: bool = False
    # AUTH-b: the clinic asks this person to set up two-step sign-in first; until
    # then only the setup routes answer (403 TWO_STEP_SETUP_REQUIRED elsewhere).
    two_step_setup_required: bool = False
    # AUTH-b: set only on the answer to a code with remember=true.
    remember_token: Optional[str] = None
    remember_until: Optional[datetime] = None


class LoginCodeRequest(BaseModel):
    """Second step of sign-in: the code from the authenticator app, or one
    recovery code, and (for someone in several workspaces) the chosen one."""

    challenge_token: str = Field(min_length=10, max_length=2048)
    code: Optional[str] = Field(default=None, max_length=12)
    recovery_code: Optional[str] = Field(default=None, max_length=20)
    clinic_id: Optional[UUID] = None
    remember: bool = False


from uuid import UUID
from typing import Dict, Literal, Optional

class UserInfoResponse(BaseModel):
    id: UUID
    clinic_id: UUID
    email: EmailStr
    name_prefix: Optional[str] = None
    first_name: str
    last_name: str
    role: str
    is_active: bool
    must_change_password: bool = False

class ClinicInfoResponse(BaseModel):
    id: UUID
    name: str
    slug: Optional[str] = None
    code: Optional[str] = None
    branding_logo_url: Optional[str] = None
    client_type: Literal["clinic", "hospital", "home_care"] = "clinic"
    branding_color: Optional[str] = None

class AuthMeResponse(BaseModel):
    user: UserInfoResponse
    clinic: ClinicInfoResponse
    capabilities: Dict[str, str]

