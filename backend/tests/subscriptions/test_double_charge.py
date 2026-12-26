"""Buying again while an earlier subscription exists, and the daily job."""

from __future__ import annotations

import time

import pytest

from app.models.audit import AuditLog
from app.models.platform import PlatformAuditLog
from app.models.subscription import Subscription, SubscriptionPayment, WebhookEvent
from app.scripts import daily_jobs
from app.services.subscriptions import replacements
from app.services.subscriptions.reconcile import reconcile
from app.services.subscriptions.settle import settle

DAY = 86400
BOTH = ("posture-tool", "psycho-social-screening")


async def owner(shop, fake, products=("posture-tool",), *, days_ago=30):
    """A clinic with one paid subscription whose period began `days_ago`."""
    plan = await shop.plan(products)
    clinic, headers = await shop.clinic()
    data = (await shop.buy(plan, headers)).json()["data"]
    sub_id = data["razorpay_subscription_id"]
    fake.pay(sub_id, amount=plan.total_paise, start=int(time.time()) - days_ago * DAY)
    await settle(sub_id)
    return plan, clinic, headers, sub_id


async def purchase(shop, fake, plan, headers):
    response = await shop.buy(plan, headers)
    assert response.status_code == 201, response.text
    new_id = response.json()["data"]["razorpay_subscription_id"]
    fake.pay(new_id, amount=plan.total_paise)
    return new_id, response.json()["data"]


async def sub_of(shop, sub_id) -> Subscription:
    [row] = await shop.rows(Subscription, Subscription.razorpay_subscription_id == sub_id)
    return row


async def audits(shop, clinic_id, action) -> int:
    return await shop.count(
        PlatformAuditLog,
        PlatformAuditLog.action == action,
        PlatformAuditLog.clinic_id == clinic_id,
    )


def cancels(fake, sub_id) -> int:
    return fake.of("POST", f"subscriptions/{sub_id}/cancel")


async def test_active_and_due_today_is_refused(shop, fake):
    plan, clinic, headers, sub_id = await owner(shop, fake)  # ends now
    for _ in range(2):
        response = await shop.buy(plan, headers)
        assert response.status_code == 409 and "ALREADY_ACTIVE" in response.text
    assert fake.of("POST", "subscriptions") == 1 and cancels(fake, sub_id) == 0


async def test_renewal_found_at_checkout_is_settled(shop, fake):
    plan, clinic, headers, sub_id = await owner(shop, fake)
    fake.pay(sub_id, amount=plan.total_paise)  # no webhook arrived
    first = await shop.buy(plan, headers)
    assert first.status_code == 409 and "PAYMENT_RECEIVED" in first.text
    second = await shop.buy(plan, headers)
    assert second.status_code == 409 and "ALREADY_ACTIVE" in second.text
    assert await shop.count(SubscriptionPayment, SubscriptionPayment.clinic_id == clinic.id) == 2


@pytest.mark.parametrize("state", ["pending", "halted"])
async def test_failed_debit_then_new_purchase_cancels_the_old(shop, fake, state):
    plan, clinic, headers, old_id = await owner(shop, fake)
    fake.subs[old_id]["status"] = state
    response = await shop.buy(plan, headers)
    assert response.status_code == 201, response.text
    again = await shop.buy(plan, headers)
    assert again.json()["data"]["checkout_id"] == response.json()["data"]["checkout_id"]
    assert cancels(fake, old_id) == 0  # nothing before the money

    new_id = response.json()["data"]["razorpay_subscription_id"]
    fake.pay(new_id, amount=plan.total_paise)
    await settle(new_id)
    before = (await shop.products(clinic.id))["posture-tool"].valid_until
    await settle(new_id)
    await reconcile(apply=True)
    assert cancels(fake, old_id) == 1 and fake.subs[old_id]["status"] == "cancelled"
    assert (await sub_of(shop, old_id)).status == "cancelled"
    assert (await shop.products(clinic.id))["posture-tool"].valid_until == before
    assert await shop.count(
        AuditLog, AuditLog.clinic_id == clinic.id, AuditLog.action == "subscription_cancel"
    ) == 1


async def test_partly_covered_stays_allowed_and_old_keeps_running(shop, fake):
    _, clinic, headers, old_id = await owner(shop, fake)
    wider = await shop.plan(BOTH)
    new_id, data = await purchase(shop, fake, wider, headers)
    assert data["already_active"] == ["posture-tool"]
    await settle(new_id)
    assert cancels(fake, old_id) == 0 and fake.subs[old_id]["status"] == "active"


async def test_pending_old_not_covered_is_left_with_an_audit_row(shop, fake):
    _, clinic, headers, old_id = await owner(shop, fake, BOTH)
    fake.subs[old_id]["status"] = "pending"
    narrow = await shop.plan(("posture-tool",))
    new_id, _ = await purchase(shop, fake, narrow, headers)
    await settle(new_id)
    await settle(new_id)
    await reconcile(apply=True)
    assert cancels(fake, old_id) == 0
    assert await audits(shop, clinic.id, "subscription.old_left_running") == 1


