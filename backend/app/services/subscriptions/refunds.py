"""Give money back, once.

    row saved as "requested" and committed   the amount is reserved
      -> Razorpay is called                  no transaction is open
      -> its id and status are saved

The row id is the idempotency key and is also written in the notes of the refund
at Razorpay. A request without a clear answer stays "requested". Before it is
sent again, the refunds of the payment are read and matched by that note. When
somebody refunded the same payment in the Razorpay dashboard in the meantime, it is
not sent again by itself: an operator decides (refund_state.needs_decision).

Every change of a refund happens under the lock of its payment. Lock order:
clinic (key share), payment, refunds, number counter. settle also takes the
clinic before the payment, so the two cannot block each other for good.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.enums.product import EntitlementSource, EntitlementStatus
from app.exceptions import BaseAppException
from app.models.audit import AuditLog
from app.models.clinic import Clinic
from app.models.platform import PlatformAuditLog
from app.models.product import Product, WorkspaceProduct
from app.models.subscription import (
    CheckoutSession,
    Subscription,
    SubscriptionDocumentCounter,
    SubscriptionInvoice,
    SubscriptionPayment,
    SubscriptionPlan,
    SubscriptionRefund,
)
from app.services.credentials import add_audit
from app.services.document_numbers import financial_year
from app.services.platform_audit import record_platform_audit
from app.services.subscriptions import checkout, entitlements, errors, razorpay, refund_state
from app.services.subscriptions.refund_state import (
    DASHBOARD_REASON,
    FAILED,
    FINAL,
    PROCESSED,
    REQUESTED,
    SECOND_REASON,
)
from app.services.subscriptions.settle import FINAL_STATUSES, _lock, cut, moment, settle

logger = logging.getLogger(__name__)

CREDIT_NOTE = "AVC"
# A request that may still be running is left alone.
IN_FLIGHT = timedelta(minutes=2)

TARGET = "subscription_payment"
REQUEST_ACTION = "payment.refund_requested"
SEND_AGAIN_ACTION = "payment.refund_send_again"
DROPPED_ACTION = "payment.refund_dropped"
STOPPED_ACTION = "payment.auto_debit_stopped"
STILL_RUNNING_ACTION = "payment.auto_debit_still_running"
TOOLS_ACTION = "payment.tools_closed"


@dataclass(frozen=True)
class Actor:
    """The operator behind a request, for the audit rows."""

    id: UUID
    ip: str | None = None
    user_agent: str | None = None

    def fields(self) -> dict:
        return {"operator_id": self.id, "ip": self.ip, "user_agent": self.user_agent}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _error(message: str, code: str, **details) -> BaseAppException:
    return BaseAppException(message, code, 409, details)


async def lock_payment(db: AsyncSession, *where) -> SubscriptionPayment | None:
    """Lock a payment, and its clinic first (see the module text)."""
    while True:
        attempt = await db.begin_nested()
        clinic_id = await db.scalar(select(SubscriptionPayment.clinic_id).where(*where))
        if clinic_id is not None:
            await db.execute(
                select(Clinic.id)
                .where(Clinic.id == clinic_id)
                .with_for_update(read=True, key_share=True)
            )
        payment = await _lock(db, SubscriptionPayment, *where)
        if payment is None or payment.clinic_id == clinic_id:
            await attempt.commit()
            return payment
        await attempt.rollback()  # it got its clinic in between: take the locks again


# --- what Razorpay says about the refunds of one payment -------------------------------


async def _credit_note_number(db: AsyncSession, issued_at: datetime) -> str:
    period = financial_year(issued_at)
    counter = SubscriptionDocumentCounter
    statement = (
        pg_insert(counter)
        .values(doc_type=CREDIT_NOTE, period=period, last_number=1)
        .on_conflict_do_update(
            index_elements=[counter.doc_type, counter.period],
            set_={"last_number": counter.last_number + 1},
        )
        .returning(counter.last_number)
    )
    return f"{CREDIT_NOTE}-{period}-{int((await db.execute(statement)).scalar_one()):06d}"


async def _set_status(
    db: AsyncSession, payment: SubscriptionPayment, row: SubscriptionRefund, status: str, **details
) -> None:
    """Move a refund on, with its credit note number and one audit row."""
    row.status = status
    if status == PROCESSED:
        row.processed_at = _now()
        if row.credit_note_number is None and await db.scalar(
            select(SubscriptionInvoice.id).where(SubscriptionInvoice.payment_id == payment.id)
        ):
            row.credit_note_number = await _credit_note_number(db, row.processed_at)
    record_platform_audit(
        db,
        operator_id=row.requested_by_operator_id,
        action=f"payment.refund_{status}",
        target_type=TARGET,
        target_id=payment.id,
        clinic_id=payment.clinic_id,
        reason=row.reason,
        details={
            "refund_id": str(row.id),
            "amount_paise": row.amount_paise,
            "credit_note_number": row.credit_note_number,
            **details,
        },
    )


async def apply_remote(
    db: AsyncSession, payment: SubscriptionPayment, remotes: list[dict]
) -> None:
    """Write Razorpay's refunds of a locked payment into our rows. Order and
    repeats do not matter: a final state is never left again."""
    rows = list(
        await db.scalars(
            select(SubscriptionRefund)
            .where(SubscriptionRefund.payment_id == payment.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    )
    by_razorpay_id = {r.razorpay_refund_id: r for r in rows if r.razorpay_refund_id}
    by_id = {str(r.id): r for r in rows}
    for remote in sorted(remotes, key=lambda r: r.get("created_at") or 0):
        refund_id, amount = remote.get("id"), remote.get("amount")
        if not razorpay.valid_id(refund_id):
            continue
        notes = remote.get("notes")  # an empty one comes as a list
        ours = by_id.get(str(notes.get(razorpay.REFUND_NOTE))) if isinstance(notes, dict) else None
        row = by_razorpay_id.get(refund_id)
        if row is None and ours is not None and ours.razorpay_refund_id is None:
            row = ours
        if row is None:
            if not isinstance(amount, int) or amount <= 0:
                continue
            if ours is not None:
                logger.error("Razorpay holds two refunds for one request.")
            row = SubscriptionRefund(
                clinic_id=payment.clinic_id,
                payment_id=payment.id,
                amount_paise=amount,
                currency=str(remote.get("currency") or payment.currency)[:3],
                status=REQUESTED,
                reason=DASHBOARD_REASON if ours is None else SECOND_REASON,
            )
            db.add(row)
            await db.flush()
        # "failed" without a Razorpay id is only our reading of a refusal. The
        # refund being there after all is stronger.
        final = row.status in FINAL and row.razorpay_refund_id is not None
        row.razorpay_refund_id = refund_id
        by_razorpay_id[refund_id] = row
        status = cut(remote.get("status"))
        if not final and status != row.status:
            await _set_status(db, payment, row, status)
    await db.flush()
    if await _paise(db, payment.id, SubscriptionRefund.status == PROCESSED) >= payment.amount_paise:
        payment.status = "refunded"
    elif payment.status == "refunded" and any(r.status == FAILED for r in rows):
        # Razorpay shows a full refund from the start, and takes it back when it fails.
        if await _paise(db, payment.id, SubscriptionRefund.status != FAILED) < payment.amount_paise:
            payment.status = "captured"


async def _paise(db: AsyncSession, payment_pk: UUID, *where) -> int:
    return int(
        await db.scalar(
            select(func.coalesce(func.sum(SubscriptionRefund.amount_paise), 0)).where(
                SubscriptionRefund.payment_id == payment_pk, *where
            )
        )
    )


async def of_known_payment(razorpay_payment_id: str) -> list[dict]:
    """Razorpay's refunds of a payment of ours; nothing for any other payment."""
    async with AsyncSessionLocal() as db:
        known = await db.scalar(
            select(SubscriptionPayment.id).where(
                SubscriptionPayment.razorpay_payment_id == razorpay_payment_id
            )
        )
    return await razorpay.payment_refunds(razorpay_payment_id) if known else []


