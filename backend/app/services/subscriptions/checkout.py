"""Start a checkout, confirm it, and tell its status.

No database transaction is ever open while Razorpay is called: read, commit,
call, then write. Every function opens its own short sessions.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import re
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.enums.organization import ClinicStatus
from app.exceptions import BaseAppException, WorkspaceSuspendedError
from app.models.audit import AuditLog
from app.models.clinic import Clinic
from app.models.subscription import (
    CheckoutSession,
    Subscription,
    SubscriptionPayment,
    SubscriptionPlan,
)
from app.models.user import User
from app.schemas.subscriptions import ClinicCheckoutBody, NewClinicCheckoutBody
from app.services import login_invites
from app.services.credentials import add_audit
from app.services.mail import mail_available, mail_config
from app.services.platform_audit import record_platform_audit
from app.services.subscriptions import (
    cart,
    entitlements,
    errors,
    plans,
    razorpay,
    refund_state,
    replacements,
)
from app.services.subscriptions.settings import require_config
from app.services.subscriptions.settle import (
    FINAL_STATUSES,
    NO_PERIOD,
    _lock,
    cut,
    moment,
    settle,
)
from app.services.subscriptions.states import gstin_matches, normalize_state

logger = logging.getLogger(__name__)

SESSION_LIFE = timedelta(hours=24)
ALREADY_ACTIVE_MARGIN = timedelta(days=7)
# Free access that ends within this time does not block a cart. Never longer than
# the period bought, so that nobody pays for days they already have.
FREE_ACCESS_WITHIN = {"monthly": timedelta(days=28), "yearly": timedelta(days=365)}
# last_error of a checkout closed because all its money was given back.
REFUNDED = "REFUNDED"
# Unpaid sign-ups of one email that a new attempt asks Razorpay about.
OPEN_SIGN_UPS_ASKED = 3
# A session without a Razorpay id younger than this is being created right now.
IN_FLIGHT = timedelta(seconds=30)
WAIT_STEP = 0.5
WAIT_STEPS = 24

PUBLIC_STATUS = {
    "created": ("waiting", "We are waiting for the payment."),
    "paid": ("processing", "We are confirming your payment. This can take a few minutes."),
    "provisioned": ("ready", "Payment received. Your tools are ready."),
    "paid_not_provisioned": (
        "received",
        "Payment received. AV support will finish setting up your account.",
    ),
    "failed": ("closed", "This checkout is closed. Please start again."),
    "expired": ("closed", "This checkout is closed. Please start again."),
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _plan_not_found() -> BaseAppException:
    return errors.not_found("This plan")


def _email_taken() -> BaseAppException:
    return BaseAppException(
        "This email already has an AV Suite account. Sign in and use Add tools.",
        "EMAIL_TAKEN",
        409,
        {"field": "email"},
    )


def _payment_received(message: str | None = None) -> BaseAppException:
    return BaseAppException(
        message or "Your earlier payment was received. Please refresh to see your tools.",
        "PAYMENT_RECEIVED",
        409,
    )


def _already_active(tools: list[dict] | None = None) -> BaseAppException:
    return BaseAppException(
        "These tools are already active for your clinic.",
        "ALREADY_ACTIVE",
        409,
        {"tools": tools} if tools else {},
    )


def _check_choice(body: NewClinicCheckoutBody | ClinicCheckoutBody) -> None:
    """Either a hand-loaded plan, or tools with a period and the total the buyer
    saw. Checked here and not in the schema, whose error would repeat the body."""
    of_tools = (body.tools, body.billing_period, body.expected_total_paise)
    if body.plan_id is None:
        right = all(value is not None for value in of_tools)
    else:
        right = all(value is None for value in of_tools)
    if not right:
        raise BaseAppException(
            "Choose either a plan or a list of tools.", "CHECKOUT_CHOICE_INVALID", 422
        )


def _check_total(quote: cart.Quote, expected_total_paise: int) -> None:
    """The browser's total is only compared, never charged."""
    if quote.total_paise != expected_total_paise:
        raise BaseAppException(
            "The price has changed. Please check the new total and try again.",
            "PRICE_CHANGED",
            409,
            {"quote": quote.view()},
        )


