"""Cancel stops the mandate at once; what the clinic sees after it, the link to
update the payment method, and buying again. All prices are test values."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.enums.user import UserRole
from app.models.audit import AuditLog
from app.models.subscription import Subscription, SubscriptionInvoice, SubscriptionPayment
from app.services.subscriptions import checkout, razorpay
from app.services.subscriptions.reconcile import reconcile
from app.services.subscriptions.settle import settle
from tests.subscriptions.conftest import API
from tests.subscriptions.test_tool_cart import (
    CRM,
    EL,
    POSTURE,
    RX,
    buy,
    error,
    ids,
    prices,  # noqa: F401  (autouse: the four monthly test prices)
    total,
)

DAY = 86400
LINK = "https://rzp.io/i/AbC123"


async def owner(shop, fake, *tools, days_ago=10):
    """A clinic whose paid month began `days_ago`: (clinic, headers, Razorpay id)."""
    tools = tools or (POSTURE,)
    clinic, headers = await shop.clinic()
    response = await buy(shop, headers, *tools)
    assert response.status_code == 201, response.text
    sub_id = response.json()["data"]["razorpay_subscription_id"]
    fake.pay(sub_id, amount=total(*tools), start=int(time.time()) - days_ago * DAY)
    await settle(sub_id)
    return clinic, headers, sub_id


async def row(shop, sub_id) -> Subscription:
    [sub] = await shop.rows(Subscription, Subscription.razorpay_subscription_id == sub_id)
    return sub


async def cancel(shop, headers, sub_id):
    sub = await row(shop, sub_id)
    return await shop.client.post(f"{API}/{sub.id}/cancel", headers=headers)


async def link(shop, headers, sub_id):
    sub = await row(shop, sub_id)
    return await shop.client.get(f"{API}/{sub.id}/payment-link", headers=headers)


async def mine(shop, headers) -> dict:
    [found] = (await shop.client.get(f"{API}/mine", headers=headers)).json()["data"]["subscriptions"]
    return found


async def audits(shop, clinic) -> list[AuditLog]:
    return await shop.rows(
        AuditLog, AuditLog.clinic_id == clinic.id, AuditLog.action == "subscription_cancel"
    )


async def until(shop, clinic, product=POSTURE) -> datetime:
    return (await shop.products(clinic.id))[product].valid_until


def around_cancel(monkeypatch, *, before=None, after=None):
    """Run something at Razorpay just before or just after our cancel call."""
    real = razorpay.cancel_subscription

    async def wrapped(subscription_id, *, at_cycle_end):
        assert at_cycle_end is False
        if before:
            await before()
        answer = await real(subscription_id, at_cycle_end=at_cycle_end)
        if after:
            await after()
        return answer

    monkeypatch.setattr(razorpay, "cancel_subscription", wrapped)


# --- cancel -------------------------------------------------------------------------


@pytest.mark.parametrize("state", ["active", "pending", "halted"])
async def test_cancel_stops_the_mandate_now(shop, fake, state):
    clinic, headers, sub_id = await owner(shop, fake)
    fake.subs[sub_id]["status"] = state
    before = await until(shop, clinic)
    response = await cancel(shop, headers, sub_id)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert (data["status"], data["can_cancel"], data["cancel_at_period_end"]) == (
        "ending", False, True)
    assert fake.subs[sub_id]["status"] == "cancelled"
    assert "cancel_scheduled" not in fake.subs[sub_id]
    sub = await row(shop, sub_id)
    assert sub.status == "cancelled" and sub.cancelled_at and not sub.cancel_at_period_end
    assert await until(shop, clinic) == before == sub.current_end + timedelta(days=7)

    assert (await cancel(shop, headers, sub_id)).status_code == 200
    assert fake.of("POST", "/cancel") == 1
    [audit] = await audits(shop, clinic)
    assert audit.details == {"at_cycle_end": False} and audit.user_id


@pytest.mark.parametrize("final", ["cancelled", "completed"])
async def test_refused_because_already_final(shop, fake, monkeypatch, final):
    clinic, headers, sub_id = await owner(shop, fake)

    async def ends_first():
        fake.subs[sub_id]["status"] = final

    around_cancel(monkeypatch, before=ends_first)
    assert (await cancel(shop, headers, sub_id)).status_code == 200
    assert (await row(shop, sub_id)).status == final
    assert len(await audits(shop, clinic)) == 1


async def test_refused_and_still_live(shop, fake, monkeypatch):
    clinic, headers, sub_id = await owner(shop, fake)
    fake.subs[sub_id]["remaining_count"] = 0  # the last cycle is no exception any more

    async def refuse(*_, **__):
        raise razorpay.RazorpayRejected("HTTP 400")

    monkeypatch.setattr(razorpay, "cancel_subscription", refuse)
    error(await cancel(shop, headers, sub_id), 502, "PAYMENT_PROVIDER_UNAVAILABLE")
    sub = await row(shop, sub_id)
    assert (sub.status, sub.cancelled_at) == ("active", None) and not await audits(shop, clinic)
    assert (await mine(shop, headers))["can_cancel"] is True


async def test_an_answer_that_is_not_final_is_not_believed(shop, fake, monkeypatch):
    clinic, headers, sub_id = await owner(shop, fake)

    async def no_effect(*_, **__):
        return {"id": sub_id, "status": "active"}

    monkeypatch.setattr(razorpay, "cancel_subscription", no_effect)
    error(await cancel(shop, headers, sub_id), 502, "PAYMENT_PROVIDER_UNAVAILABLE")
    assert (await row(shop, sub_id)).status == "active" and not await audits(shop, clinic)


@pytest.mark.parametrize("broken", [("GET", "subscriptions/"), ("GET", "invoices"),
                                    ("POST", "/cancel")])
async def test_razorpay_down_before_the_cancel(shop, fake, broken):
    clinic, headers, sub_id = await owner(shop, fake)
    fake.fail.extend([broken] * (razorpay.GET_ATTEMPTS if broken[0] == "GET" else 1))
    error(await cancel(shop, headers, sub_id), 502, "PAYMENT_PROVIDER_UNAVAILABLE")
    assert fake.subs[sub_id]["status"] == "active"
    sub = await row(shop, sub_id)
    assert (sub.status, sub.cancelled_at) == ("active", None) and not await audits(shop, clinic)
    assert (await cancel(shop, headers, sub_id)).status_code == 200
    assert len(await audits(shop, clinic)) == 1


@pytest.mark.parametrize("webhook_between", [True, False])
async def test_timeout_after_razorpay_did_cancel(shop, fake, monkeypatch, webhook_between):
    clinic, headers, sub_id = await owner(shop, fake)
    lost = [True]

    def handler(request: httpx.Request) -> httpx.Response:
        answer = fake._handle(request)
        if request.url.path.endswith("/cancel") and lost:
            lost.clear()
            raise httpx.ReadTimeout("no answer", request=request)
        return answer

    monkeypatch.setattr(razorpay, "transport", httpx.MockTransport(handler))
    error(await cancel(shop, headers, sub_id), 502, "PAYMENT_PROVIDER_UNAVAILABLE")
    assert (await row(shop, sub_id)).status == "active" and not await audits(shop, clinic)
    if webhook_between:
        await shop.webhook("subscription.cancelled", sub_id)
        assert (await row(shop, sub_id)).status == "cancelled"
    for _ in range(2):
        assert (await cancel(shop, headers, sub_id)).status_code == 200
    assert fake.of("POST", "/cancel") == 1
    assert (await row(shop, sub_id)).status == "cancelled"
    assert len(await audits(shop, clinic)) == 1


@pytest.mark.parametrize("failure", ["razorpay", "other"])
async def test_last_settle_fails_and_the_daily_job_records_the_debit(
    shop, fake, monkeypatch, failure
):
    clinic, headers, sub_id = await owner(shop, fake)
    paid = []

    async def debit_then_down():
        paid.append(fake.pay(sub_id, amount=total(POSTURE),
                             start=fake.subs[sub_id]["current_end"], status="cancelled"))
        if failure == "razorpay":
            fake.fail.extend([("GET", "subscriptions/")] * razorpay.GET_ATTEMPTS)

    around_cancel(monkeypatch, after=debit_then_down)
    if failure == "other":
        real, runs = checkout.settle, []

        async def second_breaks(subscription_id):
            runs.append(subscription_id)
            if len(runs) == 2:
                raise RuntimeError("anything")
            return await real(subscription_id)

        monkeypatch.setattr(checkout, "settle", second_breaks)
    before = await until(shop, clinic)
    response = await cancel(shop, headers, sub_id)
    assert response.status_code == 200 and response.json()["data"]["status"] == "ending"
    assert (await row(shop, sub_id)).status == "cancelled"
    assert await until(shop, clinic) == before

    await reconcile(apply=True)
    assert await shop.count(
        SubscriptionPayment, SubscriptionPayment.razorpay_payment_id == paid[0]) == 1
    assert await until(shop, clinic) == before + timedelta(days=30)
    assert (await row(shop, sub_id)).status == "cancelled"


async def test_webhook_saves_cancelled_before_we_do(shop, fake, monkeypatch):
    clinic, headers, sub_id = await owner(shop, fake)
    stamps = []

    async def webhook():
        await settle(sub_id)  # all that the webhook does
        sub = await row(shop, sub_id)
        assert sub.status == "cancelled"
        stamps.append(sub.cancelled_at)

    around_cancel(monkeypatch, after=webhook)
    assert (await cancel(shop, headers, sub_id)).status_code == 200
    assert (await row(shop, sub_id)).cancelled_at == stamps[0]
    assert len(await audits(shop, clinic)) == 1


@pytest.mark.parametrize("moment", ["before", "between", "after"])
async def test_a_renewal_around_the_cancel_is_recorded(shop, fake, monkeypatch, moment):
    clinic, headers, sub_id = await owner(shop, fake, days_ago=30)
    before = await until(shop, clinic)
    start = fake.subs[sub_id]["current_end"]

    async def debit(status="active"):
        fake.pay(sub_id, amount=total(POSTURE), start=start, status=status)

    if moment == "before":  # no webhook has told us
        await debit()
    elif moment == "between":  # after our first settle, before the cancel
        around_cancel(monkeypatch, before=debit)
    else:
        around_cancel(monkeypatch, after=lambda: debit("cancelled"))
    response = await cancel(shop, headers, sub_id)
    assert response.status_code == 200 and response.json()["data"]["status"] == "ending"
    assert fake.subs[sub_id]["status"] == "cancelled"
    sub = await row(shop, sub_id)
    assert sub.status == "cancelled" and int(sub.current_end.timestamp()) == start + 30 * DAY
    assert await until(shop, clinic) == before + timedelta(days=30)
    for model in (SubscriptionPayment, SubscriptionInvoice):
        assert await shop.count(model, model.clinic_id == clinic.id) == 2


async def test_a_late_webhook_does_not_revive_it(shop, fake):
    clinic, headers, sub_id = await owner(shop, fake)
    await cancel(shop, headers, sub_id)
    before = await until(shop, clinic)
    fake.subs[sub_id]["status"] = "active"  # a stale read
    await shop.webhook("subscription.charged", sub_id)
    assert (await row(shop, sub_id)).status == "cancelled"
    assert (await mine(shop, headers))["status"] == "ending"
    assert await until(shop, clinic) == before


async def test_a_cancel_from_before_is_made_sure_of(shop, fake):
    """An old row that asked for the end of the cycle: cancelled for real, with
    its own audit row."""
    clinic, headers, sub_id = await owner(shop, fake)
    await shop.change(Subscription, (await row(shop, sub_id)).id, cancel_at_period_end=True)
    async with checkout.AsyncSessionLocal() as db, db.begin():
        db.add(AuditLog(clinic_id=clinic.id, action="subscription_cancel",
                        entity_type="subscription", entity_id=(await row(shop, sub_id)).id,
                        details={"at_cycle_end": True}))
    assert (await cancel(shop, headers, sub_id)).status_code == 200
    assert fake.subs[sub_id]["status"] == "cancelled"
    assert (await cancel(shop, headers, sub_id)).status_code == 200
    assert len(await audits(shop, clinic)) == 2


async def test_other_clinic_and_other_roles(shop, fake):
    clinic, headers, sub_id = await owner(shop, fake)
    fake.subs[sub_id].update(status="pending", short_url=LINK)
    _, stranger = await shop.clinic()
    calls = len(fake.calls)
    for step in (cancel, link):
        error(await step(shop, stranger, sub_id), 404, "NOT_FOUND")
        for role in (UserRole.FRONT_DESK, UserRole.THERAPIST):
            _, member = await shop.clinic(role=role, clinic=clinic)
            assert (await step(shop, member, sub_id)).status_code == 403
    assert len(fake.calls) == calls and (await row(shop, sub_id)).status == "active"


# --- what the clinic sees -----------------------------------------------------------------


async def test_ending_turns_into_ended(shop, fake):
    _, headers, sub_id = await owner(shop, fake)
    await cancel(shop, headers, sub_id)
    calls = len(fake.calls)
    shown = await mine(shop, headers)
    assert (shown["status"], shown["can_cancel"], shown["cancel_at_period_end"]) == (
        "ending", False, True)
    await shop.change(Subscription, (await row(shop, sub_id)).id,
                      current_end=datetime.now(timezone.utc) - timedelta(seconds=1))
    shown = await mine(shop, headers)
    assert (shown["status"], shown["can_cancel"], shown["cancel_at_period_end"]) == (
        "ended", False, False)
    assert len(fake.calls) == calls


async def test_an_old_row_with_the_flag_still_shows_ending(shop, fake):
    _, headers, sub_id = await owner(shop, fake)
    await shop.change(Subscription, (await row(shop, sub_id)).id, cancel_at_period_end=True)
    shown = await mine(shop, headers)
    assert (shown["status"], shown["can_cancel"], shown["cancel_at_period_end"]) == (
        "ending", False, True)


@pytest.mark.parametrize("state,action", [
    ("active", None), ("pending", "update_payment"), ("halted", "buy_again"),
    ("cancelled", None), ("completed", None)])
async def test_payment_action(shop, fake, state, action):
    _, headers, sub_id = await owner(shop, fake)
    await shop.change(Subscription, (await row(shop, sub_id)).id, status=state)
    calls = len(fake.calls)
    assert (await mine(shop, headers))["payment_action"] == action
    assert len(fake.calls) == calls


# --- the link to update the payment method ----------------------------------------------------


@pytest.mark.parametrize("url", [LINK, "https://pages.razorpay.com/x?a=1", "https://RZP.io"])
async def test_link_while_pending(shop, fake, caplog, url):
    _, headers, sub_id = await owner(shop, fake)
    fake.subs[sub_id].update(status="pending", short_url=url)
    with caplog.at_level(logging.DEBUG):
        response = await link(shop, headers, sub_id)
    assert response.status_code == 200 and response.json()["data"] == {"url": url}
    assert response.headers["cache-control"] == "no-store"
    assert url not in caplog.text


@pytest.mark.parametrize("url", [
    None, "", 5, "http://rzp.io/i/x", "https://rzp.io.evil.com/x", "https://evilrzp.io/x",
    "https://evil.com/rzp.io", "https://evil.com\\@rzp.io/x", "https://evil.com@rzp.io/x",
    "https://rzp.io:8443/x", "https://rzp.io/x\n", "https://rzp.io/a b", "javascript:alert(1)"])
async def test_a_foreign_link_is_refused(shop, fake, caplog, url):
    _, headers, sub_id = await owner(shop, fake)
    fake.subs[sub_id].update(status="pending", short_url=url)
    with caplog.at_level(logging.DEBUG):
        response = await link(shop, headers, sub_id)
    error(response, 502, "PAYMENT_PROVIDER_UNAVAILABLE")
    if isinstance(url, str) and url:
        assert url not in caplog.text and url not in response.text


@pytest.mark.parametrize("state", ["halted", "cancelled", "completed"])
async def test_no_link_when_not_pending(shop, fake, state):
    _, headers, sub_id = await owner(shop, fake)
    fake.subs[sub_id].update(status=state, short_url=LINK)
    response = await link(shop, headers, sub_id)
    error(response, 409, "PAYMENT_UPDATE_NOT_NEEDED")
    assert LINK not in response.text


async def test_active_again_is_settled_first(shop, fake):
    clinic, headers, sub_id = await owner(shop, fake, days_ago=30)
    before = await until(shop, clinic)
    fake.subs[sub_id]["status"] = "pending"
    await shop.webhook("subscription.pending", sub_id)
    assert (await mine(shop, headers))["payment_action"] == "update_payment"
    fake.pay(sub_id, amount=total(POSTURE), start=fake.subs[sub_id]["current_end"])
    fake.subs[sub_id]["short_url"] = LINK
    error(await link(shop, headers, sub_id), 409, "PAYMENT_UPDATE_NOT_NEEDED")
    shown = await mine(shop, headers)
    assert (shown["status"], shown["payment_action"]) == ("active", None)
    assert await until(shop, clinic) == before + timedelta(days=30)


async def test_link_when_razorpay_is_down_and_when_payments_are_off(shop, fake, env):
    _, headers, sub_id = await owner(shop, fake)
    fake.fail.extend([("GET", "subscriptions/")] * razorpay.GET_ATTEMPTS)
    error(await link(shop, headers, sub_id), 502, "PAYMENT_PROVIDER_UNAVAILABLE")
    env(SUBSCRIPTIONS_ENABLED="false")
    error(await link(shop, headers, sub_id), 503, "PAYMENTS_NOT_AVAILABLE")


async def test_link_limit_per_clinic(shop, fake):
    _, headers, sub_id = await owner(shop, fake)
    fake.subs[sub_id].update(status="pending", short_url=LINK)
    codes = [(await link(shop, headers, sub_id)).status_code for _ in range(21)]
    assert codes == [200] * 20 + [429]


# --- buying again -----------------------------------------------------------------------------


async def as_control_center_saves_it(shop, clinic, **values):
    for product in (await shop.products(clinic.id)).values():
        await shop.change(type(product), product.id, source="direct", **values)


@pytest.mark.parametrize("source", ["purchase", "direct"])
@pytest.mark.parametrize("tool", [POSTURE, EL])
async def test_days_already_paid_are_not_sold_again(shop, fake, source, tool):
    clinic, headers, sub_id = await owner(shop, fake, tool)
    await cancel(shop, headers, sub_id)
    if source == "direct":
        await as_control_center_saves_it(shop, clinic)
    assert ids(error(await buy(shop, headers, tool, CRM), 409, "ALREADY_ACTIVE")) == [tool]
    assert (await buy(shop, headers, CRM)).status_code == 201


async def test_an_old_cancel_at_the_end_of_the_cycle_counts_too(shop, fake):
    clinic, headers, sub_id = await owner(shop, fake)
    await shop.change(Subscription, (await row(shop, sub_id)).id, cancel_at_period_end=True)
    await as_control_center_saves_it(shop, clinic)
    assert ids(error(await buy(shop, headers, POSTURE), 409, "ALREADY_ACTIVE")) == [POSTURE]


@pytest.mark.parametrize("source", ["purchase", "direct"])
async def test_buying_again_after_the_end(shop, fake, source):
    clinic, headers, sub_id = await owner(shop, fake, days_ago=31)  # in the 7 days of grace
    await cancel(shop, headers, sub_id)
    if source == "direct":
        await as_control_center_saves_it(shop, clinic)
    response = await buy(shop, headers, POSTURE)
    assert response.status_code == 201, response.text


async def test_switched_off_by_support_can_be_bought(shop, fake):
    clinic, headers, sub_id = await owner(shop, fake, EL)
    await cancel(shop, headers, sub_id)
    await as_control_center_saves_it(shop, clinic)
    rx = (await shop.products(clinic.id))[RX]
    await shop.change(type(rx), rx.id, status="disabled")
    assert (await buy(shop, headers, EL)).status_code == 201


async def test_free_access_of_another_tool_can_be_bought(shop, fake):
    clinic, headers, sub_id = await owner(shop, fake)
    await cancel(shop, headers, sub_id)
    await shop.entitle(clinic.id, CRM, days=12)
    assert (await buy(shop, headers, CRM)).status_code == 201
    other, other_headers = await shop.clinic()  # another clinic's cancel changes nothing
    await shop.entitle(other.id, POSTURE, days=12)
    assert (await buy(shop, other_headers, POSTURE)).status_code == 201


@pytest.mark.parametrize("cancel_first", [True, False])
async def test_buying_again_after_a_failed_debit(shop, fake, cancel_first):
    clinic, headers, old_id = await owner(shop, fake, days_ago=31)
    fake.subs[old_id]["status"] = "halted"
    await shop.webhook("subscription.halted", old_id)
    if cancel_first:
        assert (await cancel(shop, headers, old_id)).json()["data"]["status"] == "ended"
    response = await buy(shop, headers, POSTURE)
    assert response.status_code == 201, response.text
    new_id = response.json()["data"]["razorpay_subscription_id"]
    fake.pay(new_id, amount=total(POSTURE))
    await settle(new_id)
    assert (await row(shop, old_id)).status == "cancelled"
    assert fake.subs[old_id]["status"] == "cancelled" and fake.of("POST", f"{old_id}/cancel") == 1
    assert fake.subs[new_id]["status"] == "active"
    assert len(await audits(shop, clinic)) == 1
