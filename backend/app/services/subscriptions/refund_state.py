"""What has been given back, as SQL. Shared by the refund itself, the Control
Center list and the checkout, so that all three count the same way.

processed and failed are final. Every other status, also one Razorpay may add
later, is open: its amount stays reserved.
"""

from __future__ import annotations

from sqlalchemy import func, or_, select

from app.models.subscription import Subscription, SubscriptionPayment, SubscriptionRefund

REQUESTED = "requested"  # ours: saved, and Razorpay's answer is not known yet
PROCESSED = "processed"
FAILED = "failed"
FINAL = frozenset({PROCESSED, FAILED})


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