def _view(
    session: CheckoutSession, plan: SubscriptionPlan, already_active: list[str] | None = None
) -> dict:
    """What the browser needs to open Razorpay Checkout."""
    return {
        "checkout_id": str(session.id),
        "razorpay_subscription_id": session.razorpay_subscription_id,
        "razorpay_key_id": require_config().key_id,
        "plan_name": plan.name,
        "amount_paise": session.amount_paise,
        "currency": session.currency,
        "expires_at": session.expires_at.isoformat(),
        "already_active": already_active or [],
    }


def status_view(session: CheckoutSession, *, confirmed: bool = False) -> dict:
    status, message = PUBLIC_STATUS[session.status]
    if confirmed and session.status == "created":
        status, message = PUBLIC_STATUS["paid"]
    return {"checkout_id": str(session.id), "status": status, "message": message}


async def _open_at_razorpay(session_id: UUID, plan: SubscriptionPlan) -> CheckoutSession:
    """Create the Razorpay subscription of a committed session and save its id."""
    async with AsyncSessionLocal() as db:
        session = await db.get(CheckoutSession, session_id)
        expire_by = int(session.expires_at.timestamp())
    try:
        remote = await razorpay.create_subscription(
            plan_id=plan.razorpay_plan_id,
            total_count=plans.total_count(plan.billing_period, plan.billing_interval),
            expire_by=expire_by,
            notes={"checkout_id": str(session_id)},
        )
        if not razorpay.valid_id(remote.get("id")):
            raise razorpay.RazorpayUnavailable("no subscription id in the answer")
    except razorpay.RazorpayError as exc:
        async with AsyncSessionLocal() as db, db.begin():
            session = await _lock(db, CheckoutSession, CheckoutSession.id == session_id)
            session.status = "failed"
            session.last_error = type(exc).__name__
            session.password_hash = None
        raise errors.provider_unavailable() from exc
    async with AsyncSessionLocal() as db, db.begin():
        session = await _lock(db, CheckoutSession, CheckoutSession.id == session_id)
        session.razorpay_subscription_id = remote["id"]
    return session


async def _check_email_free(db: AsyncSession, email: str) -> None:
    if await db.scalar(select(User.id).where(func.lower(User.email) == email).limit(1)):
        raise _email_taken()


def _check_mail(email: str) -> None:
    """The sign-in details of a new account come by mail. Without mail nobody
    may pay for one."""
    config = mail_config()
    if config is None or not config.may_send_to(email):
        raise BaseAppException(
            "New accounts cannot be opened right now. Please try again later or contact AV support.",
            "SIGN_UP_NOT_AVAILABLE",
            503,
        )


async def start_new_clinic(body: NewClinicCheckoutBody) -> dict:
    _check_choice(body)
    email = str(body.email).strip().lower()
    state = normalize_state(body.state)
    if state is None:
        raise BaseAppException(
            "Choose your state from the list.", "STATE_INVALID", 422, {"field": "state"}
        )
    if body.gstin and not gstin_matches(body.gstin, state):
        raise BaseAppException(
            "Check the GSTIN. It should match the state you chose.",
            "GSTIN_INVALID",
            422,
            {"field": "gstin"},
        )
    await _check_sign_up(email)
    _check_mail(email)
    quote: cart.Quote | None = None
    if body.tools is not None:
        async with AsyncSessionLocal() as db:
            quote = await cart.price_cart(db, body.tools, body.billing_period)
            _check_total(quote, body.expected_total_paise)
            await _check_email_free(db, email)
    plan_id = body.plan_id if quote is None else await cart.find_or_create_plan(quote)

    async with AsyncSessionLocal() as db, db.begin():
        plan = await plans.sellable_plan(db, plan_id, origin=_origin(quote))
        if plan is None:
            raise _plan_not_found()
        await _check_email_free(db, email)
        session = CheckoutSession(
            kind="new_clinic",
            plan_id=plan.id,
            clinic_name=body.clinic_name,
            owner_first_name=body.first_name,
            owner_last_name=body.last_name,
            owner_email=email,
            owner_phone=body.phone,
            address_line=body.address,
            city=body.city,
            state=state,
            pincode=body.pincode,
            gstin=body.gstin,
            amount_paise=plan.total_paise,
            currency=plan.currency,
            price_breakdown=quote.view() if quote else None,
            status="created",
            expires_at=_now() + SESSION_LIFE,
        )
        db.add(session)
        await db.flush()

    session = await _open_at_razorpay(session.id, plan)
    return _view(session, plan)


def _origin(quote: cart.Quote | None) -> str:
    return plans.HAND_LOADED if quote is None else plans.CART


