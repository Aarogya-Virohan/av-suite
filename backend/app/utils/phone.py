"""One phone number format for the whole CRM: E.164 (for example +919876543210).

Every schema that takes a phone number uses ``PhoneNumber`` or
``OptionalPhoneNumber``. Stored values are E.164, so search, the lead and
patient match and the wa.me link all work on the same string.

Typed input may have spaces, hyphens, brackets, a 0 trunk prefix, a 91 prefix
or a +country code. A number without a country code is read as Indian.
"""

from __future__ import annotations

import re
from typing import Annotated, Any

import phonenumbers
from pydantic import BeforeValidator
from pydantic_core import PydanticCustomError
from sqlalchemy import ColumnElement, or_
from sqlalchemy.orm import InstrumentedAttribute

DEFAULT_REGION = "IN"
INVALID_PHONE_MESSAGE = "Please enter a valid phone number."

_TYPING_NOISE = re.compile(r"[\s\-().]")


def _clean(raw: str) -> str:
    text = _TYPING_NOISE.sub("", raw.strip())
    # "00" is the international call prefix in India and most countries.
    if text.startswith("00"):
        text = "+" + text[2:]
    return text


def normalize_phone(raw: str | None, region: str = DEFAULT_REGION) -> str | None:
    """Return the E.164 form of ``raw`` or None when it is not a valid number."""

    if raw is None:
        return None
    text = _clean(str(raw))
    if not text:
        return None
    try:
        if text.startswith("+"):
            parsed = phonenumbers.parse(text, None)
        else:
            digits = re.sub(r"\D", "", text)
            if digits != text:
                return None
            # 91 + 10 digits typed without the plus sign.
            if region == "IN" and len(digits) == 12 and digits.startswith("91"):
                parsed = phonenumbers.parse("+" + digits, None)
            else:
                parsed = phonenumbers.parse(digits, region)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(parsed):
        return None
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def _required(value: Any) -> str:
    if not isinstance(value, str):
        raise PydanticCustomError("phone_invalid", INVALID_PHONE_MESSAGE)
    normalized = normalize_phone(value)
    if normalized is None:
        raise PydanticCustomError("phone_invalid", INVALID_PHONE_MESSAGE)
    return normalized


def _optional(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return _required(value)


PhoneNumber = Annotated[str, BeforeValidator(_required)]
OptionalPhoneNumber = Annotated[str | None, BeforeValidator(_optional)]


def whatsapp_digits(phone: str | None) -> str | None:
    """Digits only, with the country code, for https://wa.me/<digits>.

    A stored value that is not valid E.164 (an old row the migration could not
    read) is tried once more as typed. None means there is nothing to link to.
    """

    normalized = normalize_phone(phone)
    if normalized is None:
        return None
    return normalized.lstrip("+")


def phone_search_digits(query: str) -> tuple[str | None, str]:
    """Split a search box value into (exact E.164 or None, digits fragment).

    A complete number in any format gives the exact value. A partial number
    gives the digits to look for inside stored numbers (a leading 0 is dropped,
    because stored numbers have none).
    """

    exact = normalize_phone(query)
    digits = re.sub(r"\D", "", query)
    fragment = digits[1:] if digits.startswith("0") and len(digits) > 1 else digits
    return exact, fragment


def looks_like_phone_query(query: str) -> bool:
    """True when the text is only digits and number punctuation."""

    stripped = query.strip()
    return bool(stripped) and bool(re.fullmatch(r"\+?[\d\s\-().]+", stripped)) and any(c.isdigit() for c in stripped)


def phone_match(column: InstrumentedAttribute, query: str) -> ColumnElement[bool]:
    """SQL condition: ``column`` matches the typed number in any format."""

    exact, fragment = phone_search_digits(query)
    conditions: list[ColumnElement[bool]] = []
    if exact is not None:
        conditions.append(column == exact)
    if fragment:
        # Old rows the migration left as typed (spaces, no plus) still match.
        conditions.append(column.icontains(fragment, autoescape=True))
    if not conditions:
        conditions.append(column.icontains(query.strip(), autoescape=True))
    return or_(*conditions)


def display_phone(phone: str | None) -> str:
    """Readable form for documents and screens, e.g. +91 98765 43210.

    Anything that is not a valid number is shown as it was stored.
    """

    if not phone:
        return ""
    normalized = normalize_phone(phone)
    if normalized is None:
        return phone
    return phonenumbers.format_number(phonenumbers.parse(normalized, None), phonenumbers.PhoneNumberFormat.INTERNATIONAL)
