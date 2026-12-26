"""Lane MAIL-a: mail settings, provider and sending rules. No network is used."""

from __future__ import annotations

import asyncio
import json
import logging

import httpx
import pytest

from app.core.config import settings
from app.services.mail import build_message, mail_available, mail_config, send_mail
from app.services.mail import resend as resend_module
from app.services.mail import service
from app.services.mail.fake import FakeSender
from app.services.mail.provider import MailSendError
from app.services.mail.resend import ResendSender

KEY = "re_test_value_1234567890"
ADDRESS = "asha.private@physio-mail.in"
GOOD = {
    "MAIL_ENABLED": "true",
    "MAIL_PROVIDER": "resend",
    "MAIL_API_KEY": KEY,
    "MAIL_FROM": "AV Suite <no-reply@physio-mail.in>",
    "MAIL_REPLY_TO": "help@physio-mail.in",
    "MAIL_APP_URL": "https://hub.physio-mail.in/crm/",
    "MAIL_TEST_RECIPIENTS": f"other@physio-mail.in, {ADDRESS.upper()}",
}


@pytest.fixture
def env(monkeypatch):
    def use(**changes):
        for name, value in {**GOOD, **changes}.items():
            if value is None:
                monkeypatch.delenv(name, raising=False)
            else:
                monkeypatch.setenv(name, value)
        mail_config.cache_clear()

    monkeypatch.setattr(service, "RETRY_WAIT_SECONDS", 0)
    yield use
    mail_config.cache_clear()


@pytest.fixture
def fake(monkeypatch):
    def use(*errors):
        sender = FakeSender(list(errors))
        monkeypatch.setattr(service, "_sender", lambda config: sender)
        return sender

    return use


def message(link="https://hub.physio-mail.in/crm/reset-password#token=SECRET-LINK"):
    return build_message(to=ADDRESS, subject="Subject", title="Title <b>", paragraphs=["Hello & welcome"],
                         button=("Open", link), after=["Bye"])


def test_good_settings(env):
    env()
    config = mail_config()
    assert mail_available() is True
    assert config.app_url == "https://hub.physio-mail.in/crm"
    assert config.sender == "AV Suite <no-reply@physio-mail.in>"
    assert KEY not in repr(config) and ADDRESS not in repr(config)


def test_off_by_default(env):
    env(**{name: None for name in GOOD})
    assert mail_available() is False


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("MAIL_PROVIDER", "fake"),
        ("MAIL_PROVIDER", ""),
        ("MAIL_API_KEY", ""),
        ("MAIL_API_KEY", "bad\nvalue"),
        ("MAIL_FROM", ""),
        ("MAIL_FROM", "wrong-value"),
        ("MAIL_FROM", "A <a@physio-mail.in>\r\nBcc: x@physio-mail.in"),
        ("MAIL_REPLY_TO", "wrong-value"),
        ("MAIL_APP_URL", ""),
        ("MAIL_APP_URL", "http://hub.physio-mail.in/crm"),
        ("MAIL_APP_URL", "https://hub.physio-mail.in/crm?x=1"),
        ("MAIL_APP_URL", "https://hub.physio-mail.in:port/crm"),
        ("MAIL_APP_URL", "/crm"),
    ],
)
def test_a_wrong_setting_switches_mail_off_with_one_line_without_the_value(env, caplog, name, value):
    env(**{name: value})
    with caplog.at_level(logging.DEBUG):
        assert mail_available() is False
        assert mail_available() is False
    lines = [r.getMessage() for r in caplog.records if r.name.startswith("app.services.mail")]
    assert lines == [f"Mail is off: {name} is missing or not valid"]


def test_unclear_enabled_value_means_off(env):
    env(MAIL_ENABLED="maybe")
    assert mail_available() is False


def test_plain_http_only_for_localhost_outside_production(env, monkeypatch):
    env(MAIL_APP_URL="http://localhost:3000")
    assert mail_available() is True
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    mail_config.cache_clear()
    assert mail_available() is False


async def test_mail_off_sends_nothing(env, fake):
    env(MAIL_ENABLED="false")
    sender = fake()
    assert await send_mail(message(), idempotency_key="k") is False
    assert sender.keys == []