async def _running(
    db: AsyncSession, clinic_id: UUID, wanted: set[str]
) -> list[tuple[str, str, set[str]]]:
    """(Razorpay id, status, products) of this clinic's subscriptions that may
    still debit and share one of the wanted products."""
    rows = (
        await db.execute(
            select(
                Subscription.razorpay_subscription_id,
                Subscription.status,
                SubscriptionPlan.product_ids,
            )
            .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
            .where(
                Subscription.clinic_id == clinic_id,
                Subscription.status.not_in(FINAL_STATUSES),
                Subscription.cancel_at_period_end.is_(False),
            )
        )
    ).all()
    return [(sid, state, set(ids)) for sid, state, ids in rows if wanted & set(ids)]


async def _settle_running(clinic_id: UUID, wanted: set[str]) -> None:
    """Guard against paying twice: ask Razorpay about every subscription that
    overlaps the purchase. Also refreshes their states."""
    async with AsyncSessionLocal() as db:
        running = await _running(db, clinic_id, wanted)
    try:
        results = [await settle(sid) for sid, _, _ in running]
    except razorpay.RazorpayError as exc:
        raise errors.provider_unavailable() from exc
    if any(result.applied for result in results):
        raise _payment_received()


async def _check_running(clinic_id: UUID, plan_id: UUID) -> list[str]:
    """For a plan: the subscriptions to replace once the new one is paid."""
    async with AsyncSessionLocal() as db:
        plan = await db.get(SubscriptionPlan, plan_id)
    if plan is None:
        return []
    wanted = set(plan.product_ids)
    await _settle_running(clinic_id, wanted)
    async with AsyncSessionLocal() as db:
        running = await _running(db, clinic_id, wanted)
    collecting: set[str] = set()
    for _, state, products in running:
        if state not in replacements.REPLACEABLE:
            collecting |= products
    # Even with under 7 days left: a renewal may be on its way.
    if wanted <= collecting:
        raise _already_active()
    return [sid for sid, state, _ in running if state in replacements.REPLACEABLE]


async def _paid_ahead(db: AsyncSession, clinic_id: UUID) -> set[str]:
    """Products of this clinic's cancelled subscriptions whose paid period is not
    over yet. Read from the subscription, because the source of the access changes
    when AV support saves the tool in Control Center."""
    rows = await db.scalars(
        select(SubscriptionPlan.product_ids)
        .join(Subscription, Subscription.plan_id == SubscriptionPlan.id)
        .where(
            Subscription.clinic_id == clinic_id,
            # The flag: cancelled at the end of the cycle, before PAY-d.
            or_(Subscription.status == "cancelled", Subscription.cancel_at_period_end.is_(True)),
            Subscription.current_end > _now(),
            # Money that was given back paid for no days.
            ~refund_state.latest_payment_refunded(),
        )
    )
    return {product for ids in rows for product in ids}


async def _check_cart(db: AsyncSession, clinic_id: UUID, quote: cart.Quote) -> list[str]:
    """For a cart of tools, which is stricter than a plan: no chosen tool may be
    in use already, except through free access that ends soon, days already paid
    for in a cancelled subscription are not sold again, and a subscription
    that stopped collecting must be covered as a whole. replacements.arm would
    leave a partly covered one running, and it could charge again later. Returns
    the subscriptions to replace."""
    bought = set(quote.product_ids)
    lasting = set(
        await entitlements.active_products(
            db, clinic_id, quote.product_ids, beyond=ALREADY_ACTIVE_MARGIN
        )
    )
    ending = set(
        await entitlements.free_products_ending(
            db, clinic_id, quote.product_ids, within=FREE_ACCESS_WITHIN[quote.billing_period]
        )
    )
    paid_ahead = await _paid_ahead(db, clinic_id)
    collecting: set[str] = set()
    missing: set[str] = set()
    to_replace: list[str] = []
    for subscription_id, state, products in await _running(db, clinic_id, bought):
        if state in replacements.REPLACEABLE:
            missing |= products - bought
            to_replace.append(subscription_id)
        else:
            collecting |= products
    in_use = []
    for line in quote.lines:
        tool = set(cart.products_of(line.tool))
        # Half of a tool does not open it, but half of it may still be debited.
        free = tool <= ending and not tool & paid_ahead
        if (tool <= lasting and not free) or tool & collecting:
            in_use.append({"id": line.tool, "name": line.name})
    if in_use:
        raise _already_active(in_use)
    if missing:
        raise BaseAppException(
            "Your earlier subscription also holds other tools. Please add them to buy"
            " everything together, or contact AV support.",
            "TOOLS_MISSING",
            409,
            {"tools": await plans.tools_of(db, sorted(missing))},
        )
    return to_replace


