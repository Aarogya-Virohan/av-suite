"""Control Center payments API (/platform/payments): list, detail, refund,
and what to do with a refund that waits.

Contract: docs/marketplace/PAYMENTS_ADMIN.md. Reading works while payments are
off; the writes then answer 503. They commit in their own short
transactions, with their audit rows, because Razorpay is called in between.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.core.dependencies import SessionDep, get_client_ip
from app.core.platform_rbac import require_platform_permission
from app.models.platform import PlatformOperator
from app.schemas.envelope import ResponseEnvelope
from app.schemas.platform_payments import (
    DecideBody,
    PaymentDetailOut,
    PaymentOut,
    PaymentStatus,
    RefundBody,
    RefundResultOut,
    RefundStateOut,
    StopBody,
    StopResultOut,
)
from app.services.subscriptions import payments_admin, refunds
from app.services.subscriptions.refund_state import DECISION_TEXT, FAILED, PROCESSED, REQUESTED
from app.services.subscriptions.settings import require_config

router = APIRouter()

Reader = Annotated[PlatformOperator, Depends(require_platform_permission("platform.payments.read"))]
Manager = Annotated[
    PlatformOperator, Depends(require_platform_permission("platform.payments.manage"))
]

AUTO_DEBIT_TEXT = {
    "stopped": "The auto-debit is stopped.",
    "already_stopped": "The auto-debit had already stopped.",
    "still_running": "The auto-debit still runs. Please try to stop it again.",
    "none": "This payment has no auto-debit.",
}
WHY_OPEN = {
    "other_subscription": "paid in another subscription",
    "given_by_support": "access was given or changed by AV support",
}


async def _actor(request: Request, operator: PlatformOperator, db: SessionDep) -> refunds.Actor:
    require_config()
    actor = refunds.Actor(
        id=operator.id, ip=get_client_ip(request), user_agent=request.headers.get("user-agent")
    )
    # Give the request's connection back: the service opens its own and calls Razorpay.
    await db.commit()
    return actor


def _message(result: dict) -> str:
    parts = [
        {
            PROCESSED: "The refund is done.",
            REQUESTED: (
                "Razorpay has not confirmed the refund yet. The amount is reserved and we keep"
                " checking. Please do not refund it a second time."
            ),
        }.get(result["refund_status"], "Razorpay has accepted the refund and is working on it.")
    ]
    if result["auto_debit"] in AUTO_DEBIT_TEXT:
        parts.append(AUTO_DEBIT_TEXT[result["auto_debit"]])
    tools = result["tools"]
    if tools["closed"]:
        parts.append(f"Closed now: {', '.join(tools['closed'])}.")
    if tools["left_open"]:
        names = ", ".join(f"{t['name']} ({WHY_OPEN[t['why']]})" for t in tools["left_open"])
        parts.append(f"Still open: {names}.")
    elif tools["state"] == "nothing_to_close":
        parts.append("There were no open tools to close.")
    if tools["state"] == "waiting":
        parts.append(
            "The tools stay open until the refund is confirmed. You can switch them off on the"
            " clinic page."
        )
    if tools["state"] == "not_closed":
        parts.append("The tools could not be closed. Please switch them off on the clinic page.")
    return " ".join(parts)


def _state_message(state: dict) -> str:
    """After "check": where the refund stands."""
    if state["needs_decision"]:
        return DECISION_TEXT
    if state["refused"]:
        return f"{state['refused']} No money was sent."
    return {
        PROCESSED: "The refund is done.",
        FAILED: "This refund is closed, and no money was sent for it.",
        REQUESTED: (
            "Razorpay has not confirmed the refund yet. The amount is reserved and we keep"
            " checking."
        ),
    }.get(state["refund_status"], "Razorpay has accepted the refund and is working on it.")


def _decided_message(state: dict, action: str) -> str:
    if action == "drop":
        return "This refund will not be sent. The amount can be refunded again."
    if state["refund_status"] == REQUESTED:
        return (
            "The refund was sent, but Razorpay has not confirmed it yet. Please look at this"
            " payment again in a few minutes."
        )
    return _state_message({**state, "refused": None})


@router.get("", response_model=ResponseEnvelope[list[PaymentOut]])
async def list_payments(
    db: SessionDep,
    _: Reader,
    clinic: Annotated[str | None, Query(max_length=255)] = None,
    clinic_id: UUID | None = None,
    status: PaymentStatus | None = None,
    needs_attention: bool = False,
    page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    rows, total = await payments_admin.list_payments(
        db,
        page=page,
        page_size=page_size,
        clinic=clinic,
        clinic_id=clinic_id,
        status=status,
        needs_attention=needs_attention,
    )
    return {"data": rows, "meta": {"total": total, "page": page, "page_size": page_size}}


@router.get("/{payment_id}", response_model=ResponseEnvelope[PaymentDetailOut])
async def get_payment(payment_id: UUID, db: SessionDep, _: Reader):
    return {"data": await payments_admin.get_payment(db, payment_id), "meta": {}}


@router.post("/{payment_id}/refund", response_model=ResponseEnvelope[RefundResultOut])
async def refund_payment(
    payment_id: UUID, body: RefundBody, request: Request, db: SessionDep, operator: Manager
):
    actor = await _actor(request, operator, db)
    result = await refunds.refund(payment_id, actor, **body.model_dump())
    return {"data": {**result, "message": _message(result)}, "meta": {}}


@router.post("/{payment_id}/stop-auto-debit", response_model=ResponseEnvelope[StopResultOut])
async def stop_auto_debit(
    payment_id: UUID, body: StopBody, request: Request, db: SessionDep, operator: Manager
):
    """Try again after a refund whose stop did not work."""
    actor = await _actor(request, operator, db)
    state = await refunds.stop_auto_debit(payment_id, actor, reason=body.reason)
    return {"data": {"auto_debit": state, "message": AUTO_DEBIT_TEXT[state]}, "meta": {}}


@router.post(
    "/{payment_id}/refunds/{refund_id}/check", response_model=ResponseEnvelope[RefundStateOut]
)
async def check_refund(
    payment_id: UUID, refund_id: UUID, request: Request, db: SessionDep, operator: Manager
):
    """Ask Razorpay about a waiting refund now, instead of with the daily job."""
    actor = await _actor(request, operator, db)
    state = await refunds.check(payment_id, refund_id, actor)
    return {"data": {**state, "message": _state_message(state)}, "meta": {}}


@router.post(
    "/{payment_id}/refunds/{refund_id}/decide", response_model=ResponseEnvelope[RefundStateOut]
)
async def decide_refund(
    payment_id: UUID,
    refund_id: UUID,
    body: DecideBody,
    request: Request,
    db: SessionDep,
    operator: Manager,
):
    """After a refund in the Razorpay dashboard: send the waiting one as well, or drop it."""
    actor = await _actor(request, operator, db)
    state = await refunds.decide(payment_id, refund_id, actor, **body.model_dump())
    return {"data": {**state, "message": _decided_message(state, body.action)}, "meta": {}}
