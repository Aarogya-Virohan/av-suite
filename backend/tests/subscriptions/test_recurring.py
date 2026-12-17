"""Existing clinics: buying, renewing, failed debits, cancel, entitlement rules."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import pytest

from app.enums.user import UserRole
from app.models.audit import AuditLog
from app.models.clinic import Clinic
from app.models.platform import PlatformAuditLog
from app.models.subscription import (
    CheckoutSession,
    Subscription,
    SubscriptionInvoice,
    SubscriptionPayment,
)
from app.services.subscriptions.settle import settle
from tests.subscriptions.conftest import API

DAY = 86400


async def bought(shop, fake, *, state="Delhi", products=("posture-tool",), before=None):
    plan = await shop.plan(products)
    clinic, headers = await shop.clinic(state=state)
    if before:
        await before(clinic)
    response = await shop.buy(plan, headers)
    assert response.status_code == 201, response.text
    session = await shop.session(response.json()["data"]["checkout_id"])
    start = int(time.time()) - 30 * DAY
    payment_id = fake.pay(session.razorpay_subscription_id, amount=plan.total_paise, start=start)
    assert (await shop.confirm(session, payment_id, headers=headers)).status_code == 200
    return plan, clinic, headers, session.razorpay_subscription_id


async def test_purchase_then_renewal(shop, fake):
    plan, clinic, headers, sub_id = await bought(shop, fake)
    first = (await shop.products(clinic.id))["posture-tool"].valid_until
    # The next period starts where the first one ends, to the second.
    fake.pay(sub_id, amount=plan.total_paise, start=fake.subs[sub_id]["current_end"])
    await shop.webhook("subscription.charged", sub_id)
    await shop.webhook("subscription.charged", sub_id)
    after = (await shop.products(clinic.id))["posture-tool"].valid_until
    assert after - first == timedelta(days=30)
    assert await shop.count(SubscriptionPayment, SubscriptionPayment.clinic_id == clinic.id) == 2
    assert await shop.count(SubscriptionInvoice, SubscriptionInvoice.clinic_id == clinic.id) == 2
    actions = [a.action for a in await shop.rows(AuditLog, AuditLog.clinic_id == clinic.id)]
    assert sorted(actions) == ["subscription_purchase", "subscription_renewal"]
    mine = (await shop.client.get(f"{API}/mine", headers=headers)).json()["data"]["subscriptions"]
    paid_until = datetime.fromisoformat(mine[0]["paid_until"])
    assert after - paid_until == timedelta(days=7)


async def test_pending_and_halted_give_no_free_time(shop, fake):
    _, clinic, headers, sub_id = await bought(shop, fake)
    before = (await shop.products(clinic.id))["posture-tool"].valid_until
    for status in ("pending", "halted"):
        fake.subs[sub_id].update(status=status, current_end=int(time.time()) + 90 * DAY)
        await shop.webhook(f"subscription.{status}", sub_id)
        row = (await shop.products(clinic.id))["posture-tool"]
        assert row.valid_until == before
        [sub] = await shop.rows(Subscription, Subscription.clinic_id == clinic.id)
        assert sub.status == status and sub.current_end + timedelta(days=7) == before
    mine = (await shop.client.get(f"{API}/mine", headers=headers)).json()["data"]["subscriptions"]
    assert mine[0]["status"] == "payment_due"


async def test_events_out_of_order_do_not_revive_a_cancelled_subscription(shop, fake):
    _, clinic, _, sub_id = await bought(shop, fake)
    fake.subs[sub_id]["status"] = "cancelled"
    await shop.webhook("subscription.cancelled", sub_id)
    fake.subs[sub_id]["status"] = "active"  # a stale read arriving late
    await shop.webhook("subscription.activated", sub_id)
    [sub] = await shop.rows(Subscription, Subscription.clinic_id == clinic.id)
    assert sub.status == "cancelled" and sub.cancelled_at


async def test_cancel_at_cycle_end_and_other_clinic_404(shop, fake):
    _, clinic, headers, sub_id = await bought(shop, fake)
    [sub] = await shop.rows(Subscription, Subscription.clinic_id == clinic.id)
    _, stranger = await shop.clinic()
    assert (await shop.client.post(f"{API}/{sub.id}/cancel", headers=stranger)).status_code == 404
    session_id = (await shop.rows(CheckoutSession, CheckoutSession.clinic_id == clinic.id))[0]
    assert (await shop.confirm(session_id, "pay_x", headers=stranger)).status_code == 404

    before = (await shop.products(clinic.id))["posture-tool"].valid_until
    response = await shop.client.post(f"{API}/{sub.id}/cancel", headers=headers)
    assert response.status_code == 200 and response.json()["data"]["status"] == "ending"
    again = await shop.client.post(f"{API}/{sub.id}/cancel", headers=headers)
    assert again.status_code == 200 and fake.of("POST", "/cancel") == 1
    assert fake.subs[sub_id]["cancel_scheduled"]
    assert (await shop.products(clinic.id))["posture-tool"].valid_until == before


async def test_cancel_a_halted_subscription_stops_now(shop, fake):
    _, clinic, headers, sub_id = await bought(shop, fake)
    fake.subs[sub_id]["status"] = "halted"
    [sub] = await shop.rows(Subscription, Subscription.clinic_id == clinic.id)
    response = await shop.client.post(f"{API}/{sub.id}/cancel", headers=headers)
    assert response.json()["data"]["status"] == "ended"


@pytest.mark.parametrize("days", [None, 400])
async def test_never_shortened(shop, fake, days):
    async def before(clinic):
        await shop.entitle(clinic.id, "exercise-library", days=days)

    # Only part of the plan is owned, so it can be bought.
    _, clinic, _, _ = await bought(
        shop, fake, products=("exercise-library", "exercise-prescription"), before=before
    )
    row = (await shop.products(clinic.id))["exercise-library"]
    if days is None:
        assert row.valid_until is None
    else:
        assert row.valid_until > datetime.now(timezone.utc) + timedelta(days=399)
    assert row.source == "direct"


async def test_disabled_row_on_purchase_and_on_renewal(shop, fake):
    async def before(clinic):
        await shop.entitle(clinic.id, "posture-tool", status="disabled")

    plan, clinic, _, sub_id = await bought(shop, fake, before=before)
    row = (await shop.products(clinic.id))["posture-tool"]
    assert row.status == "enabled" and row.valid_until is not None

    await shop.change(type(row), row.id, status="disabled")
    fake.pay(sub_id, amount=plan.total_paise)
    await settle(sub_id)
    after = (await shop.products(clinic.id))["posture-tool"]
    assert after.status == "disabled" and after.valid_until > row.valid_until
    assert await shop.count(
        PlatformAuditLog,
        PlatformAuditLog.action == "subscription.paid_but_disabled",
        PlatformAuditLog.clinic_id == clinic.id,
    ) == 1


async def test_suspended_clinic_cannot_buy_but_renewal_is_recorded(shop, fake):
    plan, clinic, headers, sub_id = await bought(shop, fake)
    await shop.change(Clinic, clinic.id, status="suspended")
    assert (await shop.buy(plan, headers)).status_code == 403
    fake.pay(sub_id, amount=plan.total_paise)
    await settle(sub_id)
    assert await shop.count(SubscriptionPayment, SubscriptionPayment.clinic_id == clinic.id) == 2
    assert (await shop.rows(Clinic, Clinic.id == clinic.id))[0].status == "suspended"


@pytest.mark.parametrize("days,status", [(None, 409), (8, 409), (6, 201), (-1, 201)])
async def test_already_active(shop, days, status):
    plan = await shop.plan()
    clinic, headers = await shop.clinic()
    await shop.entitle(clinic.id, "posture-tool", days=days)
    response = await shop.buy(plan, headers)
    assert response.status_code == status, response.text
    if days == 6:
        assert response.json()["data"]["already_active"] == ["posture-tool"]


async def test_partly_owned_plan_is_allowed(shop):
    plan = await shop.plan(("posture-tool", "psycho-social-screening"))
    clinic, headers = await shop.clinic()
    await shop.entitle(clinic.id, "posture-tool")
    response = await shop.buy(plan, headers)
    assert response.json()["data"]["already_active"] == ["posture-tool"]


async def test_roles_and_billing_state(shop):
    plan = await shop.plan()
    clinic, _ = await shop.clinic(state="nowhere")
    for role in (UserRole.FRONT_DESK, UserRole.THERAPIST):
        _, headers = await shop.clinic(role=role, clinic=clinic)
        assert (await shop.buy(plan, headers)).status_code == 403
        assert (await shop.client.get(f"{API}/mine", headers=headers)).status_code == 403
    _, admin = await shop.clinic(clinic=clinic)
    refused = await shop.buy(plan, admin)
    assert refused.status_code == 422 and "BILLING_STATE_REQUIRED" in refused.text
    ok = await shop.buy(plan, admin, billing_state="karnataka")
    session = await shop.session(ok.json()["data"]["checkout_id"])
    assert session.state == "Karnataka"


async def test_double_click_returns_one_checkout(shop, fake):
    import asyncio

    plan = await shop.plan()
    # The test client shares one request session, so the service is raced directly.
    from app.schemas.subscriptions import ClinicCheckoutBody
    from app.services.subscriptions import checkout

    clinic, _ = await shop.clinic()
    body = ClinicCheckoutBody(plan_id=plan.id)
    user_id = None
    one, two = await asyncio.gather(
        checkout.start_for_clinic(clinic.id, user_id, body),
        checkout.start_for_clinic(clinic.id, user_id, body),
    )
    assert one["checkout_id"] == two["checkout_id"]
    assert one["razorpay_subscription_id"] == two["razorpay_subscription_id"]
    assert fake.of("POST", "subscriptions") == 1


async def test_other_plan_replaces_unpaid_checkout(shop, fake):
    old_plan, new_plan = await shop.plan(), await shop.plan(("psycho-social-screening",))
    _, headers = await shop.clinic()
    old = (await shop.buy(old_plan, headers)).json()["data"]
    new = (await shop.buy(new_plan, headers)).json()["data"]
    assert old["checkout_id"] != new["checkout_id"]
    assert (await shop.session(old["checkout_id"])).status == "expired"
    assert fake.subs[old["razorpay_subscription_id"]]["status"] == "cancelled"


async def test_old_checkout_paid_meanwhile(shop, fake):
    old_plan, new_plan = await shop.plan(), await shop.plan(("psycho-social-screening",))
    clinic, headers = await shop.clinic()
    old = (await shop.buy(old_plan, headers)).json()["data"]
    fake.pay(old["razorpay_subscription_id"], amount=old_plan.total_paise)
    response = await shop.buy(new_plan, headers)
    assert response.status_code == 409 and "PAYMENT_RECEIVED" in response.text
    assert "posture-tool" in await shop.products(clinic.id)
    assert (await shop.buy(new_plan, headers)).status_code == 201


async def test_late_payment_on_an_old_session_is_honoured(shop, fake):
    old_plan, new_plan = await shop.plan(), await shop.plan(("psycho-social-screening",))
    clinic, headers = await shop.clinic()
    old = (await shop.buy(old_plan, headers)).json()["data"]
    await shop.buy(new_plan, headers)
    fake.pay(old["razorpay_subscription_id"], amount=old_plan.total_paise)
    await shop.webhook("subscription.charged", old["razorpay_subscription_id"])
    assert "posture-tool" in await shop.products(clinic.id)
    assert (await shop.session(old["checkout_id"])).status == "provisioned"


async def test_wrong_amount_does_not_block_the_next_checkout(shop, fake):
    old_plan, new_plan = await shop.plan(), await shop.plan(("psycho-social-screening",))
    clinic, headers = await shop.clinic()
    old = (await shop.buy(old_plan, headers)).json()["data"]
    fake.pay(old["razorpay_subscription_id"], amount=100)
    await settle(old["razorpay_subscription_id"])
    assert (await shop.session(old["checkout_id"])).status == "paid"
    assert await shop.products(clinic.id) == {}
    assert (await shop.buy(new_plan, headers)).status_code == 201


async def test_paid_without_a_period_blocks_a_second_payment(shop, fake):
    plan, other = await shop.plan(), await shop.plan(("psycho-social-screening",))
    clinic, headers = await shop.clinic()
    data = (await shop.buy(plan, headers)).json()["data"]
    sub_id = data["razorpay_subscription_id"]
    # Captured, but the invoice has no billing_end and the subscription is not active yet.
    payment_id = fake.pay(sub_id, amount=plan.total_paise, status="authenticated")
    invoice = fake.invoices[fake.payments[payment_id]["invoice_id"]]
    end = invoice.pop("billing_end")
    await settle(sub_id)
    stuck = await shop.session(data["checkout_id"])
    assert (stuck.status, stuck.last_error) == ("paid", "NO_PAID_PERIOD")

    for wanted in (plan, other):
        response = await shop.buy(wanted, headers)
        assert response.status_code == 409 and "PAYMENT_RECEIVED" in response.text
    fake.fail.extend([("GET", "subscriptions")] * 3)
    assert (await shop.buy(plan, headers)).status_code == 502
    assert fake.of("POST", "subscriptions") == 1
    assert await shop.products(clinic.id) == {}

    # The period arrives: the next attempt settles it and still takes no money.
    invoice["billing_end"] = end
    response = await shop.buy(other, headers)
    assert response.status_code == 409 and "PAYMENT_RECEIVED" in response.text
    assert (await shop.products(clinic.id))["posture-tool"].status == "enabled"
    done = await shop.session(data["checkout_id"])
    assert (done.status, done.last_error) == ("provisioned", None)
    assert fake.of("POST", "subscriptions") == 1
    assert (await shop.buy(other, headers)).status_code == 201
