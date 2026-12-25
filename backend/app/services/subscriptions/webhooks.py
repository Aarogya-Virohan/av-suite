"""Razorpay webhooks: verify, store, answer, then process.

A payload is never applied. Only the event type and one entity id are kept, and
the current state is fetched from Razorpay, so order and repeats do not matter.

The row is claimed with FOR UPDATE SKIP LOCKED, but the lock is not held while
Razorpay is called. Two workers may both settle (settle is idempotent); only one
writes the rest and marks the event processed, in one transaction.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.database import AsyncSessionLocal
from app.models.subscription import CheckoutSession, SubscriptionPayment, WebhookEvent
from app.services import login_invites
from app.services.platform_audit import record_platform_audit
from app.services.subscriptions import razorpay, refunds
from app.services.subscriptions.settle import cut, settle

logger = logging.getLogger(__name__)

MAX_BODY_BYTES = 256 * 1024
PROVIDER = "razorpay"
STALE_AFTER = timedelta(minutes=2)
EXTRA_PER_DELIVERY = 5
MAILS_PER_DELIVERY = 3
UNKNOWN_SUBSCRIPTION = "UNKNOWN_SUBSCRIPTION"
NOT_HANDLED = "NOT_HANDLED"


def signature_ok(body: bytes, signature: str | None, secret: str) -> bool:
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), (signature or "").encode())


def _entity(payload: dict, name: str) -> dict:
    node = payload.get(name)
    entity = node.get("entity") if isinstance(node, dict) else None
    return entity if isinstance(entity, dict) else {}


def event_target(event: dict) -> tuple[str, str | None]:
    """(event type, the one id that is enough to fetch the current state)."""
    kind = str(event.get("event") or "unknown")
    payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    entity_id = None
    if kind.startswith("subscription."):
        entity_id = _entity(payload, "subscription").get("id")
    elif kind.startswith("payment.dispute."):
        entity_id = _entity(payload, "payment").get("id") or _entity(payload, "dispute").get(
            "payment_id"
        )
    elif kind.startswith("payment."):
        entity_id = _entity(payload, "payment").get("id")
    elif kind.startswith("refund."):
        refund = _entity(payload, "refund")
        entity_id = refund.get("payment_id") or _entity(payload, "payment").get("id")
    return kind, entity_id if razorpay.valid_id(entity_id) else None


async def store(body: bytes, event: dict, event_id: str | None) -> UUID | None:
    """Save the delivery in its own committed transaction. Returns the row to
    process, or None when this event is already done."""
    digest = hashlib.sha256(body).hexdigest()
    event_id = (event_id or digest)[:128]
    kind, entity_id = event_target(event)
    async with AsyncSessionLocal() as db, db.begin():
        await db.execute(
            pg_insert(WebhookEvent)
            .values(
                provider=PROVIDER,
                event_id=event_id,
                event_type=kind[:64],
                entity_id=entity_id,
                payload_sha256=digest,
            )
            .on_conflict_do_nothing(constraint="uq_webhook_events_provider_event_id")
        )
        row = (
            await db.execute(
                select(WebhookEvent.id, WebhookEvent.processed_at).where(
                    WebhookEvent.provider == PROVIDER, WebhookEvent.event_id == event_id
                )
            )
        ).one()
    return None if row.processed_at else row.id


@dataclass
class _Outcome:
    note: str | None = None
    payment_status: str | None = None
    audit_action: str | None = None
    refunds: list[dict] = field(default_factory=list)  # all of the payment, as Razorpay has them


async def _subscription_of_payment(payment_id: str, payment: dict | None) -> str | None:
    async with AsyncSessionLocal() as db:
        known = await db.scalar(
            select(CheckoutSession.razorpay_subscription_id)
            .join(SubscriptionPayment, SubscriptionPayment.checkout_session_id == CheckoutSession.id)
            .where(SubscriptionPayment.razorpay_payment_id == payment_id)
        )
    if known:
        return known
    payment = payment or await razorpay.fetch_payment(payment_id)
    if not payment.get("invoice_id"):
        return None
    invoice = await razorpay.fetch_invoice(payment["invoice_id"])
    return invoice.get("subscription_id")


async def _handle(kind: str, entity_id: str | None) -> _Outcome:
    """Everything that needs Razorpay. No transaction is open here."""
    if entity_id is None:
        return _Outcome(note=NOT_HANDLED)

    if kind.startswith(("refund.", "payment.dispute.")):
        payment = await razorpay.fetch_payment(entity_id)
        dispute = kind.startswith("payment.dispute.")
        status = cut(payment.get("status"))
        if dispute and not kind.endswith((".won", ".closed")):
            status = "disputed"
        found = [] if dispute else await refunds.of_known_payment(entity_id)
        return _Outcome(
            refunds=found,
            payment_status=status,
            audit_action="subscription.dispute" if dispute else "subscription.refund",
        )

    if kind.startswith("subscription."):
        subscription_id = entity_id
    elif kind in ("payment.captured", "payment.failed"):
        subscription_id = await _subscription_of_payment(entity_id, None)
    else:
        return _Outcome(note=NOT_HANDLED)
    if not subscription_id or not razorpay.valid_id(subscription_id):
        return _Outcome(note=UNKNOWN_SUBSCRIPTION)
    result = await settle(subscription_id)
    return _Outcome(note=None if result.known else UNKNOWN_SUBSCRIPTION)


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


async def process(event_pk: UUID) -> bool:
    """Process one stored event. Never raises. False when it failed."""
    try:
        async with AsyncSessionLocal() as db, db.begin():
            row = await db.scalar(_claim(event_pk))
            if row is None:
                return True
            kind, entity_id = row.event_type, row.entity_id

        outcome = await _handle(kind, entity_id)

        async with AsyncSessionLocal() as db, db.begin():
            row = await db.scalar(_claim(event_pk))
            if row is None:
                return True
            if outcome.audit_action:
                payment = await refunds.lock_payment(
                    db, SubscriptionPayment.razorpay_payment_id == entity_id
                )
                if payment is not None:
                    payment.status = outcome.payment_status
                    await refunds.apply_remote(db, payment, outcome.refunds)
                record_platform_audit(
                    db,
                    action=outcome.audit_action,
                    target_type="subscription_payment",
                    target_id=payment.id if payment else entity_id,
                    clinic_id=payment.clinic_id if payment else None,
                    details={"event": kind, "status": outcome.payment_status},
                )
            row.processed_at = datetime.now(timezone.utc)
            row.attempts += 1
            row.last_error = outcome.note
        if kind.startswith("refund.") and entity_id:
            await refunds.release(entity_id)  # never raises
        return True
    except Exception as exc:  # recorded and retried; the text may hold personal data
        logger.warning("Webhook event not processed: %s", type(exc).__name__)
        await _failed(event_pk, type(exc).__name__)
        return False


async def _failed(event_pk: UUID, code: str) -> None:
    try:
        async with AsyncSessionLocal() as db, db.begin():
            row = await db.scalar(_claim(event_pk))
            if row is not None:
                row.attempts += 1
                row.last_error = code
    except Exception as exc:
        logger.warning("Could not record a webhook failure: %s", type(exc).__name__)


async def stale_events(limit: int | None, exclude: UUID | None = None) -> list[UUID]:
    """Unprocessed events older than two minutes, the least tried first."""
    statement = (
        select(WebhookEvent.id)
        .where(
            WebhookEvent.provider == PROVIDER,
            WebhookEvent.processed_at.is_(None),
            WebhookEvent.received_at < datetime.now(timezone.utc) - STALE_AFTER,
        )
        .order_by(WebhookEvent.attempts, WebhookEvent.received_at)
    )
    if exclude is not None:
        statement = statement.where(WebhookEvent.id != exclude)
    async with AsyncSessionLocal() as db:
        return list((await db.scalars(statement.limit(limit))).all())


async def process_delivery(event_pk: UUID | None) -> None:
    """The background task of one delivery: this event, then a few old ones,
    then a few sign-in mails that did not go out."""
    if event_pk is not None:
        await process(event_pk)
    try:
        for old in await stale_events(EXTRA_PER_DELIVERY, exclude=event_pk):
            await process(old)
    except Exception as exc:
        logger.warning("Retry of old webhook events failed: %s", type(exc).__name__)
    try:
        await login_invites.send_unsent(MAILS_PER_DELIVERY)
    except Exception as exc:
        logger.warning("Retry of sign-in mails failed: %s", type(exc).__name__)


def parse(body: bytes) -> dict | None:
    try:
        event = json.loads(body)
    except (ValueError, RecursionError):
        return None
    return event if isinstance(event, dict) else None
