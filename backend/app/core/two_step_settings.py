"""Settings for two-step sign-in of clinic users (lane AUTH-b).

Kept out of app/core/config.py on purpose. CLINIC_MFA_KEY is a Fernet key,
separate from PLATFORM_MFA_KEY (Control Center operators).

No key, or a key that is not a valid Fernet key: the app still starts and
sign-in works as before for everyone who has not turned two-step on. Turning it
on is not offered, and a clinic policy is not enforced. Anyone who already has
it on is never let in without a code: the code step answers 503 until the key
is back.
"""

from __future__ import annotations

import base64
import logging

from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class TwoStepSettings(BaseSettings):
    CLINIC_MFA_KEY: str | None = None

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


def _valid_fernet_key(value: str | None) -> str | None:
    if not value:
        return None
    try:
        if len(base64.urlsafe_b64decode(value.encode("ascii"))) == 32:
            return value
    except Exception:  # noqa: BLE001
        pass
    logger.error("CLINIC_MFA_KEY is set but is not a valid Fernet key; two-step setup is off")
    return None


def clinic_mfa_key() -> str | None:
    """The key, read on every call so tests (and a restart) can change it."""
    return _valid_fernet_key(TwoStepSettings().CLINIC_MFA_KEY)