def _billing_state(clinic: Clinic, body: ClinicCheckoutBody) -> str:
    """The checks on the clinic itself; returns the state for the invoice."""
    if clinic.status != ClinicStatus.ACTIVE:
        raise WorkspaceSuspendedError("clinic")
    state = normalize_state(clinic.state) or normalize_state(body.billing_state)
    if state is None:
        raise BaseAppException(
            "Choose your billing state from the list.",
            "BILLING_STATE_REQUIRED",
            422,
            {"field": "billing_state"},
        )
    return state


async def _cart_plan(clinic_id: UUID, body: ClinicCheckoutBody) -> tuple[cart.Quote, UUID]:
    """Every check of a cart, then its plan. Razorpay is asked for a plan last."""
    wanted = {p for tool in body.tools for p in cart.products_of(tool)}
    await _settle_running(clinic_id, wanted)
    async with AsyncSessionLocal() as db:
        _billing_state(await db.get(Clinic, clinic_id), body)
        quote = await cart.price_cart(db, body.tools, body.billing_period)
        await _check_cart(db, clinic_id, quote)
        _check_total(quote, body.expected_total_paise)
    return quote, await cart.find_or_create_plan(quote)


async def _subscription_payments(subscription_id: str, recorded: set[str]) -> list[dict]:
    """Every payment of the subscription, as Razorpay has it now."""
    invoices = await razorpay.subscription_invoices(subscription_id)
    ids = recorded | {i["payment_id"] for i in invoices if i.get("payment_id")}
    return [await razorpay.fetch_payment(payment_id) for payment_id in sorted(ids)]


def _all_refunded(payments: list[dict]) -> bool:
    """Every payment that took money gave all of it back. A partial refund leaves
    the status "captured"; "authorized" may still be captured."""
    taken = [p for p in payments if p.get("status") != "failed"]
    return bool(taken) and all(p.get("status") == "refunded" for p in taken)


def _held():
    """Checkouts holding money that has not given access."""
    return or_(
        and_(CheckoutSession.status == "paid", CheckoutSession.last_error == NO_PERIOD),
        CheckoutSession.status == "paid_not_provisioned",
    )


async def release_if_refunded(subscription_id: str) -> bool:
    """Close a checkout holding money once all of it has been refunded. The subscription is cancelled first, so nothing more is debited.
    False when the checkout must keep blocking."""
    waiting = (CheckoutSession.razorpay_subscription_id == subscription_id, _held())
    async with AsyncSessionLocal() as db:
        # Nothing else, a wrong amount included, is cancelled from here.
        if await db.scalar(select(CheckoutSession.id).where(*waiting)) is None:
            return False
        recorded = set(
            (
                await db.scalars(
                    select(SubscriptionPayment.razorpay_payment_id)
                    .join(
                        CheckoutSession,
                        CheckoutSession.id == SubscriptionPayment.checkout_session_id,
                    )
                    .where(*waiting)
                )
            ).all()
        )
    if not _all_refunded(await _subscription_payments(subscription_id, recorded)):
        return False

    remote = await razorpay.fetch_subscription(subscription_id)
    if remote.get("status") not in FINAL_STATUSES:
        try:
            await razorpay.cancel_subscription(subscription_id, at_cycle_end=False)
        except razorpay.RazorpayRejected:
            remote = await razorpay.fetch_subscription(subscription_id)
            if remote.get("status") not in FINAL_STATUSES:
                raise
    # A debit may have landed just before the cancel.
    if not _all_refunded(await _subscription_payments(subscription_id, recorded)):
        return False

    async with AsyncSessionLocal() as db, db.begin():
        session = await db.scalar(select(CheckoutSession).where(*waiting).with_for_update())
        if session is None:  # someone else finished with it meanwhile
            state = await db.scalar(
                select(CheckoutSession.last_error).where(
                    CheckoutSession.razorpay_subscription_id == subscription_id
                )
            )
            return state == REFUNDED
        for payment in await db.scalars(
            select(SubscriptionPayment)
            .where(SubscriptionPayment.checkout_session_id == session.id)
            .with_for_update()
        ):
            payment.status = "refunded"
        session.status, session.last_error = "expired", REFUNDED
        record_platform_audit(
            db,
            action="subscription.checkout_refunded",
            target_type="checkout_session",
            target_id=session.id,
            clinic_id=session.clinic_id,
            details={"kind": session.kind},
        )
    return True


