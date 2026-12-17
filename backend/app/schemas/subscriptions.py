"""Request bodies and public views of the subscription routes."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator

from app.utils.phone import PhoneNumber


class NewClinicCheckoutBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=False, hide_input_in_errors=True)

    plan_id: UUID
    clinic_name: str = Field(min_length=1, max_length=255)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: EmailStr = Field(max_length=255)
    phone: PhoneNumber
    password: SecretStr = Field(max_length=200)
    address: str = Field(min_length=1, max_length=500)
    city: str = Field(min_length=1, max_length=120)
    state: str = Field(min_length=1, max_length=120)
    pincode: str = Field(pattern=r"^[1-9][0-9]{5}$")
    gstin: str | None = Field(default=None, max_length=15)

    @field_validator("clinic_name", "first_name", "last_name", "address", "city", "pincode",
                     mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("gstin", mode="before")
    @classmethod
    def _gstin(cls, value: object) -> object:
        return (value.strip().upper() or None) if isinstance(value, str) else value


class ClinicCheckoutBody(BaseModel):
    plan_id: UUID
    billing_state: str | None = Field(default=None, max_length=120)


class ConfirmBody(BaseModel):
    razorpay_payment_id: str = Field(min_length=1, max_length=64)
    razorpay_signature: str = Field(min_length=1, max_length=128)


class ToolView(BaseModel):
    id: str
    name: str


class PublicPlan(BaseModel):
    id: UUID
    slug: str
    name: str
    billing_period: str
    billing_interval: int
    price_paise: int
    gst_rate: float
    total_paise: int
    currency: str
    tools: list[ToolView]
