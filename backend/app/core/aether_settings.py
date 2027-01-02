"""Optional Aether-only configuration, isolated from core API startup."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from pydantic_settings import BaseSettings, SettingsConfigDict


class _AetherEnvironment(BaseSettings):
    AETHER_API_BASE_URL: str | None = None
    AETHER_API_KEY: str | None = None
    AETHER_MODEL: str | None = None
    AETHER_INPUT_BYTE_LIMIT: str | None = None
    AETHER_OUTPUT_TOKEN_LIMIT: str | None = None
    AETHER_PROVIDER_TIMEOUT_SECONDS: str | None = None
    AETHER_USER_RATE_LIMIT: str | None = None
    AETHER_USER_RATE_WINDOW_SECONDS: str | None = None
    AETHER_DAILY_QUESTION_LIMIT: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=True
    )


@dataclass
class AetherSettings:
    AETHER_API_BASE_URL: str = ""
    AETHER_API_KEY: str = ""
    AETHER_MODEL: str = ""
    AETHER_INPUT_BYTE_LIMIT: int = 8192
    AETHER_OUTPUT_TOKEN_LIMIT: int = 1024
    AETHER_PROVIDER_TIMEOUT_SECONDS: int = 60
    AETHER_USER_RATE_LIMIT: int = 10
    AETHER_USER_RATE_WINDOW_SECONDS: int = 60
    AETHER_DAILY_QUESTION_LIMIT: int = 100
    valid: bool = True
    invalid_fields: tuple[str, ...] = ()


_LIMITS = {
    "AETHER_INPUT_BYTE_LIMIT": (8192, 1, 1_000_000),
    "AETHER_OUTPUT_TOKEN_LIMIT": (1024, 1, 8192),
    "AETHER_PROVIDER_TIMEOUT_SECONDS": (60, 1, 900),
    "AETHER_USER_RATE_LIMIT": (10, 1, 10_000),
    "AETHER_USER_RATE_WINDOW_SECONDS": (60, 1, 900),
    "AETHER_DAILY_QUESTION_LIMIT": (100, 1, 100_000),
}


def load_aether_settings(values: Mapping[str, object] | None = None) -> AetherSettings:
    """Load optional settings safely; bad values disable Aether, not the API."""
    raw = values if values is not None else _AetherEnvironment().model_dump()
    parsed = AetherSettings(
        AETHER_API_BASE_URL=str(raw.get("AETHER_API_BASE_URL") or "").strip(),
        AETHER_API_KEY=str(raw.get("AETHER_API_KEY") or "").strip(),
        AETHER_MODEL=str(raw.get("AETHER_MODEL") or "").strip(),
    )
    invalid = []
    for key, (default, minimum, maximum) in _LIMITS.items():
        value = raw.get(key)
        if value is None:
            setattr(parsed, key, default)
            continue
        try:
            numeric = int(str(value).strip())
            if not minimum <= numeric <= maximum:
                raise ValueError
        except (TypeError, ValueError):
            invalid.append(key)
            setattr(parsed, key, default)
        else:
            setattr(parsed, key, numeric)
    parsed.valid = not invalid
    parsed.invalid_fields = tuple(invalid)
    return parsed


aether_settings = load_aether_settings()
