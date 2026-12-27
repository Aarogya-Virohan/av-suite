"""Refunds from the Control Center: never more than was asked for once, whatever
Razorpay, the webhook or a second click does. All prices are test values."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.core.config import settings
from app.core.database import AsyncSessionLocal, get_db
from app.core.platform_security import create_platform_access_token
from app.enums.user import UserRole
from app.main import app
from app.models.audit import AuditLog
from app.models.platform import PlatformAuditLog, PlatformOperator
from app.models.product import WorkspaceProduct
from app.models.subscription import (
    CheckoutSession,
    Subscription,
    SubscriptionInvoice,
    SubscriptionPayment,
    SubscriptionRefund,
)
from app.models.user import User
from app.services.subscriptions import checkout, razorpay, refunds
from app.services.subscriptions.reconcile import reconcile
from app.services.subscriptions.replacements import note_charge
from app.services.subscriptions.settle import settle
from tests.subscriptions.fake import FakeRazorpay
from tests.subscriptions.test_cancel_now import cancel
from tests.subscriptions.test_tool_cart import (
    CRM,
    EL,
    POSTURE,
    RX,
    buy,
    error,
    prices,  # noqa: F401  (autouse: the four monthly test prices)
    total,
)

URL = f"{settings.API_V1_PREFIX}/platform/payments"
DAY = 86400
AMOUNT = 118000  # Posture for a month


class RefundRazorpay(FakeRazorpay):
    """Adds refunds. It forgets idempotency keys when told to, so that a test
    does not pass only because Razorpay would have caught the repeat."""

    def __init__(self):
        super().__init__()
        self.refunds: dict[str, dict] = {}
        self.keys: dict[str, tuple[dict, str]] = {}
        self.sent: list[tuple[str, dict]] = []  # (key, body) of every POST
        self.script: list[object] = []  # what happens to the next POSTs
        self.new_status = "processed"
        self.forget_keys = False

    def give_back(self, payment_id, amount, *, notes=None, status=None) -> dict:
        payment = self.payments[payment_id]
        refund = {
            "id": f"rfnd_{uuid.uuid4().hex[:14]}", "entity": "refund", "payment_id": payment_id,
            "amount": amount, "currency": "INR", "notes": notes or [],
            "status": status or self.new_status, "created_at": int(time.time()),
        }
        self.refunds[refund["id"]] = refund
        self._sum(payment)
        return refund

    def finish(self, refund, status) -> None:
        refund["status"] = status
        self._sum(self.payments[refund["payment_id"]])

    def of_payment(self, payment_id) -> list[dict]:
        return [r for r in self.refunds.values() if r["payment_id"] == payment_id]

    def paid_out(self, payment_id) -> int:
        return sum(r["amount"] for r in self.of_payment(payment_id) if r["status"] != "failed")

    def _sum(self, payment) -> None:
        back = self.paid_out(payment["id"])
        payment["amount_refunded"] = back
        payment["status"] = "refunded" if back >= payment["amount"] else "captured"

    def _handle(self, request: httpx.Request) -> httpx.Response:
        parts = request.url.path.removeprefix("/v1/").split("/")
        if parts[0] != "payments" or parts[-1] not in ("refund", "refunds"):
            return super()._handle(request)
        self.calls.append((request.method, "/".join(parts)))
        for item in list(self.fail):
            if item[0] == request.method and item[1] in "/".join(parts):
                self.fail.remove(item)
                return httpx.Response(500, json={})
        if parts[-1] == "refunds":
            return httpx.Response(200, json={"items": self.of_payment(parts[1])})

        key, body = request.headers["x-refund-idempotency"], json.loads(request.content)
        self.sent.append((key, body))
        step = self.script.pop(0) if self.script else None
        if step == "lost before":
            raise httpx.ConnectTimeout("no answer", request=request)
        if isinstance(step, int):
            return httpx.Response(step, json={"error": {"description": "scripted"}})
        if isinstance(step, str) and step.startswith("refuse:"):
            return self._refuse(step.removeprefix("refuse:"))
        answer = self._refund(parts[1], key, body)
        if step == "lost after":
            raise httpx.ReadTimeout("no answer", request=request)
        return answer

    @staticmethod
    def _refuse(text) -> httpx.Response:
        return httpx.Response(400, json={"error": {"code": "BAD_REQUEST_ERROR",
                                                   "description": text}})

    def _refund(self, payment_id, key, body) -> httpx.Response:
        if key in self.keys and not self.forget_keys:
            before, refund_id = self.keys[key]
            assert before == body
            return httpx.Response(200, json=self.refunds[refund_id])
        payment = self.payments[payment_id]
        if self.paid_out(payment_id) + body["amount"] > payment["amount"]:
            return self._refuse("The total refund amount is greater than the refund payment amount")
        refund = self.give_back(payment_id, body["amount"], notes=body["notes"])
        self.keys[key] = (body, refund["id"])
        return httpx.Response(200, json=refund)


@pytest.fixture
def fake(monkeypatch, env):
    server = RefundRazorpay()
    monkeypatch.setattr(razorpay, "transport", server.transport)
    monkeypatch.setattr(razorpay, "RETRY_DELAY", 0)
    return server


@pytest.fixture
async def operators():
    """(owner, second owner, support) headers. Committed: the refund service
    works in its own transactions."""
    async with AsyncSessionLocal() as db, db.begin():
        rows = [
            PlatformOperator(
                email=f"pay-{uuid.uuid4()}@example.com", password_hash="x", name=name, role=role,
                is_active=True, mfa_enabled=True, mfa_secret="encrypted-test-secret",
            )
            for name, role in (("Pay Owner", "owner"), ("Other Owner", "owner"),
                               ("Pay Support", "support"))
        ]
        db.add_all(rows)
    yield [
        {"Authorization": f"Bearer {create_platform_access_token(r)}", "x-id": str(r.id)}
        for r in rows
    ]
    async with AsyncSessionLocal() as db, db.begin():
        for old in rows:  # other tests count the active owners
            (await db.get(PlatformOperator, old.id)).is_active = False


class Desk:
    """What an operator does on the payments page."""

    def __init__(self, shop, fake, operators):
        self.shop, self.fake = shop, fake
        self.owner, self.other, self.support = operators

    async def paid(self, *tools, days_ago=10):
        """A clinic with one paid month: (clinic, headers, subscription id, payment row)."""
        clinic, headers = await self.shop.clinic()
        return clinic, headers, *(await self.buys(headers, *tools, days_ago=days_ago))

    async def buys(self, headers, *tools, days_ago=10):
        tools = tools or (POSTURE,)
        response = await buy(self.shop, headers, *tools)
        assert response.status_code == 201, response.text
        sub_id = response.json()["data"]["razorpay_subscription_id"]
        payment_id = self.fake.pay(
            sub_id, amount=total(*tools), start=int(time.time()) - days_ago * DAY)
        await settle(sub_id)
        return sub_id, await self.payment(payment_id)

    async def payment(self, razorpay_id) -> SubscriptionPayment:
        [found] = await self.shop.rows(
            SubscriptionPayment, SubscriptionPayment.razorpay_payment_id == razorpay_id)
        return found

    async def refunds(self, payment) -> list[SubscriptionRefund]:
        found = await self.shop.rows(
            SubscriptionRefund, SubscriptionRefund.payment_id == payment.id)
        return sorted(found, key=lambda r: r.created_at)

    async def detail(self, payment, headers=None) -> dict:
        response = await self.shop.client.get(
            f"{URL}/{payment.id}", headers=headers or self.owner)
        assert response.status_code == 200, response.text
        return response.json()["data"]

    async def list(self, headers=None, **params):
        response = await self.shop.client.get(URL, headers=headers or self.owner, params=params)
        assert response.status_code == 200, response.text
        return response.json()

    async def post(self, payment, *, left=None, headers=None, **body):
        if left is None:
            left = (await self.detail(payment))["left_paise"]
        return await self.shop.client.post(
            f"{URL}/{payment.id}/refund", headers=headers or self.owner,
            json={"reason": "Asked by phone", "expected_left_paise": left, **body})

    async def ok(self, payment, **body) -> dict:
        response = await self.post(payment, **body)
        assert response.status_code == 200, response.text
        return response.json()["data"]

    async def audits(self, payment, action) -> list[PlatformAuditLog]:
        return await self.shop.rows(
            PlatformAuditLog, PlatformAuditLog.action == action,
            PlatformAuditLog.target_id == str(payment.id))

    async def codes(self, payment) -> list[str]:
        """Attention codes, the same from the detail and from the filtered list."""
        codes = [a["code"] for a in (await self.detail(payment))["attention"]]
        listed = await self.list(needs_attention=True, page_size=100)
        assert (str(payment.id) in [p["id"] for p in listed["data"]]) == bool(codes)
        return codes

    async def age(self, model, row_id, **delta) -> None:
        await self.shop.change(
            model, row_id, created_at=datetime.now(timezone.utc) - timedelta(**delta))

    async def daily_job(self) -> dict:
        """The job, for refunds that are old enough for it."""
        for refund in await self.shop.rows(
            SubscriptionRefund, SubscriptionRefund.status.not_in(["processed", "failed"])):
            await self.age(SubscriptionRefund, refund.id, minutes=5)
        return await reconcile(apply=True)


@pytest.fixture
def desk(shop, fake, operators):
    # The real sessions, not the one all requests of a test share: two requests
    # at once need two connections.
    app.dependency_overrides.pop(get_db)
    return Desk(shop, fake, operators)


@pytest.fixture(autouse=True)
async def no_open_refunds_of_other_tests(setup_db):
    async with AsyncSessionLocal() as db, db.begin():
        await db.execute(
            SubscriptionRefund.__table__.update()
            .where(SubscriptionRefund.status.not_in(["processed", "failed"]))
            .values(status="failed"))


# --- the refund itself -------------------------------------------------------------------


async def test_full_refund(desk, shop, fake):
    clinic, headers, sub_id, payment = await desk.paid()
    before = (await shop.products(clinic.id))[POSTURE]
    data = await desk.ok(payment)
    assert (data["refund_status"], data["auto_debit"]) == ("processed", "stopped")
    assert data["tools"]["state"] == "not_asked"
    [refund] = await desk.refunds(payment)
    assert (refund.amount_paise, refund.status, refund.reason) == (
        AMOUNT, "processed", "Asked by phone")
    assert str(refund.requested_by_operator_id) == desk.owner["x-id"]
    assert refund.clinic_id == clinic.id and refund.processed_at
    # Key and body come from the row; the reason stays with us.
    assert fake.sent == [(str(refund.id), {
        "amount": AMOUNT, "speed": "normal", "notes": {"av_refund_id": str(refund.id)}})]
    assert (await desk.payment(payment.razorpay_payment_id)).status == "refunded"
    assert fake.subs[sub_id]["status"] == "cancelled"
    after = (await shop.products(clinic.id))[POSTURE]
    assert (after.status, after.valid_until) == ("enabled", before.valid_until)

    for action in ("refund_requested", "refund_processed", "auto_debit_stopped"):
        [audit] = await desk.audits(payment, f"payment.{action}")
        assert str(audit.operator_id) == desk.owner["x-id"], action
        assert audit.reason == "Asked by phone" and audit.details["amount_paise"] == AMOUNT
        assert audit.clinic_id == clinic.id

    shown = await desk.detail(payment)
    assert (shown["status"], shown["refunded_paise"], shown["left_paise"]) == (
        "refunded", AMOUNT, 0)
    assert not shown["can_refund"] and not shown["auto_debit_runs"] and not shown["attention"]
    assert shown["refunds"][0]["operator_name"] == "Pay Owner"
    error(await desk.post(payment), 409, "NOT_REFUNDABLE")
    assert len(fake.sent) == 1


async def test_partial_refunds_up_to_and_above_the_limit(desk, fake):
    _, _, sub_id, payment = await desk.paid()
    data = await desk.ok(payment, amount_paise=50000)
    assert data["auto_debit"] == "not_asked" and fake.subs[sub_id]["status"] == "active"
    assert (await desk.detail(payment))["status"] == "partly_refunded"
    assert await desk.codes(payment) == []
    assert error(await desk.post(payment, amount_paise=68001), 409, "REFUND_TOO_HIGH") == {
        "left_paise": 68000}
    await desk.ok(payment, amount_paise=18000)
    # The rest makes it a full refund, so the auto-debit stops by default.
    assert (await desk.ok(payment, amount_paise=50000))["auto_debit"] == "stopped"
    assert [r.amount_paise for r in await desk.refunds(payment)] == [50000, 18000, 50000]
    assert fake.paid_out(payment.razorpay_payment_id) == AMOUNT and len(fake.sent) == 3
    assert (await desk.detail(payment))["status"] == "refunded"


async def test_choices_are_followed(desk, fake):
    _, _, sub_id, payment = await desk.paid()
    assert (await desk.ok(payment, stop_subscription=False))["auto_debit"] == "not_asked"
    assert fake.subs[sub_id]["status"] == "active"
    assert await desk.codes(payment) == []  # the operator wanted it so
    _, _, sub_id, payment = await desk.paid()
    data = await desk.ok(payment, amount_paise=100, stop_subscription=True)
    assert data["auto_debit"] == "stopped" and fake.subs[sub_id]["status"] == "cancelled"


@pytest.mark.parametrize("body", [
    {"reason": "  "}, {"reason": None}, {"amount_paise": 0}, {"amount_paise": -5},
    {"amount_paise": 99}, {"amount_paise": 100.5}, {"amount_paise": "100"},
    {"expected_left_paise": None}, {"surprise": 1}])
async def test_a_wrong_body(desk, fake, body):
    _, _, _, payment = await desk.paid()
    assert (await desk.post(payment, **body)).status_code == 422
    assert not fake.sent and not await desk.refunds(payment)


@pytest.mark.parametrize("status", ["authorized", "failed", "disputed", "refunded"])
async def test_only_a_captured_payment(desk, shop, fake, status):
    _, _, _, payment = await desk.paid()
    await shop.change(SubscriptionPayment, payment.id, status=status)
    assert not (await desk.detail(payment))["can_refund"]
    error(await desk.post(payment), 409, "NOT_REFUNDABLE")
    assert not fake.sent


async def test_unknown_payment(desk):
    nobody = type("P", (), {"id": uuid.uuid4()})
    error(await desk.post(nobody, left=1), 404, "NOT_FOUND")
    response = await desk.shop.client.get(f"{URL}/{nobody.id}", headers=desk.owner)
    error(response, 404, "NOT_FOUND")


# --- twice at once ---------------------------------------------------------------------------


@pytest.mark.parametrize("amount", [None, 10000])
@pytest.mark.parametrize("who", ["double click", "two operators"])
async def test_two_requests_at_once(desk, fake, amount, who):
    _, _, _, payment = await desk.paid()
    second = desk.owner if who == "double click" else desk.other
    body = {"left": AMOUNT} | ({"amount_paise": amount} if amount else {})
    answers = await asyncio.gather(
        *(desk.post(payment, headers=h, **body) for h in (desk.owner, second, desk.owner)))
    assert sorted(a.status_code for a in answers) == [200, 409, 409]
    assert len(await desk.refunds(payment)) == 1 and len(fake.sent) == 1
    assert fake.paid_out(payment.razorpay_payment_id) == (amount or AMOUNT)


async def test_the_second_click_comes_after_the_first_is_done(desk, fake):
    _, _, _, payment = await desk.paid()
    await desk.ok(payment, amount_paise=10000)
    refused = await desk.post(payment, left=AMOUNT, amount_paise=10000, headers=desk.other)
    assert error(refused, 409, "REFUND_CHANGED") == {"left_paise": AMOUNT - 10000}
    await desk.ok(payment, amount_paise=10000)  # after looking again it is a new refund
    assert fake.paid_out(payment.razorpay_payment_id) == 20000


async def test_no_transaction_is_open_during_the_call(desk, monkeypatch):
    _, _, _, payment = await desk.paid()
    real, seen = razorpay.refund_payment, []

    async def look(*args, **kwargs):
        async with AsyncSessionLocal() as db, db.begin():  # would wait for any lock
            await db.execute(SubscriptionPayment.__table__.select().where(
                SubscriptionPayment.id == payment.id).with_for_update(nowait=True))
        seen.extend(r.status for r in await desk.refunds(payment))
        return await real(*args, **kwargs)

    monkeypatch.setattr(razorpay, "refund_payment", look)
    await desk.ok(payment)
    assert seen == ["requested"]


# --- no clear answer ---------------------------------------------------------------------------


@pytest.mark.parametrize("step", ["lost after", "lost before", 409, 429, 500, 503])
async def test_no_clear_answer_then_the_daily_job(desk, fake, step):
    _, _, sub_id, payment = await desk.paid()
    fake.forget_keys = True  # only our own look at the list may prevent a repeat
    fake.script = [step]
    data = await desk.ok(payment, amount_paise=60000, close_tools=True)
    assert data["refund_status"] == "requested" and "second time" in data["message"]
    assert data["tools"]["state"] == "waiting" and not data["tools"]["closed"]
    shown = await desk.detail(payment)
    assert (shown["left_paise"], shown["open_refund_paise"]) == (58000, 60000)
    error(await desk.post(payment, amount_paise=60000), 409, "REFUND_TOO_HIGH")
    assert (await reconcile(apply=True))["open_refunds"] == 0  # too young: it may still run
    assert len(fake.sent) == 1

    await desk.age(SubscriptionRefund, data["refund_id"], minutes=5)
    assert (await reconcile(apply=False))["open_refunds"] == 1
    assert len(fake.sent) == 1 and (await desk.refunds(payment))[0].status == "requested"
    for _ in range(2):
        await desk.daily_job()
    assert fake.paid_out(payment.razorpay_payment_id) == 60000
    # Found in the list: not sent again. Not there: the same key and body.
    assert len(fake.sent) == (1 if step == "lost after" else 2)
    assert fake.sent[0] == fake.sent[-1]
    [refund] = await desk.refunds(payment)
    assert refund.status == "processed" and refund.credit_note_number
    [audit] = await desk.audits(payment, "payment.refund_processed")
    assert str(audit.operator_id) == desk.owner["x-id"]


async def test_no_retry_while_the_list_cannot_be_read(desk, fake, caplog):
    _, _, _, payment = await desk.paid()
    fake.script = ["lost before"]
    await desk.ok(payment)
    fake.fail = [("GET", "/refunds")] * razorpay.GET_ATTEMPTS
    with caplog.at_level(logging.WARNING):
        await desk.daily_job()
    assert "Reconciliation step failed: RazorpayUnavailable" in caplog.text
    assert len(fake.sent) == 1 and (await desk.refunds(payment))[0].status == "requested"


async def test_a_refusal_that_hides_our_own_earlier_try(desk, fake, monkeypatch):
    """The first try arrives at Razorpay only after we looked at the list."""
    _, _, _, payment = await desk.paid()
    fake.script, fake.forget_keys = ["lost before"], True
    await desk.ok(payment)
    real = razorpay.refund_payment

    async def late(payment_id, *, amount, key):
        fake.give_back(payment_id, amount, notes={"av_refund_id": key})
        return await real(payment_id, amount=amount, key=key)

    monkeypatch.setattr(razorpay, "refund_payment", late)
    await desk.daily_job()
    [refund] = await desk.refunds(payment)
    assert refund.status == "processed"
    assert fake.paid_out(payment.razorpay_payment_id) == AMOUNT


@pytest.mark.parametrize("text,said", [
    ("Your account does not have enough balance to carry out the refund operation.", "balance"),
    ("The payment is more than 6 months old", "too old"),
    ("Something with +919876543210 in it", "did not accept")])
async def test_refusal(desk, fake, caplog, text, said):
    _, _, sub_id, payment = await desk.paid()
    fake.script = [f"refuse:{text}"]
    response = await desk.post(payment, close_tools=True)
    error(response, 409, "REFUND_REFUSED")
    message = response.json()["meta"]["error"]["message"]
    assert said in message and "No money was sent." in message
    assert text not in response.text and text not in caplog.text
    [refund] = await desk.refunds(payment)
    assert refund.status == "failed" and refund.razorpay_refund_id is None
    assert fake.subs[sub_id]["status"] == "active"  # nothing else was done
    shown = await desk.detail(payment)
    assert shown["left_paise"] == AMOUNT and shown["can_refund"]
    assert await desk.codes(payment) == ["refund_failed"]
    [audit] = await desk.audits(payment, "payment.refund_failed")
    assert text not in json.dumps(audit.details)

    await desk.ok(payment)  # the amount is free again
    assert [r.status for r in await desk.refunds(payment)] == ["failed", "processed"]
    assert await desk.codes(payment) == []


async def test_refused_because_of_a_refund_we_had_not_heard_of(desk, fake):
    _, _, _, payment = await desk.paid()
    fake.give_back(payment.razorpay_payment_id, 40000)  # dashboard; the webhook was lost
    error(await desk.post(payment), 409, "REFUND_REFUSED")
    shown = await desk.detail(payment)
    assert (shown["left_paise"], shown["refunded_paise"]) == (78000, 40000)
    await desk.ok(payment)
    assert fake.paid_out(payment.razorpay_payment_id) == AMOUNT


async def test_the_existing_calls_behave_as_before(fake):
    fake.fail = [("POST", "subscriptions")]
    with pytest.raises(razorpay.RazorpayUnavailable) as lost:
        await razorpay.create_subscription(plan_id="p", total_count=1, expire_by=1, notes={})
    assert lost.value.status == 500 and fake.of("POST", "subscriptions") == 1
    with pytest.raises(razorpay.RazorpayRejected) as refused:
        await razorpay.fetch_payment("pay_unknown")
    assert (str(refused.value), refused.value.status) == ("HTTP 400", 400)


# --- webhooks ------------------------------------------------------------------------------------


async def notify(desk, kind, refund):
    entity = {"id": refund["id"], "payment_id": refund["payment_id"]}
    assert (await desk.shop.webhook(kind, None, entity=entity)).status_code == 200


async def test_webhook_before_our_own_save(desk, fake, monkeypatch):
    _, _, _, payment = await desk.paid()
    real = razorpay.refund_payment

    async def webhook_first(*args, **kwargs):
        answer = await real(*args, **kwargs)
        await notify(desk, "refund.created", answer)
        await notify(desk, "refund.processed", answer)
        return {**answer, "status": "pending"}  # what Razorpay said to us is older

    monkeypatch.setattr(razorpay, "refund_payment", webhook_first)
    assert (await desk.ok(payment))["refund_status"] == "processed"
    [refund] = await desk.refunds(payment)
    assert refund.status == "processed" and refund.reason == "Asked by phone"
    assert len(await desk.audits(payment, "payment.refund_processed")) == 1


async def test_pending_then_processed_twice_and_out_of_order(desk, fake):
    _, _, _, payment = await desk.paid()
    fake.new_status = "pending"
    data = await desk.ok(payment)
    assert data["refund_status"] == "pending" and "working on it" in data["message"]
    [refund] = await desk.refunds(payment)
    assert refund.credit_note_number is None and refund.processed_at is None
    [remote] = fake.of_payment(payment.razorpay_payment_id)
    fake.finish(remote, "processed")
    for kind in ("refund.processed", "refund.created", "refund.processed"):
        await notify(desk, kind, remote)
    [done] = await desk.refunds(payment)
    assert done.status == "processed" and done.credit_note_number
    # An older reading arrives last.
    remote["status"] = "pending"
    await notify(desk, "refund.created", remote)
    [still] = await desk.refunds(payment)
    assert (still.status, still.credit_note_number, still.processed_at) == (
        "processed", done.credit_note_number, done.processed_at)
    # The audit row that was there before this lane is still written.
    assert len(await desk.audits(payment, "subscription.refund")) == 4


@pytest.mark.parametrize("by", ["webhook", "daily job"])
async def test_pending_then_failed_can_be_refunded_again(desk, shop, fake, by):
    _, _, _, payment = await desk.paid()
    fake.new_status = "pending"
    await desk.ok(payment)
    [remote] = fake.of_payment(payment.razorpay_payment_id)
    await notify(desk, "refund.created", remote)
    assert (await desk.payment(payment.razorpay_payment_id)).status == "refunded"
    fake.finish(remote, "failed")
    if by == "webhook":
        await notify(desk, "refund.failed", remote)
    else:
        await desk.daily_job()
    assert (await desk.payment(payment.razorpay_payment_id)).status == "captured"
    assert await desk.codes(payment) == ["refund_failed"]
    fake.new_status = "processed"
    await desk.ok(payment)
    assert await desk.codes(payment) == []


async def test_dashboard_refund(desk, shop, fake):
    clinic, _, sub_id, payment = await desk.paid()
    remote = fake.give_back(payment.razorpay_payment_id, 40000)
    await notify(desk, "refund.processed", remote)
    await notify(desk, "refund.created", remote)
    [refund] = await desk.refunds(payment)
    assert (refund.reason, refund.requested_by_operator_id, refund.razorpay_refund_id) == (
        "Refunded in the Razorpay dashboard", None, remote["id"])
    assert refund.clinic_id == clinic.id and refund.credit_note_number
    assert (await desk.detail(payment))["left_paise"] == 78000
    assert await desk.codes(payment) == []
    # The rest, also by hand: the auto-debit should not go on, and nobody chose that it does.
    await notify(desk, "refund.processed", fake.give_back(payment.razorpay_payment_id, 78000))
    assert await desk.codes(payment) == ["auto_debit_running"]


async def test_refund_of_an_unknown_payment(desk, shop, fake):
    count = await shop.count(SubscriptionRefund)
    fake.payments["pay_foreign"] = {"id": "pay_foreign", "amount": 5000, "status": "captured"}
    await notify(desk, "refund.processed", fake.give_back("pay_foreign", 5000))
    assert await shop.count(SubscriptionRefund) == count
    assert fake.of("GET", "pay_foreign/refunds") == 0


async def test_a_missing_refund_list_is_retried(desk, shop, fake):
    _, _, _, payment = await desk.paid()
    remote = fake.give_back(payment.razorpay_payment_id, 40000)
    fake.fail = [("GET", "/refunds")] * razorpay.GET_ATTEMPTS
    await notify(desk, "refund.processed", remote)
    assert not await desk.refunds(payment)
    assert not await desk.audits(payment, "subscription.refund")  # all or nothing
    await shop.webhook("refund.processed", None, event_id=None, entity={
        "id": remote["id"], "payment_id": remote["payment_id"]})
    assert len(await desk.refunds(payment)) == 1


async def test_two_refunds_at_razorpay_for_one_request_are_both_counted(desk, fake):
    _, _, _, payment = await desk.paid()
    await desk.ok(payment, amount_paise=10000)
    [ours] = await desk.refunds(payment)
    extra = fake.give_back(payment.razorpay_payment_id, 10000, notes={"av_refund_id": str(ours.id)})
    await notify(desk, "refund.processed", extra)
    assert (await desk.detail(payment))["refunded_paise"] == 20000


# --- money without a clinic -------------------------------------------------------------------------


async def taken_email(desk, shop, fake):
    """Paid for an email that got an account in the meantime."""
    plan = await shop.plan()
    session, form = await shop.checkout(plan)
    clinic, _ = await shop.clinic()
    async with AsyncSessionLocal() as db, db.begin():
        db.add(User(clinic_id=clinic.id, email=form["email"], password_hash="x",
                    role=UserRole.ADMIN, first_name="A", last_name="B"))
    payment_id = fake.pay(session.razorpay_subscription_id, amount=plan.total_paise)
    await settle(session.razorpay_subscription_id)
    row_ = await shop.session(session.id)
    assert (row_.status, row_.last_error) == ("paid_not_provisioned", "EMAIL_TAKEN")
    return session, form, await desk.payment(payment_id)


@pytest.mark.parametrize("by", ["console", "dashboard"])
async def test_email_taken(desk, shop, fake, by):
    session, form, payment = await taken_email(desk, shop, fake)
    shown = await desk.detail(payment, desk.support)
    assert shown["clinic_name"] is None and shown["email"] == f"{form['email'][0]}***@example.com"
    assert form["email"] not in json.dumps(shown) and form["phone"] not in json.dumps(shown)
    assert "9876543210" not in json.dumps(shown) and "already has" in shown["attention"][0]["text"]
    assert await desk.codes(payment) == ["not_opened"]
    if by == "console":
        data = await desk.ok(payment, close_tools=True)
        assert (data["auto_debit"], data["tools"]["state"]) == ("stopped", "nothing_to_close")
    else:
        await notify(desk, "refund.processed",
                     fake.give_back(payment.razorpay_payment_id, payment.amount_paise))
    closed = await shop.session(session.id)
    assert (closed.status, closed.last_error) == ("expired", "REFUNDED")
    assert fake.subs[session.razorpay_subscription_id]["status"] == "cancelled"
    [refund] = await desk.refunds(payment)
    assert refund.clinic_id is None and refund.credit_note_number is None  # no invoice
    assert await desk.codes(payment) == []


async def test_a_wrong_amount(desk, shop, fake):
    plan = await shop.plan()
    session, _ = await shop.checkout(plan)
    sub_id = session.razorpay_subscription_id
    payment_id = fake.pay(sub_id, amount=50000)
    await settle(sub_id)
    payment = await desk.payment(payment_id)
    assert await desk.codes(payment) == ["amount_mismatch"]
    fake.fail = [("POST", "/cancel")]
    assert (await desk.ok(payment))["auto_debit"] == "still_running"
    assert await desk.codes(payment) == ["auto_debit_running"]
    response = await shop.client.post(
        f"{URL}/{payment.id}/stop-auto-debit", headers=desk.owner, json={"reason": "Again"})
    assert response.json()["data"]["auto_debit"] == "stopped"
    assert fake.subs[sub_id]["status"] == "cancelled" and await desk.codes(payment) == []


async def test_a_wrong_renewal_does_not_mark_the_good_payment(desk, fake):
    _, _, sub_id, payment = await desk.paid(days_ago=30)
    wrong = fake.pay(sub_id, amount=500)
    await settle(sub_id)
    assert await desk.codes(payment) == []
    assert await desk.codes(await desk.payment(wrong)) == ["amount_mismatch"]


# --- the auto-debit --------------------------------------------------------------------------------


async def test_stop_fails_and_is_tried_again(desk, shop, fake):
    clinic, headers, sub_id, payment = await desk.paid()
    fake.fail = [("POST", "/cancel")]
    data = await desk.ok(payment)
    assert (data["refund_status"], data["auto_debit"]) == ("processed", "still_running")
    assert "auto-debit still runs" in data["message"]
    assert (await desk.detail(payment))["auto_debit_runs"]
    assert await desk.codes(payment) == ["auto_debit_running"]
    assert len(await desk.audits(payment, "payment.auto_debit_still_running")) == 1

    stop = f"{URL}/{payment.id}/stop-auto-debit"
    assert (await shop.client.post(stop, headers=desk.support, json={"reason": "x"})
            ).status_code == 403
    assert (await shop.client.post(stop, headers=desk.owner, json={})).status_code == 422
    for expected in ("stopped", "already_stopped"):
        response = await shop.client.post(stop, headers=desk.other, json={"reason": "Again"})
        assert response.json()["data"]["auto_debit"] == expected
    assert await desk.codes(payment) == [] and fake.subs[sub_id]["status"] == "cancelled"
    [audit] = await desk.audits(payment, "payment.auto_debit_stopped")
    assert str(audit.operator_id) == desk.other["x-id"]

    # In the clinic's log it is nobody of the clinic, also after their own cancel.
    await cancel(shop, headers, sub_id)
    [entry] = await shop.rows(
        AuditLog, AuditLog.clinic_id == clinic.id, AuditLog.action == "subscription_cancel")
    assert entry.user_id is None and entry.details["reason"] == "stopped by AV support"
    assert len(fake.sent) == 1


async def test_a_debit_around_the_stop_is_recorded(desk, shop, fake):
    clinic, _, sub_id, payment = await desk.paid(days_ago=30)
    fake.pay(sub_id, amount=AMOUNT)  # the renewal; no webhook has told us
    await desk.ok(payment)
    assert await shop.count(
        SubscriptionPayment, SubscriptionPayment.clinic_id == clinic.id) == 2


# --- closing the tools --------------------------------------------------------------------------------


async def state_of(shop, clinic) -> dict:
    return {k: v.status.value for k, v in (await shop.products(clinic.id)).items()}


async def test_close_tools_exercise_library_pair(desk, shop, fake):
    clinic, _, sub_id, payment = await desk.paid(EL)
    data = await desk.ok(payment, close_tools=True)
    assert data["tools"]["state"] == "closed" and len(data["tools"]["closed"]) == 2
    assert await state_of(shop, clinic) == {EL: "disabled", RX: "disabled"}
    [audit] = await desk.audits(payment, "payment.tools_closed")
    assert str(audit.operator_id) == desk.owner["x-id"]
    assert audit.details["amount_paise"] == total(EL) and audit.reason == "Asked by phone"
    await settle(sub_id)  # a later webhook does not open them again
    assert await state_of(shop, clinic) == {EL: "disabled", RX: "disabled"}


async def test_close_tools_leaves_what_another_subscription_pays(desk, shop, fake):
    clinic, headers, _, first = await desk.paid(EL, POSTURE)
    second_plan = await shop.plan((POSTURE, CRM))
    response = await shop.buy(second_plan, headers)
    second_sub = response.json()["data"]["razorpay_subscription_id"]
    second = fake.pay(second_sub, amount=second_plan.total_paise)
    await settle(second_sub)
    data = await desk.ok(first, close_tools=True)
    assert [t["why"] for t in data["tools"]["left_open"]] == ["other_subscription"]
    assert await state_of(shop, clinic) == {
        EL: "disabled", RX: "disabled", POSTURE: "enabled", CRM: "enabled"}
    # The first one is given back, so it covers nothing any more.
    await desk.ok(await desk.payment(second), close_tools=True)
    assert set((await state_of(shop, clinic)).values()) == {"disabled"}


async def test_close_tools_leaves_free_access_and_what_support_changed(desk, shop, fake):
    clinic, headers = await shop.clinic()
    await shop.entitle(clinic.id, POSTURE)  # free, no end: the purchase does not replace it
    plan = await shop.plan((POSTURE, EL, RX))
    sub_id = (await shop.buy(plan, headers)).json()["data"]["razorpay_subscription_id"]
    payment_id = fake.pay(sub_id, amount=plan.total_paise)
    await settle(sub_id)
    rx = (await shop.products(clinic.id))[RX]
    await shop.change(WorkspaceProduct, rx.id, source="direct")  # saved in the Control Center
    data = await desk.ok(await desk.payment(payment_id), close_tools=True)
    assert await state_of(shop, clinic) == {POSTURE: "enabled", EL: "disabled", RX: "enabled"}
    left = data["tools"]["left_open"]
    assert [t["why"] for t in left] == ["given_by_support"] * 2
    assert all(t["name"] in data["message"] for t in left)


async def test_tools_of_another_clinic_are_not_touched(desk, shop, fake):
    other, *_ = await desk.paid()
    _, _, _, payment = await desk.paid()
    await desk.ok(payment, close_tools=True)
    assert await state_of(shop, other) == {POSTURE: "enabled"}


# --- credit notes -----------------------------------------------------------------------------------------


async def test_credit_note_numbers_under_parallel_refunds(desk, shop, fake):
    payments = [(await desk.paid())[3] for _ in range(4)]
    await asyncio.gather(*(desk.ok(p, left=AMOUNT) for p in payments))
    numbers = sorted([(await desk.refunds(p))[0].credit_note_number for p in payments])
    year = refunds.financial_year()
    first = int(numbers[0][-6:])
    assert numbers == [f"AVC-{year}-{first + i:06d}" for i in range(4)]
    assert await shop.count(
        SubscriptionInvoice, SubscriptionInvoice.payment_id.in_([p.id for p in payments])) == 4
    # A refund that fails takes no number, so the series has no gap.
    fake.script = ["refuse:no"]
    extra = (await desk.paid())[3]
    await desk.post(extra)
    await desk.ok(extra)
    assert (await desk.refunds(extra))[1].credit_note_number == f"AVC-{year}-{first + 4:06d}"


async def test_refund_and_settle_do_not_block_each_other(desk, fake):
    """Opposite sides of the same clinic and payment, many times."""
    _, _, sub_id, payment = await desk.paid()
    for _ in range(4):
        left = (await desk.detail(payment))["left_paise"]
        remote = fake.give_back(payment.razorpay_payment_id, 100)
        answers = await asyncio.wait_for(asyncio.gather(
            desk.post(payment, left=left, amount_paise=100), settle(sub_id),
            notify(desk, "refund.processed", remote), settle(sub_id)), 30)
        assert answers[0].status_code in (200, 409)
    await notify(desk, "refund.processed", remote)
    assert (await desk.detail(payment))["refunded_paise"] == fake.paid_out(
        payment.razorpay_payment_id)


# --- buying again ---------------------------------------------------------------------------------------------


async def test_buying_again_after_a_full_refund(desk, shop, fake):
    clinic, headers, _, payment = await desk.paid()
    await desk.ok(payment)
    error(await buy(shop, headers, POSTURE), 409, "ALREADY_ACTIVE")  # still open: today's rule
    clinic, headers, _, payment = await desk.paid()
    await desk.ok(payment, close_tools=True)
    sub_id, again = await desk.buys(headers, POSTURE, days_ago=0)
    assert await state_of(shop, clinic) == {POSTURE: "enabled"}
    assert (await desk.detail(again))["status"] == "paid"


async def test_free_days_after_a_full_refund_can_be_bought_over(desk, shop, fake):
    """Support saved short free access: only the paid-ahead rule was in the way."""
    clinic, headers, _, payment = await desk.paid()
    await desk.ok(payment, amount_paise=1000, stop_subscription=True)
    product = (await shop.products(clinic.id))[POSTURE]
    await shop.change(WorkspaceProduct, product.id, source="direct",
                      valid_until=datetime.now(timezone.utc) + timedelta(days=12))
    error(await buy(shop, headers, POSTURE), 409, "ALREADY_ACTIVE")  # partly refunded: paid days
    await desk.ok(payment)
    assert (await buy(shop, headers, POSTURE)).status_code == 201


async def test_only_the_latest_payment_counts(desk, shop, fake):
    clinic, headers, sub_id, first = await desk.paid(days_ago=31)
    fake.pay(sub_id, amount=AMOUNT, start=int(time.time()) - DAY)
    await settle(sub_id)
    await desk.ok(first)  # last month's money; this month is still paid for
    product = (await shop.products(clinic.id))[POSTURE]
    await shop.change(WorkspaceProduct, product.id, source="direct",
                      valid_until=datetime.now(timezone.utc) + timedelta(days=12))
    error(await buy(shop, headers, POSTURE), 409, "ALREADY_ACTIVE")


# --- roles, payments off, list ------------------------------------------------------------------------------------


async def test_support_reads_and_changes_nothing(desk, shop, fake):
    clinic, headers, _, payment = await desk.paid()
    assert (await desk.detail(payment, desk.support))["amount_paise"] == AMOUNT
    assert (await desk.list(desk.support))["meta"]["total"] >= 1
    error(await desk.post(payment, headers=desk.support), 403, "FORBIDDEN")
    for bad in (headers, {}):  # a clinic admin, and nobody
        assert (await shop.client.get(URL, headers=bad)).status_code == 401
    assert not fake.sent


async def test_payments_off(desk, shop, fake, env):
    _, _, _, payment = await desk.paid()
    env(SUBSCRIPTIONS_ENABLED="false")
    assert (await desk.detail(payment))["can_refund"]
    assert (await desk.list())["meta"]["total"] >= 1
    error(await desk.post(payment, left=AMOUNT), 503, "PAYMENTS_NOT_AVAILABLE")
    error(await desk.post(payment, left=AMOUNT, headers=desk.support), 403, "FORBIDDEN")
    response = await shop.client.post(
        f"{URL}/{payment.id}/stop-auto-debit", headers=desk.owner, json={"reason": "x"})
    error(response, 503, "PAYMENTS_NOT_AVAILABLE")
    assert not await desk.refunds(payment) and not fake.sent


async def test_list_filters_and_pages(desk, shop, fake):
    clinic, _, _, payment = await desk.paid()
    other, _, _, back = await desk.paid()
    await desk.ok(back)
    listed = await desk.list(page_size=2)
    assert listed["meta"]["page_size"] == 2 and listed["meta"]["total"] >= 2
    dates = [datetime.fromisoformat(p["date"]) for p in (await desk.list(page_size=100))["data"]]
    assert dates == sorted(dates, reverse=True)
    [found] = (await desk.list(clinic=clinic.name.upper()))["data"]
    assert found["id"] == str(payment.id) and found["clinic_name"] == clinic.name
    assert found["invoice_number"].startswith("AVS-") and found["status"] == "paid"
    assert found["razorpay_payment_id"] == payment.razorpay_payment_id and found["plan_name"]
    assert (await desk.list(clinic="100%_"))["meta"]["total"] == 0
    assert (await desk.list(clinic_id=str(other.id), status="refunded"))["meta"]["total"] == 1
    assert (await desk.list(clinic_id=str(other.id), status="paid"))["meta"]["total"] == 0
    assert (await shop.client.get(URL, headers=desk.owner, params={"status": "odd"})
            ).status_code == 422


async def test_other_reasons_for_attention(desk, shop, fake):
    _, _, _, payment = await desk.paid()
    await shop.webhook("payment.dispute.created", None, entity={"id": payment.razorpay_payment_id})
    assert await desk.codes(payment) == ["disputed"]

    _, _, _, payment = await desk.paid()
    fake.new_status = "pending"
    data = await desk.ok(payment, amount_paise=1000)
    assert await desk.codes(payment) == []
    await desk.age(SubscriptionRefund, data["refund_id"], days=1, minutes=1)
    assert await desk.codes(payment) == ["refund_open"]

    fake.new_status = "processed"
    _, _, _, payment = await desk.paid()
    async with AsyncSessionLocal() as db, db.begin():
        await db.refresh(payment := await db.get(SubscriptionPayment, payment.id))
        await note_charge(db, payment)
    assert await desk.codes(payment) == ["charged_after_replacement"]
    await desk.ok(payment)
    assert await desk.codes(payment) == []


async def test_paid_without_a_period(desk, shop, fake):
    plan = await shop.plan()
    session, _ = await shop.checkout(plan)
    sub_id = session.razorpay_subscription_id
    payment_id = fake.pay(sub_id, amount=plan.total_paise, status="authenticated")
    fake.invoices[fake.payments[payment_id]["invoice_id"]].pop("billing_end")
    await settle(sub_id)
    payment = await desk.payment(payment_id)
    assert await desk.codes(payment) == ["not_opened"]
    assert "period" in (await desk.detail(payment))["attention"][0]["text"]
    await desk.ok(payment)
    assert (await shop.rows(CheckoutSession, CheckoutSession.id == session.id))[0].last_error == (
        checkout.REFUNDED)
    assert await shop.count(
        Subscription, Subscription.razorpay_subscription_id == sub_id) == 0
