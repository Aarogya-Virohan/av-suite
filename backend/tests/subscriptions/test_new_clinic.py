"""Public checkout, settle and provisioning of a new clinic."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.enums.user import UserRole
from app.models.clinic import Clinic
from app.models.membership import Membership
from app.models.organization import OrganizationMembership
from app.models.platform import PlatformAuditLog
from app.models.subscription import (
    CheckoutSession,
    Subscription,
    SubscriptionInvoice,
    SubscriptionPayment,
)
from app.models.user import User
from app.services import clinic_provisioning
from app.services.subscriptions.reconcile import reconcile
from app.services.subscriptions.settle import settle
from tests.subscriptions.conftest import API


async def test_happy_path_only_bought_products_and_mailed_password(shop, fake, client, outbox, caplog):
    caplog.set_level(logging.DEBUG, logger="app")
    caplog.set_level(logging.DEBUG, logger="httpx")
    plan = await shop.plan(("exercise-library", "exercise-prescription"))
    session, form = await shop.checkout(plan)
    assert session.password_hash is None
    remote = fake.subs[session.razorpay_subscription_id]
    assert remote["notes"] == {"checkout_id": str(session.id)}
    assert remote["expire_by"] == int(session.expires_at.timestamp()) and "start_at" not in remote

    payment_id = fake.pay(session.razorpay_subscription_id, amount=plan.total_paise)
    response = await shop.confirm(session, payment_id)
    assert response.json()["data"]["status"] == "ready", response.text

    done = await shop.session(session.id)
    assert done.status == "provisioned" and done.password_hash is None
    products = await shop.products(done.clinic_id)
    assert set(products) == {"exercise-library", "exercise-prescription"}  # no CRM
    end = fake.invoices[fake.payments[payment_id]["invoice_id"]]["billing_end"]
    assert all(
        int((p.valid_until - timedelta(days=7)).timestamp()) == end and p.source == "purchase"
        for p in products.values()
    )
    [user] = await shop.rows(User, User.email == form["email"])
    assert user.must_change_password is True and user.phone == "+919876543210"
    assert await shop.count(Membership, Membership.user_id == user.id) == 1
    [org] = await shop.rows(OrganizationMembership, OrganizationMembership.user_id == user.id)
    assert org.role == "org_owner"
    [invoice] = await shop.rows(SubscriptionInvoice, SubscriptionInvoice.clinic_id == done.clinic_id)
    assert (invoice.cgst_paise, invoice.sgst_paise, invoice.igst_paise) == (9000, 9000, 0)
    [sub] = await shop.rows(Subscription, Subscription.clinic_id == done.clinic_id)
    assert int(sub.current_end.timestamp()) == end

    # Checked before the login: the existing auth routes log the email themselves.
    # SQL echo (on while DEBUG is, which is the default) prints parameters; it is
    # the app's own setting, so only the app's and httpx's records are checked.
    logged = "\n".join(
        caplog.handler.format(record)
        for record in caplog.records
        if not record.name.startswith("sqlalchemy")
    )
    assert "httpx" in {record.name for record in caplog.records}
    mailed = outbox.password(form["email"])
    for secret in (mailed, form["email"], form["phone"], "fake-key-secret", "fake-webhook-secret"):
        assert secret not in logged

    login = await client.post(
        f"{settings.API_V1_PREFIX}/auth/login",
        json={"email": form["email"], "password": mailed},
    )
    assert login.status_code == 200, login.text


async def test_confirm_and_webhook_together_make_one_of_everything(shop, fake):
    plan = await shop.plan()
    session, form = await shop.checkout(plan)
    payment_id = fake.pay(session.razorpay_subscription_id, amount=plan.total_paise)
    sub_id = session.razorpay_subscription_id
    confirm, hook, _, _ = await asyncio.gather(
        shop.confirm(session, payment_id),
        shop.webhook("subscription.charged", sub_id),
        settle(sub_id),
        settle(sub_id),
    )
    assert confirm.status_code == 200 and hook.status_code == 200
    done = await shop.session(session.id)
    assert done.status == "provisioned"
    assert await shop.count(User, User.email == form["email"]) == 1
    assert await shop.count(SubscriptionPayment, SubscriptionPayment.clinic_id == done.clinic_id) == 1
    assert await shop.count(SubscriptionInvoice, SubscriptionInvoice.clinic_id == done.clinic_id) == 1


async def test_existing_email_is_refused_and_no_session_is_reused(shop):
    plan = await shop.plan()
    _, form = await shop.checkout(plan)
    again = await shop.client.post(f"{API}/public/checkout", json=form)
    assert again.status_code == 201
    assert await shop.count(CheckoutSession, CheckoutSession.owner_email == form["email"]) == 2
    taken = await shop.client.post(
        f"{API}/public/checkout", json={**form, "email": "ADMIN@avtest.com"}
    )
    assert taken.status_code == 409 and taken.json()["meta"]["error"]["code"] == "EMAIL_TAKEN"


async def test_two_paid_checkouts_with_one_email(shop, fake):
    """The second payment is kept, gets no account and is left for support."""
    plan = await shop.plan()
    first, form = await shop.checkout(plan)
    second, _ = await shop.checkout(plan, email=form["email"])
    for session in (first, second):
        fake.pay(session.razorpay_subscription_id, amount=plan.total_paise)
        await settle(session.razorpay_subscription_id)
        await settle(session.razorpay_subscription_id)
    second = await shop.session(second.id)
    assert (second.status, second.last_error) == ("paid_not_provisioned", "EMAIL_TAKEN")
    assert second.owner_email == form["email"]  # kept for support
    assert await shop.count(
        SubscriptionPayment, SubscriptionPayment.checkout_session_id == second.id) == 1
    assert await shop.count(
        PlatformAuditLog, PlatformAuditLog.target_id == str(second.id)) == 1
    view = await shop.client.get(f"{API}/public/checkout/{second.id}")
    assert view.json()["data"]["status"] == "received" and "email" not in view.text
    assert (await reconcile(apply=False))["not_provisioned"] == 0


async def test_provisioning_failure_keeps_money_and_retry_works(shop, fake, monkeypatch):
    plan = await shop.plan()
    session, _ = await shop.checkout(plan)
    # A row from before MAIL-b still holds a hash; it must go in the end.
    await shop.change(CheckoutSession, session.id, password_hash="old-hash")
    fake.pay(session.razorpay_subscription_id, amount=plan.total_paise)

    async def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("app.services.subscriptions.settle.create_clinic_with_admin", broken)
    await settle(session.razorpay_subscription_id)
    stuck = await shop.session(session.id)
    assert (stuck.status, stuck.last_error) == ("paid_not_provisioned", "PROVISION_FAILED")
    assert stuck.password_hash and stuck.clinic_id is None
    assert await shop.count(
        SubscriptionPayment, SubscriptionPayment.checkout_session_id == session.id) == 1

    monkeypatch.setattr(
        "app.services.subscriptions.settle.create_clinic_with_admin",
        clinic_provisioning.create_clinic_with_admin,
    )
    assert (await reconcile(apply=True))["not_provisioned"] >= 1
    done = await shop.session(session.id)
    assert done.status == "provisioned" and done.password_hash is None
    assert await shop.count(
        SubscriptionPayment, SubscriptionPayment.checkout_session_id == session.id) == 1


async def test_clinic_code_clash_is_retried(shop, fake, monkeypatch):
    plan = await shop.plan()
    session, _ = await shop.checkout(plan)
    fake.pay(session.razorpay_subscription_id, amount=plan.total_paise)
    taken = (await shop.clinic())[0].code
    real = clinic_provisioning.create_clinic_with_admin
    calls = []

    async def clash_once(db, *, clinic_fields, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            clinic_fields = {**clinic_fields, "code": taken}
        return await real(db, clinic_fields=clinic_fields, **kwargs)

    monkeypatch.setattr("app.services.subscriptions.settle.create_clinic_with_admin", clash_once)
    await settle(session.razorpay_subscription_id)
    done = await shop.session(session.id)
    assert done.status == "provisioned" and len(calls) == 2
    assert (await shop.rows(Clinic, Clinic.id == done.clinic_id))[0].code != taken


async def test_wrong_amount_currency_foreign_or_uncaptured_payment_gives_nothing(shop, fake):
    plan = await shop.plan()
    other, _ = await shop.checkout(plan)
    for case in ({"amount": 100}, {"currency": "USD"}, {"payment_status": "authorized"},
                 {"foreign": True}):
        session, form = await shop.checkout(plan)
        sub_id = session.razorpay_subscription_id
        if case.pop("foreign", False):
            payment_id = fake.pay(other.razorpay_subscription_id, amount=plan.total_paise)
        else:
            payment_id = fake.pay(sub_id, **{"amount": plan.total_paise, **case})
        response = await shop.confirm(session, payment_id)
        assert response.status_code == 200
        assert (await shop.session(session.id)).clinic_id is None, case
        assert await shop.count(User, User.email == form["email"]) == 0
    assert await shop.count(
        PlatformAuditLog, PlatformAuditLog.action == "subscription.amount_mismatch") >= 2


async def test_wrong_signatures_change_nothing(shop, fake, client):
    plan = await shop.plan()
    session, _ = await shop.checkout(plan)
    payment_id = fake.pay(session.razorpay_subscription_id, amount=plan.total_paise)
    before = len(fake.calls)
    response = await shop.confirm(session, payment_id, signature="0" * 64)
    assert response.status_code == 400 and len(fake.calls) == before
    assert (await shop.session(session.id)).status == "created"


async def test_wrong_state_and_gstin_are_refused(shop, client):
    plan = await shop.plan()
    for change, code in (
        ({"state": "Narnia"}, "STATE_INVALID"),
        ({"gstin": "27ABCDE1234F1Z5"}, "GSTIN_INVALID"),
    ):
        response = await client.post(f"{API}/public/checkout", json=shop.form(plan, **change))
        assert response.status_code == 422 and code in response.text


async def test_razorpay_failure_at_checkout_is_calm_and_not_retried(shop, fake, client):
    plan = await shop.plan()
    fake.fail.append(("POST", "subscriptions"))
    form = shop.form(plan)
    response = await client.post(f"{API}/public/checkout", json=form)
    assert response.status_code == 502
    assert fake.of("POST", "subscriptions") == 1
    [session] = await shop.rows(CheckoutSession, CheckoutSession.owner_email == form["email"])
    assert session.status == "failed" and session.password_hash is None


async def test_clean_up_removes_details_only_when_unpaid(shop, fake):
    plan = await shop.plan()
    unpaid, _ = await shop.checkout(plan)
    paid, _ = await shop.checkout(plan)
    past = paid.expires_at - timedelta(days=2)
    for session in (unpaid, paid):
        # password_hash: as in a row from before MAIL-b
        await shop.change(CheckoutSession, session.id, expires_at=past, password_hash="old-hash")
    fake.pay(paid.razorpay_subscription_id, amount=plan.total_paise)

    counts = await reconcile(apply=False)
    assert counts["old_checkouts"] >= 2
    assert (await shop.session(unpaid.id)).password_hash

    await reconcile(apply=True)
    unpaid, paid = await shop.session(unpaid.id), await shop.session(paid.id)
    assert unpaid.status == "expired" and unpaid.password_hash is None
    assert unpaid.owner_email is None and unpaid.clinic_name is None
    assert fake.subs[unpaid.razorpay_subscription_id]["status"] == "cancelled"
    assert paid.status == "provisioned"


async def test_reconcile_one_failure_does_not_stop_the_rest(shop, fake):
    plan = await shop.plan()
    a, _ = await shop.checkout(plan)
    b, _ = await shop.checkout(plan)
    for session in (a, b):
        await shop.change(CheckoutSession, session.id,
                          expires_at=session.expires_at - timedelta(days=2))
    fake.subs.pop(a.razorpay_subscription_id)
    counts = await reconcile(apply=True)
    assert counts["errors"] >= 1
    assert (await shop.session(b.id)).status == "expired"


async def test_email_taken_between_checkout_and_payment(shop, fake):
    plan = await shop.plan()
    session, form = await shop.checkout(plan)
    clinic, _ = await shop.clinic()
    async with AsyncSessionLocal() as db, db.begin():
        db.add(User(clinic_id=clinic.id, email=form["email"], password_hash="x",
                    role=UserRole.THERAPIST, first_name="Other", last_name="Person"))
    fake.pay(session.razorpay_subscription_id, amount=plan.total_paise)
    await settle(session.razorpay_subscription_id)
    done = await shop.session(session.id)
    assert (done.status, done.last_error) == ("paid_not_provisioned", "EMAIL_TAKEN")
    assert done.clinic_id is None
