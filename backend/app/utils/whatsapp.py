from __future__ import annotations

from urllib.parse import quote

from app.utils.phone import whatsapp_digits


def build_whatsapp_link(phone: str, message: str) -> str:
    """Build a wa.me click-to-chat link from the stored (E.164) phone number.

    The link carries digits only, country code included. A number that cannot
    be read gives a link without a number, so WhatsApp asks who to send to.
    """

    digits = whatsapp_digits(phone) or ""
    encoded_message = quote(message or "", safe="")
    return f"https://wa.me/{digits}?text={encoded_message}"
