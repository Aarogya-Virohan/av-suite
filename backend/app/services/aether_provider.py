from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import httpx
import tiktoken

from app.core.config import settings


@dataclass(frozen=True)
class ProviderResult:
    text: str
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class ProviderProfile:
    """A reviewed endpoint/model/tokenizer contract.

    `context_window` is the total input-plus-output context limit published by
    the provider for this exact immutable model. Reserving the whole window is
    deliberately conservative and includes chat framing, every message field,
    any tool schema in the serialized request, and maximum output.
    """

    endpoint: str
    model: str
    tokenizer: str
    context_window: int


@dataclass(frozen=True)
class PreparedProviderRequest:
    """The immutable bytes whose full model context was reserved."""

    endpoint: str
    model: str
    tokenizer: str
    output_limit: int
    reserved_tokens: int
    body: bytes


# No provider/model profile is currently admitted. The previously proposed
# GPT-3.5 profile was shut down, and no live profile has an approved token
# accounting contract that fits the clinic's 100,000-token daily ceiling.
# Adding a profile requires a source-backed context limit, tokenizer match,
# canonical endpoint, and a tested immutable request format.
SUPPORTED_PROVIDER_PROFILES: dict[tuple[str, str, str], ProviderProfile] = {}


def _configuration() -> tuple[ProviderProfile, str, int, float]:
    base = settings.AETHER_API_BASE_URL.strip().rstrip("/")
    key = settings.AETHER_API_KEY.strip()
    model = settings.AETHER_MODEL.strip()
    tokenizer_name = settings.AETHER_TOKENIZER.strip()
    if not all((base, key, model, tokenizer_name)):
        raise RuntimeError("provider_configuration_missing")

    try:
        encoding = tiktoken.encoding_for_model(model)
    except KeyError as exc:
        raise RuntimeError("unsupported_model_tokenizer") from exc
    if encoding.name != tokenizer_name:
        raise RuntimeError("model_tokenizer_mismatch")
    profile = SUPPORTED_PROVIDER_PROFILES.get((base, model, tokenizer_name))
    if profile is None:
        raise RuntimeError("unsupported_or_unverified_provider_profile")
    if profile.tokenizer != tokenizer_name:
        raise RuntimeError("model_tokenizer_mismatch")
    if profile.endpoint != base or profile.model != model:
        raise RuntimeError("unsupported_or_unverified_provider_profile")
    if (
        profile.context_window < 1
        or settings.AETHER_INPUT_TOKEN_LIMIT < 1
        or settings.AETHER_OUTPUT_TOKEN_LIMIT != 1024
        or settings.AETHER_PROVIDER_TIMEOUT_SECONDS < 1
        or settings.AETHER_USER_RATE_LIMIT != 10
        or settings.AETHER_USER_RATE_WINDOW_SECONDS != 60
        or not 1 <= settings.AETHER_MAX_MODEL_CALLS_PER_TURN <= 3
        or profile.context_window > 100_000
    ):
        raise RuntimeError("invalid_provider_limits")
    return (
        profile,
        key,
        settings.AETHER_OUTPUT_TOKEN_LIMIT,
        settings.AETHER_PROVIDER_TIMEOUT_SECONDS,
    )


def validate_provider_configuration() -> None:
    """Fail closed before any tool or provider network request."""
    _configuration()


def _serialize_request(payload: dict[str, Any], model: str, output_limit: int) -> bytes:
    # Serialize once. These exact bytes are retained through reservation and
    # transmission; no mutable payload object is re-serialized after reserve.
    return json.dumps(
        {
            **payload,
            "model": model,
            "max_tokens": output_limit,
            "stream": False,
        },
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("ascii")


def prepare_provider_request(payload: dict[str, Any]) -> PreparedProviderRequest:
    profile, _, output_limit, _ = _configuration()
    # This exact UTF-8/ASCII JSON includes all provider-bound text, request
    # metadata and tools/schemas (if any). A candidate profile is only admitted
    # when its documented context cap bounds all provider-visible input. The
    # complete cap, rather than a guessed framing constant, is reserved.
    body = _serialize_request(payload, profile.model, output_limit)
    encoding = tiktoken.get_encoding(profile.tokenizer)
    content_token_upper = max(len(encoding.encode(body.decode("ascii"))), len(body))
    if content_token_upper + output_limit > profile.context_window:
        raise RuntimeError("input_token_limit_exceeded")
    if content_token_upper > settings.AETHER_INPUT_TOKEN_LIMIT:
        raise RuntimeError("input_token_limit_exceeded")
    return PreparedProviderRequest(
        endpoint=profile.endpoint,
        model=profile.model,
        tokenizer=profile.tokenizer,
        output_limit=output_limit,
        reserved_tokens=profile.context_window,
        body=body,
    )


def token_upper_bound(payload: dict[str, Any]) -> int:
    """Return a profile-backed bound, never an approximate estimate."""
    return prepare_provider_request(payload).reserved_tokens


async def complete(request: PreparedProviderRequest) -> ProviderResult:
    profile, key, output_limit, timeout = _configuration()
    if (
        request.endpoint != profile.endpoint
        or request.model != profile.model
        or request.tokenizer != profile.tokenizer
        or request.output_limit != output_limit
        or request.reserved_tokens != profile.context_window
    ):
        raise RuntimeError("prepared_provider_request_profile_changed")
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(
            f"{request.endpoint}/chat/completions",
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
            content=request.body,
        )
        response.raise_for_status()
        data = response.json()
    try:
        content = data["choices"][0]["message"]["content"]
        usage = data["usage"]
        input_tokens, output_tokens = usage["prompt_tokens"], usage["completion_tokens"]
        if (
            not isinstance(content, str)
            or type(input_tokens) is not int
            or type(output_tokens) is not int
            or min(input_tokens, output_tokens) < 0
            or input_tokens > settings.AETHER_INPUT_TOKEN_LIMIT
            or output_tokens > settings.AETHER_OUTPUT_TOKEN_LIMIT
            or input_tokens + output_tokens > request.reserved_tokens
        ):
            raise ValueError("malformed response")
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise RuntimeError("provider_usage_missing_or_malformed") from exc
    return ProviderResult(content, input_tokens, output_tokens)
