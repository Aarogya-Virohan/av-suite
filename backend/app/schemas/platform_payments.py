"""Schemas of the Control Center payments API (/platform/payments)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
PaymentStatus = Literal["paid", "partly_refunded", "refunded", "disputed", "other"]


class AttentionOut(BaseModel):
    code: str
    text: str


class PaymentOut(BaseModel):
    id: UUID
    date: datetime
    clinic_id: UUID | None
    clinic_name: str | None
    plan_name: str | None
    amount_paise: int
    currency: str
    status: PaymentStatus
    invoice_number: str | None
    refunded_paise: int
    open_refund_paise: int
    left_paise: int
    can_refund: bool
    razorpay_payment_id: str
    attention: list[AttentionOut]


class RefundOut(BaseModel):
    id: UUID
    created_at: datetime
    amount_paise: int
    status: str
    reason: str
    operator_name: str | None
    razorpay_refund_id: str | None
    processed_at: datetime | None
    credit_note_number: str | None
    needs_decision: bool


class PaymentDetailOut(PaymentOut):
    email: str | None
    tools: list[str]
    paid_until: datetime | None
    auto_debit_runs: bool
    refunds: list[RefundOut]


class RefundBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Rs 1 is the smallest refund Razorpay takes.
    amount_paise: int | None = Field(default=None, strict=True, ge=100, le=10**12)
    # left_paise as the operator saw it. Only compared, never refunded.
    expected_left_paise: int = Field(strict=True, ge=0, le=10**12)
    reason: Reason
    stop_subscription: bool | None = None
    close_tools: bool = False


class StopBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Reason


class DecideBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["send", "drop"]
    reason: Reason


AutoDebitState = Literal["stopped", "already_stopped", "still_running", "none", "not_asked"]


class ToolLeftOpenOut(BaseModel):
    name: str
    why: Literal["other_subscription", "given_by_support"]


class ToolsOut(BaseModel):
    state: Literal["closed", "nothing_to_close", "waiting", "not_closed", "not_asked"]
    closed: list[str]
    left_open: list[ToolLeftOpenOut]


class RefundResultOut(BaseModel):
    refund_id: UUID
    refund_status: str
    amount_paise: int
    auto_debit: AutoDebitState
    tools: ToolsOut
    message: str


class RefundStateOut(BaseModel):
    """A waiting refund after "check" or "decide"."""

    refund_status: str
    needs_decision: bool
    message: str


class StopResultOut(BaseModel):
    auto_debit: AutoDebitState
    message: str