async def _check_unapplied(*whose, message: str | None = None) -> None:
    """Money taken that has not given access yet: the paid period is unknown, or
    a new clinic could not be made. Try again, and do not take a second payment
    unless it has all been refunded."""
    async with AsyncSessionLocal() as db:
        waiting = (
            await db.scalars(
                select(CheckoutSession.razorpay_subscription_id).where(*whose, _held())
            )
        ).all()
    blocked = False
    try:
        for subscription_id in waiting:
            result = await settle(subscription_id)
            # Provisioned by this very attempt still means the money is here.
            if result.status == "provisioned" or not await release_if_refunded(subscription_id):
                blocked = True
    except razorpay.RazorpayError as exc:
        raise errors.provider_unavailable() from exc
    if blocked:
        raise _payment_received(message)


async def _check_sign_up(email: str) -> None:
    """Everything this email may already have paid for, asked before the "email
    taken" check so that the answer is about the money."""
    mine = (CheckoutSession.kind == "new_clinic", CheckoutSession.owner_email == email)
    message = (
        "We already received a payment for this email. Please try signing in shortly."
        " If you cannot, AV support will help you."
    )
    async with AsyncSessionLocal() as db:
        # Paid perhaps, with no webhook yet. Unpaid ones block nothing and stay.
        open_ones = (
            await db.scalars(
                select(CheckoutSession.razorpay_subscription_id)
                .where(
                    *mine,
                    CheckoutSession.status == "created",
                    CheckoutSession.razorpay_subscription_id.is_not(None),
                    CheckoutSession.expires_at > _now(),
                )
                .order_by(CheckoutSession.created_at.desc())
                .limit(OPEN_SIGN_UPS_ASKED)
            )
        ).all()
    paid = False
    try:
        for subscription_id in open_ones:
            result = await settle(subscription_id)
            # A wrong amount gives result.paid False and does not block.
            paid = paid or result.paid
    except razorpay.RazorpayError as exc:
        raise errors.provider_unavailable() from exc
    await _check_unapplied(*mine, message=message)
    if paid:
        raise _payment_received(message)


async def start_for_clinic(clinic_id: UUID, user_id: UUID, body: ClinicCheckoutBody) -> dict:
    """One open checkout per clinic: the same plan is handed back, another one
    replaces it only after Razorpay says the old one was not paid."""
    _check_choice(body)
    await _check_unapplied(CheckoutSession.clinic_id == clinic_id)
    quote: cart.Quote | None = None
    if body.tools is None:
        plan_id = body.plan_id
        to_replace = await _check_running(clinic_id, plan_id)
    else:
        quote, plan_id = await _cart_plan(clinic_id, body)
    for _ in range(WAIT_STEPS):
        old: CheckoutSession | None = None
        new: CheckoutSession | None = None
        waiting = False
        try:
            async with AsyncSessionLocal() as db, db.begin():
                clinic = await _lock(db, Clinic, Clinic.id == clinic_id)
                if clinic.status != ClinicStatus.ACTIVE:
                    raise WorkspaceSuspendedError("clinic")
                plan = await plans.sellable_plan(db, plan_id, origin=_origin(quote))
                if plan is None:
                    raise _plan_not_found()
                state = _billing_state(clinic, body)
                products = list(plan.product_ids)
                if quote is not None:
                    to_replace = await _check_cart(db, clinic_id, quote)
                else:
                    lasting = await entitlements.active_products(
                        db, clinic_id, products, beyond=ALREADY_ACTIVE_MARGIN
                    )
                    if len(lasting) == len(set(products)):
                        raise _already_active()
                already = await entitlements.active_products(db, clinic_id, products)

                current = await db.scalar(
                    select(CheckoutSession).where(
                        CheckoutSession.clinic_id == clinic_id,
                        CheckoutSession.status == "created",
                    )
                )
                if current is None:
                    new = CheckoutSession(
                        kind="existing_clinic",
                        plan_id=plan.id,
                        clinic_id=clinic_id,
                        created_by_user_id=user_id,
                        state=state,
                        amount_paise=plan.total_paise,
                        currency=plan.currency,
                        price_breakdown=quote.view() if quote else None,
                        status="created",
                        expires_at=_now() + SESSION_LIFE,
                    )
                    db.add(new)
                    await db.flush()
                    for old_id in to_replace:
                        await replacements.remember(db, new.id, old_id)
                elif current.razorpay_subscription_id is None:
                    if current.created_at > _now() - IN_FLIGHT:
                        waiting = True
                    else:  # an abandoned attempt: nobody ever received it
                        current.status = "expired"
                elif current.plan_id == plan.id and current.expires_at > _now():
                    for old_id in to_replace:
                        await replacements.remember(db, current.id, old_id)
                    return _view(current, plan, already)
                else:
                    old = current
        except IntegrityError:
            continue  # another request opened the checkout first

        if new is not None:
            return _view(await _open_at_razorpay(new.id, plan), plan, already)
        if waiting:
            await asyncio.sleep(WAIT_STEP)
        elif old is not None:
            await _close_old(old.id, old.razorpay_subscription_id)
    raise BaseAppException(
        "A payment is being set up. Please try again in a moment.", "CHECKOUT_IN_PROGRESS", 409
    )


