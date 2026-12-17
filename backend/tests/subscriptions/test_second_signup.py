"""A sign-up whose money has arrived must not be paid for a second time, whether
the account could not be made yet or nothing has told us about the payment."""

from __future__ import annotations

from datetime import timedelta

from app.core.database import AsyncSessionLocal
from app.enums.user import UserRole
from app.models.platform import PlatformAuditLog
from app.models.subscription import CheckoutSession, SubscriptionPayment
from app.models.user import User
from app.services import clinic_provisioning
from app.services.subscriptions.reconcile import reconcile
from app.services.subscriptions.settle import settle
from tests.subscriptions.conftest import API

CREATE = "app.services.subscriptions.settle.create_clinic_with_admin"


async def signup(shop, fake, **pay):
    """A new-clinic checkout; `pay` makes Razorpay take the money, silently."""
    plan = await shop.plan()
    session, form = await shop.checkout(plan)
    payment_id = None
    if pay.get("paid", True):
        payment_id = fake.pay(session.razorpay_subscription_id, amount=plan.total_paise)

    async def again():
        return await shop.client.post(f"{API}/public/checkout", json=form)

    return plan, session, form, payment_id, again


def break_provisioning(monkeypatch) -> list:
    calls = []

    async def broken(*args, **kwargs):
        calls.append(1)
        raise RuntimeError("boom")

    monkeypatch.setattr(CREATE, broken)
    return calls


def repair_provisioning(monkeypatch) -> None:
    monkeypatch.setattr(CREATE, clinic_provisioning.create_clinic_with_admin)


def refund(fake, payment_id, amount=None) -> None:
    payment = fake.payments[payment_id]
    payment["amount_refunded"] = amount or payment["amount"]
    if amount is None:
        payment["status"] = "refunded"


async def take_email(shop, email) -> None:
    clinic, _ = await shop.clinic()
    async with AsyncSessionLocal() as db, db.begin():
        db.add(User(clinic_id=clinic.id, email=email, password_hash="x",
                    role=UserRole.THERAPIST, first_name="Other", last_name="Person"))


def received(response) -> None:
    assert response.status_code == 409, response.text
    assert response.json()["meta"]["error"]["code"] == "PAYMENT_RECEIVED"


async def state(shop, session) -> tuple[str, str | None]:
    row = await shop.session(session.id)
    return row.status, row.last_error


async def audits(shop, session) -> int:
    return await shop.count(
        PlatformAuditLog,
        PlatformAuditLog.action == "subscription.checkout_refunded",
        PlatformAuditLog.target_id == str(session.id),
    )


async def assert_released(shop, fake, session, payment_id) -> None:
    assert await state(shop, session) == ("expired", "REFUNDED")
    assert fake.subs[session.razorpay_subscription_id]["status"] == "cancelled"
    [payment] = await shop.rows(
        SubscriptionPayment, SubscriptionPayment.razorpay_payment_id == payment_id
    )
    assert payment.status == "refunded"
    assert await audits(shop, session) == 1


async def test_failed_provisioning_blocks_then_the_next_attempt_makes_the_account(
    shop, fake, monkeypatch
):
    _, session, _, _, again = await signup(shop, fake)
    calls = break_provisioning(monkeypatch)
    await settle(session.razorpay_subscription_id)
    received(await again())
    assert len(calls) == 2  # tried again, still failing
    assert await state(shop, session) == ("paid_not_provisioned", "PROVISION_FAILED")

    repair_provisioning(monkeypatch)
    received(await again())  # the account is made, but the money is already here
    assert (await state(shop, session))[0] == "provisioned"
    assert "EMAIL_TAKEN" in (await again()).text
    assert fake.of("POST", "subscriptions") == 1


async def test_full_refund_of_an_unprovisioned_signup_unblocks(shop, fake, monkeypatch):
    _, session, _, payment_id, again = await signup(shop, fake)
    break_provisioning(monkeypatch)
    await settle(session.razorpay_subscription_id)
    refund(fake, payment_id, amount=100)
    received(await again())
    assert await audits(shop, session) == 0 and fake.of("POST", "/cancel") == 0

    refund(fake, payment_id)
    response = await again()
    assert response.status_code == 201, response.text
    await assert_released(shop, fake, session, payment_id)
    repair_provisioning(monkeypatch)
    await settle(session.razorpay_subscription_id)  # a later webhook makes nothing
    await assert_released(shop, fake, session, payment_id)


async def test_refunded_email_taken_is_released_by_reconciliation(shop, fake, monkeypatch):
    before = (await reconcile(apply=False))["not_provisioned"]
    _, session, form, payment_id, again = await signup(shop, fake)
    await take_email(shop, form["email"])
    await settle(session.razorpay_subscription_id)
    assert await state(shop, session) == ("paid_not_provisioned", "EMAIL_TAKEN")
    calls = break_provisioning(monkeypatch)  # records any attempt to provision

    received(await again())  # not EMAIL_TAKEN while the money is held
    await reconcile(apply=True)
    assert await state(shop, session) == ("paid_not_provisioned", "EMAIL_TAKEN")

    refund(fake, payment_id)
    # It is not counted; rows other tests left behind still are.
    assert (await reconcile(apply=False))["not_provisioned"] == before
    assert fake.of("POST", "/cancel") == 0
    for _ in range(2):
        assert (await reconcile(apply=True))["not_provisioned"] == before
    assert not calls
    await assert_released(shop, fake, session, payment_id)
    assert "EMAIL_TAKEN" in (await again()).text  # the other account still exists


async def test_payment_with_no_webhook_yet_is_not_paid_twice(shop, fake):
    _, session, _, _, again = await signup(shop, fake)
    fake.fail.extend([("GET", "subscriptions")] * 3)
    assert (await again()).status_code == 502
    received(await again())
    assert (await state(shop, session))[0] == "provisioned"
    assert fake.of("POST", "subscriptions") == 1
    assert "EMAIL_TAKEN" in (await again()).text


async def test_late_payment_for_a_taken_email_answers_payment_received(shop, fake):
    _, session, form, payment_id, again = await signup(shop, fake)
    await take_email(shop, form["email"])
    received(await again())
    assert await state(shop, session) == ("paid_not_provisioned", "EMAIL_TAKEN")
    refund(fake, payment_id)
    assert "EMAIL_TAKEN" in (await again()).text
    await assert_released(shop, fake, session, payment_id)


async def test_two_unpaid_checkouts_block_nothing_and_are_not_cancelled(shop, fake):
    _, first, form, _, again = await signup(shop, fake, paid=False)
    assert (await again()).status_code == 201
    assert (await again()).status_code == 201
    assert fake.of("POST", "/cancel") == 0
    rows = await shop.rows(CheckoutSession, CheckoutSession.owner_email == form["email"])
    assert [r.status for r in rows] == ["created"] * 3
    for row in rows:
        await shop.change(CheckoutSession, row.id, expires_at=row.expires_at - timedelta(days=2))
    await reconcile(apply=True)
    assert await state(shop, first) == ("expired", None)


async def test_only_the_newest_three_open_checkouts_are_asked_about(shop, fake):
    _, _, form, _, again = await signup(shop, fake, paid=False)
    for _ in range(3):
        assert (await again()).status_code == 201
    before = fake.of("GET", "subscriptions/")
    assert (await again()).status_code == 201
    assert fake.of("GET", "subscriptions/") - before == 3
    for row in await shop.rows(CheckoutSession, CheckoutSession.owner_email == form["email"]):
        await shop.change(CheckoutSession, row.id, expires_at=row.expires_at - timedelta(days=2))
    await reconcile(apply=True)
