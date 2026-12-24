"""Settle one Razorpay subscription: the single place that records money and
gives access. Used by confirm, the webhook, checkout replacement and the
reconciliation run, and safe to call any number of times in any order.

Razorpay is read first, outside any transaction. Then one transaction takes its
locks in this order: checkout, clinic, subscription, payment, products.

A payment with subscription_id set has been applied; it is never applied twice.
A captured payment without it (mismatch, or the clinic could not be created)
is kept and looked at again next time.

subscriptions.current_start / current_end hold the last PAID period, never a
cycle Razorpay has merely opened.
"""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.core.security import get_password_hash_async
from app.models.clinic import Clinic
from app.models.subscription import (
    CheckoutSession,
    Subscription,
    SubscriptionPayment,
    SubscriptionPlan,
)
from app.models.user import User
from app.services import login_invites
from app.services.clinic_provisioning import create_clinic_with_admin
from app.services.credentials import add_audit
from app.services.platform_audit import record_platform_audit
from app.services.subscriptions import entitlements, invoices, razorpay, replacements

logger = logging.getLogger(__name__)

EMAIL_TAKEN = "EMAIL_TAKEN"
PROVISION_FAILED = "PROVISION_FAILED"
CODE_CLASH = "CLINIC_CODE_CLASH"
DETAILS_REMOVED = "DETAILS_REMOVED"
AMOUNT_MISMATCH = "AMOUNT_MISMATCH"
NO_PERIOD = "NO_PAID_PERIOD"
CODE_RETRIES = 3
FINAL_STATUSES = razorpay.FINAL_STATUSES


@dataclass(frozen=True)
class SettleResult:
    known: bool
    paid: bool = False  # a captured payment of the right amount exists
    status: str | None = None  # checkout session status after this run
    applied: int = 0  # payments that gave access in this run
    replaced: tuple[UUID, ...] = ()  # old subscriptions to cancel now
    new_user_id: UUID | None = None  # the owner created in this run


def cut(value: object, size: int = 20) -> str:
    text = str(value or "unknown")
    if len(text) > size:
        logger.warning("A Razorpay value longer than %s characters was cut.", size)
    return text[:size]


def moment(value: object) -> datetime | None:
    if isinstance(value, (int, float)) and value > 0:
        return datetime.fromtimestamp(value, tz=timezone.utc)
    return None


async def _gather(subscription_id: str) -> tuple[dict, list[tuple[dict, dict]]]:
    """The subscription and every (paid invoice, captured payment) still to apply."""
    remote = await razorpay.fetch_subscription(subscription_id)
    paid = [
        inv
        for inv in await razorpay.subscription_invoices(subscription_id)
        if inv.get("subscription_id") == subscription_id
        and inv.get("status") == "paid"
        and razorpay.valid_id(inv.get("payment_id"))
    ]
    applied: set[str] = set()
    if paid:
        async with AsyncSessionLocal() as db:
            applied = set(
                (
                    await db.scalars(
                        select(SubscriptionPayment.razorpay_payment_id).where(
                            SubscriptionPayment.razorpay_payment_id.in_(
                                [inv["payment_id"] for inv in paid]
                            ),
                            SubscriptionPayment.subscription_id.is_not(None),
                        )
                    )
                ).all()
            )
    found: list[tuple[dict, dict]] = []
    for inv in sorted(paid, key=lambda i: i.get("billing_start") or i.get("created_at") or 0):
        if inv["payment_id"] in applied:
            continue
        payment = await razorpay.fetch_payment(inv["payment_id"])
        if payment.get("status") == "captured" and payment.get("id") == inv["payment_id"]:
            found.append((inv, payment))
    return remote, found


async def settle(subscription_id: str) -> SettleResult:
    """Raises razorpay.RazorpayError when Razorpay cannot be read."""
    async with AsyncSessionLocal() as db:
        known = await db.scalar(
            select(CheckoutSession.id).where(
                CheckoutSession.razorpay_subscription_id == subscription_id
            )
        )
    if known is None:
        return SettleResult(known=False)

    remote, found = await _gather(subscription_id)
    async with AsyncSessionLocal() as db:
        async with db.begin():
            result = await _apply(db, subscription_id, remote, found)
    # After the commit: these call Razorpay, and a failure must not undo the purchase.
    for event_pk in result.replaced:
        await replacements.process(event_pk)
    if result.new_user_id is not None:
        await login_invites.deliver(result.new_user_id)  # never raises
    return result


async def _lock(db: AsyncSession, model: type, *where: Any):
    return await db.scalar(
        select(model).where(*where).with_for_update().execution_options(populate_existing=True)
    )


