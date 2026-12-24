"""Resend over HTTPS (Railway can block SMTP)."""

from __future__ import annotations

import asyncio

import httpx

from app.services.mail.message import MailMessage
from app.services.mail.provider import MailSendError
from app.services.mail.settings import MailConfig

RESEND_URL = "https://api.resend.com/emails"
TIMEOUT_SECONDS = 10.0
# 409 = the first attempt with this key is still running at Resend.
_RETRY_STATUS = {408, 409, 425, 429}


class ResendSender:
    def __init__(self, config: MailConfig, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._config = config
        self._transport = transport  # tests only

    async def send(self, message: MailMessage, *, idempotency_key: str) -> None:
        payload = {
            "from": self._config.sender,
            "to": [message.to],
            "subject": message.subject,
            "text": message.text,
            "html": message.html,
        }
        if self._config.reply_to:
            payload["reply_to"] = self._config.reply_to
        try:
            # httpx counts its timeout per phase; asyncio.timeout bounds the whole attempt.
            async with asyncio.timeout(TIMEOUT_SECONDS):
                async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=self._transport) as client:
                    response = await client.post(
                        RESEND_URL,
                        json=payload,
                        headers={
                            "Authorization": f"Bearer {self._config.api_key.get_secret_value()}",
                            "Idempotency-Key": idempotency_key,
                        },
                    )
        except (httpx.HTTPError, TimeoutError) as exc:
            raise MailSendError(type(exc).__name__, retry=True) from None
        if not response.is_success:
            status = response.status_code
            raise MailSendError(f"HTTP {status}", retry=status >= 500 or status in _RETRY_STATUS)
