"""Calm, client-facing errors of the subscription routes."""

from __future__ import annotations

from app.exceptions import BaseAppException


def not_available() -> BaseAppException:
    return BaseAppException(
        "Online payments are not available yet. Please contact AV support.",
        "PAYMENTS_NOT_AVAILABLE",
        503,
    )


def provider_unavailable() -> BaseAppException:
    return BaseAppException(
        "We could not reach the payment service. Please try again in a few minutes.",
        "PAYMENT_PROVIDER_UNAVAILABLE",
        502,
    )


def not_found(what: str = "This item") -> BaseAppException:
    return BaseAppException(f"{what} could not be found.", "NOT_FOUND", 404)