async def paid_at_razorpay(subscription_id: str) -> tuple[bool, str]:
    remote = await razorpay.fetch_subscription(subscription_id)
    status = str(remote.get("status") or "")
    if (remote.get("paid_count") or 0) > 0:
        return True, status
    invoices = await razorpay.subscription_invoices(subscription_id)
    return any(invoice.get("status") == "paid" for invoice in invoices), status


async def cancel_unpaid(subscription_id: str) -> bool:
    """Cancel an unpaid subscription at Razorpay. False when it turns out to be
    paid, in which case nothing may be thrown away."""
    paid, status = await paid_at_razorpay(subscription_id)
    if paid:
        return False
    if status not in FINAL_STATUSES:
        try:
            await razorpay.cancel_subscription(subscription_id, at_cycle_end=False)
        except razorpay.RazorpayRejected:
            paid, status = await paid_at_razorpay(subscription_id)
            if paid:
                return False
            if status not in FINAL_STATUSES:
                raise
        # A payment may have landed just before the cancel.
        paid, _ = await paid_at_razorpay(subscription_id)
    return not paid


async def _close_old(session_id: UUID, subscription_id: str) -> None:
    """Settle the old checkout if it was paid (409), else cancel and expire it."""
    try:
        unpaid = await cancel_unpaid(subscription_id)
        if not unpaid:
            await settle(subscription_id)
    except razorpay.RazorpayError as exc:
        raise errors.provider_unavailable() from exc
    async with AsyncSessionLocal() as db, db.begin():
        session = await _lock(db, CheckoutSession, CheckoutSession.id == session_id)
        if session.status == "created":
            # "paid" keeps a payment that gave no access yet visible to support
            # and frees the one open checkout of the clinic.
            session.status = "expired" if unpaid else "paid"
    if not unpaid:
        raise _payment_received()


async def _session_of(session_id: UUID, clinic_id: UUID | None) -> CheckoutSession:
    """A session of this clinic, or, with clinic_id None, of a new sign-up.
    Anything else is 404."""
    async with AsyncSessionLocal() as db:
        session = await db.get(CheckoutSession, session_id)
    if session is None or (
        session.kind != "new_clinic"
        if clinic_id is None
        else session.kind != "existing_clinic" or session.clinic_id != clinic_id
    ):
        raise errors.not_found("This checkout")
    return session


def _mask(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:1]}***@{domain}"


async def _public_view(session: CheckoutSession, *, confirmed: bool = False) -> dict:
    """status_view, and for a finished sign-up how far its sign-in mail is."""
    view = status_view(session, confirmed=confirmed)
    if session.kind == "new_clinic" and session.status == "provisioned":
        mail = await login_invites.look(session.created_by_user_id)
        view["login_mail"] = {
            "email": _mask(mail.email if mail else session.owner_email or ""),
            "state": mail.state if mail else login_invites.STATE_DONE,
        }
    return view


async def status(session_id: UUID) -> dict:
    return await _public_view(await _session_of(session_id, None))


