"""Webhook intake, configuration, gate, plan loader and invoice numbering."""

from __future__ import annotations

import json
import logging
from datetime import timedelta

import pytest

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.platform import PlatformAuditLog
from app.models.subscription import (
    SubscriptionInvoice,
    SubscriptionPayment,
    SubscriptionPlan,
    WebhookEvent,
)
from app.scripts.load_subscription_plans import LoadError, load, main
from app.services.subscriptions import invoices
from app.services.subscriptions.settings import payment_config
from app.services.subscriptions.settle import settle
from tests.subscriptions.conftest import API
from tests.subscriptions.fake import webhook_signature


async def event(shop, event_id):
    [row] = await shop.rows(WebhookEvent, WebhookEvent.event_id == event_id)
    return row


async def test_bad_signature_or_changed_body_stores_nothing(shop, client):
    body = json.dumps({"event": "subscription.charged"}).encode()
    before = await shop.count(WebhookEvent)
    for content, signature in ((body, "0" * 64), (body + b" ", webhook_signature(body)),
                               (body, "")):
        response = await client.post(f"{API}/webhooks/razorpay", content=content,
                                     headers={"x-razorpay-signature": signature})
        assert response.status_code == 400
    huge = b"x" * (300 * 1024)
    response = await client.post(f"{API}/webhooks/razorpay", content=huge,
                                 headers={"x-razorpay-signature": webhook_signature(huge)})
    assert response.status_code == 413
    assert await shop.count(WebhookEvent) == before


async def test_same_event_twice_and_failed_once_then_succeeds(shop, fake):
    plan = await shop.plan()
    session, _ = await shop.checkout(plan)
    sub_id = session.razorpay_subscription_id
    fake.pay(sub_id, amount=plan.total_paise)
    fake.fail.extend([("GET", "subscriptions")] * 3)  # all attempts of one read
    assert (await shop.webhook("subscription.charged", sub_id, event_id="evt_retry")).status_code == 200
    row = await event(shop, "evt_retry")
    assert row.processed_at is None and row.attempts == 1
    assert row.last_error == "RazorpayUnavailable"

    await shop.webhook("subscription.charged", sub_id, event_id="evt_retry")
    row = await event(shop, "evt_retry")
    assert row.processed_at and row.attempts == 2 and row.last_error is None
    calls = len(fake.calls)
    again = await shop.webhook("subscription.charged", sub_id, event_id="evt_retry")
    assert again.status_code == 200 and len(fake.calls) == calls
    assert (await shop.session(session.id)).status == "provisioned"


async def test_a_delivery_retries_old_events(shop, fake):
    plan = await shop.plan()
    session, _ = await shop.checkout(plan)
    sub_id = session.razorpay_subscription_id
    fake.pay(sub_id, amount=plan.total_paise)
    fake.fail.extend([("GET", "subscriptions")] * 3)
    await shop.webhook("subscription.charged", sub_id, event_id="evt_old")
    row = await event(shop, "evt_old")
    await shop.change(WebhookEvent, row.id, received_at=row.received_at - timedelta(minutes=5))
    await shop.webhook("subscription.charged", "sub_someoneelse")
    assert (await event(shop, "evt_old")).processed_at


async def test_unknown_subscription_is_noted_without_error(shop):
    await shop.webhook("subscription.charged", "sub_notours", event_id="evt_unknown")
    row = await event(shop, "evt_unknown")
    assert row.processed_at and row.last_error == "UNKNOWN_SUBSCRIPTION"


async def test_payment_captured_finds_the_subscription(shop, fake):
    plan = await shop.plan()
    session, _ = await shop.checkout(plan)
    payment_id = fake.pay(session.razorpay_subscription_id, amount=plan.total_paise)
    await shop.webhook("payment.captured", payment_id)
    assert (await shop.session(session.id)).status == "provisioned"