async def test_failed_cancel_is_retried_by_reconciliation(shop, fake):
    plan, clinic, headers, old_id = await owner(shop, fake)
    fake.subs[old_id]["status"] = "halted"
    new_id, _ = await purchase(shop, fake, plan, headers)
    fake.fail.append(("POST", "/cancel"))
    result = await settle(new_id)
    assert result.applied == 1 and result.status == "provisioned"
    assert fake.subs[old_id]["status"] == "halted"
    assert await audits(shop, clinic.id, "subscription.replace_cancel_failed") == 1
    before = (await shop.products(clinic.id))["posture-tool"].valid_until

    assert (await reconcile(apply=False))["old_to_cancel"] >= 1
    assert fake.subs[old_id]["status"] == "halted"
    await reconcile(apply=True)
    await reconcile(apply=True)
    assert fake.subs[old_id]["status"] == "cancelled" and cancels(fake, old_id) == 2
    assert (await shop.products(clinic.id))["posture-tool"].valid_until == before


@pytest.mark.parametrize("webhook_first", [True, False])
async def test_old_one_charged_in_between(shop, fake, webhook_first):
    plan, clinic, headers, old_id = await owner(shop, fake)
    fake.subs[old_id]["status"] = "pending"
    new_id, _ = await purchase(shop, fake, plan, headers)
    charged = fake.pay(old_id, amount=plan.total_paise, days=60)  # the retry went through
    if webhook_first:
        await settle(old_id)  # recorded before the new payment is settled
    await settle(new_id)
    await settle(old_id)
    await settle(new_id)
    await reconcile(apply=True)
    [payment] = await shop.rows(
        SubscriptionPayment, SubscriptionPayment.razorpay_payment_id == charged
    )
    assert payment.subscription_id is not None
    end = fake.invoices[fake.payments[charged]["invoice_id"]]["billing_end"]
    row = (await shop.products(clinic.id))["posture-tool"]
    assert int(row.valid_until.timestamp()) == end + 7 * DAY
    assert await audits(shop, clinic.id, "subscription.charged_after_replacement") == 1
    assert fake.subs[old_id]["status"] == "cancelled"


async def test_abandoned_checkout_never_cancels_the_old(shop, fake):
    plan, clinic, headers, old_id = await owner(shop, fake)
    fake.subs[old_id]["status"] = "halted"
    data = (await shop.buy(plan, headers)).json()["data"]
    other = await shop.plan(("posture-tool",), price=200000)
    assert (await shop.buy(other, headers)).status_code == 201  # replaces the first
    await reconcile(apply=True)
    assert cancels(fake, old_id) == 0
    rows = await shop.rows(
        WebhookEvent, WebhookEvent.provider == "av", WebhookEvent.entity_id == old_id
    )
    notes = sorted(str(r.last_error) for r in rows)
    assert notes == ["NOT_BOUGHT", "None"]

    # A late payment on the closed checkout still replaces the old one.
    fake.pay(data["razorpay_subscription_id"], amount=plan.total_paise)
    await settle(data["razorpay_subscription_id"])
    assert fake.subs[old_id]["status"] == "cancelled"


async def test_disabled_row_without_end_date_takes_the_purchase_end(shop, fake):
    plan = await shop.plan()
    clinic, headers = await shop.clinic()
    await shop.entitle(clinic.id, "posture-tool", status="disabled")  # no end date
    sub_id, _ = await purchase(shop, fake, plan, headers)
    await settle(sub_id)
    await settle(sub_id)
    row = (await shop.products(clinic.id))["posture-tool"]
    end = fake.subs[sub_id]["current_end"]
    assert row.status == "enabled" and int(row.valid_until.timestamp()) == end + 7 * DAY


# --- the daily job ----------------------------------------------------------------


def job() -> daily_jobs.Job:
    [found] = [j for j in daily_jobs.JOBS if j.name == "subscription_reconciliation"]
    return found


async def test_job_counts_and_failures_map_to_the_outcome(shop, fake):
    await job().run(True)  # clear what other tests left
    plan = await shop.plan()
    session, _ = await shop.checkout(plan)
    await shop.change(type(session), session.id,
                      expires_at=session.expires_at.replace(year=2020))
    outcome = await job().run(False)
    assert outcome.counts["old_checkouts"] == 1 and "errors" not in outcome.counts
    fake.subs.pop(session.razorpay_subscription_id)
    assert (await job().run(True)).failed >= 1


async def test_job_dry_run_changes_nothing(shop, fake):
    plan, clinic, headers, old_id = await owner(shop, fake)
    fake.subs[old_id]["status"] = "halted"
    new_id, _ = await purchase(shop, fake, plan, headers)
    fake.fail.append(("POST", "/cancel"))
    await settle(new_id)
    session, _ = await shop.checkout(await shop.plan())
    # password_hash: as in a row from before MAIL-b
    await shop.change(type(session), session.id, password_hash="old-hash",
                      expires_at=session.expires_at.replace(year=2020))
    before_events = [(e.processed_at, e.attempts) for e in await shop.rows(WebhookEvent)]
    posts = sum(1 for method, _ in fake.calls if method == "POST")

    outcome = await job().run(False)
    assert outcome.counts["old_to_cancel"] >= 1 and outcome.counts["old_checkouts"] >= 1
    assert sum(1 for method, _ in fake.calls if method == "POST") == posts
    assert [(e.processed_at, e.attempts) for e in await shop.rows(WebhookEvent)] == before_events
    after = await shop.session(session.id)
    assert after.status == "created" and after.password_hash


async def test_job_with_payments_off_succeeds_with_zero_counts(fake, env):
    env(SUBSCRIPTIONS_ENABLED="false")
    for apply in (False, True):
        outcome = await job().run(apply)
        assert outcome.failed == 0 and set(outcome.counts.values()) == {0}
    assert not fake.calls
    assert await daily_jobs.run_jobs([job()], apply=True) == 0
