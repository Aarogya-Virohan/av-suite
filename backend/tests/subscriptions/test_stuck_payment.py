"""Money taken whose paid period is not known: no second payment while it is
ours to deliver, and no lasting block once it has been refunded."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.models.platform import PlatformAuditLog
from app.models.subscription import CheckoutSession, SubscriptionPayment
from app.services.subscriptions.reconcile import reconcile
from app.services.subscriptions.settle import settle
from tests.subscriptions.conftest import API


def take_money(fake, sub_id, plan) -> str:
    """Captured, but no billing_end and the subscription is not active yet."""
    payment_id = fake.pay(sub_id, amount=plan.total_paise, status="authenticated")
    fake.invoices[fake.payments[payment_id]["invoice_id"]].pop("billing_end")
    return payment_id


def refund(fake, payment_id, amount=None) -> None:
    payment = fake.payments[payment_id]
    payment["amount_refunded"] = amount or payment["amount"]
    payment["refund_status"] = "full" if amount is None else "partial"
    if amount is None:
        payment["status"] = "refunded"


async def stuck(shop, fake, kind):
    """A paid checkout waiting for its period. `again` repeats the purchase."""
    plan = await shop.plan()
    if kind == "new":
        session, form = await shop.checkout(plan)

        async def again():
            return await shop.client.post(
                f"{API}/public/checkout", json={**form, "email": form["email"].upper()}
            )
    else:
        _, headers = await shop.clinic()
        data = (await shop.buy(plan, headers)).json()["data"]
        session = await shop.session(data["checkout_id"])

        async def again():
            return await shop.buy(plan, headers)

    sub_id = session.razorpay_subscription_id
    payment_id = take_money(fake, sub_id, plan)
    await settle(sub_id)
    row = await shop.session(session.id)
    assert (row.status, row.last_error) == ("paid", "NO_PAID_PERIOD")
    return plan, session, sub_id, payment_id, again


def blocked(response) -> None:
    assert response.status_code == 409, response.text
    assert response.json()["meta"]["error"]["code"] == "PAYMENT_RECEIVED"


async def audits(shop, session) -> int:
    return await shop.count(
        PlatformAuditLog,
        PlatformAuditLog.action == "subscription.checkout_refunded",
        PlatformAuditLog.target_id == str(session.id),
    )


async def assert_closed(shop, fake, session, sub_id, payment_id) -> None:
    row = await shop.session(session.id)
    assert (row.status, row.last_error) == ("expired", "REFUNDED")
    assert fake.subs[sub_id]["status"] == "cancelled"
    [payment] = await shop.rows(
        SubscriptionPayment, SubscriptionPayment.razorpay_payment_id == payment_id
    )
    assert payment.status == "refunded"
    assert await audits(shop, session) == 1


async def test_new_clinic_cannot_pay_twice(shop, fake):
    plan, session, sub_id, payment_id, again = await stuck(shop, fake, "new")
    response = await again()  # each case stays within 5 sign-ups per email
    blocked(response)
    assert "your tools" not in response.text and "sign" in response.text.lower()
    fake.fail.extend([("GET", "subscriptions")] * 3)
    assert (await again()).status_code == 502
    assert fake.of("POST", "subscriptions") == 1

    # The period arrives: this attempt sets the clinic up and takes no money.
    invoice = fake.invoices[fake.payments[payment_id]["invoice_id"]]
    invoice["billing_end"] = fake.subs[sub_id]["current_end"]
    blocked(await again())
    assert (await shop.session(session.id)).status == "provisioned"
    assert "EMAIL_TAKEN" in (await again()).text


async def test_an_unpaid_checkout_blocks_no_email(shop, fake):
    plan = await shop.plan()
    session, form = await shop.checkout(plan)
    again = await shop.client.post(f"{API}/public/checkout", json=form)
    assert again.status_code == 201
    for row in await shop.rows(CheckoutSession, CheckoutSession.owner_email == form["email"]):
        await shop.change(CheckoutSession, row.id, expires_at=row.expires_at - timedelta(days=2))
    await reconcile(apply=True)


@pytest.mark.parametrize("kind", ["new", "existing"])
async def test_full_refund_unblocks(shop, fake, kind):
    _, session, sub_id, payment_id, again = await stuck(shop, fake, kind)
    refund(fake, payment_id)
    response = await again()
    assert response.status_code == 201, response.text
    await assert_closed(shop, fake, session, sub_id, payment_id)
    await settle(sub_id)  # a later webhook changes nothing
    await assert_closed(shop, fake, session, sub_id, payment_id)


@pytest.mark.parametrize("kind", ["new", "existing"])
async def test_partial_refund_still_blocks(shop, fake, kind):
    _, session, sub_id, payment_id, again = await stuck(shop, fake, kind)
    refund(fake, payment_id, amount=100)
    blocked(await again())
    await reconcile(apply=True)
    assert (await shop.session(session.id)).status == "paid"
    assert fake.of("POST", "/cancel") == 0 and await audits(shop, session) == 0
    refund(fake, payment_id)
    assert (await again()).status_code == 201


async def test_one_refunded_and_one_captured_still_blocks(shop, fake):
    plan, session, sub_id, payment_id, again = await stuck(shop, fake, "existing")
    second = take_money(fake, sub_id, plan)  # not recorded by us yet
    refund(fake, payment_id)
    blocked(await again())
    assert (await shop.session(session.id)).status == "paid"
    refund(fake, second)
    assert (await again()).status_code == 201


@pytest.mark.parametrize("kind", ["new", "existing"])
async def test_failed_cancel_is_retried(shop, fake, kind):
    _, session, sub_id, payment_id, again = await stuck(shop, fake, kind)
    refund(fake, payment_id)
    posts = fake.of("POST", "subscriptions")
    fake.fail.append(("POST", "/cancel"))
    assert (await again()).status_code == 502
    assert (await shop.session(session.id)).status == "paid"
    assert await audits(shop, session) == 0
    assert (await again()).status_code == 201
    await assert_closed(shop, fake, session, sub_id, payment_id)
    assert fake.of("POST", "/cancel") == 2
    assert fake.of("POST", "subscriptions") == posts + 3  # two cancel calls, one new


@pytest.mark.parametrize("kind", ["new", "existing"])
async def test_reconcile_twice(shop, fake, kind):
    _, session, sub_id, payment_id, again = await stuck(shop, fake, kind)
    refund(fake, payment_id)
    await reconcile(apply=False)
    assert fake.of("POST", "/cancel") == 0
    assert (await shop.session(session.id)).status == "paid"
    await reconcile(apply=True)
    await assert_closed(shop, fake, session, sub_id, payment_id)
    await reconcile(apply=True)
    await assert_closed(shop, fake, session, sub_id, payment_id)
    assert fake.of("POST", "/cancel") == 1

    # The usual clean-up removes a new clinic's sign-up details after expiry.
    await shop.change(
        CheckoutSession, session.id, expires_at=session.expires_at - timedelta(days=2),
        # As in a row from before MAIL-b; only a new clinic has one.
        password_hash="old-hash" if kind == "new" else None,
    )
    await reconcile(apply=True)
    await reconcile(apply=True)
    row = await shop.session(session.id)
    assert (row.status, row.last_error) == ("expired", "REFUNDED")
    if kind == "new":
        assert row.password_hash is None and row.owner_email is None
    assert await audits(shop, session) == 1
    assert (await again()).status_code == 201


async def test_a_refunded_wrong_amount_is_left_alone(shop, fake):
    plan = await shop.plan()
    session, _ = await shop.checkout(plan)
    sub_id = session.razorpay_subscription_id
    payment_id = fake.pay(sub_id, amount=100)
    await settle(sub_id)
    refund(fake, payment_id)
    await reconcile(apply=True)
    row = await shop.session(session.id)
    assert (row.status, row.last_error) == ("paid", "AMOUNT_MISMATCH")
    assert fake.of("POST", "/cancel") == 0