@pytest.mark.parametrize(
    "kind,status,action",
    [("refund.processed", "refunded", "subscription.refund"),
     ("payment.dispute.created", "disputed", "subscription.dispute")],
)
async def test_refund_and_dispute_mark_the_payment(shop, fake, kind, status, action):
    plan = await shop.plan()
    session, _ = await shop.checkout(plan)
    payment_id = fake.pay(session.razorpay_subscription_id, amount=plan.total_paise)
    await settle(session.razorpay_subscription_id)
    if status == "refunded":
        fake.payments[payment_id]["status"] = "refunded"
        entity = {"id": "rfnd_1", "payment_id": payment_id}
    else:
        entity = {"id": payment_id}
    await shop.webhook(kind, None, entity=entity, event_id=f"evt_{payment_id}")
    await shop.webhook(kind, None, entity=entity, event_id=f"evt_{payment_id}")
    [payment] = await shop.rows(
        SubscriptionPayment, SubscriptionPayment.razorpay_payment_id == payment_id)
    assert payment.status == status
    assert await shop.count(
        PlatformAuditLog, PlatformAuditLog.action == action,
        PlatformAuditLog.target_id == str(payment.id)) == 1


# --- switching on and off ------------------------------------------------------


@pytest.mark.parametrize(
    "environment,values,usable",
    [
        ("development", {}, True),
        ("development", {"RAZORPAY_KEY_ID": "rzp_live_x"}, False),
        ("staging", {"RAZORPAY_KEY_ID": "rzp_live_x"}, False),
        ("production", {}, False),
        ("production", {"RAZORPAY_KEY_ID": "rzp_live_x"}, True),
        ("production", {"RAZORPAY_KEY_ID": "rzp_live_x", "SUBSCRIPTION_SAC_CODE": ""}, False),
        ("production", {"RAZORPAY_KEY_ID": "rzp_live_x", "SUBSCRIPTION_SELLER_STATE": ""}, False),
        ("development", {"SUBSCRIPTIONS_ENABLED": "nonsense"}, False),
        ("development", {"RAZORPAY_WEBHOOK_SECRET": ""}, False),
    ],
)
def test_key_kind_per_environment(env, monkeypatch, caplog, environment, values, usable):
    monkeypatch.setattr(settings, "ENVIRONMENT", environment)
    env(**values)
    with caplog.at_level(logging.ERROR):
        assert (payment_config() is not None) is usable
        payment_config()
    assert len([r for r in caplog.records if "switched off" in r.message]) <= 1
    assert "rzp_" not in caplog.text and "fake-key-secret" not in caplog.text


async def test_payments_off_every_route_is_calm(shop, client, env):
    clinic, admin = await shop.clinic()
    env(SUBSCRIPTIONS_ENABLED="false")
    some = "00000000-0000-0000-0000-000000000001"
    for method, path, headers in (
        ("get", "/public/plans", None), ("post", "/public/checkout", None),
        ("post", f"/public/checkout/{some}/confirm", None),
        ("get", f"/public/checkout/{some}", None), ("post", "/webhooks/razorpay", None),
        ("get", "/mine", admin), ("post", "/checkout", admin),
        ("post", f"/checkout/{some}/confirm", admin), ("post", f"/{some}/cancel", admin),
    ):
        response = await client.request(method, f"{API}{path}", headers=headers)
        assert response.status_code == 503, path
        assert response.json()["meta"]["error"]["code"] == "PAYMENTS_NOT_AVAILABLE"


async def test_gate_opens_only_the_two_prefixes(shop, client):
    assert (await client.get(f"{API}/public/plans")).status_code == 200
    for method, path in (("get", "/mine"), ("post", "/checkout"), ("get", "/publicx")):
        assert (await client.request(method, f"{API}{path}")).status_code == 401


async def test_public_plans_hide_prescription_as_a_tool(shop, client):
    plan = await shop.plan(("exercise-library", "exercise-prescription"))
    hidden = await shop.plan()
    await shop.change(SubscriptionPlan, hidden.id, razorpay_plan_id=None)
    data = {p["id"]: p for p in (await client.get(f"{API}/public/plans")).json()["data"]}
    assert [t["id"] for t in data[str(plan.id)]["tools"]] == ["exercise-library"]
    assert str(hidden.id) not in data


