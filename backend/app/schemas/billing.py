from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, ClassVar
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.enums.billing import InvoiceStatus, PaymentMethod, PaymentStatus
from app.enums.package import PackageStatus


# --- Checks for new input ---
#
# Used on the Create / Update payloads only, never on a response: an old row
# must stay readable whatever it contains. The limits are the column sizes
# (NUMERIC(10, 2), INTEGER, VARCHAR(255)); beyond them the database answered 500.

MONEY_MAX = Decimal("99999999.99")
WHOLE_NUMBER_MAX = 2_147_483_647
TEXT_MAX = 255
_PAISA = Decimal("0.01")


def _money_limit(value: Decimal) -> Decimal:
    if value > MONEY_MAX:
        raise ValueError("The amount is too large. The highest possible amount is Rs. 9,99,99,999.99.")
    return value


def _exact_money(value: Decimal) -> Decimal:
    if _money_limit(value) != value.quantize(_PAISA):
        raise ValueError("An amount can have at most 2 decimals, e.g. 799.50.")
    return value


def _whole_number(value: int) -> int:
    if value > WHOLE_NUMBER_MAX:
        raise ValueError("The number is too large.")
    return value


def _text(missing: str, too_long: str):
    def check(value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError(missing)
        if len(value) > TEXT_MAX:
            raise ValueError(f"{too_long} is too long. Use at most {TEXT_MAX} characters.")
        return value

    return AfterValidator(check)


def _not_empty(value: Any) -> Any:
    if value is None:
        raise ValueError("This value cannot be empty.")
    return value


Money = Annotated[Decimal, AfterValidator(_exact_money)]
# A discount or tax may be a calculated value with more decimals; the service rounds it.
CalculatedMoney = Annotated[Decimal, AfterValidator(_money_limit)]
WholeNumber = Annotated[int, AfterValidator(_whole_number)]
PackageName = Annotated[str, _text("Enter a name for the package.", "The package name")]
LineText = Annotated[str, _text("Enter a description for every invoice line.", "The description of an invoice line")]


# --- Package Catalog Schemas ---

class PackageBase(BaseModel):
    """Base fields for clinic package catalogue."""

    name: str
    total_sessions: int = Field(gt=0)
    price: Decimal = Field(ge=Decimal("0.00"))
    validity_days: int = Field(gt=0)


class PackageCreate(PackageBase):
    """Payload to create a package in catalogue."""

    name: PackageName
    total_sessions: WholeNumber = Field(gt=0)
    price: Money = Field(ge=Decimal("0.00"))
    validity_days: WholeNumber = Field(gt=0)


class PackageUpdate(BaseModel):
    """Payload to update a package in catalogue."""

    name: PackageName | None = None
    total_sessions: WholeNumber | None = Field(default=None, gt=0)
    price: Money | None = Field(default=None, ge=Decimal("0.00"))
    validity_days: WholeNumber | None = Field(default=None, gt=0)
    status: PackageStatus | None = None
    # When the form was opened with this value and the package has changed
    # since, nothing is saved (409 CHANGED_ELSEWHERE). Missing: not checked.
    expected_updated_at: datetime | None = None

    _required = field_validator(
        "name", "total_sessions", "price", "validity_days", "status"
    )(_not_empty)


class PackageResponse(PackageBase):
    """Response payload for package catalogue."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    # No limits here: a stored row must stay readable whatever it contains.
    total_sessions: int
    price: Decimal
    validity_days: int
    id: UUID
    clinic_id: UUID
    status: PackageStatus
    created_at: datetime
    updated_at: datetime


class PackageListResponse(BaseModel):
    """Paginated list response for packages catalogue."""

    items: list[PackageResponse]
    total: int
    offset: int
    limit: int


# --- Patient Package Schemas ---

class PatientPackageBase(BaseModel):
    """Base fields for Patient Package."""

    patient_id: UUID
    package_id: UUID | None = None
    package_name: str
    total_sessions: int = Field(gt=0)
    price: Decimal = Field(ge=Decimal("0.00"))
    expires_at: datetime | None = None


class PatientPackageCreate(PatientPackageBase):
    """Payload to purchase a patient treatment package."""

    package_name: PackageName
    total_sessions: WholeNumber = Field(gt=0)
    price: Money = Field(ge=Decimal("0.00"))


class PatientPackageUpdate(BaseModel):
    """Payload to update a patient package."""

    completed_sessions: int | None = Field(default=None, ge=0)
    status: PackageStatus | None = None
    expires_at: datetime | None = None

    _required = field_validator("completed_sessions", "status")(_not_empty)


class PatientPackageResponse(PatientPackageBase):
    """Response payload for Patient Package."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    # No limits here: a stored row must stay readable whatever it contains.
    total_sessions: int
    price: Decimal
    id: UUID
    clinic_id: UUID
    completed_sessions: int
    sessions_remaining: int
    status: PackageStatus
    purchased_at: datetime
    created_at: datetime
    updated_at: datetime


class PatientPackageListResponse(BaseModel):
    """Paginated list response for Patient Packages."""

    items: list[PatientPackageResponse]
    total: int
    offset: int
    limit: int


# --- Invoice Item Schemas ---

class InvoiceItemBase(BaseModel):
    """Base fields for Invoice Line Item."""

    description: str
    quantity: int = Field(default=1, ge=1)
    unit_price: Decimal = Field(ge=Decimal("0.00"))


class InvoiceItemCreate(InvoiceItemBase):
    """Payload to create an invoice line item."""

    description: LineText
    quantity: WholeNumber = Field(default=1, ge=1)
    unit_price: Money = Field(ge=Decimal("0.00"))
    # The fee list entry this line was added from, so a fixed price is checked
    # even when the text of the line was changed (BT-D11). Not stored.
    fee_item_id: UUID | None = None


class InvoiceItemResponse(InvoiceItemBase):
    """Response payload for invoice line item."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    # No limits here: a stored row must stay readable whatever it contains.
    quantity: int
    unit_price: Decimal
    id: UUID
    clinic_id: UUID
    invoice_id: UUID
    total_price: Decimal
    created_at: datetime
    updated_at: datetime


# --- Invoice Schemas ---

class InvoiceBase(BaseModel):
    """Base fields for Invoice."""

    patient_id: UUID
    appointment_id: UUID | None = None
    invoice_number: str
    issue_date: datetime
    due_date: datetime | None = None
    discount_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    tax_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    discount_percent: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("100"), max_digits=5, decimal_places=2)
    tax_percent: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("100"), max_digits=5, decimal_places=2)
    notes: str | None = None
    discount_reason: str | None = None


class InvoiceCreate(InvoiceBase):
    """Payload to create an invoice with line items."""

    # Accepted only for request compatibility. BillingService always generates
    # the persisted invoice number itself.
    invoice_number: str | None = None
    discount_amount: CalculatedMoney = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    tax_amount: CalculatedMoney = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    items: list[InvoiceItemCreate] = Field(default_factory=list)
    line_items: list[dict[str, Any]] = Field(default_factory=list)


class InvoiceUpdate(BaseModel):
    """Payload to update an invoice."""

    appointment_id: UUID | None = None
    due_date: datetime | None = None
    discount_amount: CalculatedMoney | None = Field(default=None, ge=Decimal("0.00"))
    tax_amount: CalculatedMoney | None = Field(default=None, ge=Decimal("0.00"))
    discount_percent: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("100"), max_digits=5, decimal_places=2)
    tax_percent: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("100"), max_digits=5, decimal_places=2)
    status: InvoiceStatus | None = None
    notes: str | None = None
    cancel_reason: str | None = None
    discount_reason: str | None = None

    # discount_percent / tax_percent may be null: that removes the percent.
    _required = field_validator("discount_amount", "tax_amount", "status")(_not_empty)

    @model_validator(mode="after")
    def validate_cancel_reason(self):
        if self.status == InvoiceStatus.CANCELLED and not (self.cancel_reason or "").strip():
            raise ValueError("cancel_reason is required when cancelling an invoice.")
        return self


class InvoiceResponse(InvoiceBase):
    """Response payload for Invoice."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    # No limits here: a stored row must stay readable whatever it contains.
    discount_amount: Decimal
    tax_amount: Decimal
    discount_percent: Decimal | None = None
    tax_percent: Decimal | None = None
    id: UUID
    patient_name: str | None = None
    clinic_id: UUID
    subtotal: Decimal
    total_amount: Decimal
    paid_amount: Decimal
    status: InvoiceStatus
    cancel_reason: str | None = None
    line_items: list[dict[str, Any]] = Field(default_factory=list)
    items: list[InvoiceItemResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class InvoiceListResponse(BaseModel):
    """Paginated list response for Invoices."""

    items: list[InvoiceResponse]
    total: int
    offset: int
    limit: int


# --- Payment Schemas ---

class PaymentBase(BaseModel):
    """Base fields for Payment."""

    invoice_id: UUID
    patient_id: UUID
    amount: Decimal = Field(gt=Decimal("0.00"))
    payment_method: PaymentMethod
    payment_date: datetime
    transaction_reference: str | None = None
    notes: str | None = None


class PaymentCreate(PaymentBase):
    """Payload to record a payment."""

    amount: Money = Field(gt=Decimal("0.00"))
    transaction_reference: str | None = None

    @field_validator("transaction_reference")
    @classmethod
    def validate_reference(cls, value: str | None) -> str | None:
        if value is not None and len(value) > TEXT_MAX:
            raise ValueError(f"The transaction reference is too long. Use at most {TEXT_MAX} characters.")
        return value


class PaymentResponse(PaymentBase):
    """Response payload for Payment."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    # No limits here: a stored row must stay readable whatever it contains.
    amount: Decimal
    id: UUID
    patient_name: str | None = None
    clinic_id: UUID
    created_at: datetime
    updated_at: datetime
    status: PaymentStatus
    void_reason: str | None = None
    voided_by: UUID | None = None
    # D-043 RCP-<FY>-<6 digits>; null for payments recorded before 27 Nov 2026.
    receipt_number: str | None = None


class PaymentVoidRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 5:
            raise ValueError("reason must contain at least 5 non-whitespace characters.")
        return value


class PaymentListResponse(BaseModel):
    """Paginated list response for Payments."""

    items: list[PaymentResponse]
    total: int
    offset: int
    limit: int
