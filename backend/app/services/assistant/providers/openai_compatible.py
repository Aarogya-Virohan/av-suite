from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.services.assistant.errors import (
    ProviderAuthenticationFailure,
    ProviderConnectionFailure,
    ProviderContextOverflow,
    ProviderInvalidResponse,
    ProviderInvalidToolCall,
    ProviderOutputLimit,
    ProviderRateLimited,
    ProviderRequestRejected,
    ProviderServerUnavailable,
    ProviderTimeout,
)
from app.services.assistant.providers.protocol import (
    ModelCompletion,
    ModelToolCall,
    UsageMetadata,
)

logger = logging.getLogger(__name__)
MAX_PROVIDER_RESPONSE_BYTES = 64 * 1024
MAX_PROVIDER_ERROR_BYTES = 4 * 1024
MAX_CONTENT_CHARS = 8000
MAX_TOOL_CALLS = 8
MAX_TOOL_ARGUMENT_CHARS = 4096
MAX_RETRY_BACKOFF_SECONDS = 2.0


class _DuplicateJsonKey(ValueError):
    pass


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise _DuplicateJsonKey("duplicate JSON key")
        value[key] = item
    return value


def _strict_json(raw: bytes | str) -> Any:
    return json.loads(
        raw,
        object_pairs_hook=_strict_object,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid JSON constant")),
    )


def _resolve_schema_ref(schema: dict[str, Any], root: dict[str, Any]) -> dict[str, Any]:
    ref = schema.get("$ref")
    if ref is None:
        return schema
    if not isinstance(ref, str) or not ref.startswith("#/"):
        raise ValueError("unsupported schema reference")
    value: Any = root
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(value, dict) or part not in value:
            raise ValueError("invalid schema reference")
        value = value[part]
    if not isinstance(value, dict):
        raise ValueError("invalid schema reference")
    return value


def _matches_schema(value: Any, schema: dict[str, Any], root: dict[str, Any], depth: int = 0) -> bool:
    if depth > 20 or not isinstance(schema, dict):
        return False
    schema = _resolve_schema_ref(schema, root)
    if "anyOf" in schema:
        variants = schema["anyOf"]
        return isinstance(variants, list) and any(
            _matches_schema(value, variant, root, depth + 1)
            for variant in variants if isinstance(variant, dict)
        )
    if "oneOf" in schema:
        variants = schema["oneOf"]
        return isinstance(variants, list) and sum(
            _matches_schema(value, variant, root, depth + 1)
            for variant in variants if isinstance(variant, dict)
        ) == 1

    kind = schema.get("type")
    kinds = kind if isinstance(kind, list) else [kind] if kind else []
    if kinds:
        matches = {
            "object": lambda v: isinstance(v, dict),
            "array": lambda v: isinstance(v, list),
            "string": lambda v: isinstance(v, str),
            "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
            "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v),
            "boolean": lambda v: isinstance(v, bool),
            "null": lambda v: v is None,
        }
        if not any(check(value) for name in kinds if (check := matches.get(name))):
            return False

    if "enum" in schema and value not in schema["enum"]:
        return False
    if "const" in schema and value != schema["const"]:
        return False

    if isinstance(value, dict):
        required = schema.get("required", [])
        properties = schema.get("properties", {})
        if not isinstance(required, list) or any(not isinstance(k, str) for k in required):
            return False
        if any(key not in value for key in required):
            return False
        if not isinstance(properties, dict):
            return False
        additional = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in properties:
                if not _matches_schema(item, properties[key], root, depth + 1):
                    return False
            elif additional is False:
                return False
            elif isinstance(additional, dict) and not _matches_schema(item, additional, root, depth + 1):
                return False
        if len(value) < schema.get("minProperties", 0):
            return False
        if len(value) > schema.get("maxProperties", math.inf):
            return False
    elif isinstance(value, list):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", math.inf):
            return False
        items = schema.get("items")
        if isinstance(items, dict) and any(not _matches_schema(v, items, root, depth + 1) for v in value):
            return False
    elif isinstance(value, str):
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", math.inf):
            return False
        pattern = schema.get("pattern")
        if pattern is not None and (not isinstance(pattern, str) or re.search(pattern, value) is None):
            return False
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if value < schema.get("minimum", -math.inf) or value > schema.get("maximum", math.inf):
            return False
        if value < schema.get("exclusiveMinimum", -math.inf) or value > schema.get("exclusiveMaximum", math.inf):
            return False
    return True


