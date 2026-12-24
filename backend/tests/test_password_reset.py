"""Lane MAIL-a: forgot password by email link."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import func, select, update

from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, get_password_hash, verify_password
from app.enums.user import UserRole
from app.main import app
from app.models.audit import AuditLog
from app.models.clinic import Clinic
from app.models.marketplace_store import LoginInvite
from app.models.membership import Membership
from app.models.platform import PlatformAuthRateLimit
from app.models.user import User
from app.models.user_security import PasswordResetToken
from app.services import password_reset, two_step
from app.services.mail import mail_config, service
from app.services.mail.fake import FakeSender
from app.services.mail.provider import MailSendError
from app.services.platform_rate_limit import clear_all_limits

pytestmark = pytest.mark.asyncio

API = settings.API_V1_PREFIX
OLD = "Old-Sunrise-42"
NEW = "New-Sunrise-43"


@pytest.fixture
async def client(client):
    """The real get_db: one session per request, rolled back on an error (the
    shared test session would keep the row locks of a refused confirm)."""
    app.dependency_overrides.pop(get_db, None)
    yield client


@pytest.fixture
def mail_off(monkeypatch):
    monkeypatch.setenv("MAIL_ENABLED", "false")
    mail_config.cache_clear()
    yield
    mail_config.cache_clear()


@pytest.fixture
def outbox(monkeypatch):
    """Mail on, as in production, with a sender that keeps the messages."""
    for name, value in {
        "MAIL_ENABLED": "true",
        "MAIL_PROVIDER": "resend",
        "MAIL_API_KEY": "re_test_value_1234567890",
        "MAIL_FROM": "no-reply@physio-mail.in",
        "MAIL_REPLY_TO": "",
        "MAIL_APP_URL": "https://hub.physio-mail.in/crm",
        "MAIL_TEST_RECIPIENTS": "",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(service, "RETRY_WAIT_SECONDS", 0)
    monkeypatch.setattr(password_reset, "AFTER_ANSWER_SECONDS", 0)
    sender = FakeSender()
    monkeypatch.setattr(service, "_sender", lambda config: sender)
    mail_config.cache_clear()
    yield sender
    mail_config.cache_clear()


async def make_user(db, *, clinics=1, active=True, email=None, **extra) -> User:
    user = User(
        id=uuid.uuid4(), clinic_id=None, email=email or f"reset-{uuid.uuid4().hex[:10]}@physio-mail.in",
        password_hash=get_password_hash(OLD), role=UserRole.ADMIN, first_name="Re", last_name="Set",
        is_active=active, **extra,
    )
    db.add(user)
    rows = [Clinic(name=f"Reset Clinic {uuid.uuid4().hex[:6]}") for _ in range(clinics)]
    db.add_all(rows)
    await db.flush()
    db.add_all([Membership(user_id=user.id, clinic_id=c.id, role=UserRole.ADMIN) for c in rows])
    await db.commit()
    user.test_clinic_ids = [c.id for c in rows]
    return user


async def ask(client, email):
    return await client.post(f"{API}/auth/password-reset/request", json={"email": email})


async def confirm(client, token, password=NEW):
    return await client.post(
        f"{API}/auth/password-reset/confirm", json={"token": token, "new_password": password}
    )


async def login(client, email, password):
    return await client.post(f"{API}/auth/login", json={"email": email, "password": password})


def token_in(mail) -> str:
    return re.search(r"https://hub\.physio-mail\.in/crm/reset-password#token=([\w-]+)", mail.text).group(1)


async def link_for(client, outbox, user) -> str:
    r = await ask(client, user.email)
    assert r.status_code == 200, r.text
    return token_in(outbox.sent[-1])


async def count(db, model, *where) -> int:
    return await db.scalar(select(func.count()).select_from(model).where(*where))


def assert_invalid(r):
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == {
        "code": "RESET_LINK_INVALID", "message": password_reset.LINK_INVALID_MESSAGE,
    }
    assert r.headers["cache-control"] == "no-store"


# ---------------------------------------------------------------- mail off


async def test_mail_off_answers_503_and_writes_nothing(client, db_session, mail_off):
    user = await make_user(db_session)
    r = await client.get(f"{API}/auth/password-reset/available")
    assert r.status_code == 200 and r.json()["data"] == {"available": False}
    limits, tokens = await count(db_session, PlatformAuthRateLimit), await count(db_session, PasswordResetToken)
    for r in (await ask(client, user.email), await confirm(client, "x")):
        assert r.status_code == 503 and r.json()["detail"]["code"] == "MAIL_OFF"
    assert await count(db_session, PlatformAuthRateLimit) == limits
    assert await count(db_session, PasswordResetToken) == tokens
    assert (await login(client, user.email, OLD)).status_code == 200


async def test_available_when_on(client, outbox):
    r = await client.get(f"{API}/auth/password-reset/available")
    assert r.json()["data"] == {"available": True} and r.headers["cache-control"] == "no-store"


# ----------------------------------------------------------------- request


async def test_same_answer_for_known_unknown_and_inactive(client, db_session, outbox):
    known, inactive = await make_user(db_session), await make_user(db_session, active=False)
    answers = [await ask(client, e) for e in (known.email, "nobody@physio-mail.in", inactive.email)]
    assert {(a.status_code, a.text) for a in answers} == {(200, answers[0].text)}
    names = [sorted(k for k in a.headers) for a in answers]
    assert names[0] == names[1] == names[2]
    assert [m.to for m in outbox.sent] == [known.email]
    assert await count(db_session, PasswordResetToken, PasswordResetToken.user_id == inactive.id) == 0


async def test_account_is_looked_up_only_after_the_answer_left(client, outbox, monkeypatch):
    events = []
    monkeypatch.setattr(password_reset, "AFTER_ANSWER_SECONDS", 0.1)  # the real value

    async def lookup(email):
        events.append("lookup")
        return None

    monkeypatch.setattr(password_reset, "_create_link", lookup)
    body = b'{"email":"someone@physio-mail.in"}'
    path = f"{API}/auth/password-reset/request"
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
        "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "", "client": ("127.0.0.1", 1),
        "server": ("test", 80), "headers": [(b"content-type", b"application/json"), (b"host", b"test")],
    }

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(msg):
        if msg["type"] == "http.response.body" and not msg.get("more_body"):
            await asyncio.sleep(0.02)
            events.append("answer complete")

    await app(scope, receive, send)
    assert events == ["answer complete", "lookup"]


async def test_link_is_stored_as_a_hash_for_30_minutes(client, db_session, outbox):
    user = await make_user(db_session)
    before = datetime.now(timezone.utc)
    token = await link_for(client, outbox, user)
    row = await db_session.scalar(select(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
    assert len(token) == 43 and row.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert timedelta(minutes=29) < row.expires_at - before < timedelta(minutes=31)
    assert outbox.keys == [f"password-reset/{row.id}"]
    assert token in outbox.sent[0].html


async def test_same_account_as_sign_in_when_two_differ_only_by_case(client, db_session, outbox):
    mixed = f"Case-{uuid.uuid4().hex[:8]}@physio-mail.in"
    first = await make_user(db_session, email=mixed)
    second = await make_user(db_session, email=mixed.lower())
    await db_session.execute(update(User).where(User.id == first.id).values(created_at=datetime(2020, 1, 1, tzinfo=timezone.utc)))
    await db_session.commit()
    for typed, expected in ((mixed, mixed), (mixed.lower(), second.email), (mixed.replace("Case", "CASE"), mixed)):
        await clear_all_limits()
        await ask(client, typed)
        assert outbox.sent[-1].to == expected


@pytest.mark.parametrize("known", [True, False])
async def test_three_requests_per_email(client, db_session, outbox, known):
    email = (await make_user(db_session)).email if known else f"no-{uuid.uuid4().hex[:8]}@physio-mail.in"
    assert [(await ask(client, e)).status_code for e in (email, email.upper(), email)] == [200] * 3
    r = await ask(client, email)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "RATE_LIMITED"
    assert 0 < int(r.headers["retry-after"]) <= 900
    assert "sign-in" not in r.json()["detail"]["message"]


async def test_twenty_requests_and_confirms_per_ip(client, outbox):
    codes = [(await ask(client, f"n{i}-{uuid.uuid4().hex[:6]}@physio-mail.in")).status_code for i in range(21)]
    assert codes == [200] * 20 + [429]
    codes = [(await confirm(client, f"unknown-{i}")).status_code for i in range(21)]
    assert codes == [400] * 20 + [429]


async def test_staging_sends_only_to_the_test_list(client, db_session, outbox, monkeypatch):
    listed, other = await make_user(db_session), await make_user(db_session)
    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
    monkeypatch.setenv("MAIL_TEST_RECIPIENTS", listed.email)
    mail_config.cache_clear()
    assert (await ask(client, listed.email)).text == (await ask(client, other.email)).text
    assert [m.to for m in outbox.sent] == [listed.email]


@pytest.mark.parametrize("error", [MailSendError("TimeoutError", retry=True), RuntimeError("x")])
async def test_provider_failure_keeps_the_answer(client, db_session, outbox, error):
    user = await make_user(db_session)
    outbox._errors = [error, error]
    r = await ask(client, user.email)
    assert r.status_code == 200 and r.json()["data"]["message"] == password_reset.REQUEST_MESSAGE
    assert outbox.sent == []
    assert (await login(client, user.email, OLD)).status_code == 200


async def test_database_failure_after_the_answer_is_not_shown_or_quoted(client, outbox, monkeypatch, caplog):
    async def broken(email):
        raise RuntimeError(f"failed for {email}")

    monkeypatch.setattr(password_reset, "_create_link", broken)
    assert (await ask(client, "someone@physio-mail.in")).status_code == 200
    assert "RuntimeError" in caplog.text and "someone@" not in caplog.text


# ----------------------------------------------------------------- confirm


async def test_new_password_ends_old_sessions_and_writes_audit(client, db_session, outbox):
    user = await make_user(db_session, clinics=7, must_change_password=True)
    clinic_ids, version = user.test_clinic_ids, user.token_version
    old_session = create_access_token(
        subject=user.id, clinic_id=str(clinic_ids[0]), role="admin", token_version=version
    )
    r = await confirm(client, await link_for(client, outbox, user))
    assert r.status_code == 200, r.text
    assert r.json()["data"] == {"message": password_reset.CONFIRM_MESSAGE}
    assert r.headers["cache-control"] == "no-store" and "token" not in r.text.lower()

    await db_session.refresh(user)
    assert verify_password(NEW, user.password_hash)
    assert user.must_change_password is False and user.token_version == version + 1
    rows = (await db_session.scalars(select(AuditLog).where(AuditLog.entity_id == user.id, AuditLog.action == "password_change"))).all()
    assert len(rows) == 5 and len({a.clinic_id for a in rows}) == 5
    assert {a.clinic_id for a in rows} <= set(clinic_ids)
    assert all(a.details == {"via": "email_link"} and a.user_id == user.id for a in rows)

    me = await client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {old_session}"})
    assert me.status_code == 401
    assert (await login(client, user.email, OLD)).status_code == 401


async def test_sign_in_with_the_new_password(client, db_session, outbox):
    user = await make_user(db_session)
    await confirm(client, await link_for(client, outbox, user))
    assert (await login(client, user.email, NEW)).status_code == 200


async def test_used_replaced_old_and_unknown_links(client, db_session, outbox):
    user = await make_user(db_session)
    first = await link_for(client, outbox, user)
    second = await link_for(client, outbox, user)
    assert first != second
    assert_invalid(await confirm(client, first))  # replaced
    assert (await confirm(client, second)).status_code == 200
    assert_invalid(await confirm(client, second))  # used
    third = await link_for(client, outbox, user)
    await db_session.execute(
        update(PasswordResetToken).where(PasswordResetToken.token_hash == hashlib.sha256(third.encode()).hexdigest())
        .values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))
    )
    await db_session.commit()
    assert_invalid(await confirm(client, third))  # over 30 minutes
    for unknown in ("", "x" * 5000, "not-a-link"):
        assert_invalid(await confirm(client, unknown))


async def test_link_of_an_account_switched_off_later(client, db_session, outbox):
    user = await make_user(db_session)
    token = await link_for(client, outbox, user)
    user.is_active = False
    await db_session.commit()
    assert_invalid(await confirm(client, token))
    await db_session.refresh(user)
    assert verify_password(OLD, user.password_hash)


async def test_weak_password_keeps_the_link(client, db_session, outbox):
    user = await make_user(db_session)
    token = await link_for(client, outbox, user)
    for weak in ("short", " " * 12, "é" * 40, user.email.upper()):
        r = await confirm(client, token, weak)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "PASSWORD_POLICY", r.text
        assert r.headers["cache-control"] == "no-store"
    assert (await confirm(client, token)).status_code == 200


async def test_two_confirms_at_once_one_success(client, db_session, outbox):
    user = await make_user(db_session)
    token, version = await link_for(client, outbox, user), user.token_version

    answers = await asyncio.gather(*[confirm(client, token, f"{NEW}-{i}") for i in range(5)])
    assert sorted(a.status_code for a in answers) == [200, 400, 400, 400, 400]
    await db_session.refresh(user)
    assert user.token_version == version + 1
    winner = next(i for i, a in enumerate(answers) if a.status_code == 200)
    assert verify_password(f"{NEW}-{winner}", user.password_hash)


async def test_two_requests_at_once_leave_one_link(client, db_session, outbox):
    user = await make_user(db_session)
    await asyncio.gather(*[password_reset.send_reset_link(user.email) for _ in range(3)])
    assert len(outbox.sent) == 3
    assert await count(
        db_session, PasswordResetToken, PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None)
    ) == 1


async def test_two_step_is_still_asked(client, db_session, outbox, monkeypatch):
    monkeypatch.setenv("CLINIC_MFA_KEY", Fernet.generate_key().decode())
    user = await make_user(db_session, mfa_enabled=True, mfa_secret=two_step.encrypt_secret(two_step.new_secret()))
    assert (await confirm(client, await link_for(client, outbox, user))).status_code == 200
    await db_session.refresh(user)
    assert user.mfa_enabled is True and user.mfa_secret
    r = await login(client, user.email, NEW)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "TWO_STEP_CODE_REQUIRED"


async def test_nothing_private_in_logs(client, db_session, outbox, caplog, monkeypatch):
    # The SQL echo of DEBUG=true prints every value of every query; it is a local
    # setting that is off on a server, so it is not part of this check.
    from app.core.database import engine

    monkeypatch.setattr(engine.sync_engine, "echo", False)
    user = await make_user(db_session)
    with caplog.at_level(logging.DEBUG):
        for name in ("sqlalchemy.engine", "sqlalchemy.engine.Engine", "asyncpg"):
            caplog.set_level(logging.WARNING, logger=name)
        token = await link_for(client, outbox, user)
        await ask(client, "nobody.private@physio-mail.in")
        await confirm(client, token, "short")
        await confirm(client, token)
        await confirm(client, token)
    for private in (user.email, "nobody.private", token, hashlib.sha256(token.encode()).hexdigest(), NEW,
                    "re_test_value"):
        assert private not in caplog.text


async def test_a_link_ends_the_72_hours_only_once_it_is_used(client, db_session, outbox):
    """MAIL-b: asking for a link changes nothing, choosing a password does."""
    user = await make_user(db_session, must_change_password=True)
    db_session.add(LoginInvite(user_id=user.id, expires_at=datetime.now(timezone.utc) - timedelta(hours=1)))
    await db_session.commit()
    token = await link_for(client, outbox, user)
    assert await count(db_session, LoginInvite, LoginInvite.user_id == user.id) == 1
    assert (await confirm(client, token)).status_code == 200
    assert await count(db_session, LoginInvite, LoginInvite.user_id == user.id) == 0
    done = await login(client, user.email, NEW)
    assert done.status_code == 200 and done.json()["data"]["must_change_password"] is False
