from __future__ import annotations

import asyncio
import json
import uuid
from types import SimpleNamespace

import httpx
import pytest
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import settings
from app.core.products import product_for_capability
from app.core.rbac import ADMIN_TEMPLATE_EXCLUDED, get_role_template
from app.enums.permission import CapabilityScope
from app.enums.product import EntitlementSource, EntitlementStatus
from app.enums.user import UserRole
from app.services.assistant.api_client import FixedRouteApiClient
from app.services.assistant.conversations import InMemoryConversationStore
from app.services.assistant.errors import (
    AssistantNotReady,
    AuditPersistenceFailed,
    InvalidToolCall,
    ParallelToolCallsRejected,
    ProviderUnavailable,
    SessionExpired,
    SessionNotFound,
    SessionOwnershipError,
    ToolAuthorizationDenied,
)
from app.services.assistant.orchestrator import BoundedOrchestrator, MAX_TOOL_ROUNDS
from app.services.assistant.providers.openai_compatible import OpenAICompatibleProvider
from app.services.assistant.providers.protocol import ModelCompletion, ModelToolCall
from app.services.assistant.tools import ToolContext, ToolDefinition, ToolRegistry
from app.models.clinic import Clinic
from app.models.product import WorkspaceProduct
from app.models.user import User
from app.models.user_permission import UserPermission
from app.services.product_entitlements import ensure_canonical_products
from sqlalchemy import select


class StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    query: str = Field(min_length=2, max_length=30)


class StrictResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    result: str


class FakeProvider:
    def __init__(self, completions: list[ModelCompletion]):
        self.completions = completions
        self.calls: list[tuple[list[dict], list[dict], bool]] = []

    async def complete(self, messages, tools, *, tools_enabled):
        self.calls.append((json.loads(json.dumps(messages)), tools, tools_enabled))
        if not self.completions:
            raise AssertionError("unexpected provider call")
        return self.completions.pop(0)


def make_context(*, scope=CapabilityScope.ALL, entitled=True, token="secret-user-jwt"):
    permissions = SimpleNamespace(
        user=SimpleNamespace(id="user-1"),
        clinic=SimpleNamespace(id="clinic-1"),
        effective_scope=lambda _: scope,
        is_product_entitled=lambda _: entitled,
    )
    return ToolContext(
        user_id="user-1",
        clinic_id="clinic-1",
        user_token=token,
        permissions=permissions,
        api_client=FixedRouteApiClient("http://backend.test"),
        conversation_id="conversation-1",
        patient_refs={},
    )


def make_tool(handler, *, capability="patients.view"):
    return ToolDefinition(
        name="search_patients",
        description="Test-only approved read operation.",
        arguments_model=StrictArgs,
        result_model=StrictResult,
        required_capability=capability,
        handler=handler,
    )


@pytest.mark.asyncio
async def test_tool_calls_are_validated_and_projected_before_return():
    seen = []

    async def handler(args, context):
        seen.append((args.query, context.user_token))
        return {"result": "ok"}

    registry = ToolRegistry([make_tool(handler)])
    result = await registry.execute(
        ModelToolCall("call-1", "search_patients", '{"query":"An"}'), make_context()
    )
    assert json.loads(result) == {"result": "ok"}
    assert seen == [("An", "secret-user-jwt")]


@pytest.mark.asyncio
async def test_unknown_arguments_and_non_object_json_are_rejected():
    async def handler(args, context):
        raise AssertionError("handler must not run")

    registry = ToolRegistry([make_tool(handler)])
    for args in ('{"query":"An","phone":"123"}', '["An"]'):
        with pytest.raises(InvalidToolCall):
            await registry.execute(
                ModelToolCall("call-1", "search_patients", args), make_context()
            )


@pytest.mark.asyncio
async def test_tool_requires_resource_capability_and_product_entitlement():
    called = False

    async def handler(args, context):
        nonlocal called
        called = True
        return {"result": "ok"}

    registry = ToolRegistry([make_tool(handler, capability="appointments.view")])
    with pytest.raises(ToolAuthorizationDenied):
        await registry.execute(
            ModelToolCall("call-1", "search_patients", '{"query":"An"}'),
            make_context(scope=CapabilityScope.NONE),
        )
    with pytest.raises(ToolAuthorizationDenied):
        await registry.execute(
            ModelToolCall("call-1", "search_patients", '{"query":"An"}'),
            make_context(entitled=False),
        )
    assert not called


