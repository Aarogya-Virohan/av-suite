"""Stop the old subscription once its replacement is paid, so a clinic is not
charged twice.

A clinic whose subscription is pending or halted may buy again. What has to be
cancelled is written down as a row in webhook_events (provider "av"), one per
new checkout and old subscription, so that it survives a crash or a failed
Razorpay call. It is acted on only when that checkout is paid ("armed"):

  written at checkout  ->  armed when the new payment is settled
                       ->  cancelled at Razorpay, outside any transaction
                       ->  processed

Cancelling only stops future debits. It never touches workspace_products.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.models.clinic import Clinic
from app.models.platform import PlatformAuditLog
from app.models.subscription import (
    CheckoutSession,
    Subscription,
    SubscriptionPayment,
    SubscriptionPlan,
    WebhookEvent,
)
from app.services.credentials import add_audit
from app.services.platform_audit import record_platform_audit
from app.services.subscriptions import razorpay

logger = logging.getLogger(__name__)

PROVIDER = "av"
EVENT_TYPE = "replace_subscription"
# Live states that are not collecting money right now.
REPLACEABLE = frozenset({"pending", "halted", "paused"})
NOT_COVERED = "NOT_COVERED"
NOT_BOUGHT = "NOT_BOUGHT"


def _event_id(checkout_id: UUID, old_id: str) -> str:
    return f"replace:{checkout_id.hex}:{old_id}"


def _checkout_id(event_id: str) -> UUID:
    return UUID(hex=event_id.split(":")[1])


async def _row(db: AsyncSession, event_id: str) -> WebhookEvent | None:
    return await db.scalar(
        select(WebhookEvent).where(
            WebhookEvent.provider == PROVIDER, WebhookEvent.event_id == event_id
        )
    )


async def remember(db: AsyncSession, checkout_id: UUID, old_id: str) -> None:
    """Note that `old_id` is to be replaced if this checkout is paid."""
    event_id = _event_id(checkout_id, old_id)
    await db.execute(
        pg_insert(WebhookEvent)
        .values(
            provider=PROVIDER,
            event_id=event_id,
            event_type=EVENT_TYPE,
            entity_id=old_id,
            payload_sha256=hashlib.sha256(event_id.encode()).hexdigest(),
        )
        .on_conflict_do_nothing(constraint="uq_webhook_events_provider_event_id")
    )


async def is_armed(db: AsyncSession, old_id: str) -> bool:
    """Has a paid purchase replaced this subscription?"""
    event_ids = (
        await db.scalars(
            select(WebhookEvent.event_id).where(
                WebhookEvent.provider == PROVIDER,
                WebhookEvent.entity_id == old_id,
                WebhookEvent.last_error.is_distinct_from(NOT_COVERED),
            )
        )
    ).all()
    if not event_ids:
        return False
    return bool(
        await db.scalar(
            select(CheckoutSession.id)
            .where(
                CheckoutSession.id.in_([_checkout_id(e) for e in event_ids]),
                CheckoutSession.status == "provisioned",
            )
            .limit(1)
        )
    )


async def note_charge(db: AsyncSession, payment: SubscriptionPayment) -> None:
    """One platform audit row per payment of a replaced subscription."""
    await db.flush()
    action = "subscription.charged_after_replacement"
    if await db.scalar(
        select(PlatformAuditLog.id)
        .where(PlatformAuditLog.action == action, PlatformAuditLog.target_id == str(payment.id))
        .limit(1)
    ):
        return
    record_platform_audit(
        db,
        action=action,
        target_type="subscription_payment",
        target_id=payment.id,
        clinic_id=payment.clinic_id,
        details={"amount_paise": payment.amount_paise, "todo": "refund"},
    )


async def arm(
    db: AsyncSession,
    *,
    checkout: CheckoutSession,
    plan: SubscriptionPlan,
    new: Subscription,
) -> list[UUID]:
    """Inside the settle transaction of a new purchase. Returns the rows whose
    old subscription must now be cancelled."""
    await db.flush()
    others = (
        await db.execute(
            select(Subscription, SubscriptionPlan.product_ids)
            .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
            .where(
                Subscription.clinic_id == new.clinic_id,
                Subscription.id != new.id,
                Subscription.status.not_in(razorpay.FINAL_STATUSES),
                Subscription.cancel_at_period_end.is_(False),
                # Only what existed when this purchase was started.
                Subscription.created_at <= checkout.created_at,
            )
        )
    ).all()
    due: list[UUID] = []
    bought = set(plan.product_ids)
    for old, products in others:
        if not bought & set(products):
            continue
        old_id = old.razorpay_subscription_id
        row = await _row(db, _event_id(checkout.id, old_id))
        if row is None and old.status not in REPLACEABLE:
            continue
        if row is None:
            await remember(db, checkout.id, old_id)
            row = await _row(db, _event_id(checkout.id, old_id))
        if not set(products) <= bought:
            row.processed_at, row.last_error = datetime.now(timezone.utc), NOT_COVERED
            record_platform_audit(
                db,
                action="subscription.old_left_running",
                target_type="subscription",
                target_id=old.id,
                clinic_id=new.clinic_id,
                details={"not_in_new_plan": sorted(set(products) - bought)},
            )
            continue
        row.processed_at, row.last_error = None, None
        due.append(row.id)
        # Money the old one took since this purchase was started.
        for payment in await db.scalars(
            select(SubscriptionPayment).where(
                SubscriptionPayment.subscription_id == old.id,
                SubscriptionPayment.created_at >= checkout.created_at,
            )
        ):
            await note_charge(db, payment)
    return due


def _claim(event_pk: UUID):
    return (
        select(WebhookEvent)
        .where(
            WebhookEvent.id == event_pk,
            WebhookEvent.provider == PROVIDER,
            WebhookEvent.processed_at.is_(None),
        )
        .with_for_update(skip_locked=True)
    )


async def pending() -> tuple[list[UUID], list[UUID]]:
    """(rows due for a cancel, rows of purchases that were never paid)."""
    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(
                select(WebhookEvent.id, WebhookEvent.event_id)
                .where(WebhookEvent.provider == PROVIDER, WebhookEvent.processed_at.is_(None))
                .order_by(WebhookEvent.attempts, WebhookEvent.received_at)
            )
        ).all()
        states = dict(
            (
                await db.execute(
                    select(CheckoutSession.id, CheckoutSession.status).where(
                        CheckoutSession.id.in_([_checkout_id(r.event_id) for r in rows])
                    )
                )
            ).all()
        )
    due = [r.id for r in rows if states.get(_checkout_id(r.event_id)) == "provisioned"]
    dead = [
        r.id for r in rows if states.get(_checkout_id(r.event_id)) in (None, "expired", "failed")
    ]
    return due, dead


async def close_unbought(event_pk: UUID) -> None:
    async with AsyncSessionLocal() as db, db.begin():
        row = await db.scalar(_claim(event_pk))
        if row is not None:
            row.processed_at, row.last_error = datetime.now(timezone.utc), NOT_BOUGHT


async def process(event_pk: UUID) -> bool:
    """Cancel one replaced subscription. Never raises. False when it failed."""
    from app.services.subscriptions.settle import cut, moment, settle

    try:
        async with AsyncSessionLocal() as db, db.begin():
            row = await db.scalar(_claim(event_pk))
            if row is None:
                return True
            old_id = row.entity_id
            checkout = await db.get(CheckoutSession, _checkout_id(row.event_id))
            if checkout is None or checkout.status != "provisioned":
                return True

        await settle(old_id)  # record a debit that landed in between
        remote = await razorpay.fetch_subscription(old_id)
        if remote.get("status") not in razorpay.FINAL_STATUSES:
            try:
                remote = await razorpay.cancel_subscription(old_id, at_cycle_end=False)
            except razorpay.RazorpayRejected:
                remote = await razorpay.fetch_subscription(old_id)
                if remote.get("status") not in razorpay.FINAL_STATUSES:
                    raise

        async with AsyncSessionLocal() as db, db.begin():
            row = await db.scalar(_claim(event_pk))
            if row is None:
                return True
            old = await db.scalar(
                select(Subscription).where(Subscription.razorpay_subscription_id == old_id)
            )
            if old is not None:
                # Same lock order as settle (clinic, then subscription).
                await db.execute(
                    select(Clinic.id).where(Clinic.id == old.clinic_id).with_for_update()
                )
                await db.refresh(old, with_for_update=True)
                old.status = cut(remote.get("status"))
                if old.status == "cancelled" and old.cancelled_at is None:
                    old.cancelled_at = moment(remote.get("ended_at")) or datetime.now(timezone.utc)
                add_audit(
                    db,
                    clinic_id=old.clinic_id,
                    user_id=None,
                    action="subscription_cancel",
                    entity_type="subscription",
                    entity_id=old.id,
                    details={"reason": "replaced by a new purchase"},
                )
            row.processed_at = datetime.now(timezone.utc)
            row.attempts += 1
            row.last_error = None
        return True
    except Exception as exc:  # the new purchase stands; reconciliation tries again
        logger.warning("Old subscription not cancelled: %s", type(exc).__name__)
        await _failed(event_pk, type(exc).__name__)
        return False


async def _failed(event_pk: UUID, code: str) -> None:
    try:
        async with AsyncSessionLocal() as db, db.begin():
            row = await db.scalar(_claim(event_pk))
            if row is None:
                return
            row.attempts += 1
            row.last_error = code
            if row.attempts == 1:
                clinic_id = await db.scalar(
                    select(Subscription.clinic_id).where(
                        Subscription.razorpay_subscription_id == row.entity_id
                    )
                )
                record_platform_audit(
                    db,
                    action="subscription.replace_cancel_failed",
                    target_type="subscription_replacement",
                    target_id=row.id,
                    clinic_id=clinic_id,
                    details={"reason": code},
                )
    except Exception as exc:
        logger.warning("Could not record a failed cancel: %s", type(exc).__name__)