async def _apply(
    db: AsyncSession, subscription_id: str, remote: dict, found: list[tuple[dict, dict]]
) -> SettleResult:
    checkout = await _lock(
        db, CheckoutSession, CheckoutSession.razorpay_subscription_id == subscription_id
    )
    plan = await db.get(SubscriptionPlan, checkout.plan_id)
    clinic = None
    if checkout.clinic_id is not None:
        clinic = await _lock(db, Clinic, Clinic.id == checkout.clinic_id)
    subscription = await _lock(
        db, Subscription, Subscription.razorpay_subscription_id == subscription_id
    )

    good: list[tuple[dict, SubscriptionPayment]] = []
    any_applied = subscription is not None and bool(
        await db.scalar(
            select(func.count(SubscriptionPayment.id)).where(
                SubscriptionPayment.subscription_id == subscription.id
            )
        )
    )
    for invoice, data in found:
        row = await _lock(
            db, SubscriptionPayment, SubscriptionPayment.razorpay_payment_id == data["id"]
        )
        if row is not None and row.subscription_id is not None:
            continue  # applied by someone else while we were reading Razorpay
        amount, currency = data.get("amount"), data.get("currency")
        expected = plan.total_paise if any_applied else checkout.amount_paise
        matches = (
            amount == expected
            and currency == checkout.currency
            and data.get("invoice_id") in (None, invoice.get("id"))
        )
        if row is None:
            if not isinstance(amount, int) or amount <= 0:
                continue
            row = SubscriptionPayment(
                clinic_id=clinic.id if clinic else None,
                checkout_session_id=checkout.id,
                razorpay_payment_id=data["id"],
                razorpay_invoice_id=invoice.get("id"),
                amount_paise=amount,
                currency=str(currency or checkout.currency)[:3],
                status="captured",
                paid_at=moment(invoice.get("paid_at")) or moment(data.get("created_at")),
            )
            db.add(row)
            await db.flush()
            if not matches:
                checkout.last_error = AMOUNT_MISMATCH
                record_platform_audit(
                    db,
                    action="subscription.amount_mismatch",
                    target_type="subscription_payment",
                    target_id=row.id,
                    clinic_id=clinic.id if clinic else None,
                    details={"expected_paise": expected, "received_paise": amount},
                )
        if matches:
            good.append((invoice, row))

    paid_any = bool(good) or any_applied
    applied, replaced = 0, []
    # Money that matches nothing gives no access, but the checkout must not stay
    # open: it would block the clinic's next one and never be cleaned up.
    if found and not paid_any and checkout.status in ("created", "expired", "failed"):
        checkout.status = "paid"

    # Work out each payment's paid period; without one it cannot give access yet.
    periods: list[tuple[SubscriptionPayment, datetime | None, datetime]] = []
    for invoice, row in good:
        start, end = moment(invoice.get("billing_start")), moment(invoice.get("billing_end"))
        if end is None and remote.get("status") == "active":
            start, end = moment(remote.get("current_start")), moment(remote.get("current_end"))
        if end is None:
            checkout.last_error = NO_PERIOD
            if checkout.status in ("created", "expired"):
                checkout.status = "paid"
            continue
        periods.append((row, start, end))

    new_user_id: UUID | None = None
    if periods and clinic is None:
        checkout.razorpay_payment_id = periods[0][0].razorpay_payment_id
        clinic = await _provision(db, checkout, plan, periods[0][0])
        if clinic is not None:
            new_user_id = checkout.created_by_user_id

    if clinic is not None and (periods or subscription is not None):
        if subscription is None:
            subscription = Subscription(
                clinic_id=clinic.id,
                plan_id=plan.id,
                razorpay_subscription_id=subscription_id,
                status=cut(remote.get("status")),
            )
            db.add(subscription)
            await db.flush()
        _refresh_subscription(subscription, remote)
        replaced_earlier = await replacements.is_armed(db, subscription_id)

        for row, start, end in periods:
            first = not any_applied
            row.clinic_id = clinic.id
            row.subscription_id = subscription.id
            row.status = "captured"
            if subscription.current_end is None or end > subscription.current_end:
                subscription.current_start, subscription.current_end = start, end
            paid_until = end + entitlements.GRACE
            switched_off = await entitlements.grant(
                db,
                clinic_id=clinic.id,
                product_ids=list(plan.product_ids),
                paid_until=paid_until,
                first_purchase=first,
            )
            await invoices.issue_invoice(
                db, payment=row, plan=plan, clinic=clinic, checkout=checkout
            )
            if switched_off:
                record_platform_audit(
                    db,
                    action="subscription.paid_but_disabled",
                    target_type="subscription_payment",
                    target_id=row.id,
                    clinic_id=clinic.id,
                    organization_id=clinic.organization_id,
                    details={"products": switched_off},
                )
            add_audit(
                db,
                clinic_id=clinic.id,
                user_id=checkout.created_by_user_id if first else None,
                action="subscription_purchase" if first else "subscription_renewal",
                entity_type="subscription",
                entity_id=subscription.id,
                details={
                    "plan": plan.slug,
                    "amount_paise": row.amount_paise,
                    "paid_until": end.date().isoformat(),
                    "products": list(plan.product_ids),
                },
            )
            if first:
                checkout.status = "provisioned"
                checkout.password_hash = None
                checkout.provisioned_at = datetime.now(timezone.utc)
                checkout.razorpay_payment_id = row.razorpay_payment_id
                checkout.last_error = None
            if first:
                replaced += await replacements.arm(
                    db, checkout=checkout, plan=plan, new=subscription
                )
            elif replaced_earlier:
                await replacements.note_charge(db, row)
            applied += 1
            any_applied = True
            await db.flush()

    await db.flush()
    return SettleResult(
        known=True,
        paid=paid_any,
        status=checkout.status,
        applied=applied,
        replaced=tuple(replaced),
        new_user_id=new_user_id,
    )


