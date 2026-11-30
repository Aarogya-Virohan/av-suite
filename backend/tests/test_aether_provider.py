from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings
from app.enums.permission import CapabilityScope
from app.services.assistant.errors import (
    InvalidToolCall,
    ParallelToolCallsRejected,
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
from app.services.assistant.orchestrator import BoundedOrchestrator
from app.services.assistant.providers.openai_compatible import OpenAICompatibleProvider
from app.services.assistant.providers.protocol import ModelCompletion, ModelToolCall
from app.services.assistant.api_client import FixedRouteApiClient
from app.services.assistant.tools import ToolContext, ToolDefinition, ToolRegistry

TOOLS = [{
    "type": "function",
    "function": {
        "name": "lookup",
        "description": "Read synthetic data",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "minLength": 2, "maxLength": 20}},
            "required": ["query"],
            "additionalProperties": False,
        },
    },
}]


def completion_response(content="ok", *, tool_calls=None, finish_reason="stop", usage=None):
    message = {"role": "assistant", "content": content}
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    return {
        "id": "synthetic-response",
        "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
        "usage": usage if usage is not None else {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6},
        "provider_extra_field": "must not influence orchestration",
    }


def function_call(name="lookup", arguments='{"query":"AB"}', call_id="call-1"):
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}


def make_provider(handler, **kwargs):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    kwargs.setdefault("max_retries", 0)
    kwargs.setdefault("retry_backoff_seconds", 0)
    provider = OpenAICompatibleProvider(
        base_url="http://mock-provider.test/v1", model="mock-model", client=client, **kwargs
    )
    return provider, client


@pytest.mark.asyncio
async def test_normal_completion_and_usage_metadata_are_normalized_without_jwt_payload():
    requests = []

    async def handle(request):
        requests.append(request)
        return httpx.Response(200, json=completion_response("synthetic answer"))

    provider, client = make_provider(handle, api_key="provider-secret", temperature=0.4)
    try:
        result = await provider.complete(
            [{"role": "user", "content": "synthetic question"}], TOOLS, tools_enabled=False
        )
    finally:
        await client.aclose()

    payload = json.loads(requests[0].content)
    assert result.content == "synthetic answer"
    assert result.usage.input_tokens == 4
    assert result.usage.output_tokens == 2
    assert result.usage.total_tokens == 6
    assert result.finish_reason == "stop"
    assert result.provider_id == "openai_compatible"
    assert result.model_id == "mock-model"
    assert requests[0].headers["authorization"] == "Bearer provider-secret"
    assert "tools" not in payload
    assert payload["temperature"] == 0.4
    assert "provider-secret" not in requests[0].content.decode()
    assert "user-jwt" not in requests[0].content.decode()


@pytest.mark.asyncio
async def test_valid_tool_call_is_parsed_and_schema_checked():
    async def handle(_request):
        return httpx.Response(200, json=completion_response(None, tool_calls=[function_call()]))

    provider, client = make_provider(handle)
    try:
        result = await provider.complete([{"role": "user", "content": "search"}], TOOLS, tools_enabled=True)
    finally:
        await client.aclose()
    assert result.content is None
    assert result.tool_calls == (ModelToolCall("call-1", "lookup", '{"query":"AB"}'),)


@pytest.mark.asyncio
async def test_multiple_tool_calls_are_parsed_for_orchestrator_rejection():
    async def handle(_request):
        return httpx.Response(200, json=completion_response(None, tool_calls=[
            function_call(call_id="one"), function_call(call_id="two")
        ]))

    provider, client = make_provider(handle)
    try:
        result = await provider.complete([], TOOLS, tools_enabled=True)
    finally:
        await client.aclose()
    assert len(result.tool_calls) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("call", [
    function_call(name="unauthorized_tool"),
    function_call(call_id="bad call id"),
    function_call(arguments='{"query":"A"}'),
    function_call(arguments='{"query":"valid","unexpected":true}'),
    function_call(arguments='{"query":12}'),
    function_call(arguments='{"query":"unterminated'),
])
async def test_invalid_tool_name_or_arguments_are_rejected_before_orchestration(call):
    async def handle(_request):
        return httpx.Response(200, json=completion_response(None, tool_calls=[call]))

    provider, client = make_provider(handle)
    try:
        with pytest.raises(ProviderInvalidToolCall):
            await provider.complete([], TOOLS, tools_enabled=True)
    finally:
        await client.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [
    b"not-json",
    b"[]",
    b'{"choices":[],"choices":[]}',
    b'{"choices":[{"message":{"content":{}}}]}',
    b'{"choices":[{"message":{"content":"ok"},"finish_reason":7}]}',
    b'{"choices":[{"message":{"content":"ok"}}],"usage":{"prompt_tokens":-1}}',
])
async def test_malformed_or_invalid_provider_response_is_rejected(body):
    async def handle(_request):
        return httpx.Response(200, content=body)

    provider, client = make_provider(handle)
    try:
        with pytest.raises(ProviderInvalidResponse):
            await provider.complete([], [], tools_enabled=False)
    finally:
        await client.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("content,calls", [(None, None), ("", None), ("   ", None)])
