from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ValidationError

from app.core.dependencies import PermissionContext
from app.core.products import product_for_capability
from app.enums.permission import CapabilityScope
from app.services.assistant.api_client import FixedRouteApiClient
from app.services.assistant.errors import (
    InvalidToolCall,
    ToolAuthorizationDenied,
    ToolExecutionFailed,
)
from app.services.assistant.providers.protocol import ModelToolCall

APPROVED_TOOL_NAMES = frozenset(
    {"list_appointments", "search_patients", "get_my_analytics", "search_pubmed"}
)
MAX_TOOL_RESULT_CHARS = 6000


@dataclass(slots=True)
class ToolContext:
    user_id: str
    clinic_id: str
    user_token: str
    permissions: PermissionContext
    api_client: FixedRouteApiClient
    conversation_id: str
    patient_refs: dict[str, str]


ToolHandler = Callable[[BaseModel, ToolContext], Awaitable[Any]]


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    name: str
    description: str
    arguments_model: type[BaseModel]
    result_model: type[BaseModel]
    required_capability: str
    handler: ToolHandler
    read_only: bool = True

    def __post_init__(self) -> None:
        if self.name not in APPROVED_TOOL_NAMES:
            raise ValueError("Tool name is not in the Phase 1 allowlist")
        if not self.read_only:
            raise ValueError("Aether only accepts read-only tools")

    def provider_schema(self) -> dict[str, Any]:
        schema = self.arguments_model.model_json_schema()
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description[:500],
                "parameters": schema,
            },
        }


class ToolRegistry:
    def __init__(self, tools: list[ToolDefinition] | None = None) -> None:
        self._tools: dict[str, ToolDefinition] = {}
        for tool in tools or []:
            if tool.name in self._tools:
                raise ValueError("Duplicate Aether tool name")
            self._tools[tool.name] = tool

    @property
    def is_empty(self) -> bool:
        return not self._tools

    def schemas(self) -> list[dict[str, Any]]:
        return [self._tools[name].provider_schema() for name in sorted(self._tools)]

    def get(self, name: str) -> ToolDefinition:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise InvalidToolCall("The requested tool is not available.") from exc

    async def execute(self, call: ModelToolCall, context: ToolContext) -> str:
        tool = self.get(call.name)
        if not context.user_token or not context.user_id or not context.clinic_id:
            raise ToolAuthorizationDenied("Authenticated tool context is required.")
        permission_user = getattr(getattr(context.permissions, "user", None), "id", None)
        permission_clinic = getattr(getattr(context.permissions, "clinic", None), "id", None)
        if (
            permission_user is None
            or permission_clinic is None
            or str(permission_user) != context.user_id
            or str(permission_clinic) != context.clinic_id
        ):
            raise ToolAuthorizationDenied("Tool context does not match the authenticated user and clinic.")
        scope = context.permissions.effective_scope(tool.required_capability)
        if scope == CapabilityScope.NONE:
            raise ToolAuthorizationDenied("The user is not authorized for this tool.")
        product_id = product_for_capability(tool.required_capability)
        if product_id and not context.permissions.is_product_entitled(product_id):
            raise ToolAuthorizationDenied("The workspace is not entitled to this tool.")
        try:
            arguments = json.loads(call.arguments)
            if not isinstance(arguments, dict):
                raise ValueError("arguments must be an object")
            parsed = tool.arguments_model.model_validate(arguments)
        except (json.JSONDecodeError, ValidationError, ValueError, TypeError) as exc:
            raise InvalidToolCall("Tool arguments did not match the approved schema.") from exc

        try:
            raw_result = await tool.handler(parsed, context)
            result = tool.result_model.model_validate(jsonable_encoder(raw_result))
            encoded = json.dumps(result.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":"))
            if len(encoded) > MAX_TOOL_RESULT_CHARS:
                raise ToolExecutionFailed("Tool result exceeded the configured size limit.")
            return encoded
        except ToolExecutionFailed:
            raise
        except Exception as exc:
            # Handler exceptions may contain identifiers or provider/API data.
            raise ToolExecutionFailed("The approved tool could not complete the request.") from exc