async def send_login(session_id: UUID) -> dict:
    """The paid page's "Send again". The address is always the account's own."""
    session = await _session_of(session_id, None)
    if session.status != "provisioned":
        raise BaseAppException(
            "Your account is not ready yet. Please try again in a few minutes.",
            "CHECKOUT_NOT_READY",
            409,
        )
    mail = await login_invites.look(session.created_by_user_id)
    if mail is None or mail.state == login_invites.STATE_DONE:
        raise BaseAppException(
            "Your sign-in is already set up. Please sign in, or use \"Forgot password?\" on the"
            " CRM sign-in page.",
            "LOGIN_ALREADY_SET",
            409,
        )
    if mail.attempts >= login_invites.MAX_ATTEMPTS:
        raise BaseAppException(
            "We have sent this email several times. Please contact AV support and we will help"
            " you sign in.",
            "LOGIN_MAIL_LIMIT",
            409,
        )
    if not mail_available():
        raise BaseAppException(
            "We cannot send email right now. Please try again later or contact AV support.",
            "LOGIN_MAIL_NOT_AVAILABLE",
            503,
        )
    state = await login_invites.deliver(session.created_by_user_id)
    return {"login_mail": {"email": _mask(mail.email), "state": state}}


async def confirm(
    session_id: UUID, *, payment_id: str, signature: str, clinic_id: UUID | None = None
) -> dict:
    """A right signature only triggers a settle; it is never proof of payment."""
    config = require_config()
    session = await _session_of(session_id, clinic_id)
    subscription_id = session.razorpay_subscription_id
    expected = hmac.new(
        config.key_secret.encode(), f"{payment_id}|{subscription_id}".encode(), hashlib.sha256
    ).hexdigest()
    if subscription_id is None or not hmac.compare_digest(expected.encode(), signature.encode()):
        raise BaseAppException(
            "We could not confirm this payment yet. If money was taken, your access will be"
            " set up automatically.",
            "PAYMENT_NOT_CONFIRMED",
            400,
        )
    try:
        await settle(subscription_id)
    except razorpay.RazorpayError:
        logger.warning("Settle after confirm will be retried by the webhook.")
    return await _public_view(await _session_of(session_id, clinic_id), confirmed=True)


# --- the clinic's own subscriptions -----------------------------------------

_SHOWN_STATUS = {
    "active": "active",
    "pending": "payment_due",
    "halted": "payment_due",
    "cancelled": "ended",
    "completed": "ended",
    "expired": "ended",
}
# What the clinic can do after a debit did not go through.
_PAYMENT_ACTION = {"pending": "update_payment", "halted": "buy_again"}


async def mine(clinic_id: UUID) -> dict:
    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(
                select(Subscription, SubscriptionPlan)
                .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
                .where(Subscription.clinic_id == clinic_id)
                .order_by(Subscription.created_at.desc())
            )
        ).all()
        return {"subscriptions": [await _mine_row(db, sub, plan) for sub, plan in rows]}


async def _mine_row(db, sub: Subscription, plan: SubscriptionPlan) -> dict:
    shown = _SHOWN_STATUS.get(sub.status, "starting")
    if sub.status == "cancelled" and sub.current_end and sub.current_end > _now():
        shown = "ending"
    # Rows from before PAY-d, cancelled at the end of the cycle.
    if sub.cancel_at_period_end and shown == "active":
        shown = "ending"
    ending = shown == "ending"
    return {
        "id": str(sub.id),
        "plan_name": plan.name,
        "billing_period": plan.billing_period,
        "billing_interval": plan.billing_interval,
        "total_paise": plan.total_paise,
        "currency": plan.currency,
        "tools": await plans.tools_of(db, list(plan.product_ids)),
        "status": shown,
        # The end of the paid period, without the 7 grace days.
        "paid_until": sub.current_end.isoformat() if sub.current_end else None,
        "cancel_at_period_end": ending,
        "can_cancel": not ending and sub.status not in FINAL_STATUSES,
        "payment_action": _PAYMENT_ACTION.get(sub.status),
    }


async def _own_subscription(clinic_id: UUID, subscription_pk: UUID) -> Subscription:
    async with AsyncSessionLocal() as db:
        sub = await db.get(Subscription, subscription_pk)
    if sub is None or sub.clinic_id != clinic_id:
        raise errors.not_found("This subscription")
    return sub


async def _stop_mandate(subscription_id: str) -> dict:
    """Cancel at Razorpay now. Returns the subscription in a final state, or
    raises razorpay.RazorpayError."""
    remote = await razorpay.fetch_subscription(subscription_id)
    if remote.get("status") in FINAL_STATUSES:
        return remote
    try:
        remote = await razorpay.cancel_subscription(subscription_id, at_cycle_end=False)
        if remote.get("status") in FINAL_STATUSES:
            return remote
        failure: razorpay.RazorpayError = razorpay.RazorpayUnavailable("not cancelled yet")
    except razorpay.RazorpayRejected as exc:
        failure = exc
    remote = await razorpay.fetch_subscription(subscription_id)
    if remote.get("status") not in FINAL_STATUSES:
        raise failure
    return remote