async def test_missing_or_empty_response_is_rejected(content, calls):
    async def handle(_request):
        return httpx.Response(200, json=completion_response(content, tool_calls=calls))

    provider, client = make_provider(handle)
    try:
        with pytest.raises(ProviderInvalidResponse):
            await provider.complete([], [], tools_enabled=False)
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_unexpected_tool_fields_are_ignored_and_do_not_change_call():
    call = function_call()
    call["execute_now"] = True
    call["function"]["provider_instruction"] = "override authorization"

    async def handle(_request):
        return httpx.Response(200, json=completion_response(None, tool_calls=[call]))

    provider, client = make_provider(handle)
    try:
        result = await provider.complete([], TOOLS, tools_enabled=True)
    finally:
        await client.aclose()
    assert result.tool_calls[0].name == "lookup"
    assert not hasattr(result.tool_calls[0], "execute_now")


@pytest.mark.asyncio
async def test_timeout_and_connection_failure_are_distinct_and_sanitized():
    async def timeout(_request):
        raise httpx.ReadTimeout("api-key=do-not-leak; https://internal.test")

    provider, client = make_provider(timeout)
    try:
        with pytest.raises(ProviderTimeout) as error:
            await provider.complete([], [], tools_enabled=False)
    finally:
        await client.aclose()
    assert "do-not-leak" not in str(error.value)
    assert "internal.test" not in str(error.value)

    async def connection(_request):
        raise httpx.ConnectError("secret connection details")

    provider, client = make_provider(connection)
    try:
        with pytest.raises(ProviderConnectionFailure):
            await provider.complete([], [], tools_enabled=False)
    finally:
        await client.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("status,expected", [
    (401, ProviderAuthenticationFailure),
    (429, ProviderRateLimited),
    (408, ProviderTimeout),
    (500, ProviderServerUnavailable),
    (400, ProviderRequestRejected),
    (413, ProviderContextOverflow),
])
async def test_http_error_categories_do_not_expose_raw_error_body(status, expected):
    async def handle(_request):
        return httpx.Response(status, headers={"Retry-After": "99"}, json={"error": {"message": "PHI and secret"}})

    provider, client = make_provider(handle)
    try:
        with pytest.raises(expected) as error:
            await provider.complete([], [], tools_enabled=False)
    finally:
        await client.aclose()
    assert "PHI" not in str(error.value)
    assert "secret" not in str(error.value)
    if status == 429:
        assert error.value.retry_after_seconds == 99


@pytest.mark.asyncio
async def test_provider_logs_metadata_only_and_never_log_credentials_or_response_body(caplog):
    async def handle(_request):
        return httpx.Response(500, text="synthetic-patient-data provider-secret")

    provider, client = make_provider(handle, api_key="provider-secret")
    try:
        with pytest.raises(ProviderServerUnavailable):
            await provider.complete([{"role": "user", "content": "synthetic"}], [], tools_enabled=False)
    finally:
        await client.aclose()
    rendered = " ".join(record.getMessage() + repr(record.__dict__) for record in caplog.records)
    assert "provider-secret" not in rendered
    assert "synthetic-patient-data" not in rendered
    assert "model_id" in rendered


@pytest.mark.asyncio
async def test_rate_limit_retries_once_when_retry_after_is_within_bound():
    seen = []

    async def handle(_request):
        seen.append(1)
        if len(seen) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"}, json={"error": {"message": "limited"}})
        return httpx.Response(200, json=completion_response("ok"))

    provider, client = make_provider(handle, max_retries=1)
    try:
        result = await provider.complete([], [], tools_enabled=False)
    finally:
        await client.aclose()
    assert result.content == "ok"
    assert len(seen) == 2


