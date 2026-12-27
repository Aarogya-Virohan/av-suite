"""Catch up with Razorpay: missed payments, unfinished events, clinics not yet
created, open refunds, and old checkouts. Dry run unless apply=True. Returns counts only.
One failure never stops the rest. Does nothing while payments are off.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select

from app.core.database import AsyncSessionLocal
from app.models.subscription import CheckoutSession, SubscriptionPayment
from app.services.subscriptions import checkout, razorpay, refunds, replacements, webhooks
from app.services.subscriptions.settings import payment_config
from app.services.subscriptions.settle import EMAIL_TAKEN, _lock, settle

logger = logging.getLogger(__name__)

LOOK_BACK = timedelta(hours=48)

_SIGN_UP_FIELDS = (
    "password_hash",
    "clinic_name",
    "owner_first_name",
    "owner_last_name",
    "owner_email",
    "owner_phone",
    "address_line",
    "city",
    "state",
    "pincode",
    "gstin",
)


async def reconcile(apply: bool = False) -> dict[str, int]:
    counts = {
        "missing_payments": 0,
        "unprocessed_events": 0,
        "not_provisioned": 0,
        "old_checkouts": 0,
        "old_to_cancel": 0,
        "open_refunds": 0,
        "errors": 0,
    }
    if payment_config() is None:
        return counts

    async def step(run: Callable[[], Awaitable[object]]) -> None:
        try:
            await run()
        except Exception as exc:  # type only: the text may hold personal data
            counts["errors"] += 1
            logger.warning("Reconciliation step failed: %s", type(exc).__name__)

    async def recent() -> None:
        for subscription_id in await _missing_recent(counts, step):
            counts["missing_payments"] += 1
            if apply:
                await step(lambda s=subscription_id: settle(s))

    async def events() -> None:
        for event_pk in await webhooks.stale_events(None):
            counts["unprocessed_events"] += 1
            if apply and not await webhooks.process(event_pk):
                counts["errors"] += 1

    async def open_refunds() -> None:
        for refund_id in await refunds.unfinished():
            counts["open_refunds"] += 1
            if apply:
                await step(lambda r=refund_id: refunds.finish(r))

    async def unfinished() -> None:
        async with AsyncSessionLocal() as db:
            ids = (
                await db.scalars(
                    select(CheckoutSession.razorpay_subscription_id).where(
                        CheckoutSession.razorpay_subscription_id.is_not(None),
                        or_(
                            CheckoutSession.status == "paid",
                            (CheckoutSession.status == "paid_not_provisioned")
                            & (CheckoutSession.last_error.is_distinct_from(EMAIL_TAKEN)),
                        ),
                    )
                )
            ).all()
            taken = (
                await db.scalars(
                    select(CheckoutSession.razorpay_subscription_id).where(
                        CheckoutSession.razorpay_subscription_id.is_not(None),
                        CheckoutSession.status == "paid_not_provisioned",
                        CheckoutSession.last_error == EMAIL_TAKEN,
                    )
                )
            ).all()
        for subscription_id in ids:
            counts["not_provisioned"] += 1
            if apply:
                await step(lambda s=subscription_id: _retry(s))
        if apply:
            # Never provisioned again (support resolves it) and not counted,
            # but a full refund still closes it.
            for subscription_id in taken:
                await step(lambda s=subscription_id: checkout.release_if_refunded(s))

    async def old() -> None:
        async with AsyncSessionLocal() as db:
            rows = (
                await db.execute(
                    select(CheckoutSession.id, CheckoutSession.razorpay_subscription_id).where(
                        CheckoutSession.expires_at < datetime.now(timezone.utc),
                        or_(
                            CheckoutSession.status == "created",
                            # sign-up details not yet removed
                            (CheckoutSession.status.in_(("failed", "expired")))
                            & (CheckoutSession.owner_email.is_not(None)),
                        ),
                    )
                )
            ).all()
        for session_id, subscription_id in rows:
            counts["old_checkouts"] += 1
            if apply:
                await step(lambda i=session_id, s=subscription_id: _close(i, s))

    async def replaced() -> None:
        due, unbought = await replacements.pending()
        for event_pk in due:
            counts["old_to_cancel"] += 1
            if apply and not await replacements.process(event_pk):
                counts["errors"] += 1
        if apply:
            for event_pk in unbought:
                await step(lambda e=event_pk: replacements.close_unbought(e))

    for part in (recent, events, open_refunds, unfinished, old, replaced):
        await step(part)
    logger.info(
        "Subscription reconciliation (%s): %s",
        "apply" if apply else "dry run",
        " ".join(f"{name}={number}" for name, number in counts.items()),
    )
    return counts


async def _retry(subscription_id: str) -> None:
    """Settle again; close a checkout whose money has all been refunded."""
    if (await settle(subscription_id)).status in ("paid", "paid_not_provisioned"):
        await checkout.release_if_refunded(subscription_id)


async def _missing_recent(counts: dict[str, int], step) -> list[str]:
    """Subscriptions of ours with money at Razorpay in the last 48 hours that
    the database has not applied."""
    until = datetime.now(timezone.utc)
    since, end = int((until - LOOK_BACK).timestamp()), int(until.timestamp())
    candidates: set[str] = set()

    async def from_subscriptions() -> None:
        for sub in await razorpay.recent_subscriptions(since, end):
            if (sub.get("paid_count") or 0) > 0 and razorpay.valid_id(sub.get("id")):
                async with AsyncSessionLocal() as db:
                    applied = await db.scalar(
                        select(SubscriptionPayment.id)
                        .join(
                            CheckoutSession,
                            CheckoutSession.id == SubscriptionPayment.checkout_session_id,
                        )
                        .where(CheckoutSession.razorpay_subscription_id == sub["id"])
                        .limit(1)
                    )
                if not applied:
                    candidates.add(sub["id"])

    async def one_payment(payment: dict) -> None:
        invoice = await razorpay.fetch_invoice(payment["invoice_id"])
        if razorpay.valid_id(invoice.get("subscription_id")):
            candidates.add(invoice["subscription_id"])

    async def from_payments() -> None:
        found = [
            p
            for p in await razorpay.recent_payments(since, end)
            if p.get("status") == "captured" and p.get("invoice_id") and p.get("id")
        ]
        async with AsyncSessionLocal() as db:
            seen = set(
                (
                    await db.scalars(
                        select(SubscriptionPayment.razorpay_payment_id).where(
                            SubscriptionPayment.razorpay_payment_id.in_([p["id"] for p in found])
                        )
                    )
                ).all()
            )
        for payment in found:
            if payment["id"] not in seen:
                await step(lambda p=payment: one_payment(p))

    await step(from_subscriptions)
    await step(from_payments)
    if not candidates:
        return []
    async with AsyncSessionLocal() as db:
        ours = (
            await db.scalars(
                select(CheckoutSession.razorpay_subscription_id).where(
                    CheckoutSession.razorpay_subscription_id.in_(candidates)
                )
            )
        ).all()
    return sorted(ours)


async def _close(session_id, subscription_id: str | None) -> None:
    """Paid: settle. Unpaid or refunded: cancel at Razorpay, expire, remove
    sign-up details."""
    async with AsyncSessionLocal() as db:
        reason = await db.scalar(
            select(CheckoutSession.last_error).where(CheckoutSession.id == session_id)
        )
    # A refunded one still shows a paid invoice; it is cancelled already.
    if reason != checkout.REFUNDED and subscription_id and not await checkout.cancel_unpaid(subscription_id):
        await settle(subscription_id)
        return
    async with AsyncSessionLocal() as db, db.begin():
        session = await _lock(db, CheckoutSession, CheckoutSession.id == session_id)
        if session.status not in ("created", "failed", "expired"):
            return
        session.status = "expired"
        if session.kind == "new_clinic":
            for name in _SIGN_UP_FIELDS:
                setattr(session, name, None)