def _parse_retry_after(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        try:
            retry_at = parsedate_to_datetime(value)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            seconds = (retry_at - datetime.now(timezone.utc)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return None
    return max(0.0, seconds) if math.isfinite(seconds) else None


def _error_code(body: bytes) -> str | None:
    try:
        value = _strict_json(body)
        error = value.get("error") if isinstance(value, dict) else None
        code = (error.get("code") or error.get("type")) if isinstance(error, dict) else None
        return code if isinstance(code, str) else None
    except (ValueError, TypeError):
        return None


class OpenAICompatibleProvider:
    """Bounded OpenAI-compatible chat adapter; provider output remains untrusted."""

    provider_id = "openai_compatible"

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout_seconds: float = 45.0,
        temperature: float = 0.1,
        max_output_tokens: int = 512,
        max_input_bytes: int = 65536,
        max_retries: int = 1,
        retry_backoff_seconds: float = 0.25,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        normalized_base_url = base_url.strip()
        parsed_url = urlsplit(normalized_base_url)
        if (
            parsed_url.scheme not in {"http", "https"}
            or not parsed_url.netloc
            or parsed_url.username is not None
            or parsed_url.password is not None
            or parsed_url.query
            or parsed_url.fragment
        ):
            raise ValueError("Provider base URL must be an absolute HTTP(S) URL without credentials or query data")
        if not model.strip():
            raise ValueError("Aether provider model must be configured")
        if len(model.strip()) > 200 or "\r" in model or "\n" in model:
            raise ValueError("Aether provider model identifier is invalid")
        if not math.isfinite(timeout_seconds) or not 0 < timeout_seconds <= 120:
            raise ValueError("Provider timeout must be between 0 and 120 seconds")
        if not math.isfinite(temperature) or not 0 <= temperature <= 2:
            raise ValueError("Provider temperature must be between 0 and 2")
        if not 1 <= max_output_tokens <= 2048:
            raise ValueError("Provider output-token limit is out of range")
        if not 1024 <= max_input_bytes <= 1024 * 1024:
            raise ValueError("Provider input-size limit is out of range")
        if max_retries not in (0, 1):
            raise ValueError("Provider retries are limited to zero or one")
        if not math.isfinite(retry_backoff_seconds) or not 0 <= retry_backoff_seconds <= MAX_RETRY_BACKOFF_SECONDS:
            raise ValueError("Provider retry backoff is out of range")

        self._url = f"{normalized_base_url.rstrip('/')}/chat/completions"
        self._model = model.strip()
        self._api_key = api_key.strip() if api_key and api_key.strip() else None
        self._timeout = httpx.Timeout(timeout_seconds, connect=min(5.0, timeout_seconds))
        self._temperature = temperature
        self._max_output_tokens = max_output_tokens
        self._max_input_bytes = max_input_bytes
        self._max_retries = max_retries
        self._retry_backoff_seconds = retry_backoff_seconds
        self._client = client

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        tools_enabled: bool,
    ) -> ModelCompletion:
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "stream": False,
            "temperature": self._temperature,
            "max_tokens": self._max_output_tokens,
        }
        offered_tools = tools if tools_enabled else []
        if offered_tools:
            payload.update(tools=offered_tools, tool_choice="auto", parallel_tool_calls=False)
        try:
            request_bytes = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        except (TypeError, ValueError, UnicodeError):
            raise ProviderInvalidResponse("Aether could not prepare a valid provider request.") from None
        if len(request_bytes) > self._max_input_bytes:
            raise ProviderContextOverflow("The conversation exceeds the configured model input limit.")

        retry_count = 0
        started = time.monotonic()
        while True:
            try:
                body = await self._post(request_bytes)
                completion = self._parse_completion(body, offered_tools)
                duration_ms = round((time.monotonic() - started) * 1000)
                usage = completion.usage
                logger.info(
                    "Aether provider request completed",
                    extra={
                        "provider_id": self.provider_id,
                        "model_id": self._model,
                        "duration_ms": duration_ms,
                        "input_tokens": usage.input_tokens if usage else None,
                        "output_tokens": usage.output_tokens if usage else None,
                        "success": True,
                        "failure_category": None,
                        "retry_count": retry_count,
                    },
                )
                return completion
            except (ProviderTimeout, ProviderConnectionFailure, ProviderRateLimited, ProviderServerUnavailable) as exc:
                retryable = not isinstance(exc, ProviderRateLimited) or (
                    exc.retry_after_seconds is None
                    or exc.retry_after_seconds <= MAX_RETRY_BACKOFF_SECONDS
                )
                if retry_count < self._max_retries and retryable:
                    delay = (
                        exc.retry_after_seconds
                        if isinstance(exc, ProviderRateLimited) and exc.retry_after_seconds is not None
                        else self._retry_backoff_seconds * (2 ** retry_count)
                    )
                    retry_count += 1
                    await asyncio.sleep(min(delay, MAX_RETRY_BACKOFF_SECONDS))
                    continue
                category = type(exc).__name__
                logger.warning(
                    "Aether provider request failed",
                    extra={
                        "provider_id": self.provider_id,
                        "model_id": self._model,
                        "duration_ms": round((time.monotonic() - started) * 1000),
                        "success": False,
                        "failure_category": category,
                        "retry_count": retry_count,
                    },
                )
                raise
            except (ProviderAuthenticationFailure, ProviderInvalidResponse, ProviderInvalidToolCall,
                    ProviderContextOverflow, ProviderOutputLimit, ProviderRequestRejected) as exc:
                logger.warning(
                    "Aether provider request failed",
                    extra={
                        "provider_id": self.provider_id,
                        "model_id": self._model,
                        "duration_ms": round((time.monotonic() - started) * 1000),
                        "success": False,
                        "failure_category": type(exc).__name__,
                        "retry_count": retry_count,
                    },
                )
                raise

    async def _post(self, request_bytes: bytes) -> bytes:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        try:
            if self._client is not None:
                return await self._send(self._client, request_bytes, headers)
            async with httpx.AsyncClient(follow_redirects=False) as client:
                return await self._send(client, request_bytes, headers)
        except httpx.TimeoutException:
            raise ProviderTimeout("The model provider request timed out.") from None
        except (httpx.ConnectError, httpx.NetworkError, httpx.RemoteProtocolError):
            raise ProviderConnectionFailure("The model provider could not be reached.") from None
        except httpx.RequestError:
            raise ProviderConnectionFailure("The model provider could not be reached.") from None

    async def _send(self, client: httpx.AsyncClient, request_bytes: bytes, headers: dict[str, str]) -> bytes:
        response_body = bytearray()
        async with client.stream(
            "POST", self._url, content=request_bytes, headers=headers,
            timeout=self._timeout, follow_redirects=False,
        ) as response:
            limit = MAX_PROVIDER_RESPONSE_BYTES if response.status_code < 400 else MAX_PROVIDER_ERROR_BYTES
            async for chunk in response.aiter_bytes():
                if len(response_body) + len(chunk) > limit:
                    if response.status_code >= 400:
                        break
                    raise ProviderInvalidResponse("The model provider response exceeded the size limit.")
                response_body.extend(chunk)
            status = response.status_code
            if status in (401, 403):
                raise ProviderAuthenticationFailure("The model provider rejected its configured credentials.")
            if status == 429:
                raise ProviderRateLimited(
                    "The model provider is rate limited.",
                    retry_after_seconds=_parse_retry_after(response.headers.get("retry-after")),
                )
            if status == 408:
                raise ProviderTimeout("The model provider request timed out.")
            if status >= 500:
                raise ProviderServerUnavailable("The model provider is temporarily unavailable.")
            if status in (400, 413):
                if _error_code(bytes(response_body)) in {
                    "context_length_exceeded", "context_window_exceeded", "input_too_long"
                }:
                    raise ProviderContextOverflow("The request exceeds the model context limit.")
                if status == 413:
                    raise ProviderContextOverflow("The request exceeds the model context limit.")
                raise ProviderRequestRejected("The model provider rejected the request.")
            if status >= 400:
                raise ProviderRequestRejected("The model provider rejected the request.")
        return bytes(response_body)

    def _parse_completion(self, raw_body: bytes, offered_tools: list[dict[str, Any]]) -> ModelCompletion:
        try:
            body = _strict_json(raw_body)
            if not isinstance(body, dict):
                raise ValueError("response must be an object")
            choices = body.get("choices")
            if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
                raise ValueError("response must contain exactly one choice")
            message = choices[0].get("message")
            if not isinstance(message, dict):
                raise ValueError("choice is missing a message")
            content = message.get("content")
            if content is not None and (not isinstance(content, str) or len(content) > MAX_CONTENT_CHARS):
                raise ValueError("response content is invalid")
            finish_reason = choices[0].get("finish_reason")
            if finish_reason is not None and not isinstance(finish_reason, str):
                raise ValueError("finish reason is invalid")
            usage = self._parse_usage(body.get("usage"))
            raw_calls = message.get("tool_calls", [])
            if raw_calls is None:
                raw_calls = []
            if not isinstance(raw_calls, list) or len(raw_calls) > MAX_TOOL_CALLS:
                raise ValueError("tool call list is invalid")
            allowed = self._offered_schema_map(offered_tools)
            calls: list[ModelToolCall] = []
            seen_ids: set[str] = set()
            for item in raw_calls:
                if not isinstance(item, dict) or item.get("type") != "function":
                    raise ProviderInvalidToolCall("The model provider returned an invalid tool call.")
                function = item.get("function")
                if not isinstance(function, dict):
                    raise ProviderInvalidToolCall("The model provider returned an invalid tool call.")
                call_id, name, arguments = item.get("id"), function.get("name"), function.get("arguments")
                if (
                    not isinstance(call_id, str)
                    or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", call_id) is None
                    or call_id in seen_ids
                    or not isinstance(name, str) or not name or len(name) > 80
                    or not isinstance(arguments, str) or len(arguments) > MAX_TOOL_ARGUMENT_CHARS
                ):
                    raise ProviderInvalidToolCall("The model provider returned an invalid tool call.")
                schema = allowed.get(name)
                if schema is None:
                    raise ProviderInvalidToolCall("The model requested a tool that was not provided.")
                try:
                    parsed_args = _strict_json(arguments)
                except (ValueError, TypeError):
                    raise ProviderInvalidToolCall("The model returned malformed tool arguments.") from None
                if not isinstance(parsed_args, dict) or not _matches_schema(parsed_args, schema, schema):
                    raise ProviderInvalidToolCall("The model returned tool arguments outside the approved schema.")
                calls.append(ModelToolCall(id=call_id, name=name, arguments=arguments))
                seen_ids.add(call_id)
            if (content is None or not content.strip()) and not calls:
                raise ProviderInvalidResponse("The model provider returned an empty response.")
            return ModelCompletion(
                content=content,
                tool_calls=tuple(calls),
                usage=usage,
                finish_reason=finish_reason,
                provider_id=self.provider_id,
                model_id=self._model,
            )
        except ProviderInvalidToolCall:
            raise
        except ProviderInvalidResponse:
            raise
        except (KeyError, TypeError, ValueError, _DuplicateJsonKey):
            raise ProviderInvalidResponse("The model provider returned an invalid response.") from None

    @staticmethod
    def _offered_schema_map(tools: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        for item in tools:
            if not isinstance(item, dict):
                raise ProviderInvalidResponse("Aether tool definitions are invalid.")
            function = item.get("function")
            if not isinstance(function, dict):
                raise ProviderInvalidResponse("Aether tool definitions are invalid.")
            name, parameters = function.get("name"), function.get("parameters")
            if not isinstance(name, str) or not isinstance(parameters, dict) or name in result:
                raise ProviderInvalidResponse("Aether tool definitions are invalid.")
            result[name] = parameters
        return result

    @staticmethod
    def _parse_usage(value: Any) -> UsageMetadata | None:
        if value is None:
            return None
        if not isinstance(value, dict):
            raise ProviderInvalidResponse("The model provider returned invalid usage metadata.")
        normalized: dict[str, int | None] = {}
        for source, target in (
            ("prompt_tokens", "input_tokens"),
            ("completion_tokens", "output_tokens"),
            ("total_tokens", "total_tokens"),
        ):
            count = value.get(source)
            if count is not None and (not isinstance(count, int) or isinstance(count, bool) or count < 0):
                raise ProviderInvalidResponse("The model provider returned invalid usage metadata.")
            normalized[target] = count
        return UsageMetadata(**normalized)