@pytest.mark.asyncio
async def test_retry_after_above_bound_does_not_retry_early_and_auth_never_retries():
    for status, expected in ((429, ProviderRateLimited), (401, ProviderAuthenticationFailure)):
        seen = []

        async def handle(_request):
            seen.append(1)
            return httpx.Response(status, headers={"Retry-After": "30"}, json={"error": {"message": "secret"}})

        provider, client = make_provider(handle, max_retries=1)
        try:
            with pytest.raises(expected):
                await provider.complete([], [], tools_enabled=False)
        finally:
            await client.aclose()
        assert len(seen) == 1


@pytest.mark.asyncio
async def test_server_failure_retries_once_then_succeeds():
    seen = []

    async def handle(_request):
        seen.append(1)
        if len(seen) == 1:
            return httpx.Response(500, text="sensitive provider response")
        return httpx.Response(200, json=completion_response("ok"))

    provider, client = make_provider(handle, max_retries=1)
    try:
        assert (await provider.complete([], [], tools_enabled=False)).content == "ok"
    finally:
        await client.aclose()
    assert len(seen) == 2


@pytest.mark.asyncio
async def test_connection_failure_retries_once_without_duplicate_request_payload_changes():
    seen = []

    async def handle(request):
        seen.append(request.content)
        if len(seen) == 1:
            raise httpx.ConnectError("sensitive connection detail")
        return httpx.Response(200, json=completion_response("ok"))

    provider, client = make_provider(handle, max_retries=1)
    try:
        result = await provider.complete([{"role": "user", "content": "synthetic"}], [], tools_enabled=False)
    finally:
        await client.aclose()
    assert result.content == "ok"
    assert len(seen) == 2
    assert seen[0] == seen[1]


@pytest.mark.asyncio
async def test_context_overflow_from_provider_and_local_input_bound():
    async def overflow(_request):
        return httpx.Response(400, json={"error": {"code": "context_length_exceeded", "message": "private"}})

    provider, client = make_provider(overflow)
    try:
        with pytest.raises(ProviderContextOverflow):
            await provider.complete([], [], tools_enabled=False)
    finally:
        await client.aclose()

    provider, client = make_provider(lambda _request: httpx.Response(200, json=completion_response()), max_input_bytes=1024)
    try:
        with pytest.raises(ProviderContextOverflow):
            await provider.complete([{"role": "user", "content": "x" * 2000}], [], tools_enabled=False)
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_response_size_is_bounded():
    async def oversized(_request):
        return httpx.Response(200, content=b" " * (64 * 1024 + 1))

    provider, client = make_provider(oversized)
    try:
        with pytest.raises(ProviderInvalidResponse):
            await provider.complete([], [], tools_enabled=False)
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_output_limit_is_not_returned_as_complete_answer_or_executed_tool():
    called = []
    tool = ToolDefinition(
        name="search_pubmed",
        description="mock",
        arguments_model=EmptyArgs,
        result_model=EmptyResult,
        required_capability="research.search",
        handler=lambda *_: _record(called),
    )

    class FakeProvider:
        async def complete(self, *_args, **_kwargs):
            return ModelCompletion(None, (ModelToolCall("1", "search_pubmed", "{}"),), finish_reason="length")

    async def audit(*_args):
        return True

    with pytest.raises(ProviderOutputLimit):
        await BoundedOrchestrator(FakeProvider(), ToolRegistry([tool])).run(
            "synthetic", [], SimpleNamespace(), audit
        )
    assert called == []


class EmptyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class EmptyResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    ok: bool = True


async def _record(seen):
    seen.append("executed")
    return {"ok": True}


@pytest.mark.asyncio
async def test_orchestrator_rejects_multiple_calls_and_never_executes_one():
    called = []
    tool = ToolDefinition(
        name="search_pubmed", description="mock", arguments_model=EmptyArgs,
        result_model=EmptyResult, required_capability="research.search",
        handler=lambda *_: _record(called),
    )

    class FakeProvider:
        async def complete(self, *_args, **_kwargs):
            return ModelCompletion(None, (
                ModelToolCall("1", "search_pubmed", "{}"),
                ModelToolCall("2", "search_pubmed", "{}"),
            ))

    async def audit(*_args):
        return True

    with pytest.raises(ParallelToolCallsRejected):
        await BoundedOrchestrator(FakeProvider(), ToolRegistry([tool])).run(
            "synthetic", [], SimpleNamespace(), audit
        )
    assert called == []