async def _save(razorpay_payment_id: str, remotes: list[dict]) -> None:
    async with AsyncSessionLocal() as db, db.begin():
        payment = await lock_payment(
            db, SubscriptionPayment.razorpay_payment_id == razorpay_payment_id
        )
        await apply_remote(db, payment, remotes)


async def release(razorpay_payment_id: str) -> None:
    """After a full refund of money that gave no access: close its checkout, so
    that the buyer can start again. Never raises; the daily job tries again."""
    try:
        async with AsyncSessionLocal() as db:
            subscription_id = await db.scalar(
                select(CheckoutSession.razorpay_subscription_id)
                .join(
                    SubscriptionPayment,
                    SubscriptionPayment.checkout_session_id == CheckoutSession.id,
                )
                .where(
                    SubscriptionPayment.razorpay_payment_id == razorpay_payment_id,
                    SubscriptionPayment.subscription_id.is_(None),
                    refund_state.fully_refunded(),
                )
            )
        if subscription_id:
            await checkout.release_if_refunded(subscription_id)
    except Exception as exc:
        logger.warning("Refunded checkout not closed yet: %s", type(exc).__name__)


# --- one refund of ours ------------------------------------------------------------------


async def _load(refund_id: UUID) -> tuple[SubscriptionRefund, str]:
    """The refund and the Razorpay id of its payment."""
    async with AsyncSessionLocal() as db:
        return (
            await db.execute(
                select(SubscriptionRefund, SubscriptionPayment.razorpay_payment_id)
                .join(SubscriptionPayment, SubscriptionPayment.id == SubscriptionRefund.payment_id)
                .where(SubscriptionRefund.id == refund_id)
            )
        ).one()