@pytest.mark.asyncio
async def test_result_schema_rejects_unapproved_fields():
    async def handler(args, context):
        return {"result": "ok", "phone": "9999999999"}

    registry = ToolRegistry([make_tool(handler)])
    with pytest.raises(Exception):
        await registry.execute(
            ModelToolCall("call-1", "search_patients", '{"query":"An"}'), make_context()
        )


@pytest.mark.asyncio
async def test_orchestrator_executes_serially_and_disables_tools_after_three_rounds():
    async def handler(args, context):
        return {"result": args.query}

    tool = make_tool(handler)
    provider = FakeProvider(
        [
            ModelCompletion(None, (ModelToolCall("1", tool.name, '{"query":"a1"}'),)),
            ModelCompletion(None, (ModelToolCall("2", tool.name, '{"query":"a2"}'),)),
            ModelCompletion(None, (ModelToolCall("3", tool.name, '{"query":"a3"}'),)),
            ModelCompletion("done"),
        ]
    )
    audit_events = []

    async def audit(name, outcome):
        audit_events.append((name, outcome))
        return True

    answer = await BoundedOrchestrator(provider, ToolRegistry([tool])).run(
        "hello", [], make_context(), audit
    )
    assert answer == "done"
    assert len(audit_events) == MAX_TOOL_ROUNDS == 3
    assert [call[2] for call in provider.calls] == [True, True, True, False]
    assert provider.calls[-1][1] == []


@pytest.mark.asyncio
async def test_parallel_and_unknown_tool_calls_fail_closed():
    async def handler(args, context):
        return {"result": "ok"}

    tool = make_tool(handler)
    parallel = FakeProvider(
        [ModelCompletion(None, (
            ModelToolCall("1", tool.name, '{"query":"a1"}'),
            ModelToolCall("2", tool.name, '{"query":"a2"}'),
        ))]
    )
    async def audit(*args):
        return True
    with pytest.raises(ParallelToolCallsRejected):
        await BoundedOrchestrator(parallel, ToolRegistry([tool])).run(
            "hello", [], make_context(), audit
        )

    unknown = FakeProvider([ModelCompletion(None, (ModelToolCall("1", "terminal", "{}"),))])
    with pytest.raises(InvalidToolCall):
        await BoundedOrchestrator(unknown, ToolRegistry([tool])).run(
            "hello", [], make_context(), audit
        )


@pytest.mark.asyncio
async def test_audit_failure_blocks_result_from_reaching_model():
    async def handler(args, context):
        return {"result": "sensitive demo value"}

    tool = make_tool(handler)
    provider = FakeProvider(
        [
            ModelCompletion(None, (ModelToolCall("1", tool.name, '{"query":"an"}'),)),
            ModelCompletion("must not be called"),
        ]
    )
    async def audit(*args):
        return False
    with pytest.raises(AuditPersistenceFailed):
        await BoundedOrchestrator(provider, ToolRegistry([tool])).run(
            "hello", [], make_context(), audit
        )
    assert len(provider.calls) == 1
    assert "sensitive demo value" not in json.dumps(provider.calls)


@pytest.mark.asyncio
async def test_no_tools_is_not_ready_instead_of_answering_from_model_memory():
    provider = FakeProvider([ModelCompletion("unsupported answer")])
    with pytest.raises(AssistantNotReady):
        await BoundedOrchestrator(provider, ToolRegistry()).run(
            "what is my schedule", [], make_context(), lambda *_: asyncio.sleep(0, result=True)
        )
    assert provider.calls == []


@pytest.mark.asyncio
async def test_user_jwt_in_tool_context_never_enters_provider_messages():
    async def handler(args, context):
        assert context.user_token == "secret-user-jwt"
        return {"result": "ok"}

    tool = make_tool(handler)
    provider = FakeProvider(
        [
            ModelCompletion(None, (ModelToolCall("1", tool.name, '{"query":"An"}'),)),
            ModelCompletion("done"),
        ]
    )
    async def audit(*args):
        return True
    await BoundedOrchestrator(provider, ToolRegistry([tool])).run(
        "hello", [], make_context(), audit
    )
    assert "secret-user-jwt" not in json.dumps(provider.calls)


@pytest.mark.asyncio
async def test_provider_normalizes_response_and_never_redirects():
    requests = []

    async def handle(request):
        requests.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    provider = OpenAICompatibleProvider(
        base_url="http://ollama.test/v1", model="demo", client=client
    )
    result = await provider.complete([], [], tools_enabled=False)
    await client.aclose()
    assert result.content == "ok"
    assert requests[0].url.path == "/v1/chat/completions"
    assert requests[0].headers.get("authorization") is None
    assert json.loads(requests[0].content)["stream"] is False


