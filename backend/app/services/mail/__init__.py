"""Mail sending (lane MAIL-a). Off unless MAIL_ENABLED and every setting is right.

Use `mail_available()` and `send_mail()`; nothing else in the app talks to a
mail provider. Setup and rules: docs/mail.md.
"""

from app.services.mail.message import MailMessage, build_message
from app.services.mail.service import mail_available, send_mail
from app.services.mail.settings import mail_config

__all__ = ["MailMessage", "build_message", "mail_available", "mail_config", "send_mail"]