# Razorpay's wording -> ours. Anything else gets the general text.
_TOO_OLD = "This payment is too old for a refund to the same payment method."
_REFUSALS = (
    (r"\bbalance\b", "The Razorpay account does not have enough balance for this refund."),
    (r"fully refunded", "Razorpay has already refunded this payment in full."),
    (r"greater than", "Razorpay has less left to refund on this payment."),
    (r"\b(months?|old|older)\b", _TOO_OLD),
)
_REFUSED = "Razorpay did not accept this refund."


def _refusal(exc: razorpay.RazorpayError) -> str:
    text = exc.description.lower()
    return next((ours for pattern, ours in _REFUSALS if re.search(pattern, text)), _REFUSED)


async def _send(refund_id: UUID) -> str | None:
    """Send a saved refund. Returns our text when Razorpay refused it. Without a
    clear answer the row stays "requested"."""
    row, payment_id = await _load(refund_id)
    key = str(row.id)
    try:
        remote = await razorpay.refund_payment(payment_id, amount=row.amount_paise, key=key)
        if not razorpay.valid_id(remote.get("id")):
            raise razorpay.RazorpayUnavailable("no refund id in the answer")
    except razorpay.RazorpayError as exc:
        if not (isinstance(exc, razorpay.RazorpayRejected) and exc.status == 400):
            logger.warning("Refund not confirmed yet: %s", exc)
            return None
        return await _refused(refund_id, payment_id, exc)
    # The row is ours whatever the answer repeats of our notes.
    await _save(payment_id, [{**remote, "notes": {razorpay.REFUND_NOTE: key}}])
    return None


async def _refused(refund_id: UUID, payment_id: str, exc: razorpay.RazorpayError) -> str | None:
    """A 400 can also mean that an earlier try of ours went through. Free the
    amount only once Razorpay's own list shows no such refund."""
    try:
        remotes = await razorpay.payment_refunds(payment_id)
    except razorpay.RazorpayError:
        return None
    message = _refusal(exc)
    async with AsyncSessionLocal() as db, db.begin():
        payment = await lock_payment(db, SubscriptionPayment.razorpay_payment_id == payment_id)
        await apply_remote(db, payment, remotes)
        row = await db.get(SubscriptionRefund, refund_id, populate_existing=True)
        if row.razorpay_refund_id is not None:
            return None
        if row.status not in FINAL:
            await _set_status(db, payment, row, FAILED, why=message)
    return message


async def unfinished() -> list[UUID]:
    """Refunds without a final state, the oldest first."""
    async with AsyncSessionLocal() as db:
        return list(
            await db.scalars(
                select(SubscriptionRefund.id)
                .where(
                    SubscriptionRefund.status.not_in(FINAL),
                    SubscriptionRefund.created_at < _now() - IN_FLIGHT,
                )
                .order_by(SubscriptionRefund.created_at)
            )
        )