async def test_per_email_limit(shop, client):
    plan = await shop.plan()
    form = shop.form(plan)
    codes = [(await client.post(f"{API}/public/checkout", json=form)).status_code for _ in range(6)]
    assert codes == [201] * 5 + [429]


# --- plan loader ----------------------------------------------------------------


def entry(**extra):
    return {"slug": "loader-x", "name": "Loader", "products": ["posture-tool"],
            "billing_period": "monthly", "price_paise": 100000, "gst_rate": 18,
            "total_paise": 118000, **extra}


@pytest.mark.parametrize(
    "change",
    [
        {"products": ["nope"]},
        {"products": ["clinical-decision-support"]},
        {"products": ["exercise-library"]},
        {"products": ["exercise-prescription"]},
        {"price_paise": 1500000, "total_paise": 1770000},
        {"total_paise": 118001},
        {"price_paise": 100050, "total_paise": 118059},
    ],
)
async def test_loader_refusals(shop, fake, change):
    await shop.plan()  # canonical products exist
    with pytest.raises(LoadError):
        await load({"plans": [entry(**change)]}, apply=True)
    assert not fake.plans


async def test_loader_dry_run_apply_and_new_version(shop, fake):
    await shop.plan()
    slug = "loader-versions"
    assert "would create" in (await load({"plans": [entry(slug=slug)]}, apply=False))[0]
    assert not fake.plans
    await load({"plans": [entry(slug=slug)]}, apply=True)
    assert "unchanged" in (await load({"plans": [entry(slug=slug)]}, apply=True))[0]
    await load({"plans": [entry(slug=slug, price_paise=200000, total_paise=236000)]}, apply=True)
    rows = sorted(await shop.rows(SubscriptionPlan, SubscriptionPlan.slug == slug),
                  key=lambda p: p.version)
    assert [(p.version, p.is_active) for p in rows] == [(1, False), (2, True)]
    assert all(p.razorpay_plan_id in fake.plans for p in rows)


def test_loader_needs_a_target_flag(tmp_path):
    with pytest.raises(SystemExit):
        main([str(tmp_path / "p.yaml")])


# --- invoices -------------------------------------------------------------------


async def test_other_state_is_igst_and_numbers_have_no_gap(shop, fake, monkeypatch):
    plan = await shop.plan()
    session, _ = await shop.checkout(plan, state="Karnataka", city="Bengaluru")
    fake.pay(session.razorpay_subscription_id, amount=plan.total_paise)
    await settle(session.razorpay_subscription_id)
    done = await shop.session(session.id)
    [first] = await shop.rows(SubscriptionInvoice, SubscriptionInvoice.clinic_id == done.clinic_id)
    assert (first.cgst_paise, first.sgst_paise, first.igst_paise) == (0, 0, 18000)
    assert first.place_of_supply == "Karnataka" and len(first.number) <= 16

    with pytest.raises(RuntimeError):
        async with AsyncSessionLocal() as db, db.begin():
            await invoices.next_invoice_number(db, first.issued_at)
            raise RuntimeError("rolled back")
    async with AsyncSessionLocal() as db, db.begin():
        number = await invoices.next_invoice_number(db, first.issued_at)
        await db.rollback()
    assert int(number[-6:]) == int(first.number[-6:]) + 1


async def test_no_invoice_without_seller_details(shop, fake, env):
    env(SUBSCRIPTION_SAC_CODE="")
    plan = await shop.plan()
    session, _ = await shop.checkout(plan)
    fake.pay(session.razorpay_subscription_id, amount=plan.total_paise)
    await settle(session.razorpay_subscription_id)
    done = await shop.session(session.id)
    assert done.status == "provisioned"
    assert await shop.count(SubscriptionInvoice, SubscriptionInvoice.clinic_id == done.clinic_id) == 0