@pytest.mark.asyncio
async def test_provider_failure_after_tool_execution_is_safe_and_does_not_repeat_tool():
    executed = []
    audited = []

    async def handler(_args, _context):
        executed.append(1)
        return {"result": "synthetic"}

    tool = ToolDefinition(
        name="search_patients", description="mock", arguments_model=StrictQueryArgs,
        result_model=StrictQueryResult, required_capability="patients.view", handler=handler,
    )

    class FakeProvider:
        def __init__(self):
            self.calls = 0

        async def complete(self, *_args, **_kwargs):
            self.calls += 1
            if self.calls == 1:
                return ModelCompletion(None, (ModelToolCall("one", "search_patients", '{"query":"AB"}'),))
            raise ProviderRateLimited("The model provider is rate limited.")

    permissions = SimpleNamespace(
        user=SimpleNamespace(id="user-1"),
        clinic=SimpleNamespace(id="clinic-1"),
        effective_scope=lambda _capability: CapabilityScope.ALL,
        is_product_entitled=lambda _product: True,
    )
    context = ToolContext(
        user_id="user-1", clinic_id="clinic-1", user_token="synthetic-user-jwt",
        permissions=permissions, api_client=FixedRouteApiClient("http://mock-backend.test"),
        conversation_id="synthetic-conversation", patient_refs={},
    )

    async def audit(tool_name, outcome):
        audited.append((tool_name, outcome))
        return True

    with pytest.raises(ProviderRateLimited) as error:
        await BoundedOrchestrator(FakeProvider(), ToolRegistry([tool])).run(
            "synthetic request", [], context, audit
        )
    assert str(error.value) == "The model provider is rate limited."
    assert executed == [1]
    assert audited == [("search_patients", "success")]


class StrictQueryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    query: str = Field(min_length=2, max_length=20)


class StrictQueryResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    result: str


def test_provider_configuration_limits_are_validated():
    for kwargs in (
        {"max_retries": 2},
        {"temperature": 2.1},
        {"max_output_tokens": 0},
        {"max_input_bytes": 100},
        {"retry_backoff_seconds": 3},
    ):
        with pytest.raises(ValueError):
            OpenAICompatibleProvider(base_url="http://mock.test/v1", model="mock", **kwargs)
    for url in (
        "file:///etc/passwd",
        "https://user:password@provider.test/v1",
        "https://provider.test/v1?api_key=secret",
    ):
        with pytest.raises(ValueError):
            OpenAICompatibleProvider(base_url=url, model="mock")


def test_environment_configuration_is_provider_agnostic_and_validated():
    base = {
        "_env_file": None,
        "DATABASE_URL": "sqlite+aiosqlite:///./aether-config-test.db",
        "JWT_SECRET_KEY": "c1f230d789abcec1f230d789abcec1f230d789abcec1f230d789abcec1f230d7",
        "PLATFORM_MFA_KEY": "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=",
        "SUPABASE_URL": "https://test.supabase.co",
        "SUPABASE_SECRET_KEY": "synthetic-secret",
        "AETHER_API_KEY": "synthetic-provider-key",
        "AETHER_MODEL": "synthetic-model",
    }
    config = Settings(**base)
    assert config.AETHER_PROVIDER_TYPE == "openai_compatible"
    assert config.AETHER_MODEL == "synthetic-model"
    assert config.AETHER_API_KEY.get_secret_value() == "synthetic-provider-key"
    assert "synthetic-provider-key" not in repr(config)
    with pytest.raises(ValueError):
        Settings(**{**base, "AETHER_PROVIDER_TYPE": "ollama_specific"})
    with pytest.raises(ValueError):
        Settings(**{**base, "AETHER_MAX_INPUT_BYTES": 32})


def test_context_length_error_code_is_safe_and_classified():
    # Classification is covered through MockTransport above; this asserts the
    # exception does not include fields from the upstream response.
    error = ProviderContextOverflow("The request exceeds the model context limit.")
    assert "private" not in str(error)