async def finish(refund_id: UUID) -> None:
    """Read Razorpay's refunds of the payment; send ours again only when it is
    not among them and nobody has to decide about it. Raises
    razorpay.RazorpayError when they cannot be read."""
    _, payment_id = await _load(refund_id)
    await _save(payment_id, await razorpay.payment_refunds(payment_id))
    async with AsyncSessionLocal() as db:
        row, undecided = await _look(db, refund_id)
        send = _not_at_razorpay(row) and not undecided and not await _may_run(db, row)
    if send:
        await _send(refund_id)
    await release(payment_id)


# --- a waiting refund in the hands of an operator ------------------------------------------


async def _look(db: AsyncSession, refund_id: UUID) -> tuple[SubscriptionRefund, bool]:
    """The refund as it is now, and whether an operator has to decide about it."""
    return (
        await db.execute(
            select(SubscriptionRefund, refund_state.needs_decision())
            .join(SubscriptionPayment, SubscriptionPayment.id == SubscriptionRefund.payment_id)
            .where(SubscriptionRefund.id == refund_id)
            .execution_options(populate_existing=True)
        )
    ).one()


def _not_at_razorpay(row: SubscriptionRefund) -> bool:
    return row.status == REQUESTED and row.razorpay_refund_id is None


async def _may_run(db: AsyncSession, row: SubscriptionRefund) -> bool:
    """Was it sent, for the first time or again, so lately that the call may
    still be running?"""
    since = _now() - IN_FLIGHT
    return row.created_at > since or bool(
        await db.scalar(
            select(PlatformAuditLog.id)
            .where(
                PlatformAuditLog.action == SEND_AGAIN_ACTION,
                PlatformAuditLog.target_id == str(row.payment_id),
                PlatformAuditLog.details["refund_id"].as_string() == str(row.id),
                PlatformAuditLog.created_at > since,
            )
            .limit(1)
        )
    )


def _audit_choice(
    db: AsyncSession, row: SubscriptionRefund, actor: Actor, action: str, reason: str | None
) -> None:
    record_platform_audit(
        db,
        **actor.fields(),
        action=action,
        target_type=TARGET,
        target_id=row.payment_id,
        clinic_id=row.clinic_id,
        reason=reason,
        details={"refund_id": str(row.id), "amount_paise": row.amount_paise},
    )


async def _of_payment(payment_pk: UUID, refund_id: UUID) -> tuple[SubscriptionRefund, str]:
    async with AsyncSessionLocal() as db:
        found = (
            await db.execute(
                select(SubscriptionRefund, SubscriptionPayment.razorpay_payment_id)
                .join(SubscriptionPayment, SubscriptionPayment.id == SubscriptionRefund.payment_id)
                .where(
                    SubscriptionRefund.id == refund_id,
                    SubscriptionRefund.payment_id == payment_pk,
                )
            )
        ).one_or_none()
    if found is None:
        raise errors.not_found("This refund")
    return found


async def _read_and_save(payment_id: str) -> None:
    try:
        remotes = await razorpay.payment_refunds(payment_id)
    except razorpay.RazorpayError as exc:
        logger.warning("Refunds could not be read: %s", exc)
        raise errors.provider_unavailable() from exc
    await _save(payment_id, remotes)


async def _state(refund_id: UUID) -> dict:
    async with AsyncSessionLocal() as db:
        row, undecided = await _look(db, refund_id)
    return {"refund_status": row.status, "needs_decision": undecided}


async def check(payment_pk: UUID, refund_id: UUID, actor: Actor) -> dict:
    """What the daily job does with this refund, now. Returns its state, and our
    text when Razorpay refused it."""
    row, payment_id = await _of_payment(payment_pk, refund_id)
    refused = None
    if row.status not in FINAL:
        await _read_and_save(payment_id)
        # Two clicks at once: the lock and the audit row let only one of them send.
        async with AsyncSessionLocal() as db, db.begin():
            await lock_payment(db, SubscriptionPayment.id == payment_pk)
            row, undecided = await _look(db, refund_id)
            send = _not_at_razorpay(row) and not undecided and not await _may_run(db, row)
            if send:
                _audit_choice(db, row, actor, SEND_AGAIN_ACTION, None)
        if send:
            refused = await _send(refund_id)
        await release(payment_id)
    return {**await _state(refund_id), "refused": refused}


