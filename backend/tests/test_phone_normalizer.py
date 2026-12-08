"""L-PHONE: the shared phone normalizer, the pydantic types and the wa.me link."""

from __future__ import annotations

import pytest
from pydantic import BaseModel, ValidationError

from app.utils.phone import (
    INVALID_PHONE_MESSAGE,
    OptionalPhoneNumber,
    PhoneNumber,
    display_phone,
    looks_like_phone_query,
    normalize_phone,
    phone_search_digits,
    whatsapp_digits,
)
from app.utils.whatsapp import build_whatsapp_link


@pytest.mark.parametrize(
    "typed",
    [
        "9876543210",  # 10 digits
        "98765 43210",
        "98765-43210",
        "09876543210",  # 0 in front
        "0 98765 43210",
        "919876543210",  # 91 without plus
        "+919876543210",  # +91
        "+91 98765 43210",
        "+91-98765-43210",
        "(+91) 98765 43210",
        "00919876543210",  # 00 international prefix
        "  9876543210  ",
    ],
)
def test_indian_mobile_in_any_format_becomes_one_value(typed):
    assert normalize_phone(typed) == "+919876543210"


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("+14155552671", "+14155552671"),  # US
        ("+1 415 555 2671", "+14155552671"),
        ("+442071838750", "+442071838750"),  # UK landline
        ("+44 20 7183 8750", "+442071838750"),
        ("+971501234567", "+971501234567"),  # UAE
        ("+65 8123 4567", "+6581234567"),  # Singapore
    ],
)
def test_international_numbers_keep_their_country_code(typed, expected):
    assert normalize_phone(typed) == expected


@pytest.mark.parametrize(
    "typed",
    [
        "",
        "   ",
        "12345",  # too short
        "0000000000",  # 10 digits, not a number
        "1111111111",
        "98765432",  # 8 digits
        "98765432101",  # 11 digits, not 0 in front
        "abcdefghij",
        "98765 4321O",  # letter O
        "+91 12345",
        "+999 1234567890",  # no such country code
        "9876543210 ext 5",
        "14416",  # a helpline, not a phone number
    ],
)
def test_invalid_numbers_are_none(typed):
    assert normalize_phone(typed) is None


def test_indian_landline_with_std_code_is_valid():
    # libphonenumber accepts 10-digit landlines (STD code + number), with or without the 0.
    assert normalize_phone("011 2345 6789") == "+911123456789"
    assert normalize_phone("11 2345 6789") == "+911123456789"
    assert normalize_phone("+91 11 2345 6789") == "+911123456789"


def test_none_is_none():
    assert normalize_phone(None) is None


class _Required(BaseModel):
    phone: PhoneNumber


class _Optional(BaseModel):
    phone: OptionalPhoneNumber = None


def test_required_type_normalizes_and_rejects_with_the_ui_message():
    assert _Required(phone="098765 43210").phone == "+919876543210"
    for bad in ("12345", "", "   ", 9876543210, None):
        with pytest.raises(ValidationError) as err:
            _Required(phone=bad)
        assert err.value.errors()[0]["msg"] == INVALID_PHONE_MESSAGE == "Please enter a valid phone number."


def test_optional_type_turns_blank_into_none_and_still_rejects_bad_numbers():
    assert _Optional().phone is None
    assert _Optional(phone=None).phone is None
    assert _Optional(phone="").phone is None
    assert _Optional(phone="   ").phone is None
    assert _Optional(phone="+91 98765 43210").phone == "+919876543210"
    with pytest.raises(ValidationError) as err:
        _Optional(phone="12345")
    assert err.value.errors()[0]["msg"] == INVALID_PHONE_MESSAGE


def test_whatsapp_digits_and_link_use_the_normalized_number():
    for typed in ("9876543210", "09876543210", "+91 98765 43210", "+919876543210"):
        assert whatsapp_digits(typed) == "919876543210"
        link = build_whatsapp_link(typed, "Hello there")
        assert link == "https://wa.me/919876543210?text=Hello%20there"
    assert build_whatsapp_link("+14155552671", "Hi").startswith("https://wa.me/14155552671?text=")
    # Digits only: no plus sign, spaces or hyphens ever reach the link.
    assert "+" not in build_whatsapp_link("+91 98765-43210", "x").split("?")[0]
    # Nothing readable: a link with no number, never a made-up 91 number.
    assert build_whatsapp_link("12345", "Hi").startswith("https://wa.me/?text=")
    assert build_whatsapp_link("", "Hi").startswith("https://wa.me/?text=")


def test_display_phone():
    assert display_phone("+919876543210") == "+91 98765 43210"
    assert display_phone("9876543210") == "+91 98765 43210"
    assert display_phone("14416") == "14416"
    assert display_phone(None) == ""


def test_search_helpers():
    assert phone_search_digits("+91 98765 43210") == ("+919876543210", "919876543210")
    assert phone_search_digits("09876543210")[0] == "+919876543210"
    assert phone_search_digits("98765") == (None, "98765")
    assert phone_search_digits("098765") == (None, "98765")
    assert looks_like_phone_query("+91 (98765) 43-210")
    assert looks_like_phone_query("98765")
    assert not looks_like_phone_query("Anita")
    assert not looks_like_phone_query("ASC2-000004")
    assert not looks_like_phone_query("")
