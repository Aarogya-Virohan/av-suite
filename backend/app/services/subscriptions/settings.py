"""Payment settings, read from the same .env as the rest of the app.

A wrong combination turns payments off and logs one line without any value. The
application itself always starts.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import settings as app_settings
from app.services.subscriptions import errors
from app.services.subscriptions.states import gstin_matches, normalize_state

logger = logging.getLogger(__name__)


class SubscriptionSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: SecretStr = SecretStr("")
    RAZORPAY_WEBHOOK_SECRET: SecretStr = SecretStr("")
    # A string on purpose: a typo must switch payments off, not stop the app.
    SUBSCRIPTIONS_ENABLED: str = "false"
    SUBSCRIPTION_SELLER_STATE: str = ""
    SUBSCRIPTION_SAC_CODE: str = ""
    SUBSCRIPTION_SELLER_NAME: str = ""
    SUBSCRIPTION_SELLER_ADDRESS: str = ""
    SUBSCRIPTION_SELLER_GSTIN: str = ""


@dataclass(frozen=True)
class PaymentConfig:
    key_id: str
    key_secret: str = field(repr=False)
    webhook_secret: str = field(repr=False)
    seller_state: str | None
    sac_code: str | None
    live: bool


@dataclass(frozen=True)
class SellerDetails:
    """AV as printed on its own invoices."""

    name: str
    address: str
    gstin: str
    state: str


def is_production() -> bool:
    return (app_settings.ENVIRONMENT or "").strip().lower() == "production"


def key_problem(key_id: str, key_secret: str) -> str | None:
    """Why this key pair may not be used in this environment, or None."""
    if not key_id or not key_secret:
        return "the Razorpay key id or secret is empty"
    if is_production() and not key_id.startswith("rzp_live_"):
        return "production accepts only live Razorpay keys"
    if not is_production() and not key_id.startswith("rzp_test_"):
        return "only test Razorpay keys are accepted outside production"
    return None


def seller_details(raw: SubscriptionSettings | None = None) -> SellerDetails | None:
    """The seller, or None when a value is missing or the GSTIN does not fit the
    state. Does not depend on payments being on: issued invoices need it too."""
    raw = raw or SubscriptionSettings()
    name = raw.SUBSCRIPTION_SELLER_NAME.strip()
    address = raw.SUBSCRIPTION_SELLER_ADDRESS.strip()
    gstin = raw.SUBSCRIPTION_SELLER_GSTIN.strip().upper()
    state = normalize_state(raw.SUBSCRIPTION_SELLER_STATE)
    if not name or not address or state is None or not gstin_matches(gstin, state):
        return None
    return SellerDetails(name, address, gstin, state)


@lru_cache(maxsize=1)
def payment_config() -> PaymentConfig | None:
    """The usable configuration, or None when payments are off. Cached, so a
    problem is logged once per process."""
    raw = SubscriptionSettings()
    if raw.SUBSCRIPTIONS_ENABLED.strip().lower() not in {"true", "1", "yes", "on"}:
        return None
    key_id = raw.RAZORPAY_KEY_ID.strip()
    key_secret = raw.RAZORPAY_KEY_SECRET.get_secret_value().strip()
    webhook_secret = raw.RAZORPAY_WEBHOOK_SECRET.get_secret_value().strip()
    seller = normalize_state(raw.SUBSCRIPTION_SELLER_STATE)
    sac = raw.SUBSCRIPTION_SAC_CODE.strip() or None
    live = is_production()

    problem = key_problem(key_id, key_secret)
    if problem is None and not webhook_secret:
        problem = "RAZORPAY_WEBHOOK_SECRET is empty"
    if problem is None and raw.SUBSCRIPTION_SELLER_STATE.strip() and seller is None:
        problem = "SUBSCRIPTION_SELLER_STATE is not a known state name"
    if problem is None and sac is not None and len(sac) > 8:
        problem = "SUBSCRIPTION_SAC_CODE is longer than 8 characters"
    if problem is None and live and (seller is None or sac is None):
        problem = "live payments need SUBSCRIPTION_SELLER_STATE and SUBSCRIPTION_SAC_CODE"
    if problem is None and live and seller_details(raw) is None:
        problem = (
            "live payments need SUBSCRIPTION_SELLER_NAME, SUBSCRIPTION_SELLER_ADDRESS and a "
            "SUBSCRIPTION_SELLER_GSTIN that fits SUBSCRIPTION_SELLER_STATE"
        )
    if problem is not None:
        logger.error("Payments are switched off: %s.", problem)
        return None
    return PaymentConfig(key_id, key_secret, webhook_secret, seller, sac, live)


def require_config() -> PaymentConfig:
    config = payment_config()
    if config is None:
        raise errors.not_available()
    return config