_NOW = {
    PROCESSED: "It is done.",
    FAILED: "It is closed, and no money was sent for it.",
    REQUESTED: "It is still waiting for Razorpay.",
}


async def decide(
    payment_pk: UUID, refund_id: UUID, actor: Actor, *, action: str, reason: str
) -> dict:
    """Send a refund that needs a decision as well, or drop it. The auto-debit
    and the tools stay as they are."""
    _, payment_id = await _of_payment(payment_pk, refund_id)
    await _read_and_save(payment_id)
    refused = None
    try:
        async with AsyncSessionLocal() as db, db.begin():
            payment = await lock_payment(db, SubscriptionPayment.id == payment_pk)
            row, undecided = await _look(db, refund_id)
            if not undecided:
                now = _NOW.get(row.status, "Razorpay has accepted it and is working on it.")
                raise _error(f"This refund no longer needs a decision. {now}", "REFUND_DECIDED")
            if await _may_run(db, row):
                raise _error(
                    "This refund was sent a moment ago and may still go through. Please try"
                    " again in two minutes.",
                    "REFUND_STILL_RUNNING",
                )
            if action == "send":
                _audit_choice(db, row, actor, SEND_AGAIN_ACTION, reason)
            else:
                # Not final for good: if Razorpay has it after all, apply_remote says so.
                await _set_status(db, payment, row, FAILED, why="Not needed any more")
                _audit_choice(db, row, actor, DROPPED_ACTION, reason)
        if action == "send":
            refused = await _send(refund_id)
    finally:
        await release(payment_id)
    if refused:
        raise _error(f"{refused} No money was sent.", "REFUND_REFUSED")
    return await _state(refund_id)


async def _reserve(
    payment_pk: UUID,
    actor: Actor,
    *,
    amount_paise: int | None,
    expected_left_paise: int,
    reason: str,
    stop_subscription: bool | None,
    close_tools: bool,
) -> tuple[SubscriptionRefund, bool, str]:
    """Save the refund as "requested". Returns it, whether to stop the
    auto-debit, and the Razorpay id of the payment."""
    async with AsyncSessionLocal() as db, db.begin():
        payment = await lock_payment(db, SubscriptionPayment.id == payment_pk)
        if payment is None:
            raise errors.not_found("This payment")
        if payment.status != "captured":
            raise _error(
                "Only a payment that was received, and is not refunded or disputed, can be"
                " refunded.",
                "NOT_REFUNDABLE",
            )
        reserved = await _paise(db, payment.id, SubscriptionRefund.status != FAILED)
        left = max(0, payment.amount_paise - reserved)
        # Every refund changes what is left. A second click, or a second operator
        # with the same page open, still sends the old number and stops here.
        if expected_left_paise != left:
            raise _error(
                "Another refund of this payment was made in the meantime. Please check the"
                " payment again before you refund more.",
                "REFUND_CHANGED",
                left_paise=left,
            )
        amount = left if amount_paise is None else amount_paise
        if left == 0 or amount > left:
            raise _error(
                "This is more than what is left of the payment.",
                "REFUND_TOO_HIGH",
                left_paise=left,
            )
        stop = amount == left if stop_subscription is None else stop_subscription
        row = SubscriptionRefund(
            clinic_id=payment.clinic_id,
            payment_id=payment.id,
            amount_paise=amount,
            currency=payment.currency,
            status=REQUESTED,
            reason=reason,
            requested_by_operator_id=actor.id,
        )
        db.add(row)
        await db.flush()
        record_platform_audit(
            db,
            **actor.fields(),
            action=REQUEST_ACTION,
            target_type=TARGET,
            target_id=payment.id,
            clinic_id=payment.clinic_id,
            reason=reason,
            details={
                "refund_id": str(row.id),
                "amount_paise": amount,
                "stop_subscription": stop,
                "close_tools": close_tools,
            },
        )
        return row, stop, payment.razorpay_payment_id