@pytest.mark.asyncio
async def test_provider_errors_are_sanitized():
    async def handle(request):
        return httpx.Response(500, text="PHI must not escape")
    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    provider = OpenAICompatibleProvider(base_url="http://ollama.test/v1", model="demo", client=client)
    with pytest.raises(ProviderUnavailable) as error:
        await provider.complete([], [], tools_enabled=False)
    await client.aclose()
    assert "PHI" not in str(error.value)


@pytest.mark.asyncio
async def test_provider_rejects_oversized_response():
    async def handle(request):
        return httpx.Response(200, content=b" " * (64 * 1024 + 1))

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    provider = OpenAICompatibleProvider(base_url="http://ollama.test/v1", model="demo", client=client)
    with pytest.raises(ProviderUnavailable):
        await provider.complete([], [], tools_enabled=False)
    await client.aclose()


@pytest.mark.asyncio
async def test_provider_timeout_is_sanitized():
    async def handle(request):
        raise httpx.ReadTimeout("sensitive provider details")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    provider = OpenAICompatibleProvider(base_url="http://ollama.test/v1", model="demo", client=client)
    with pytest.raises(ProviderUnavailable) as error:
        await provider.complete([], [], tools_enabled=False)
    await client.aclose()
    assert "sensitive" not in str(error.value)


@pytest.mark.asyncio
async def test_fixed_api_client_only_allows_fixed_get_routes_and_forwards_user_token():
    seen = []
    async def handle(request):
        seen.append(request)
        return httpx.Response(200, json={"ok": True})
    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    api = FixedRouteApiClient("http://backend.test", client=client)
    result = await api.get(
        "appointments.list", user_token="user-jwt", params={"date": "2026-11-29"}
    )
    await client.aclose()
    assert result == {"ok": True}
    assert seen[0].method == "GET"
    assert seen[0].headers["authorization"] == "Bearer user-jwt"
    with pytest.raises(ValueError):
        await api.get("anything", user_token="user-jwt")


@pytest.mark.asyncio
async def test_conversation_store_owner_clinic_expiry_and_clear():
    now = [100.0]
    store = InMemoryConversationStore(clock=lambda: now[0])
    async with store.turn(conversation_id=None, user_id="u1", clinic_id="c1") as session:
        session_id = session.id
        store.append_exchange(session, "hello", "hi")
        session.patient_refs["pref_x"] = "internal-patient-id"
    with pytest.raises(SessionOwnershipError):
        async with store.turn(conversation_id=session_id, user_id="u2", clinic_id="c1"):
            pass
    with pytest.raises(SessionOwnershipError):
        async with store.turn(conversation_id=session_id, user_id="u1", clinic_id="c2"):
            pass
    await store.clear(conversation_id=session_id, user_id="u1", clinic_id="c1")
    async with store.turn(conversation_id=session_id, user_id="u1", clinic_id="c1") as session:
        assert session.messages == []
        assert session.patient_refs == {}
    now[0] += 15 * 60
    with pytest.raises(SessionExpired):
        async with store.turn(conversation_id=session_id, user_id="u1", clinic_id="c1"):
            pass
    with pytest.raises(SessionNotFound):
        async with store.turn(conversation_id=session_id, user_id="u1", clinic_id="c1"):
            pass


@pytest.mark.asyncio
async def test_conversation_turns_serialize_and_history_is_bounded():
    store = InMemoryConversationStore()
    async with store.turn(conversation_id=None, user_id="u1", clinic_id="c1") as session:
        session_id = session.id
        entered = asyncio.Event()
        async def concurrent_turn():
            async with store.turn(conversation_id=session_id, user_id="u1", clinic_id="c1"):
                entered.set()

        task = asyncio.create_task(concurrent_turn())
        await asyncio.sleep(0.01)
        assert not entered.is_set()
    await asyncio.wait_for(task, timeout=1)
    async with store.turn(conversation_id=session_id, user_id="u1", clinic_id="c1") as session:
        for i in range(5):
            store.append_exchange(session, f"u{i}", f"a{i}")
        assert len(session.messages) == 6


def test_aether_product_capability_is_explicit_and_not_admin_default():
    assert product_for_capability("assistant.use") == "aether"
    assert "assistant.use" in ADMIN_TEMPLATE_EXCLUDED
    assert get_role_template(UserRole.ADMIN)["assistant.use"] == CapabilityScope.NONE


