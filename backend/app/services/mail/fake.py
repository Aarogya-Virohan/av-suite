"""A sender that keeps messages in memory. For tests; it cannot be chosen with MAIL_PROVIDER."""

from __future__ import annotations

from app.services.mail.message import MailMessage


class FakeSender:
    def __init__(self, errors: list[Exception] | None = None) -> None:
        self.sent: list[MailMessage] = []
        self.keys: list[str] = []  # one per attempt
        self._errors = list(errors or [])

    async def send(self, message: MailMessage, *, idempotency_key: str) -> None:
        self.keys.append(idempotency_key)
        if self._errors:
            raise self._errors.pop(0)
        self.sent.append(message)