async def refund(
    payment_pk: UUID, actor: Actor, *, reason: str, close_tools: bool = False, **asked
) -> dict:
    """The whole request of an operator. Once Razorpay has the refund, nothing
    that follows can turn the answer into an error."""
    row, stop, payment_id = await _reserve(
        payment_pk, actor, reason=reason, close_tools=close_tools, **asked
    )
    refused = await _send(row.id)
    if refused:
        raise _error(f"{refused} No money was sent.", "REFUND_REFUSED")
    row, _ = await _load(row.id)
    if row.status == FAILED:
        raise _error("The refund did not go through. No money was sent.", "REFUND_REFUSED")
    await release(payment_id)

    context = {"reason": reason, "amount_paise": row.amount_paise}
    auto_debit = await stop_auto_debit(payment_pk, actor, **context) if stop else "not_asked"
    tools = {"state": "not_asked", "closed": [], "left_open": []}
    if close_tools and row.status == REQUESTED:
        tools["state"] = "waiting"  # do not take access away before the money is on its way
    elif close_tools:
        try:
            tools = await _close_tools(payment_pk, actor, **context)
        except Exception as exc:
            logger.error("Tools not closed after a refund: %s", type(exc).__name__)
            tools["state"] = "not_closed"
    return {
        "refund_id": row.id,
        "refund_status": row.status,
        "amount_paise": row.amount_paise,
        "auto_debit": auto_debit,
        "tools": tools,
    }


# --- the auto-debit ------------------------------------------------------------------------


async def _subscription_of(payment_pk: UUID) -> tuple[Subscription | None, str | None]:
    """(our subscription row, Razorpay's id). Money that gave no access has no row."""
    async with AsyncSessionLocal() as db:
        found = (
            await db.execute(
                select(Subscription, CheckoutSession.razorpay_subscription_id)
                .select_from(SubscriptionPayment)
                .outerjoin(Subscription, Subscription.id == SubscriptionPayment.subscription_id)
                .outerjoin(
                    CheckoutSession, CheckoutSession.id == SubscriptionPayment.checkout_session_id
                )
                .where(SubscriptionPayment.id == payment_pk)
            )
        ).one_or_none()
    if found is None:
        raise errors.not_found("This payment")
    subscription, of_checkout = found
    return subscription, subscription.razorpay_subscription_id if subscription else of_checkout


async def stop_auto_debit(
    payment_pk: UUID, actor: Actor, *, reason: str, amount_paise: int | None = None
) -> str:
    """Cancel at Razorpay now, as the clinic's own cancel does. Access keeps its
    end date. Returns stopped, already_stopped, still_running or none."""
    subscription, razorpay_id = await _subscription_of(payment_pk)
    if razorpay_id is None:
        return "none"
    if subscription is not None and subscription.status in FINAL_STATUSES:
        return "already_stopped"
    details = {"razorpay_subscription_id": razorpay_id, "amount_paise": amount_paise}
    try:
        if subscription is not None:
            await settle(razorpay_id)  # record a debit that just landed
        remote = await checkout._stop_mandate(razorpay_id)
        await _record_stop(payment_pk, subscription, remote, actor, reason, details)
    except Exception as exc:
        logger.warning("Auto-debit not stopped: %s", type(exc).__name__)
        async with AsyncSessionLocal() as db, db.begin():
            record_platform_audit(
                db,
                **actor.fields(),
                action=STILL_RUNNING_ACTION,
                target_type=TARGET,
                target_id=payment_pk,
                clinic_id=subscription.clinic_id if subscription else None,
                reason=reason,
                details=details,
            )
        return "still_running"
    if subscription is not None:
        try:
            await settle(razorpay_id)  # record a debit that landed in between
        except Exception as exc:  # stopped all the same; the daily job settles
            logger.warning("Settle after a stop failed: %s", type(exc).__name__)
    return "stopped"


