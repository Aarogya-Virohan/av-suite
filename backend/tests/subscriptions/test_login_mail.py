"""Lane MAIL-b: sign-in details by mail after a purchase, retries and "Send again"."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, func, update

from app.core.config import settings
from app.core.database import AsyncSessionLocal, get_db
from app.core.security import verify_password
from app.main import app
from app.models.audit import AuditLog
from app.models.clinic import Clinic
from app.models.marketplace_store import LoginInvite
from app.models.platform import PlatformAuditLog
from app.models.subscription import (
    CheckoutSession,
    SubscriptionInvoice,
    SubscriptionPayment,
    WebhookEvent,
)
from app.models.user import User
from app.models.user_security import PasswordResetToken
from app.scripts import daily_jobs
from app.services import login_invites, password_reset
from app.services.mail.provider import MailSendError
from app.services.mail.settings import MailConfig
from app.services.platform_rate_limit import clear_all_limits
from app.services.subscriptions import webhooks
from app.services.subscriptions.settle import settle
from tests.subscriptions.conftest import API

AUTH = f"{settings.API_V1_PREFIX}/auth"
OWN = "Own-Sunrise-43"
REAL_MAY_SEND_TO = MailConfig.may_send_to


def refused() -> MailSendError:
    return MailSendError("HTTP 422", retry=False)


@pytest.fixture
async def client(client):
    app.dependency_overrides.pop(get_db, None)  # the real one: a session per request
    yield client


@pytest.fixture(autouse=True)
async def no_old_invites(client):
    """Other tests leave invites; the retries here must find only their own."""
    async with AsyncSessionLocal() as db, db.begin():
        await db.execute(delete(LoginInvite))


async def pay(shop, fake, **extra):
    """(session, form) of a paid new-clinic checkout, not settled yet."""
    plan = await shop.plan()
    session, form = await shop.checkout(plan, **extra)
    form["payment_id"] = fake.pay(session.razorpay_subscription_id, amount=plan.total_paise)
    return session, form


async def bought(shop, fake):
    """(session, form, user) after the payment was settled."""
    session, form = await pay(shop, fake)
    await settle(session.razorpay_subscription_id)
    return await shop.session(session.id), form, await owner(shop, form)


async def owner(shop, form) -> User:
    [user] = await shop.rows(User, User.email == form["email"])
    return user


async def invite(shop, user) -> LoginInvite | None:
    rows = await shop.rows(LoginInvite, LoginInvite.user_id == user.id)
    return rows[0] if rows else None


async def age(user, *, minutes: float = 0, **values) -> None:
    """Make the last change of the invite `minutes` older."""
    async with AsyncSessionLocal() as db, db.begin():
        await db.execute(
            update(LoginInvite)
            .where(LoginInvite.user_id == user.id)
            .values(updated_at=func.now() - timedelta(minutes=minutes), **values)
        )


async def login(client, email, password):
    return await client.post(f"{AUTH}/login", json={"email": email, "password": password})


async def choose_own(client, email, temporary) -> None:
    first = await login(client, email, temporary)
    assert first.status_code == 200, first.text
    assert first.json()["data"]["must_change_password"] is True
    headers = {"Authorization": f"Bearer {first.json()['data']['access_token']}"}
    assert (await client.get(f"{API}/mine", headers=headers)).status_code == 403
    changed = await client.post(
        f"{AUTH}/change-password", headers=headers,
        json={"current_password": temporary, "new_password": OWN},
    )
    assert changed.status_code == 200, changed.text


async def not_sent_rows(shop, user) -> list[PlatformAuditLog]:
    return await shop.rows(
        PlatformAuditLog,
        PlatformAuditLog.action == "login_mail.not_sent",
        PlatformAuditLog.target_id == str(user.id),
    )


def refusal(response, status, code) -> str:
    assert response.status_code == status, response.text
    assert response.json()["meta"]["error"]["code"] == code
    return response.json()["meta"]["error"]["message"]


# --- checkout -----------------------------------------------------------------


async def test_the_full_way(shop, fake, client, outbox):
    session, form = await pay(shop, fake)
    answer = (await shop.confirm(session, form["payment_id"])).json()["data"]
    assert answer["status"] == "ready"
    assert answer["login_mail"] == {"email": "p***@example.com", "state": "sent"}

    [mail] = outbox.to(form["email"])
    temporary = outbox.password(form["email"])
    assert mail.subject == "Your AV Suite sign-in details"
    for words in ("received your payment", f"Sign-in email: {form['email']}", "72 hours",
                  "choose your own password", "https://hub.physio-mail.in/crm/login",
                  "use the newest one", 'use "Forgot password?" on the sign-in page'):
        assert words in mail.text
    assert "\u2014" not in mail.text and "\u2013" not in mail.text and temporary in mail.html

    user = await owner(shop, form)
    row = await invite(shop, user)
    assert (row.attempts, row.last_error) == (1, None) and row.sent_at is not None
    assert timedelta(hours=71.9) < row.expires_at - datetime.now(timezone.utc) <= timedelta(hours=72)
    assert outbox.keys == [f"login-details/{user.id}/1"]

    await choose_own(client, form["email"], temporary)
    assert await invite(shop, user) is None
    assert (await login(client, form["email"], temporary)).status_code == 401
    own = await login(client, form["email"], OWN)
    assert own.status_code == 200 and own.json()["data"]["must_change_password"] is False
    status = (await client.get(f"{API}/public/checkout/{session.id}")).json()["data"]
    assert status["login_mail"]["state"] == "done"


async def test_a_password_from_an_old_client_is_ignored(shop, fake, client, caplog):
    caplog.set_level(logging.DEBUG, logger="app")
    typed = "Old-Client-Pass-42"
    session, form = await pay(shop, fake, password=typed)
    assert session.password_hash is None
    await settle(session.razorpay_subscription_id)
    assert (await login(client, form["email"], typed)).status_code == 401
    assert typed not in caplog.text
    # Not repeated either when something else in the body is wrong.
    body = shop.form(await shop.plan(), password=typed)
    for change in ({"pincode": "x"}, {"city": None}):
        response = await client.post(f"{API}/public/checkout", json={**body, **change})
        assert response.status_code == 422 and typed not in response.text
    body.pop("city")
    response = await client.post(f"{API}/public/checkout", json=body)
    assert response.status_code == 422 and typed not in response.text


@pytest.mark.parametrize("why", ["mail off", "address not on the test list"])
async def test_no_new_account_without_mail(shop, fake, outbox, monkeypatch, why):
    plan = await shop.plan()
    if why == "mail off":
        outbox.switch(False)
    else:
        monkeypatch.setattr(MailConfig, "may_send_to", REAL_MAY_SEND_TO)
        outbox.switch(True, MAIL_TEST_RECIPIENTS="somebody@example.com")
    form = shop.form(plan)
    response = await shop.client.post(f"{API}/public/checkout", json=form)
    assert refusal(response, 503, "SIGN_UP_NOT_AVAILABLE") == (
        "New accounts cannot be opened right now. Please try again later or contact AV support."
    )
    assert await shop.count(CheckoutSession, CheckoutSession.owner_email == form["email"]) == 0
    assert not fake.calls

    _, headers = await shop.clinic()  # an existing clinic does not need mail
    assert (await shop.buy(plan, headers)).status_code == 201
    if why != "mail off":
        response = await shop.client.post(
            f"{API}/public/checkout", json={**form, "email": "Somebody@Example.com"})
        assert response.status_code == 201, response.text


async def test_money_already_received_is_answered_before_mail_off(shop, fake, outbox):
    _, form = await pay(shop, fake)
    outbox.switch(False)
    form.pop("payment_id")
    refusal(await shop.client.post(f"{API}/public/checkout", json=form), 409, "PAYMENT_RECEIVED")
    [note] = await not_sent_rows(shop, await owner(shop, form))
    assert note.details == {"reason": "MAIL_OFF"}


# --- after the payment --------------------------------------------------------


async def test_a_mail_failure_changes_nothing_of_the_purchase(shop, fake, client, outbox):
    session, form = await pay(shop, fake)
    outbox.break_next(refused())
    answer = (await shop.confirm(session, form["payment_id"])).json()["data"]
    assert answer["status"] == "ready" and answer["login_mail"]["state"] == "not_sent"
    done = await shop.session(session.id)
    assert done.status == "provisioned" and await shop.products(done.clinic_id)
    assert await shop.count(SubscriptionInvoice, SubscriptionInvoice.clinic_id == done.clinic_id) == 1

    user = await owner(shop, form)
    row = await invite(shop, user)
    assert (row.attempts, row.last_error, row.sent_at) == (1, "NOT_SENT", None)
    [note] = await not_sent_rows(shop, user)
    assert note.clinic_id == done.clinic_id and note.details == {"reason": "NOT_SENT"}
    assert form["email"] not in json.dumps([note.target_id, note.reason, note.details])

    # The second failure writes no second audit row.
    await age(user, minutes=3)
    outbox.break_next(refused())
    assert await login_invites.send_unsent() == {"unsent": 1, "sent": 0, "not_sent": 1}
    assert len(await not_sent_rows(shop, user)) == 1
    hash_before = (await owner(shop, form)).password_hash

    await age(user, minutes=3)
    assert await login_invites.send_unsent() == {"unsent": 1, "sent": 1, "not_sent": 0}
    after = await owner(shop, form)
    assert after.password_hash != hash_before and after.token_version == 3
    assert outbox.keys == [f"login-details/{user.id}/{n}" for n in (1, 2, 3)]
    await choose_own(client, form["email"], outbox.password(form["email"]))


@pytest.mark.parametrize("where", ["_message", "get_password_hash_async", "end_reset_links"])
async def test_a_crash_in_the_mail_code_never_reaches_the_payment(shop, fake, monkeypatch, where, caplog):
    session, form = await pay(shop, fake)

    def boom(*args, **kwargs):
        raise RuntimeError(form["email"])

    monkeypatch.setattr(login_invites, where, boom)
    result = await settle(session.razorpay_subscription_id)
    assert (result.status, result.applied) == ("provisioned", 1)
    assert "RuntimeError" in caplog.text
    app_logs = [r.getMessage() for r in caplog.records if r.name.startswith("app")]
    assert form["email"] not in "\n".join(app_logs)


async def test_mail_goes_off_between_checkout_and_payment(shop, fake, client, outbox):
    session, form = await pay(shop, fake)
    outbox.switch(False)
    answer = (await shop.confirm(session, form["payment_id"])).json()["data"]
    assert answer["status"] == "ready" and answer["login_mail"]["state"] == "not_sent"
    user = await owner(shop, form)
    row = await invite(shop, user)
    assert (row.attempts, row.last_error, user.token_version) == (0, "MAIL_OFF", 0)
    assert len(await not_sent_rows(shop, user)) == 1

    await age(user, minutes=3)
    before = (await invite(shop, user)).updated_at
    assert await login_invites.send_unsent() == {"unsent": 1, "sent": 0, "not_sent": 0}
    assert (await invite(shop, user)).updated_at == before  # nothing changed

    outbox.switch(True)
    assert (await login_invites.send_unsent())["sent"] == 1
    await choose_own(client, form["email"], outbox.password(form["email"]))


async def test_a_process_that_stops_in_the_middle(shop, fake, client, outbox, monkeypatch):
    session, form = await pay(shop, fake)

    async def killed(*args, **kwargs):
        raise asyncio.CancelledError

    with monkeypatch.context() as patch:
        patch.setattr(login_invites, "send_mail", killed)
        with pytest.raises(asyncio.CancelledError):
            await settle(session.razorpay_subscription_id)
    assert (await shop.session(session.id)).status == "provisioned"
    user = await owner(shop, form)
    row = await invite(shop, user)
    assert (row.attempts, row.last_error, row.sent_at) == (1, "SENDING", None)
    assert (await login_invites.look(user.id)).state == "sending"
    assert await login_invites.send_unsent() == {"unsent": 0, "sent": 0, "not_sent": 0}  # too early

    await age(user, minutes=3)
    assert (await login_invites.look(user.id)).state == "not_sent"
    assert (await login_invites.send_unsent())["sent"] == 1
    await choose_own(client, form["email"], outbox.password(form["email"]))


async def test_a_process_that_stops_before_the_first_mail(shop, fake, outbox, monkeypatch):
    session, form = await pay(shop, fake)
    with monkeypatch.context() as patch:
        async def nothing(user_id):
            return "not_sent"

        patch.setattr(login_invites, "deliver", nothing)
        await settle(session.razorpay_subscription_id)
    user = await owner(shop, form)
    assert (await login_invites.look(user.id)).state == "sending"
    await age(user, minutes=3)
    assert (await login_invites.send_unsent())["sent"] == 1
    assert len(outbox.to(form["email"])) == 1


async def test_confirm_and_webhook_together_send_one_mail(shop, fake, outbox):
    session, form = await pay(shop, fake)
    sub_id = session.razorpay_subscription_id
    confirm, hook, _ = await asyncio.gather(
        shop.confirm(session, form["payment_id"]), shop.webhook("subscription.charged", sub_id), settle(sub_id)
    )
    assert confirm.status_code == 200 and hook.status_code == 200
    done = await shop.session(session.id)
    assert await shop.count(Clinic, Clinic.name == form["clinic_name"]) == 1
    assert await shop.count(SubscriptionPayment, SubscriptionPayment.clinic_id == done.clinic_id) == 1
    assert len(outbox.to(form["email"])) == 1
    user = await owner(shop, form)
    assert verify_password(outbox.password(form["email"]), user.password_hash)


async def test_a_password_chosen_while_the_mail_is_on_its_way_stays(shop, fake, client, outbox, monkeypatch):
    """The late end of a send must not bring the invite or an old state back."""
    session, form = await pay(shop, fake)

    async def slow(message, *, idempotency_key):
        temporary = re.search(r"Temporary password: (\S+)", message.text).group(1)
        await choose_own(client, form["email"], temporary)
        return False

    monkeypatch.setattr(login_invites, "send_mail", slow)
    await settle(session.razorpay_subscription_id)
    user = await owner(shop, form)
    assert await invite(shop, user) is None and user.must_change_password is False
    assert await not_sent_rows(shop, user) == []
    assert await login_invites.deliver(user.id) == "done"
    assert (await login(client, form["email"], OWN)).status_code == 200


async def test_a_new_mail_ends_reset_links_but_keeps_the_limit(shop, fake, outbox):
    _, form, user = await bought(shop, fake)
    async with AsyncSessionLocal() as db, db.begin():
        db.add(PasswordResetToken(
            user_id=user.id, token_hash=user.id.hex * 2,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=30)))
    await age(user, minutes=2)
    assert await login_invites.deliver(user.id) == "sent"
    [link] = await shop.rows(PasswordResetToken, PasswordResetToken.user_id == user.id)
    assert link.used_at is not None and await invite(shop, user) is not None


async def test_after_72_hours_forgot_password_works(shop, fake, client, outbox, monkeypatch):
    monkeypatch.setattr(password_reset, "AFTER_ANSWER_SECONDS", 0)
    _, form, user = await bought(shop, fake)
    temporary = outbox.password(form["email"])
    await age(user, expires_at=datetime.now(timezone.utc) + timedelta(minutes=1))
    assert (await login(client, form["email"], temporary)).status_code == 200
    await age(user, expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))
    late = await login(client, form["email"], temporary)
    assert late.status_code == 400 and late.json()["detail"]["code"] == "TEMP_PASSWORD_EXPIRED"

    await client.post(f"{AUTH}/password-reset/request", json={"email": form["email"]})
    token = re.search(r"#token=([\w-]+)", outbox.to(form["email"])[-1].text).group(1)
    confirmed = await client.post(
        f"{AUTH}/password-reset/confirm", json={"token": token, "new_password": OWN})
    assert confirmed.status_code == 200, confirmed.text
    again = await login(client, form["email"], OWN)
    assert again.status_code == 200 and again.json()["data"]["must_change_password"] is False


async def test_nothing_private_is_kept_or_logged(shop, fake, client, outbox, caplog):
    caplog.set_level(logging.DEBUG, logger="app")
    caplog.set_level(logging.DEBUG, logger="httpx")
    session, form = await pay(shop, fake)
    outbox.break_next(refused())
    answers = [(await shop.confirm(session, form["payment_id"])).text]
    user = await owner(shop, form)
    await age(user, minutes=3)
    answers.append((await client.post(f"{API}/public/checkout/{session.id}/send-login")).text)
    answers.append((await client.get(f"{API}/public/checkout/{session.id}")).text)
    temporary = outbox.password(form["email"])

    logged = "\n".join(
        caplog.handler.format(r) for r in caplog.records if not r.name.startswith("sqlalchemy"))
    assert "Mail not sent" in logged
    for text in (logged, *answers):
        for secret in (temporary, form["email"], form["phone"], "re_test_value"):
            assert secret not in text
    done = await shop.session(session.id)
    audits = [
        (r.details, r.reason) for r in await shop.rows(PlatformAuditLog, PlatformAuditLog.clinic_id == done.clinic_id)
    ] + [(r.details,) for r in await shop.rows(AuditLog, AuditLog.clinic_id == done.clinic_id)]
    row = await invite(shop, user)
    kept = json.dumps(audits, default=str) + str(row.last_error)
    assert temporary not in kept and form["email"] not in kept


# --- retries ------------------------------------------------------------------


async def unsent(shop, fake, outbox):
    session, form = await pay(shop, fake)
    outbox.break_next(refused())
    await settle(session.razorpay_subscription_id)
    user = await owner(shop, form)
    await age(user, minutes=3)
    return form, user


async def test_a_webhook_delivery_sends_at_most_three(shop, fake, outbox):
    waiting = [await unsent(shop, fake, outbox) for _ in range(4)]
    await webhooks.process_delivery(None)
    assert sum(len(outbox.to(form["email"])) for form, _ in waiting) == 3
    await webhooks.process_delivery(None)
    assert all(len(outbox.to(form["email"])) == 1 for form, _ in waiting)


async def test_a_mail_problem_does_not_touch_the_webhook_event(shop, fake, outbox, monkeypatch):
    async def boom(*args, **kwargs):
        raise RuntimeError("x")

    monkeypatch.setattr(login_invites, "send_unsent", boom)
    session, _ = await pay(shop, fake)
    response = await shop.webhook(
        "subscription.charged", session.razorpay_subscription_id, event_id=f"evt_{session.id.hex}")
    assert response.status_code == 200
    [event] = await shop.rows(WebhookEvent, WebhookEvent.event_id == f"evt_{session.id.hex}")
    assert event.processed_at is not None and event.last_error is None


async def test_who_is_not_retried(shop, fake, outbox):
    cases = [await unsent(shop, fake, outbox) for _ in range(5)]
    (_, five), (_, off), (_, own), (_, young), (_, sent) = cases
    await age(five, minutes=3, attempts=5)
    await shop.change(User, off.id, is_active=False)
    await shop.change(User, own.id, must_change_password=False)
    await age(young, minutes=1.5)
    await age(sent, minutes=3, sent_at=datetime.now(timezone.utc))
    assert await login_invites.send_unsent() == {"unsent": 0, "sent": 0, "not_sent": 0}
    assert await login_invites.deliver(off.id) == "done"
    assert not any(outbox.to(form["email"]) for form, _ in cases)


def job() -> daily_jobs.Job:
    [found] = [j for j in daily_jobs.JOBS if j.name == "login_details_mail"]
    return found


async def test_the_daily_job(shop, fake, outbox, env):
    form, user = await unsent(shop, fake, outbox)
    env(SUBSCRIPTIONS_ENABLED="false")  # it does not depend on payments
    outcome = await job().run(False)
    assert outcome.counts["unsent"] == 1 and outcome.failed == 0 and not outbox.to(form["email"])

    outbox.switch(False)
    outcome = await job().run(True)
    assert outcome.failed == 0 and (await invite(shop, user)).attempts == 1

    outbox.switch(True)
    outbox.break_next(refused())
    assert (await job().run(True)).failed == 1
    await age(user, minutes=3)
    outcome = await job().run(True)
    assert (outcome.counts["sent"], outcome.failed) == (1, 0) and len(outbox.to(form["email"])) == 1


# --- "Send again" -------------------------------------------------------------


async def again(shop, session):
    return await shop.client.post(f"{API}/public/checkout/{session.id}/send-login")


async def test_send_again_replaces_the_password(shop, fake, client, outbox):
    session, form, user = await bought(shop, fake)
    old = outbox.password(form["email"])
    # Within a minute nothing new goes out.
    first = await again(shop, session)
    assert first.status_code == 200, first.text
    assert first.json()["data"] == {"login_mail": {"email": "p***@example.com", "state": "sent"}}
    assert len(outbox.to(form["email"])) == 1

    await age(user, minutes=1.1)
    second = await again(shop, session)
    assert second.json()["data"]["login_mail"]["state"] == "sent"
    assert len(outbox.to(form["email"])) == 2
    new = outbox.password(form["email"])
    assert new != old and (await login(client, form["email"], old)).status_code == 401
    await choose_own(client, form["email"], new)


async def test_send_again_twice_at_once_sends_one_mail(shop, fake, outbox):
    session, form, user = await bought(shop, fake)
    await age(user, minutes=1.1)
    answers = await asyncio.gather(again(shop, session), again(shop, session))
    assert [a.status_code for a in answers] == [200, 200]
    assert {a.json()["data"]["login_mail"]["state"] for a in answers} <= {"sent", "sending"}
    assert len(outbox.to(form["email"])) == 2  # the first one and one new
    assert verify_password(outbox.password(form["email"]), (await owner(shop, form)).password_hash)


async def test_send_again_takes_no_address(shop, fake, outbox):
    session, form, user = await bought(shop, fake)
    await age(user, minutes=1.1)
    response = await shop.client.post(
        f"{API}/public/checkout/{session.id}/send-login", json={"email": "thief@example.com"})
    assert response.status_code == 200
    assert not outbox.to("thief@example.com") and len(outbox.to(form["email"])) == 2


async def test_send_again_refusals(shop, fake, client, outbox):
    plan = await shop.plan()
    unpaid, _ = await shop.checkout(plan)
    refusal(await again(shop, unpaid), 409, "CHECKOUT_NOT_READY")

    session, form, user = await bought(shop, fake)
    await age(user, minutes=1.1)
    outbox.switch(False)
    hash_before = (await owner(shop, form)).password_hash
    refusal(await again(shop, session), 503, "LOGIN_MAIL_NOT_AVAILABLE")
    outbox.switch(True)
    assert (await owner(shop, form)).password_hash == hash_before

    await clear_all_limits()
    await age(user, minutes=1.1, attempts=9)
    assert (await again(shop, session)).status_code == 200
    await age(user, minutes=1.1)
    assert "AV support" in refusal(await again(shop, session), 409, "LOGIN_MAIL_LIMIT")
    assert (await invite(shop, user)).attempts == 10

    await choose_own(client, form["email"], outbox.password(form["email"]))
    refusal(await again(shop, session), 409, "LOGIN_ALREADY_SET")

    await clear_all_limits()
    other, _, person = await bought(shop, fake)
    async with AsyncSessionLocal() as db, db.begin():  # as after a reset by AV support
        await db.execute(delete(LoginInvite).where(LoginInvite.user_id == person.id))
    refusal(await again(shop, other), 409, "LOGIN_ALREADY_SET")


async def test_send_again_only_for_new_clinics(shop, fake, client):
    _, headers = await shop.clinic()
    data = (await shop.buy(await shop.plan(), headers)).json()["data"]
    mine = await shop.session(data["checkout_id"])
    refusal(await again(shop, mine), 404, "NOT_FOUND")
    unknown = await client.post(f"{API}/public/checkout/{mine.plan_id}/send-login")
    refusal(unknown, 404, "NOT_FOUND")


async def test_send_again_limits(shop, fake, client):
    sessions = [(await bought(shop, fake))[0] for _ in range(4)]
    for _ in range(3):
        assert (await again(shop, sessions[0])).status_code == 200
    refusal(await again(shop, sessions[0]), 429, "RATE_LIMITED")  # 3 per checkout
    for session in (sessions[1], sessions[2]):
        for _ in range(3):
            assert (await again(shop, session)).status_code == 200
    refusal(await again(shop, sessions[3]), 429, "RATE_LIMITED")  # 10 per IP


async def test_login_mail_only_where_it_belongs(shop, fake, client):
    plan = await shop.plan()
    unpaid, _ = await shop.checkout(plan)
    assert "login_mail" not in (await client.get(f"{API}/public/checkout/{unpaid.id}")).json()["data"]

    _, headers = await shop.clinic()
    data = (await shop.buy(plan, headers)).json()["data"]
    mine = await shop.session(data["checkout_id"])
    payment_id = fake.pay(mine.razorpay_subscription_id, amount=plan.total_paise)
    answer = (await shop.confirm(mine, payment_id, headers=headers)).json()["data"]
    assert answer["status"] == "ready" and set(answer) == {"checkout_id", "status", "message"}
