"""Request bodies and public views of the subscription routes."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.utils.phone import PhoneNumber


BillingPeriod = Literal["monthly", "yearly"]
ToolKeys = Annotated[list[Annotated[str, Field(max_length=64)]], Field(max_length=20)]


class _Purchase(BaseModel):
    """Either plan_id, or tools + billing_period + expected_total_paise; the
    service refuses anything else (CHECKOUT_CHOICE_INVALID)."""

    plan_id: UUID | None = None
    tools: ToolKeys | None = None
    billing_period: BillingPeriod | None = None
    expected_total_paise: int | None = None


class QuoteBody(BaseModel):
    tools: ToolKeys
    billing_period: BillingPeriod


class NewClinicCheckoutBody(_Purchase):
    model_config = ConfigDict(str_strip_whitespace=False, hide_input_in_errors=True)

    clinic_name: str = Field(min_length=1, max_length=255)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: EmailStr = Field(max_length=255)
    phone: PhoneNumber
    address: str = Field(min_length=1, max_length=500)
    city: str = Field(min_length=1, max_length=120)
    state: str = Field(min_length=1, max_length=120)
    pincode: str = Field(pattern=r"^[1-9][0-9]{5}$")
    gstin: str | None = Field(default=None, max_length=15)

    @model_validator(mode="before")
    @classmethod
    def _no_password(cls, data: object) -> object:
        """An old client may still send one. Dropped first, because the 422 for a
        missing field repeats the whole body."""
        if isinstance(data, dict) and "password" in data:
            return {name: value for name, value in data.items() if name != "password"}
        return data

    @field_validator("clinic_name", "first_name", "last_name", "address", "city", "pincode",
                     mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("gstin", mode="before")
    @classmethod
    def _gstin(cls, value: object) -> object:
        return (value.strip().upper() or None) if isinstance(value, str) else value


class ClinicCheckoutBody(_Purchase):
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


class ToolPrice(BaseModel):
    """One tool for one billing period."""

    id: str
    name: str
    price_paise: int
    price_version: int
    billing_period: str
    billing_interval: int
    gst_rate: float
    gst_paise: int
    total_paise: int
    currency: str


class QuoteTool(ToolView):
    price_paise: int
    price_version: int


class CartQuote(BaseModel):
    tools: list[QuoteTool]
    billing_period: str
    billing_interval: int
    price_paise: int
    discount_paise: int
    gst_rate: float
    gst_paise: int
    total_paise: int
    currency: str
