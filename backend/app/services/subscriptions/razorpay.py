"""Small Razorpay API client on httpx.

Only GET is retried: a repeated POST could create a second subscription. A refund
carries an idempotency key, and its caller decides about a retry (refunds.py).
Request and response bodies, keys, emails and phone numbers are never logged.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import httpx

from app.services.subscriptions.settings import require_config

logger = logging.getLogger(__name__)

BASE_URL = "https://api.razorpay.com/v1/"
TIMEOUT = httpx.Timeout(10.0, connect=5.0)
GET_ATTEMPTS = 3
RETRY_DELAY = 0.3
PAGE = 100
# The note that ties a refund at Razorpay to our row.
REFUND_NOTE = "av_refund_id"
# Subscription states after which Razorpay never debits again.
FINAL_STATUSES = frozenset({"cancelled", "completed", "expired"})

# Tests put an httpx.MockTransport here. None means the real network.
transport: httpx.AsyncBaseTransport | None = None

_ID = re.compile(r"[A-Za-z0-9_]{1,64}")


class RazorpayError(Exception):
    """Any failed call. The message never holds a body or a secret.

    status is the HTTP status, None when there was no answer. description is
    Razorpay's own text of a refusal: only to choose our words, never logged."""

    def __init__(self, message: str = "", *, status: int | None = None, description: str = ""):
        super().__init__(message)
        self.status = status
        self.description = description


class RazorpayUnavailable(RazorpayError):
    """Network problem, timeout, rate limit or a 5xx answer."""


class RazorpayRejected(RazorpayError):
    """Razorpay understood the call and refused it (4xx)."""


def valid_id(value: object) -> bool:
    return isinstance(value, str) and bool(_ID.fullmatch(value))


def _checked(value: str) -> str:
    # Ids can come from a webhook body and end up in a URL path.
    if not valid_id(value):
        raise RazorpayRejected("malformed id")
    return value


def _description(response: httpx.Response) -> str:
    try:
        text = response.json()["error"]["description"]
    except (ValueError, KeyError, TypeError):
        return ""
    return text[:500] if isinstance(text, str) else ""


async def _request(
    method: str,
    path: str,
    *,
    json: dict | None = None,
    params: dict | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    config = require_config_for_call()
    attempts = GET_ATTEMPTS if method == "GET" else 1
    failure: RazorpayError = RazorpayUnavailable("no attempt made")
    async with httpx.AsyncClient(
        base_url=BASE_URL, auth=config, timeout=TIMEOUT, transport=transport
    ) as client:
        for attempt in range(attempts):
            if attempt:
                await asyncio.sleep(RETRY_DELAY * attempt)
            try:
                response = await client.request(
                    method, path, json=json, params=params, headers=headers
                )
            except httpx.HTTPError as exc:
                failure = RazorpayUnavailable(type(exc).__name__)
                continue
            if response.status_code == 429 or response.status_code >= 500:
                failure = RazorpayUnavailable(
                    f"HTTP {response.status_code}", status=response.status_code
                )
                continue
            if response.status_code >= 400:
                logger.warning("Razorpay refused %s: HTTP %s", method, response.status_code)
                raise RazorpayRejected(
                    f"HTTP {response.status_code}",
                    status=response.status_code,
                    description=_description(response),
                )
            try:
                data = response.json()
            except ValueError as exc:
                raise RazorpayUnavailable("unreadable answer") from exc
            if not isinstance(data, dict):
                raise RazorpayUnavailable("unreadable answer")
            return data
    logger.warning("Razorpay %s failed: %s", method, failure)
    raise failure


# The plan loader runs with SUBSCRIPTIONS_ENABLED off, so it passes its own keys.
_override_auth: tuple[str, str] | None = None


def use_keys(key_id: str, key_secret: str) -> None:
    global _override_auth
    _override_auth = (key_id, key_secret)


def require_config_for_call() -> tuple[str, str]:
    if _override_auth is not None:
        return _override_auth
    config = require_config()
    return (config.key_id, config.key_secret)


async def create_plan(
    *, period: str, interval: int, name: str, amount: int, currency: str, notes: dict
) -> dict:
    return await _request(
        "POST",
        "plans",
        json={
            "period": period,
            "interval": interval,
            "item": {"name": name, "amount": amount, "currency": currency},
            "notes": notes,
        },
    )


async def create_subscription(
    *, plan_id: str, total_count: int, expire_by: int, notes: dict
) -> dict:
    return await _request(
        "POST",
        "subscriptions",
        json={
            "plan_id": plan_id,
            "total_count": total_count,
            "quantity": 1,
            "expire_by": expire_by,
            "notes": notes,
        },
    )


async def fetch_subscription(subscription_id: str) -> dict:
    return await _request("GET", f"subscriptions/{_checked(subscription_id)}")


async def cancel_subscription(subscription_id: str, *, at_cycle_end: bool) -> dict:
    return await _request(
        "POST",
        f"subscriptions/{_checked(subscription_id)}/cancel",
        json={"cancel_at_cycle_end": at_cycle_end},
    )


async def subscription_invoices(subscription_id: str) -> list[dict]:
    items: list[dict] = []
    skip = 0
    while True:
        page = (
            await _request(
                "GET",
                "invoices",
                params={"subscription_id": _checked(subscription_id), "count": PAGE, "skip": skip},
            )
        ).get("items") or []
        items.extend(page)
        if len(page) < PAGE:
            return items
        skip += PAGE


async def fetch_invoice(invoice_id: str) -> dict:
    return await _request("GET", f"invoices/{_checked(invoice_id)}")


async def fetch_payment(payment_id: str) -> dict:
    return await _request("GET", f"payments/{_checked(payment_id)}")


async def refund_payment(payment_id: str, *, amount: int, key: str) -> dict:
    """Send one refund. The body depends only on the arguments, because a retry
    must carry the same key and the same body."""
    return await _request(
        "POST",
        f"payments/{_checked(payment_id)}/refund",
        json={"amount": amount, "speed": "normal", "notes": {REFUND_NOTE: key}},
        headers={"X-Refund-Idempotency": key},
    )


async def payment_refunds(payment_id: str) -> list[dict]:
    """Every refund of the payment, whoever made it."""
    path = f"payments/{_checked(payment_id)}/refunds"
    items: list[dict] = []
    while True:
        page = (
            await _request("GET", path, params={"count": PAGE, "skip": len(items)})
        ).get("items") or []
        items.extend(page)
        if len(page) < PAGE:
            return items


async def _recent(path: str, since: int, until: int) -> list[dict]:
    items: list[dict] = []
    skip = 0
    while True:
        page = (
            await _request(
                "GET", path, params={"from": since, "to": until, "count": PAGE, "skip": skip}
            )
        ).get("items") or []
        items.extend(page)
        if len(page) < PAGE:
            return items
        skip += PAGE


async def recent_subscriptions(since: int, until: int) -> list[dict]:
    return await _recent("subscriptions", since, until)


async def recent_payments(since: int, until: int) -> list[dict]:
    return await _recent("payments", since, until)
