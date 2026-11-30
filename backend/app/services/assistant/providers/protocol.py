from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class ModelToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True, slots=True)
class ModelCompletion:
    content: str | None
    tool_calls: tuple[ModelToolCall, ...] = ()
    usage: UsageMetadata | None = None
    finish_reason: str | None = None
    provider_id: str | None = None
    model_id: str | None = None


@dataclass(frozen=True, slots=True)
class UsageMetadata:
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


class ModelProvider(Protocol):
    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        tools_enabled: bool,
    ) -> ModelCompletion: ...
