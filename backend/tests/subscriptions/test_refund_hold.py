"""A refund that waits for Razorpay while somebody refunds the same payment in the
Razorpay dashboard: it is never sent again by itself, an operator decides.

The fake forgets idempotency keys, so only our own checks can prevent a repeat."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from app.models.platform import PlatformAuditLog
from app.models.subscription import SubscriptionRefund
from app.services.subscriptions import razorpay
from app.services.subscriptions.reconcile import reconcile
from tests.subscriptions.test_refunds import (  # noqa: F401  (fixtures)
    AMOUNT,
    URL,
    desk,
    error,
    fake,
    no_open_refunds_of_other_tests,
    notify,
    operators,
    prices,
    taken_email,
)

HALF = 50000
SENTENCE = (
    "A refund was made in the Razorpay dashboard while one here was still waiting."
    " Please decide whether the waiting one is still needed."
)


async def waiting(desk, fake, *, amount=HALF, step="lost before", age=5, payment=None):
    """A refund of ours without an answer: (payment, refund id)."""
    if payment is None:
        _, _, _, payment = await desk.paid()
    fake.forget_keys, fake.script = True, [step]
    data = await desk.ok(payment, amount_paise=amount)
    assert data["refund_status"] == "requested"
    if age:
        await desk.age(SubscriptionRefund, data["refund_id"], minutes=age)
    return payment, data["refund_id"]


async def by_hand(desk, fake, payment, amount=HALF, *, tell=True, **more):
    remote = fake.give_back(payment.razorpay_payment_id, amount, **more)
    if tell:
        await notify(desk, "refund.processed", remote)
    return remote


async def held(desk, fake, **more):
    payment, refund_id = await waiting(desk, fake, **more)
    await by_hand(desk, fake, payment)
    return payment, refund_id


async def check(desk, payment, refund_id, headers=None):
    return await desk.shop.client.post(
        f"{URL}/{payment.id}/refunds/{refund_id}/check", headers=headers or desk.owner)


async def decide(desk, payment, refund_id, action="send", *, headers=None, **body):
    return await desk.shop.client.post(
        f"{URL}/{payment.id}/refunds/{refund_id}/decide", headers=headers or desk.other,
        json={"action": action, "reason": "Talked to the clinic", **body})


def data_of(response) -> dict:
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert set(data) == {"refund_status", "needs_decision", "message"} and data["message"]
    return data


async def shown(desk, payment, refund_id) -> dict:
    [found] = [r for r in (await desk.detail(payment))["refunds"] if r["id"] == str(refund_id)]
    return found


def out(fake, payment) -> int:
    return fake.paid_out(payment.razorpay_payment_id)


# --- the hold ------------------------------------------------------------------------------


@pytest.mark.parametrize("heard_by", ["webhook", "daily job"])
async def test_a_dashboard_refund_holds_the_waiting_one(desk, fake, heard_by):
    payment, refund_id = await waiting(desk, fake)
    await by_hand(desk, fake, payment, tell=heard_by == "webhook")
    for _ in range(4):
        await desk.daily_job()
        assert out(fake, payment) == HALF and len(fake.sent) == 1
        assert (await shown(desk, payment, refund_id))["needs_decision"] is True
        assert await desk.codes(payment) == ["refund_decision"]
    [reason] = (await desk.detail(payment))["attention"]
    assert reason["text"] == SENTENCE
    assert [r["needs_decision"] for r in (await desk.detail(payment))["refunds"]].count(True) == 1


async def test_the_decision_is_shown_at_once_and_instead_of_refund_open(desk, fake):
    payment, refund_id = await held(desk, fake, age=0)
    assert await desk.codes(payment) == ["refund_decision"]
    await desk.age(SubscriptionRefund, refund_id, days=2)
    assert await desk.codes(payment) == ["refund_decision"]


async def test_a_second_refund_at_razorpay_for_one_request_holds_too(desk, fake):
    _, _, _, payment = await desk.paid()
    await desk.ok(payment, amount_paise=10000)
    [done] = await desk.refunds(payment)
    payment, refund_id = await waiting(desk, fake, payment=payment, amount=20000)
    await by_hand(desk, fake, payment, 10000, notes={"av_refund_id": str(done.id)})
    await desk.daily_job()
    assert (await shown(desk, payment, refund_id))["needs_decision"] is True
    assert out(fake, payment) == 20000


async def test_a_deleted_operator_does_not_make_a_dashboard_refund(desk, shop, fake):
    """requested_by_operator_id is NULL then, on a refund made here."""
    _, _, _, payment = await desk.paid()
    await desk.ok(payment, amount_paise=10000)
    [done] = await desk.refunds(payment)
    await shop.change(SubscriptionRefund, done.id, requested_by_operator_id=None)
    payment, refund_id = await waiting(desk, fake, payment=payment)
    assert (await shown(desk, payment, refund_id))["needs_decision"] is False
    await desk.daily_job()
    assert out(fake, payment) == 10000 + HALF


async def test_a_full_dashboard_refund_is_as_before(desk, fake):
    payment, refund_id = await waiting(desk, fake)
    await by_hand(desk, fake, payment, AMOUNT)
    assert (await shown(desk, payment, refund_id))["needs_decision"] is False
    await desk.daily_job()
    assert out(fake, payment) == AMOUNT and len(fake.sent) == 2
    assert (await shown(desk, payment, refund_id))["status"] == "failed"


async def test_exactly_the_whole_payment_is_held(desk, fake):
    payment, refund_id = await waiting(desk, fake)
    await by_hand(desk, fake, payment, AMOUNT - HALF)
    await desk.daily_job()
    assert out(fake, payment) == AMOUNT - HALF
    assert (await shown(desk, payment, refund_id))["needs_decision"] is True


async def test_a_failed_dashboard_refund_is_as_before(desk, fake):
    payment, refund_id = await waiting(desk, fake)
    await by_hand(desk, fake, payment, status="failed")
    assert (await shown(desk, payment, refund_id))["needs_decision"] is False
    await desk.daily_job()
    assert out(fake, payment) == HALF
    assert (await shown(desk, payment, refund_id))["status"] == "processed"


async def test_two_open_refunds_from_here_do_not_hold_each_other(desk, fake):
    payment, first = await waiting(desk, fake)
    _, second = await waiting(desk, fake, payment=payment, amount=30000)
    assert await desk.codes(payment) == []
    await desk.daily_job()
    assert out(fake, payment) == HALF + 30000
    for refund_id in (first, second):
        assert (await shown(desk, payment, refund_id))["status"] == "processed"


# --- send ------------------------------------------------------------------------------------


async def test_send(desk, fake):
    payment, refund_id = await held(desk, fake)
    data = data_of(await decide(desk, payment, refund_id, "send"))
    assert (data["refund_status"], data["needs_decision"]) == ("processed", False)
    assert out(fake, payment) == 2 * HALF
    assert len(fake.sent) == 2 and fake.sent[0] == fake.sent[1]
    assert await desk.codes(payment) == []
    [audit] = await desk.audits(payment, "payment.refund_send_again")
    assert str(audit.operator_id) == desk.other["x-id"] and audit.reason == "Talked to the clinic"
    assert audit.details == {"refund_id": refund_id, "amount_paise": HALF}
    error(await decide(desk, payment, refund_id, "send"), 409, "REFUND_DECIDED")
    assert len(fake.sent) == 2


@pytest.mark.parametrize("step", [None, "lost before", "lost after"])
async def test_send_twice_at_once(desk, fake, step):
    payment, refund_id = await held(desk, fake)
    fake.script = [step]
    answers = await asyncio.gather(
        *(decide(desk, payment, refund_id, "send", headers=h) for h in (desk.owner, desk.other)))
    assert sorted(a.status_code for a in answers) == [200, 409]
    assert len(fake.sent) == 2  # the lost first one, and one of the two clicks
    assert len(await desk.audits(payment, "payment.refund_send_again")) == 1
    await desk.daily_job()
    assert out(fake, payment) == (HALF if step == "lost before" else 2 * HALF)


async def test_send_without_an_answer_asks_again(desk, fake):
    payment, refund_id = await held(desk, fake)
    fake.script = ["lost before"]
    data = data_of(await decide(desk, payment, refund_id, "send"))
    assert (data["refund_status"], data["needs_decision"]) == ("requested", True)
    for action in ("send", "drop"):  # it may still be running
        error(await decide(desk, payment, refund_id, action), 409, "REFUND_STILL_RUNNING")
    await desk.daily_job()
    assert out(fake, payment) == HALF and len(fake.sent) == 2
    [audit] = await desk.audits(payment, "payment.refund_send_again")
    await desk.age(PlatformAuditLog, audit.id, minutes=3)
    data_of(await decide(desk, payment, refund_id, "send"))
    assert out(fake, payment) == 2 * HALF


async def test_send_is_refused_by_razorpay(desk, fake):
    payment, refund_id = await held(desk, fake)
    fake.script = ["refuse:Your account does not have enough balance"]
    response = await decide(desk, payment, refund_id, "send")
    error(response, 409, "REFUND_REFUSED")
    assert "balance" in response.json()["meta"]["error"]["message"]
    assert (await shown(desk, payment, refund_id))["status"] == "failed"


# --- drop -------------------------------------------------------------------------------------


async def test_drop(desk, fake):
    payment, refund_id = await held(desk, fake)
    data = data_of(await decide(desk, payment, refund_id, "drop"))
    assert (data["refund_status"], data["needs_decision"]) == ("failed", False)
    assert out(fake, payment) == HALF and len(fake.sent) == 1
    after = await desk.detail(payment)
    assert (after["left_paise"], after["open_refund_paise"]) == (AMOUNT - HALF, 0)
    assert after["can_refund"] and await desk.codes(payment) == []
    [audit] = await desk.audits(payment, "payment.refund_dropped")
    assert str(audit.operator_id) == desk.other["x-id"] and audit.reason == "Talked to the clinic"
    assert audit.details == {"refund_id": refund_id, "amount_paise": HALF}
    assert not await desk.audits(payment, "payment.auto_debit_stopped")
    for action in ("send", "drop"):
        response = await decide(desk, payment, refund_id, action)
        error(response, 409, "REFUND_DECIDED")
    await desk.daily_job()
    assert out(fake, payment) == HALF and len(fake.sent) == 1
    await desk.ok(payment)  # the amount is really free
    assert out(fake, payment) == AMOUNT


async def test_a_dropped_refund_that_razorpay_has_after_all(desk, fake):
    payment, refund_id = await held(desk, fake)
    data_of(await decide(desk, payment, refund_id, "drop"))
    await by_hand(desk, fake, payment, notes={"av_refund_id": refund_id})
    assert (await shown(desk, payment, refund_id))["status"] == "processed"
    assert (await desk.detail(payment))["refunded_paise"] == 2 * HALF


async def test_a_dropped_refund_is_not_a_failed_one(desk, fake):
    """Without a later refund: that alone would hide "refund_failed"."""
    _, _, _, payment = await desk.paid()
    await by_hand(desk, fake, payment)
    payment, refund_id = await waiting(desk, fake, payment=payment)
    older = [r for r in await desk.refunds(payment) if str(r.id) != refund_id]
    await desk.age(SubscriptionRefund, older[0].id, minutes=9)
    data_of(await decide(desk, payment, refund_id, "drop"))
    assert await desk.codes(payment) == []


async def test_a_real_failure_still_shows_beside_a_dropped_one(desk, fake):
    payment, refund_id = await held(desk, fake)
    data_of(await decide(desk, payment, refund_id, "drop"))
    fake.script = ["refuse:no"]
    error(await desk.post(payment, amount_paise=1000), 409, "REFUND_REFUSED")
    assert await desk.codes(payment) == ["refund_failed"]


@pytest.mark.parametrize("action", ["drop", "send"])
async def test_no_decision_while_the_request_may_still_run(desk, fake, action):
    payment, refund_id = await held(desk, fake, age=0)
    error(await decide(desk, payment, refund_id, action), 409, "REFUND_STILL_RUNNING")
    assert (await shown(desk, payment, refund_id))["status"] == "requested"
    assert len(fake.sent) == 1 and not await desk.audits(payment, "payment.refund_dropped")


async def test_drop_and_send_at_once(desk, fake):
    payment, refund_id = await held(desk, fake)
    answers = await asyncio.gather(
        *(decide(desk, payment, refund_id, action) for action in ("send", "drop")))
    assert sorted(a.status_code for a in answers) == [200, 409]
    sent = answers[0].status_code == 200
    assert out(fake, payment) == (2 * HALF if sent else HALF)
    assert len(await desk.audits(payment, "payment.refund_dropped")) == (0 if sent else 1)


# --- decide reads Razorpay first -----------------------------------------------------------------


@pytest.mark.parametrize("action", ["send", "drop"])
async def test_found_at_razorpay_before_the_decision(desk, fake, action):
    payment, refund_id = await waiting(desk, fake, step="lost after")
    await by_hand(desk, fake, payment, tell=False)
    response = await decide(desk, payment, refund_id, action)
    error(response, 409, "REFUND_DECIDED")
    assert "done" in response.json()["meta"]["error"]["message"]
    assert out(fake, payment) == 2 * HALF and len(fake.sent) == 1


@pytest.mark.parametrize("action", ["send", "drop"])
async def test_the_dashboard_refund_failed_in_the_meantime(desk, fake, action):
    payment, refund_id = await waiting(desk, fake)
    remote = await by_hand(desk, fake, payment, status="pending")
    assert (await shown(desk, payment, refund_id))["needs_decision"] is True
    fake.finish(remote, "failed")
    error(await decide(desk, payment, refund_id, action), 409, "REFUND_DECIDED")
    assert len(fake.sent) == 1
    await desk.daily_job()  # ours is still wanted
    assert out(fake, payment) == HALF


@pytest.mark.parametrize("call", ["check", "send", "drop"])
async def test_razorpay_down_changes_nothing(desk, fake, call):
    payment, refund_id = await held(desk, fake)
    fake.fail = [("GET", "/refunds")] * razorpay.GET_ATTEMPTS
    response = await (check(desk, payment, refund_id) if call == "check"
                      else decide(desk, payment, refund_id, call))
    error(response, 502, "PAYMENT_PROVIDER_UNAVAILABLE")
    assert (await shown(desk, payment, refund_id))["needs_decision"] is True
    assert len(fake.sent) == 1
    for action in ("send_again", "dropped", "failed"):
        assert not await desk.audits(payment, f"payment.refund_{action}")


# --- check again -----------------------------------------------------------------------------------


async def test_check_found(desk, fake):
    payment, refund_id = await waiting(desk, fake, step="lost after", age=0)
    assert data_of(await check(desk, payment, refund_id))["refund_status"] == "processed"
    assert out(fake, payment) == HALF and len(fake.sent) == 1


async def test_check_not_found_and_old(desk, fake):
    payment, refund_id = await waiting(desk, fake)
    assert data_of(await check(desk, payment, refund_id, desk.other))["refund_status"] == "processed"
    assert out(fake, payment) == HALF
    assert len(fake.sent) == 2 and fake.sent[0] == fake.sent[1]
    [audit] = await desk.audits(payment, "payment.refund_send_again")
    assert str(audit.operator_id) == desk.other["x-id"]


async def test_check_not_found_and_young(desk, fake):
    payment, refund_id = await waiting(desk, fake, age=0)
    data = data_of(await check(desk, payment, refund_id))
    assert (data["refund_status"], data["needs_decision"]) == ("requested", False)
    assert len(fake.sent) == 1


async def test_check_twice_at_once_and_the_daily_job(desk, fake):
    payment, refund_id = await waiting(desk, fake)
    answers = await asyncio.gather(*(check(desk, payment, refund_id) for _ in range(3)))
    assert [a.status_code for a in answers] == [200] * 3
    assert out(fake, payment) == HALF and len(fake.sent) == 2


async def test_the_daily_job_leaves_a_send_alone_that_just_started(desk, fake):
    payment, refund_id = await waiting(desk, fake)
    fake.script = ["lost before"]
    assert data_of(await check(desk, payment, refund_id))["refund_status"] == "requested"
    await reconcile(apply=True)
    assert len(fake.sent) == 2
    [audit] = await desk.audits(payment, "payment.refund_send_again")
    await desk.age(PlatformAuditLog, audit.id, minutes=3)
    await reconcile(apply=True)
    assert len(fake.sent) == 3 and out(fake, payment) == HALF


async def test_check_that_needs_a_decision(desk, fake):
    payment, refund_id = await waiting(desk, fake)
    await by_hand(desk, fake, payment, tell=False)
    data = data_of(await check(desk, payment, refund_id))
    assert data == {"refund_status": "requested", "needs_decision": True, "message": SENTENCE}
    assert len(fake.sent) == 1


async def test_check_a_pending_refund(desk, fake):
    _, _, _, payment = await desk.paid()
    fake.new_status = "pending"
    refund_id = (await desk.ok(payment, amount_paise=HALF))["refund_id"]
    assert data_of(await check(desk, payment, refund_id))["refund_status"] == "pending"
    [remote] = fake.of_payment(payment.razorpay_payment_id)
    fake.finish(remote, "processed")
    assert data_of(await check(desk, payment, refund_id))["refund_status"] == "processed"
    assert len(fake.sent) == 1


async def test_check_refused_by_razorpay(desk, fake):
    payment, refund_id = await waiting(desk, fake)
    fake.script = ["refuse:The payment is more than 6 months old"]
    data = data_of(await check(desk, payment, refund_id))
    assert data["refund_status"] == "failed" and "too old" in data["message"]


async def test_check_already_final(desk, fake):
    _, _, _, payment = await desk.paid()
    refund_id = (await desk.ok(payment, amount_paise=HALF))["refund_id"]
    calls = len(fake.calls)
    assert data_of(await check(desk, payment, refund_id))["refund_status"] == "processed"
    assert len(fake.calls) == calls


async def test_a_refund_of_another_payment(desk, fake):
    payment, refund_id = await held(desk, fake)
    _, _, _, other = await desk.paid()
    nobody = type("P", (), {"id": uuid.uuid4()})
    for where, which in ((other, refund_id), (nobody, refund_id), (payment, uuid.uuid4())):
        error(await check(desk, where, which), 404, "NOT_FOUND")
        for action in ("send", "drop"):
            error(await decide(desk, where, which, action), 404, "NOT_FOUND")
    assert len(fake.sent) == 1


async def test_a_checkout_is_closed_after_the_decision(desk, shop, fake):
    """Money without a clinic: once it is all given back, the buyer can start again."""
    session, _, payment = await taken_email(desk, shop, fake)
    payment, refund_id = await waiting(desk, fake, payment=payment)
    await by_hand(desk, fake, payment, payment.amount_paise - HALF)
    data_of(await decide(desk, payment, refund_id, "send"))
    assert (await shop.session(session.id)).last_error == "REFUNDED"


# --- roles, payments off, body --------------------------------------------------------------------------


async def test_who_and_what_is_refused(desk, fake, env):
    payment, refund_id = await held(desk, fake)
    error(await check(desk, payment, refund_id, desk.support), 403, "FORBIDDEN")
    error(await decide(desk, payment, refund_id, headers=desk.support), 403, "FORBIDDEN")
    assert (await shown(desk, payment, refund_id))["needs_decision"]
    assert (await desk.detail(payment, desk.support))["attention"][0]["code"] == "refund_decision"
    for body in ({"action": None}, {"action": "keep"}, {"reason": None}, {"reason": "  "},
                 {"reason": "x" * 1001}, {"surprise": 1}):
        assert (await decide(desk, payment, refund_id, **body)).status_code == 422, body
    for missing in ({"action": "send"}, {"reason": "x"}):
        response = await desk.shop.client.post(
            f"{URL}/{payment.id}/refunds/{refund_id}/decide", headers=desk.owner, json=missing)
        assert response.status_code == 422
    env(SUBSCRIPTIONS_ENABLED="false")
    error(await check(desk, payment, refund_id), 503, "PAYMENTS_NOT_AVAILABLE")
    error(await decide(desk, payment, refund_id), 503, "PAYMENTS_NOT_AVAILABLE")
    assert (await desk.detail(payment))["attention"][0]["code"] == "refund_decision"
    assert len(fake.sent) == 1
