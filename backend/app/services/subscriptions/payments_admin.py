"""The Control Center's view of payments. Reads our own tables only, so it also
works while payments are off. Never gives out phone, card or UPI data."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import String, and_, case, cast, exists, false, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.clinic import Clinic
from app.models.platform import PlatformAuditLog, PlatformOperator
from app.models.product import Product
from app.models.subscription import (
    CheckoutSession,
    Subscription,
    SubscriptionInvoice,
    SubscriptionPayment,
    SubscriptionPlan,
    SubscriptionRefund,
)
from app.services.subscriptions import errors, refund_state, refunds
from app.services.subscriptions.checkout import REFUNDED, _mask
from app.services.subscriptions.refund_state import FAILED, FINAL
from app.services.subscriptions.settle import (
    AMOUNT_MISMATCH,
    CODE_CLASH,
    DETAILS_REMOVED,
    EMAIL_TAKEN,
    FINAL_STATUSES,
    NO_PERIOD,
)

OPEN_TOO_LONG = timedelta(days=1)

Payment, Refund, Checkout = SubscriptionPayment, SubscriptionRefund, CheckoutSession

# Why money has not opened anything (CheckoutSession.last_error).
_HELD_TEXT = {
    AMOUNT_MISMATCH: "The amount received is not the price of the plan, so nothing was opened.",
    NO_PERIOD: "The payment was received, but Razorpay has not told us the paid period yet.",
    EMAIL_TAKEN: "The clinic was not created: this email already has an AV Suite account.",
    CODE_CLASH: "The clinic was not created: no free clinic code was found.",
    DETAILS_REMOVED: "The clinic was not created: the sign-up details were already removed.",
}
_NOT_CREATED = "The payment was received, but the clinic could not be created."
_NOT_OPENED = "The payment was received, but it has not opened the tools yet."

_TEXT = {
    "disputed": "The payer has disputed this payment with their bank.",
    "refund_decision": refund_state.DECISION_TEXT,
    "refund_failed": "A refund of this payment did not go through.",
    "refund_open": "A refund has been open for more than a day.",
    "auto_debit_running": "The money was given back, but the auto-debit still runs.",
    "charged_after_replacement": (
        "This was charged for an old subscription after the clinic had bought a new one."
        " Please refund it."
    ),
}


def _audited(action: str, target: type, *where):
    """Is there a platform audit row of this action about the row?"""
    return cast(target.id, String).in_(
        select(PlatformAuditLog.target_id).where(PlatformAuditLog.action == action, *where)
    )


def _auto_debit_runs():
    """May Razorpay still debit the subscription behind this payment?"""
    return case(
        (
            Subscription.id.is_not(None),
            and_(
                Subscription.status.not_in(FINAL_STATUSES),
                Subscription.cancel_at_period_end.is_(False),
            ),
        ),
        else_=and_(
            Checkout.razorpay_subscription_id.is_not(None),
            Checkout.last_error.is_distinct_from(REFUNDED),
            Checkout.razorpay_subscription_id.not_in(refunds.stopped_subscription_ids()),
        ),
    )


def _attention(now: datetime) -> dict:
    """code -> SQL condition. Used for the filter and for the reasons shown."""
    given_back = refund_state.fully_refunded()
    held = and_(Payment.subscription_id.is_(None), ~given_back)
    mine = Refund.payment_id == Payment.id
    later = aliased(Refund)
    mismatch = _audited("subscription.amount_mismatch", Payment)
    details = PlatformAuditLog.details
    asked_to_stop = exists().where(
        mine,
        Refund.status != FAILED,
        cast(Refund.id, String).in_(
            select(details["refund_id"].as_string()).where(
                PlatformAuditLog.action == refunds.REQUEST_ACTION,
                details["stop_subscription"].as_boolean().is_(True),
            )
        ),
    )
    dropped = exists().where(
        PlatformAuditLog.action == refunds.DROPPED_ACTION,
        details["refund_id"].as_string() == cast(Refund.id, String),
    )
    undecided = refund_state.needs_decision()
    by_dashboard = exists().where(
        mine, Refund.status != FAILED, Refund.reason == refunds.DASHBOARD_REASON
    )
    return {
        "disputed": Payment.status == "disputed",
        "amount_mismatch": and_(held, mismatch),
        "not_opened": and_(
            held,
            ~mismatch,
            or_(
                and_(Checkout.status == "paid", Checkout.last_error.is_not(None)),
                Checkout.status == "paid_not_provisioned",
            ),
        ),
        "charged_after_replacement": and_(
            _audited("subscription.charged_after_replacement", Payment),
            Payment.status != "refunded",
            ~exists().where(mine, Refund.status != FAILED),
        ),
        "refund_decision": exists().where(mine, undecided),
        "refund_failed": exists().where(
            mine,
            Refund.status == FAILED,
            ~dropped,
            ~exists().where(
                later.payment_id == Refund.payment_id,
                later.status != FAILED,
                later.created_at > Refund.created_at,
            ),
        ),
        "refund_open": exists().where(
            mine,
            Refund.status.not_in(FINAL),
            Refund.created_at < now - OPEN_TOO_LONG,
            ~undecided,
        ),
        "auto_debit_running": and_(
            _auto_debit_runs(), or_(asked_to_stop, and_(given_back, by_dashboard))
        ),
    }


def _shown_status():
    return case(
        (refund_state.fully_refunded(), "refunded"),
        (Payment.status == "disputed", "disputed"),
        (refund_state.processed_paise() > 0, "partly_refunded"),
        (Payment.status == "captured", "paid"),
        else_="other",
    )


_DATE = func.coalesce(Payment.paid_at, Payment.created_at)


def _statement(now: datetime):
    return (
        select(
            Payment,
            _DATE.label("date"),
            Clinic.name.label("clinic_name"),
            SubscriptionPlan.name.label("plan_name"),
            SubscriptionPlan.product_ids,
            SubscriptionInvoice.number.label("invoice_number"),
            _shown_status().label("shown_status"),
            refund_state.processed_paise().label("processed"),
            refund_state.open_paise().label("open"),
            _auto_debit_runs().label("auto_debit_runs"),
            Checkout.status.label("checkout_status"),
            Checkout.last_error,
            Checkout.owner_email,
            Subscription.current_end,
            *(found.label(f"needs_{code}") for code, found in _attention(now).items()),
        )
        .outerjoin(Subscription, Subscription.id == Payment.subscription_id)
        .outerjoin(Checkout, Checkout.id == Payment.checkout_session_id)
        .outerjoin(
            SubscriptionPlan,
            SubscriptionPlan.id == func.coalesce(Subscription.plan_id, Checkout.plan_id),
        )
        .outerjoin(Clinic, Clinic.id == Payment.clinic_id)
        .outerjoin(SubscriptionInvoice, SubscriptionInvoice.payment_id == Payment.id)
    )


def _reasons(row) -> list[dict]:
    held = _HELD_TEXT.get(
        row.last_error,
        _NOT_CREATED if row.checkout_status == "paid_not_provisioned" else _NOT_OPENED,
    )
    texts = {**_TEXT, "amount_mismatch": _HELD_TEXT[AMOUNT_MISMATCH], "not_opened": held}
    return [
        {"code": code, "text": text}
        for code, text in texts.items()
        if getattr(row, f"needs_{code}")
    ]


def _view(row) -> dict:
    payment = row.SubscriptionPayment
    # Closed by the checkout before the refund itself reached us.
    back = payment.status == "refunded" and not row.open
    refunded = payment.amount_paise if back else row.processed
    left = max(0, payment.amount_paise - refunded - row.open)
    return {
        "id": payment.id,
        "date": row.date,
        "clinic_id": payment.clinic_id,
        "clinic_name": row.clinic_name,
        "plan_name": row.plan_name,
        "amount_paise": payment.amount_paise,
        "currency": payment.currency,
        "status": row.shown_status,
        "invoice_number": row.invoice_number,
        "refunded_paise": refunded,
        "open_refund_paise": row.open,
        "left_paise": left,
        "can_refund": payment.status == "captured" and left > 0,
        "razorpay_payment_id": payment.razorpay_payment_id,
        "attention": _reasons(row),
    }


def _like(text: str) -> str:
    for char in ("\\", "%", "_"):
        text = text.replace(char, f"\\{char}")
    return f"%{text}%"


async def list_payments(
    db: AsyncSession,
    *,
    page: int,
    page_size: int,
    clinic: str | None = None,
    clinic_id: UUID | None = None,
    status: str | None = None,
    needs_attention: bool = False,
) -> tuple[list[dict], int]:
    now = datetime.now(timezone.utc)
    where = []
    if clinic and clinic.strip():
        where.append(Clinic.name.ilike(_like(clinic.strip()), escape="\\"))
    if clinic_id:
        where.append(Payment.clinic_id == clinic_id)
    if status:
        where.append(_shown_status() == status)
    if needs_attention:
        where.append(or_(false(), *_attention(now).values()))
    statement = _statement(now).where(*where)
    total = await db.scalar(
        select(func.count()).select_from(
            statement.with_only_columns(Payment.id, maintain_column_froms=True).subquery()
        )
    )
    rows = await db.execute(
        statement.order_by(_DATE.desc(), Payment.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return [_view(row) for row in rows], total or 0


async def get_payment(db: AsyncSession, payment_id: UUID) -> dict:
    row = (
        await db.execute(
            _statement(datetime.now(timezone.utc)).where(Payment.id == payment_id)
        )
    ).one_or_none()
    if row is None:
        raise errors.not_found("This payment")
    refund_rows = await db.execute(
        select(Refund, PlatformOperator.name, refund_state.needs_decision())
        .join(Payment, Payment.id == Refund.payment_id)
        .outerjoin(PlatformOperator, PlatformOperator.id == Refund.requested_by_operator_id)
        .where(Refund.payment_id == payment_id)
        .order_by(Refund.created_at.desc(), Refund.id)
    )
    tools = await db.scalars(
        select(Product.name).where(Product.id.in_(row.product_ids or [])).order_by(Product.name)
    )
    no_clinic = row.SubscriptionPayment.clinic_id is None
    return {
        **_view(row),
        "email": _mask(row.owner_email) if no_clinic and row.owner_email else None,
        "tools": list(tools),
        "paid_until": row.current_end,
        "auto_debit_runs": row.auto_debit_runs,
        "refunds": [
            {
                "id": refund.id,
                "created_at": refund.created_at,
                "amount_paise": refund.amount_paise,
                "status": refund.status,
                "reason": refund.reason,
                "operator_name": operator_name,
                "razorpay_refund_id": refund.razorpay_refund_id,
                "processed_at": refund.processed_at,
                "credit_note_number": refund.credit_note_number,
                "needs_decision": undecided,
            }
            for refund, operator_name, undecided in refund_rows
        ],
    }
