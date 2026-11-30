from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AssistantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = Field(default=None, min_length=32, max_length=128)


class NavigationIntent(BaseModel):
    """Allowlisted route intent. The model cannot provide a URL or route path."""

    model_config = ConfigDict(extra="forbid", strict=True)

    target: Literal[
        "appointments.list",
        "patients.list",
        "patients.detail",
        "analytics.overview",
    ]
    patient_ref: str | None = Field(default=None, min_length=8, max_length=128)


class AssistantResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    conversation_id: str
    answer: str = Field(max_length=8000)
    navigation: NavigationIntent | None = None


class AssistantClearResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    cleared: bool
