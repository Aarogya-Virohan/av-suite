from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.aether_settings import aether_settings


@dataclass(frozen=True)
class ProviderResult:
    text: str
    input_tokens: int | None
    output_tokens: int | None


@dataclass(frozen=True)
class ProviderProfile:
    """Reviewed provider contract with a complete serialized-input byte cap.

    Byte length bounds the exact ASCII request we transmit; it is not claimed
    to be a universal token count for arbitrary provider tokenizers.
    """

    endpoint: str
    model: str
    max_input_bytes: int


@dataclass(frozen=True)
class PreparedProviderRequest:
    """Immutable serialized request and conservative clinic-budget reservation."""

    endpoint: str
    model: str
    output_limit: int
    reserved_tokens: int
    body: bytes


class ProviderInputTooLarge(RuntimeError):
    """The complete serialized request exceeds the configured profile bound."""


# Intentionally empty until founders approve a provider and its byte/output
# accounting contract. Unknown endpoints and models fail closed.
SUPPORTED_PROVIDER_PROFILES: dict[tuple[str, str], ProviderProfile] = {}


def _configuration() -> tuple[ProviderProfile, str, int, float]:
    if not aether_settings.valid:
        raise RuntimeError("invalid_aether_settings")
    base = aether_settings.AETHER_API_BASE_URL.strip().rstrip("/")
    key = aether_settings.AETHER_API_KEY.strip()
    model = aether_settings.AETHER_MODEL.strip()
    if not all((base, key, model)):
        raise RuntimeError("provider_configuration_missing")
    profile = SUPPORTED_PROVIDER_PROFILES.get((base, model))
    if profile is None or profile.endpoint != base or profile.model != model:
        raise RuntimeError("unsupported_or_unverified_provider_profile")
    if (
        profile.max_input_bytes < 1
        or aether_settings.AETHER_INPUT_BYTE_LIMIT < 1
        or aether_settings.AETHER_OUTPUT_TOKEN_LIMIT < 1
        or aether_settings.AETHER_PROVIDER_TIMEOUT_SECONDS < 1
        or aether_settings.AETHER_USER_RATE_LIMIT < 1
        or aether_settings.AETHER_USER_RATE_WINDOW_SECONDS < 1
        or aether_settings.AETHER_DAILY_QUESTION_LIMIT < 1
    ):
        raise RuntimeError("invalid_provider_limits")
    return profile, key, aether_settings.AETHER_OUTPUT_TOKEN_LIMIT, aether_settings.AETHER_PROVIDER_TIMEOUT_SECONDS


def validate_provider_configuration() -> None:
    """Fail closed before any tool or provider network request."""
    _configuration()


def _serialize_request(payload: dict[str, Any], model: str, output_limit: int) -> bytes:
    return json.dumps(
        {**payload, "model": model, "max_tokens": output_limit, "stream": False},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def prepare_provider_request(payload: dict[str, Any]) -> PreparedProviderRequest:
    profile, _, output_limit, _ = _configuration()
    # Counting the final serialized bytes covers system text, history, tool
    # schemas, metadata and JSON framing without claiming exact provider tokens.
    body = _serialize_request(payload, profile.model, output_limit)
    input_upper_bound = len(body)
    if input_upper_bound > aether_settings.AETHER_INPUT_BYTE_LIMIT:
        raise ProviderInputTooLarge("input_byte_limit_exceeded")
    if input_upper_bound > profile.max_input_bytes:
        raise ProviderInputTooLarge("provider_input_byte_limit_exceeded")
    # The assistant route currently performs one provider request per question.
    reserved = input_upper_bound + output_limit
    return PreparedProviderRequest(
        endpoint=profile.endpoint,
        model=profile.model,
        output_limit=output_limit,
        reserved_tokens=reserved,
        body=body,
    )


def token_upper_bound(payload: dict[str, Any]) -> int:
    """Return the conservative serialized-byte-plus-output budget reservation."""
    return prepare_provider_request(payload).reserved_tokens


async def complete(request: PreparedProviderRequest) -> ProviderResult:
    profile, key, output_limit, timeout = _configuration()
    if (
        request.endpoint != profile.endpoint
        or request.model != profile.model
        or request.output_limit != output_limit
        or len(request.body) > profile.max_input_bytes
        or request.reserved_tokens != len(request.body) + output_limit
    ):
        raise RuntimeError("prepared_provider_request_profile_changed")
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(
            f"{request.endpoint}/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            content=request.body,
        )
        response.raise_for_status()
        data = response.json()
    try:
        content = data["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            raise ValueError("malformed response")
        usage = data.get("usage")
        if not isinstance(usage, dict) or "prompt_tokens" not in usage or "completion_tokens" not in usage:
            return ProviderResult(content, None, None)
        input_tokens, output_tokens = usage["prompt_tokens"], usage["completion_tokens"]
        if (
            type(input_tokens) is not int
            or type(output_tokens) is not int
            or min(input_tokens, output_tokens) < 0
            or output_tokens > output_limit
            or input_tokens + output_tokens > request.reserved_tokens
        ):
            raise ValueError("malformed usage")
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise RuntimeError("provider_response_malformed") from exc
    return ProviderResult(content, input_tokens, output_tokens)
