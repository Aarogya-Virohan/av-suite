"""What has been given back, as SQL. Shared by the refund itself, the Control
Center list and the checkout, so that all three count the same way.

processed and failed are final. Every other status, also one Razorpay may add
later, is open: its amount stays reserved.
"""

from __future__ import annotations

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import aliased

from app.models.subscription import Subscription, SubscriptionPayment, SubscriptionRefund

REQUESTED = "requested"  # ours: saved, and Razorpay's answer is not known yet
PROCESSED = "processed"
FAILED = "failed"
FINAL = frozenset({PROCESSED, FAILED})

# The reason of a refund that was not made here. Do not tell it by an empty
# operator: that is also what a deleted operator leaves behind.
DASHBOARD_REASON = "Refunded in the Razorpay dashboard"
SECOND_REASON = "A second refund at Razorpay for the same request"

DECISION_TEXT = (
    "A refund was made in the Razorpay dashboard while one here was still waiting."
    " Please decide whether the waiting one is still needed."
)


def refund_sum(*where):
    """Paise in the refunds of the payment in the outer query."""
    return (
        select(func.coalesce(func.sum(SubscriptionRefund.amount_paise), 0))
        .where(SubscriptionRefund.payment_id == SubscriptionPayment.id, *where)
        .correlate(SubscriptionPayment)
        .scalar_subquery()
    )


def processed_paise():
    return refund_sum(SubscriptionRefund.status == PROCESSED)


def open_paise():
    return refund_sum(SubscriptionRefund.status.not_in(FINAL))


def needs_decision():
    """Must an operator decide about the refund in the outer query? The outer
    query, or the one around it, also holds its payment.

    Ours waits, and money of the same payment was given back outside of here:
    that may have been meant to replace ours. When all of them together are more
    than the payment, Razorpay refuses ours anyway and nobody has to decide.
    """
    refund = SubscriptionRefund
    other, every = aliased(refund), aliased(refund)
    together = (
        select(func.coalesce(func.sum(every.amount_paise), 0))
        .where(every.payment_id == refund.payment_id, every.status != FAILED)
        .correlate(refund)
        .scalar_subquery()
    )
    return and_(
        refund.status == REQUESTED,
        refund.razorpay_refund_id.is_(None),
        exists()
        .where(
            other.payment_id == refund.payment_id,
            other.status != FAILED,
            other.razorpay_refund_id.is_not(None),
            other.reason.in_((DASHBOARD_REASON, SECOND_REASON)),
        )
        .correlate(refund),
        together <= SubscriptionPayment.amount_paise,
    )


def fully_refunded():
    return or_(
        SubscriptionPayment.status == "refunded",
        processed_paise() >= SubscriptionPayment.amount_paise,
    )


def latest_payment_refunded():
    """Has the last payment of the subscription in the outer query been given
    back in full? False when it has no payment."""
    return func.coalesce(
        select(fully_refunded())
        .where(SubscriptionPayment.subscription_id == Subscription.id)
        .order_by(
            SubscriptionPayment.paid_at.desc().nulls_last(), SubscriptionPayment.created_at.desc()
        )
        .limit(1)
        .correlate(Subscription)
        .scalar_subquery(),
        False,
    )