def _refresh_subscription(subscription: Subscription, remote: dict) -> None:
    status = cut(remote.get("status"))
    # An older read that arrives late must not bring an ended subscription back.
    if not (subscription.status in FINAL_STATUSES and status not in FINAL_STATUSES):
        subscription.status = status
    if status == "cancelled" and subscription.cancelled_at is None:
        subscription.cancelled_at = moment(remote.get("ended_at")) or datetime.now(timezone.utc)
    if moment(remote.get("ended_at")):
        subscription.ended_at = moment(remote.get("ended_at"))


class _ProvisionError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _classify(exc: IntegrityError) -> str:
    # Only the constraint name is looked at: the full text holds personal data.
    detail = str(exc.orig)
    if "clinics_code" in detail:
        return CODE_CLASH
    if "users" in detail and "email" in detail:
        return EMAIL_TAKEN
    return PROVISION_FAILED


async def _create(db: AsyncSession, checkout: CheckoutSession) -> Clinic:
    email = (checkout.owner_email or "").lower()
    if not email:
        raise _ProvisionError(DETAILS_REMOVED)
    if await db.scalar(select(User.id).where(func.lower(User.email) == email).limit(1)):
        raise _ProvisionError(EMAIL_TAKEN)
    # Nobody ever knows this one: the first password comes with the mail.
    unknown_password = await get_password_hash_async(secrets.token_urlsafe(32))
    clinic, owner = await create_clinic_with_admin(
        db,
        clinic_fields={
            "name": checkout.clinic_name,
            "client_type": "clinic",
            "status": "active",
            "address_line": checkout.address_line,
            "city": checkout.city,
            "state": checkout.state,
            "pincode": checkout.pincode,
            "gstin": checkout.gstin,
            "phone": checkout.owner_phone,
            "email": email,
        },
        owner_fields={
            "email": email,
            "password_hash": unknown_password,
            "first_name": checkout.owner_first_name,
            "last_name": checkout.owner_last_name,
            "phone": checkout.owner_phone,
            "must_change_password": True,
        },
    )
    checkout.created_by_user_id = owner.id
    login_invites.add_invite(db, owner.id)
    await db.flush()
    return clinic


async def _provision(
    db: AsyncSession,
    checkout: CheckoutSession,
    plan: SubscriptionPlan,
    payment: SubscriptionPayment,
) -> Clinic | None:
    """Create the clinic inside a savepoint. On failure the payment stays and
    the session is marked paid_not_provisioned, with the sign-up details kept."""
    if checkout.status == "paid_not_provisioned" and checkout.last_error == EMAIL_TAKEN:
        return None  # AV support resolves this one

    code = PROVISION_FAILED
    for _ in range(CODE_RETRIES + 1):
        savepoint = await db.begin_nested()
        try:
            clinic = await _create(db, checkout)
            checkout.clinic_id = clinic.id
            await db.flush()
            await savepoint.commit()
            return clinic
        except _ProvisionError as exc:
            code = exc.code
        except IntegrityError as exc:
            code = _classify(exc)
        except Exception as exc:  # the money must be kept whatever goes wrong
            logger.error("Provisioning after payment failed: %s", type(exc).__name__)
            code = PROVISION_FAILED
        await savepoint.rollback()
        # A rollback expires what the savepoint touched; read it again.
        await db.refresh(checkout)
        await db.refresh(payment)
        await db.refresh(plan)
        if code != CODE_CLASH:
            break

    changed = checkout.status != "paid_not_provisioned" or checkout.last_error != code
    checkout.status = "paid_not_provisioned"
    checkout.last_error = code
    if changed:
        record_platform_audit(
            db,
            action="subscription.paid_not_provisioned",
            target_type="subscription_checkout",
            target_id=checkout.id,
            details={"reason": code, "amount_paise": payment.amount_paise},
        )
    return None
