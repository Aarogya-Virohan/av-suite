"""Mail settings, kept out of app/core/config.py on purpose (like two_step_settings).

A missing or wrong setting never stops the app: mail is then simply off, with
one log line that names the setting but never shows its value.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from email.utils import formataddr, parseaddr
from functools import lru_cache
from urllib.parse import urlsplit

from email_validator import EmailNotValidError, validate_email
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import settings

logger = logging.getLogger(__name__)

PROVIDERS = ("resend",)
_ON = {"1", "true", "yes", "on"}
_LOCAL_HOSTS = {"localhost", "127.0.0.1"}


class MailEnv(BaseSettings):
    # Plain strings, checked below: a typo must switch mail off, not raise at start.
    MAIL_ENABLED: str = ""
    MAIL_PROVIDER: str = ""
    MAIL_API_KEY: SecretStr = SecretStr("")
    MAIL_FROM: str = ""
    MAIL_REPLY_TO: str = ""
    MAIL_APP_URL: str = ""
    MAIL_TEST_RECIPIENTS: str = ""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )


@dataclass(frozen=True)
class MailConfig:
    provider: str
    api_key: SecretStr
    sender: str
    app_url: str
    reply_to: str | None = None
    production: bool = False
    test_recipients: frozenset[str] = field(default_factory=frozenset, repr=False)

    def may_send_to(self, address: str) -> bool:
        """Production: everybody. Anywhere else: only MAIL_TEST_RECIPIENTS (empty = nobody)."""
        return self.production or address.strip().lower() in self.test_recipients


class _Wrong(Exception):
    """Holds the name of the setting, never its value."""


def _address(name: str, value: str) -> str:
    if not value.isprintable():
        raise _Wrong(name)
    display, address = parseaddr(value.strip())
    try:
        address = validate_email(address, check_deliverability=False).normalized
    except EmailNotValidError:
        raise _Wrong(name) from None
    return formataddr((display, address)) if display else address


def _app_url(value: str, production: bool) -> str:
    try:
        parts = urlsplit(value.strip())
        host = parts.hostname
        _ = parts.port  # raises ValueError when it is not a number
    except ValueError:
        raise _Wrong("MAIL_APP_URL") from None
    secure = parts.scheme == "https" or (
        parts.scheme == "http" and host in _LOCAL_HOSTS and not production
    )
    if not secure or not host or parts.query or parts.fragment or parts.username or " " in value.strip():
        raise _Wrong("MAIL_APP_URL")
    return value.strip().rstrip("/")


def _read() -> MailConfig | None:
    env = MailEnv()
    if env.MAIL_ENABLED.strip().lower() not in _ON:
        logger.info("Mail is off (MAIL_ENABLED)")
        return None
    production = settings.ENVIRONMENT.strip().lower() == "production"
    provider = env.MAIL_PROVIDER.strip().lower()
    if provider not in PROVIDERS:
        raise _Wrong("MAIL_PROVIDER")
    key = env.MAIL_API_KEY.get_secret_value().strip()
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise _Wrong("MAIL_API_KEY")
    return MailConfig(
        provider=provider,
        api_key=SecretStr(key),
        sender=_address("MAIL_FROM", env.MAIL_FROM),
        reply_to=_address("MAIL_REPLY_TO", env.MAIL_REPLY_TO) if env.MAIL_REPLY_TO.strip() else None,
        app_url=_app_url(env.MAIL_APP_URL, production),
        production=production,
        test_recipients=frozenset(
            a.strip().lower() for a in env.MAIL_TEST_RECIPIENTS.split(",") if a.strip()
        ),
    )


@lru_cache(maxsize=1)
def mail_config() -> MailConfig | None:
    """The settings, or None when mail is off. Read once per process, so a wrong
    setting gives one log line. Tests call mail_config.cache_clear()."""
    try:
        return _read()
    except _Wrong as exc:
        logger.warning("Mail is off: %s is missing or not valid", exc)
    except Exception as exc:  # noqa: BLE001 - e.g. an unreadable .env; never stop the app
        logger.warning("Mail is off: settings could not be read (%s)", type(exc).__name__)
    return None