async def _record_stop(
    payment_pk: UUID,
    subscription: Subscription | None,
    remote: dict,
    actor: Actor,
    reason: str,
    details: dict,
) -> None:
    async with AsyncSessionLocal() as db, db.begin():
        clinic_id = subscription.clinic_id if subscription else None
        if subscription is not None:
            # Same lock order as settle (clinic, then subscription).
            await _lock(db, Clinic, Clinic.id == clinic_id)
            row = await _lock(db, Subscription, Subscription.id == subscription.id)
            row.status = cut(remote.get("status"))
            if row.status == "cancelled" and row.cancelled_at is None:
                row.cancelled_at = moment(remote.get("ended_at")) or _now()
            # One row in the clinic's own log, without a user. The clinic's cancel
            # looks for it, and so does not put this under a clinic user's name.
            if not await db.scalar(
                select(AuditLog.id)
                .where(
                    AuditLog.clinic_id == clinic_id,
                    AuditLog.action == "subscription_cancel",
                    AuditLog.entity_id == row.id,
                    AuditLog.details["at_cycle_end"].as_boolean().is_distinct_from(True),
                )
                .limit(1)
            ):
                add_audit(
                    db,
                    clinic_id=clinic_id,
                    user_id=None,
                    action="subscription_cancel",
                    entity_type="subscription",
                    entity_id=row.id,
                    details={"at_cycle_end": False, "reason": "stopped by AV support"},
                )
        record_platform_audit(
            db,
            **actor.fields(),
            action=STOPPED_ACTION,
            target_type=TARGET,
            target_id=payment_pk,
            clinic_id=clinic_id,
            reason=reason,
            details=details,
        )


def stopped_subscription_ids():
    """Razorpay ids stopped from here. For money without a subscription row this
    is the only place that knows."""
    return select(PlatformAuditLog.details["razorpay_subscription_id"].as_string()).where(
        PlatformAuditLog.action == STOPPED_ACTION,
        PlatformAuditLog.details["razorpay_subscription_id"].as_string().is_not(None),
    )


# --- the tools -----------------------------------------------------------------------------


async def _close_tools(
    payment_pk: UUID, actor: Actor, *, reason: str, amount_paise: int
) -> dict:
    """Switch off the products this subscription opened. No clinic data is touched."""
    answer: dict = {"state": "closed", "closed": [], "left_open": []}
    subscription, _ = await _subscription_of(payment_pk)
    if subscription is None:  # the money never opened anything
        return {**answer, "state": "nothing_to_close"}
    clinic_id, now = subscription.clinic_id, _now()
    async with AsyncSessionLocal() as db, db.begin():
        # Same lock order as settle: clinic, then products.
        clinic = await _lock(db, Clinic, Clinic.id == clinic_id)
        products = set(
            await db.scalar(
                select(SubscriptionPlan.product_ids).where(
                    SubscriptionPlan.id == subscription.plan_id
                )
            )
        )
        others = await db.scalars(
            select(SubscriptionPlan.product_ids)
            .join(Subscription, Subscription.plan_id == SubscriptionPlan.id)
            .where(
                Subscription.clinic_id == clinic_id,
                Subscription.id != subscription.id,
                # One that still debits may have its next payment on the way.
                or_(
                    Subscription.current_end > now,
                    Subscription.status.not_in(FINAL_STATUSES)
                    & (Subscription.current_end > now - entitlements.GRACE),
                ),
                ~refund_state.latest_payment_refunded(),
            )
        )
        covered = {product for ids in others for product in ids}
        rows = (
            await db.execute(
                select(WorkspaceProduct, Product.name)
                .join(Product, Product.id == WorkspaceProduct.product_id)
                .where(
                    WorkspaceProduct.clinic_id == clinic_id,
                    WorkspaceProduct.product_id.in_(products),
                    WorkspaceProduct.status == EntitlementStatus.ENABLED,
                    or_(
                        WorkspaceProduct.valid_until.is_(None), WorkspaceProduct.valid_until > now
                    ),
                )
                .order_by(WorkspaceProduct.product_id)
                .with_for_update(of=WorkspaceProduct)
            )
        ).all()
        for row, name in rows:
            if row.product_id in covered:
                answer["left_open"].append({"name": name, "why": "other_subscription"})
            elif row.source != EntitlementSource.PURCHASE:
                answer["left_open"].append({"name": name, "why": "given_by_support"})
            else:
                row.status = EntitlementStatus.DISABLED
                answer["closed"].append(name)
        if not answer["closed"]:
            answer["state"] = "nothing_to_close"
        record_platform_audit(
            db,
            **actor.fields(),
            action=TOOLS_ACTION,
            target_type=TARGET,
            target_id=payment_pk,
            clinic_id=clinic_id,
            organization_id=clinic.organization_id,
            reason=reason,
            details={
                "amount_paise": amount_paise,
                "closed": answer["closed"],
                "left_open": answer["left_open"],
            },
        )
    return answer