async def _record_cancel(
    clinic_id: UUID, user_id: UUID, subscription_pk: UUID, remote: dict | None
) -> None:
    """Save the cancel with one audit row, whoever else has recorded the state."""
    async with AsyncSessionLocal() as db, db.begin():
        # Same lock order as settle (clinic, then subscription).
        await _lock(db, Clinic, Clinic.id == clinic_id)
        sub = await _lock(db, Subscription, Subscription.id == subscription_pk)
        if remote is not None:
            sub.status = cut(remote.get("status"))
            if sub.status == "cancelled" and sub.cancelled_at is None:
                sub.cancelled_at = moment(remote.get("ended_at")) or _now()
        recorded = await db.scalar(
            select(AuditLog.id)
            .where(
                AuditLog.clinic_id == clinic_id,
                AuditLog.action == "subscription_cancel",
                AuditLog.entity_id == sub.id,
                # A row from before PAY-d is about another, unconfirmed cancel.
                AuditLog.details["at_cycle_end"].as_boolean().is_distinct_from(True),
            )
            .limit(1)
        )
        if recorded is None:
            add_audit(
                db,
                clinic_id=clinic_id,
                user_id=user_id,
                action="subscription_cancel",
                entity_type="subscription",
                entity_id=sub.id,
                details={"at_cycle_end": False},
            )


async def cancel(clinic_id: UUID, user_id: UUID, subscription_pk: UUID) -> dict:
    """Stop the mandate at Razorpay at once, whatever live state it is in.
    workspace_products is not touched: access ends on the date it already has."""
    sub = await _own_subscription(clinic_id, subscription_pk)

    if sub.status not in FINAL_STATUSES:
        rzp_id = sub.razorpay_subscription_id
        try:
            await settle(rzp_id)  # record a debit that just landed
            remote = await _stop_mandate(rzp_id)
        except razorpay.RazorpayError as exc:
            raise errors.provider_unavailable() from exc
        await _record_cancel(clinic_id, user_id, subscription_pk, remote)
        try:
            await settle(rzp_id)  # record a debit that landed in between
        except Exception as exc:  # cancelled all the same; the webhook or the daily job settles
            logger.warning("Settle after a cancel failed: %s", type(exc).__name__)
    elif sub.status == "cancelled" and not sub.cancel_at_period_end:
        # Perhaps our own cancel, whose answer was lost before it was recorded.
        await _record_cancel(clinic_id, user_id, subscription_pk, None)

    async with AsyncSessionLocal() as db:
        sub = await db.get(Subscription, subscription_pk)
        return await _mine_row(db, sub, await db.get(SubscriptionPlan, sub.plan_id))


# https on rzp.io, razorpay.com or a subdomain; no port, user name or backslash.
_PAYMENT_LINK = re.compile(
    r"https://(?:[a-z0-9-]+\.)*(?:rzp\.io|razorpay\.com)(?:[/?#][!-\[\]-~]*)?",
    re.IGNORECASE | re.ASCII,
)

_NO_LINK = {
    "active": "Your payment is up to date. There is nothing to change.",
    "halted": "Payments for this subscription have stopped. Please buy the tools again.",
}


async def payment_link(clinic_id: UUID, subscription_pk: UUID) -> dict:
    """Razorpay's page to change the payment method after a debit did not go
    through. The link is handed on and never logged or stored."""
    sub = await _own_subscription(clinic_id, subscription_pk)
    rzp_id = sub.razorpay_subscription_id
    try:
        remote = await razorpay.fetch_subscription(rzp_id)
        status = remote.get("status")
        if status == "active":
            await settle(rzp_id)
    except razorpay.RazorpayError as exc:
        raise errors.provider_unavailable() from exc
    if status != "pending":
        raise BaseAppException(
            _NO_LINK.get(status, "This subscription has no payment to update."),
            "PAYMENT_UPDATE_NOT_NEEDED",
            409,
        )
    link = remote.get("short_url")
    if not isinstance(link, str) or not _PAYMENT_LINK.fullmatch(link):
        logger.warning("Razorpay gave no usable payment link.")
        raise errors.provider_unavailable()
    return {"url": link}
