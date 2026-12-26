"""What a mail provider must do. One attempt per call; the service retries."""

from __future__ import annotations

from typing import Protocol

from app.services.mail.message import MailMessage


class MailSendError(Exception):
    """A send that did not work. `reason` is a status or an error type, never
    provider text: that can repeat the address."""

    def __init__(self, reason: str, *, retry: bool) -> None:
        super().__init__(reason)
        self.reason = reason
        self.retry = retry


class MailSender(Protocol):
    async def send(self, message: MailMessage, *, idempotency_key: str) -> None:
        """Hand the message to the provider or raise MailSendError."""
