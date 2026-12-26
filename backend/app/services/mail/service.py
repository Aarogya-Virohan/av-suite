"""The one way to send a mail. Never raises and never logs an address, link, token or key."""

from __future__ import annotations

import asyncio
import logging

from app.services.mail.message import MailMessage
from app.services.mail.provider import MailSender, MailSendError
from app.services.mail.resend import ResendSender
from app.services.mail.settings import MailConfig, mail_config

logger = logging.getLogger(__name__)

ATTEMPTS = 2
RETRY_WAIT_SECONDS = 1.0


def mail_available() -> bool:
    return mail_config() is not None


def _sender(config: MailConfig) -> MailSender:
    return ResendSender(config)


async def send_mail(message: MailMessage, *, idempotency_key: str) -> bool:
    """True when the provider took the message. `idempotency_key` names this one
    mail (e.g. "password-reset/<row id>"), so the retry cannot send it twice."""
    config = mail_config()
    if config is None:
        return False
    if not config.may_send_to(message.to):
        logger.warning("Mail not sent: recipient is not in MAIL_TEST_RECIPIENTS (not production)")
        return False
    sender = _sender(config)
    for attempt in range(1, ATTEMPTS + 1):
        try:
            await sender.send(message, idempotency_key=idempotency_key)
            return True
        except MailSendError as exc:
            reason, retry = exc.reason, exc.retry
        except Exception as exc:  # noqa: BLE001 - the text could hold the address
            reason, retry = type(exc).__name__, False
        if not retry or attempt == ATTEMPTS:
            break
        await asyncio.sleep(RETRY_WAIT_SECONDS)
    logger.error("Mail not sent after %d attempt(s): %s", attempt, reason)
    return False