@pytest.mark.parametrize("environment", ["staging", "development", "anything"])
async def test_outside_production_only_the_test_list_gets_mail(env, fake, monkeypatch, environment):
    monkeypatch.setattr(settings, "ENVIRONMENT", environment)
    env()
    sender = fake()
    assert await send_mail(message(), idempotency_key="k") is True
    for recipients in ("", "other@physio-mail.in", " , "):
        env(MAIL_TEST_RECIPIENTS=recipients)
        assert await send_mail(message(), idempotency_key="k") is False
    assert len(sender.sent) == 1


async def test_production_sends_to_everybody(env, fake, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    env(MAIL_TEST_RECIPIENTS="")
    sender = fake()
    assert await send_mail(message(), idempotency_key="k") is True
    assert len(sender.sent) == 1


async def test_one_retry_with_the_same_key(env, fake):
    env()
    sender = fake(MailSendError("HTTP 500", retry=True))
    assert await send_mail(message(), idempotency_key="k1") is True
    assert sender.keys == ["k1", "k1"] and len(sender.sent) == 1


async def test_never_more_than_two_attempts(env, fake):
    env()
    sender = fake(*[MailSendError("HTTP 500", retry=True)] * 5)
    assert await send_mail(message(), idempotency_key="k") is False
    assert len(sender.keys) == 2


async def test_no_retry_when_refused_and_nothing_private_in_logs(env, fake, caplog):
    env()
    with caplog.at_level(logging.DEBUG):
        sender = fake(MailSendError("HTTP 422", retry=False))
        assert await send_mail(message(), idempotency_key="k") is False
        assert len(sender.keys) == 1
        fake(RuntimeError(f"boom {ADDRESS} {KEY} SECRET-LINK"))
        assert await send_mail(message(), idempotency_key="k") is False
    for private in (ADDRESS, KEY, "SECRET-LINK"):
        assert private not in caplog.text
    assert "RuntimeError" in caplog.text


def _resend(handler):
    return ResendSender(mail_config(), transport=httpx.MockTransport(handler))


async def test_resend_request(env, caplog):
    env()
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"id": "1"})

    with caplog.at_level(logging.DEBUG):
        await _resend(handler).send(message(), idempotency_key="password-reset/1")
    request = seen[0]
    assert str(request.url) == "https://api.resend.com/emails" and request.method == "POST"
    assert request.headers["Authorization"] == f"Bearer {KEY}"
    assert request.headers["Idempotency-Key"] == "password-reset/1"
    body = json.loads(request.content)
    assert body["to"] == [ADDRESS] and body["reply_to"] == "help@physio-mail.in"
    assert body["from"] == "AV Suite <no-reply@physio-mail.in>"
    for private in (ADDRESS, KEY, "SECRET-LINK"):
        assert private not in caplog.text


@pytest.mark.parametrize(
    ("status", "retry"), [(400, False), (401, False), (302, False), (422, False), (409, True), (429, True), (500, True), (503, True)]
)
async def test_resend_status(env, status, retry):
    env()
    with pytest.raises(MailSendError) as err:
        await _resend(lambda r: httpx.Response(status, text=f"about {ADDRESS}")).send(message(), idempotency_key="k")
    assert err.value.retry is retry and str(err.value) == f"HTTP {status}"


async def test_resend_connection_failure_and_timeout(env, monkeypatch):
    env()

    def refuse(request):
        raise httpx.ConnectError(f"no route {ADDRESS}")

    with pytest.raises(MailSendError) as err:
        await _resend(refuse).send(message(), idempotency_key="k")
    assert str(err.value) == "ConnectError" and err.value.retry

    assert resend_module.TIMEOUT_SECONDS == 10
    monkeypatch.setattr(resend_module, "TIMEOUT_SECONDS", 0.05)

    async def slow(request):
        await asyncio.sleep(5)
        return httpx.Response(200)

    with pytest.raises(MailSendError) as err:
        await _resend(slow).send(message(), idempotency_key="k")
    assert str(err.value) == "TimeoutError" and err.value.retry


def test_layout_has_the_same_words_in_text_and_html():
    m = message('https://x.in/r#token=a"b')
    assert "Hello & welcome" in m.text and "Hello &amp; welcome" in m.html
    assert "Title &lt;b&gt;" in m.html and "<b>" not in m.html
    assert 'https://x.in/r#token=a"b' in m.text and 'token=a"b' not in m.html
    assert ADDRESS not in repr(m) and "token" not in repr(m)