def test_demo_access_denied_by_default_and_requires_explicit_environment_allowlists(monkeypatch):
    from app.api.v1.assistant import _demo_access_allowed

    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "AETHER_ENABLED", False)
    monkeypatch.setattr(settings, "AETHER_DEMO_ENABLED", True)
    monkeypatch.setattr(settings, "AETHER_DEMO_USER_IDS", str(uuid.uuid4()))
    monkeypatch.setattr(settings, "AETHER_DEMO_CLINIC_IDS", str(uuid.uuid4()))
    assert not _demo_access_allowed(str(uuid.uuid4()), str(uuid.uuid4()))
    monkeypatch.setattr(settings, "AETHER_ENABLED", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert not _demo_access_allowed(str(uuid.uuid4()), str(uuid.uuid4()))


@pytest.mark.asyncio
async def test_api_auth_capability_entitlement_and_demo_allowlist_fail_closed(
    client, auth_headers, db_session, monkeypatch
):
    from app.models.clinic import Clinic
    from app.models.user import User

    unauthenticated = await client.post(
        "/api/v1/assistant", json={"message": "show my appointments"}
    )
    assert unauthenticated.status_code == 401

    user = await db_session.scalar(select(User).where(User.email == "admin@avtest.com"))
    clinic = await db_session.scalar(select(Clinic).where(Clinic.id == user.clinic_id))
    await ensure_canonical_products(db_session)
    permission = UserPermission(
        clinic_id=clinic.id,
        user_id=user.id,
        capability_key="assistant.use",
        scope=CapabilityScope.ALL,
        granted_by=user.id,
    )
    db_session.add(permission)
    await db_session.commit()

    # The explicit Aether capability alone cannot bypass the product gate.
    response = await client.post(
        "/api/v1/assistant", headers=auth_headers, json={"message": "show my appointments"}
    )
    assert response.status_code == 403

    entitlement = WorkspaceProduct(
        clinic_id=clinic.id,
        product_id="aether",
        status=EntitlementStatus.ENABLED,
        source=EntitlementSource.DIRECT,
    )
    db_session.add(entitlement)
    await db_session.commit()

    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "AETHER_ENABLED", True)
    monkeypatch.setattr(settings, "AETHER_DEMO_ENABLED", True)
    monkeypatch.setattr(settings, "AETHER_DEMO_USER_IDS", str(user.id))
    monkeypatch.setattr(settings, "AETHER_DEMO_CLINIC_IDS", str(clinic.id))
    monkeypatch.delenv("WEB_CONCURRENCY", raising=False)
    from app.api.v1 import assistant as assistant_api

    async def not_ready(*_args):
        raise AssistantNotReady("tool backend disabled for this integration test")

    monkeypatch.setattr(assistant_api, "_orchestrator", lambda: SimpleNamespace(run=not_ready))

    response = await client.post(
        "/api/v1/assistant", headers=auth_headers, json={"message": "show my appointments"}
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "AETHER_NOT_READY"

    # Cleanup explicit grants so this integration test cannot affect others.
    await db_session.delete(permission)
    await db_session.delete(entitlement)
    await db_session.commit()


@pytest.mark.asyncio
async def test_demo_allowlist_denial_after_rbac_and_entitlement(client, auth_headers, db_session, monkeypatch):
    user = await db_session.scalar(select(User).where(User.email == "admin@avtest.com"))
    clinic = await db_session.scalar(select(Clinic).where(Clinic.id == user.clinic_id))
    await ensure_canonical_products(db_session)
    permission = UserPermission(
        clinic_id=clinic.id, user_id=user.id, capability_key="assistant.use",
        scope=CapabilityScope.ALL, granted_by=user.id,
    )
    entitlement = WorkspaceProduct(
        clinic_id=clinic.id, product_id="aether", status=EntitlementStatus.ENABLED,
        source=EntitlementSource.DIRECT,
    )
    db_session.add_all([permission, entitlement])
    await db_session.commit()
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "AETHER_ENABLED", True)
    monkeypatch.setattr(settings, "AETHER_DEMO_ENABLED", True)
    monkeypatch.setattr(settings, "AETHER_DEMO_USER_IDS", str(uuid.uuid4()))
    monkeypatch.setattr(settings, "AETHER_DEMO_CLINIC_IDS", str(clinic.id))
    monkeypatch.delenv("WEB_CONCURRENCY", raising=False)
    response = await client.post(
        "/api/v1/assistant", headers=auth_headers, json={"message": "hello"}
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "AETHER_DISABLED"
    await db_session.delete(permission)
    await db_session.delete(entitlement)
    await db_session.commit()
