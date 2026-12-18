from __future__ import annotations

import asyncio
import hashlib
import json
import re
from datetime import date, timedelta
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.dependencies import PermissionContextDep, SessionDep, require_capability
from app.core.platform_rbac import require_platform_permission
from app.models.aether import AetherRuntimeControl
from app.models.platform import PlatformOperator
from app.services.aether_provider import (
    PreparedProviderRequest,
    ProviderResult,
    complete,
    prepare_provider_request,
    validate_provider_configuration,
)
from app.services.aether_runtime import (
    acquire_provider_lease,
    admit_conversation,
    assistant_enabled,
    check_idempotency,
    enabled_response_guard,
    mark_uncertain,
    record_refused_request,
    release_conversation,
    release_pre_send,
    release_provider_lease,
    reserve_tokens,
    settle_tokens,
)
from app.services.aether_tools import DISCLAIMER, execute_tool
from app.services.platform_rate_limit import consume_limits

router = APIRouter()
platform_router = APIRouter()
SAFETY = re.compile(
    r"\b(diagnos(?:e|is|ing)|risk score|clinical score|clinical scoring|score (?:the )?patient|patient score|severity|recommend (?:a )?treatment|treatment recommendation|what treatment|prescribe)\b",
    re.I,
)
SAFETY_OUTPUT = re.compile(
    r"\b(diagnos(?:e|is|ing)|risk score|severity classification|you should (?:take|do|use)|recommend(?:s|ed)? (?:a )?(?:treatment|therapy|exercise|medication)|prescribe)\b",
    re.I,
)


async def _complete_with_kill_switch(
    request: PreparedProviderRequest,
) -> ProviderResult:
    """Run provider I/O without holding or polling a database session.

    The uncached switch is checked immediately before this call and again
    before response delivery. A disable during the request causes its result
    to be discarded after the request settles. Local cancellation is still
    propagated conservatively; it cannot guarantee remote cancellation.
    """
    provider_task = asyncio.create_task(complete(request))
    try:
        result = await provider_task
        # A provider coroutine may suppress cancellation while cleaning up and
        # return a late response. The outer request's cancellation still wins.
        current_task = asyncio.current_task()
        if current_task is not None and current_task.cancelling():
            raise asyncio.CancelledError
        return result
    except asyncio.CancelledError:
        provider_task.cancel()
        await asyncio.gather(provider_task, return_exceptions=True)
        raise
    except Exception:
        if not provider_task.done():
            provider_task.cancel()
            await asyncio.gather(provider_task, return_exceptions=True)
        raise


class AssistantRequest(BaseModel):
    conversation_id: UUID
    idempotency_key: UUID
    intent: str
    message: str | None = Field(default=None, max_length=4000)
    section: str | None = None
    topic: str | None = None
    date_from: str | None = None
    date_to: str | None = None

    @field_validator("date_from", "date_to")
    @classmethod
    def strict_iso_date(cls, value: str | None) -> str | None:
        if value is not None:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                raise ValueError("Date must use YYYY-MM-DD")
            date.fromisoformat(value)
        return value

    @field_validator("intent")
    @classmethod
    def valid_intent(cls, value: str) -> str:
        if value not in {"help", "pubmed", "appointments"}:
            raise ValueError("Unsupported assistant intent")
        return value

    @field_validator("section")
    @classmethod
    def valid_section(cls, value: str | None) -> str | None:
        if value is not None and value not in {
            "appointments",
            "patients",
            "exercises",
            "billing",
        }:
            raise ValueError("Unsupported help section")
        return value

    @field_validator("topic")
    @classmethod
    def valid_topic(cls, value: str | None) -> str | None:
        if value is not None and value not in {
            "low_back_pain",
            "knee_osteoarthritis",
            "shoulder_pain",
            "stroke_rehabilitation",
        }:
            raise ValueError("Unsupported PubMed topic")
        return value


class AssistantResponse(BaseModel):
    answer: str
    disclaimer: str


def _answer(text: str) -> AssistantResponse:
    if SAFETY_OUTPUT.search(text):
        text = "I can’t provide diagnoses, clinical scores, severity classifications, or treatment decisions."
    return AssistantResponse(
        answer=f"{text.strip()}\n\n{DISCLAIMER}", disclaimer=DISCLAIMER
    )


class SwitchCheckedJSONResponse(JSONResponse):
    """Check and lock the global switch through the final response send."""

    async def __call__(self, scope, receive, send) -> None:
        try:
            async with enabled_response_guard() as enabled:
                if enabled:
                    await super().__call__(scope, receive, send)
                else:
                    await JSONResponse(
                        status_code=503,
                        content={"detail": "Assistant is temporarily unavailable."},
                    )(scope, receive, send)
        except SQLAlchemyError:
            # If the uncached switch cannot be read/locked, fail closed.
            await JSONResponse(
                status_code=503,
                content={"detail": "Assistant is temporarily unavailable."},
            )(scope, receive, send)


def _checked_answer(text: str) -> SwitchCheckedJSONResponse:
    return SwitchCheckedJSONResponse(content=_answer(text).model_dump())


@router.post("/assistant", response_model=AssistantResponse)
async def assistant_request(
    body: AssistantRequest,
    db: SessionDep,
    perm_ctx: PermissionContextDep,
    _scope=Depends(require_capability("assistant.use")),
):
    identity = perm_ctx
    clinic_id, user_id = identity.clinic.id, identity.user.id
    if not await assistant_enabled():
        raise HTTPException(503, "Assistant is temporarily unavailable.")

    canonical = {
        "intent": body.intent,
        "section": body.section,
        "topic": body.topic,
        "date_from": body.date_from,
        "date_to": body.date_to,
        "message": body.message,
    }
    request_hash = hashlib.sha256(
        json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    try:
        await check_idempotency(clinic_id, user_id, body.idempotency_key, request_hash)
    except ValueError as exc:
        raise HTTPException(409, "This request key has already been used.") from exc
    turn_id = uuid4()
    try:
        await admit_conversation(clinic_id, user_id, body.conversation_id, turn_id)
    except RuntimeError as exc:
        detail = {
            "conversation_limit": "Too many active conversations.",
            "conversation_busy": "This conversation is already processing a request.",
            "assistant_disabled": "Assistant is temporarily unavailable.",
        }.get(str(exc), "Assistant is temporarily unavailable.")
        raise HTTPException(
            409 if str(exc) in {"conversation_limit", "conversation_busy"} else 503,
            detail,
        ) from exc

    reservation_id = None
    lease_id = None
    request_sent = False
    try:
        limits = await consume_limits(
            [
                (
                    "aether_user",
                    f"{clinic_id}:{user_id}",
                    settings.AETHER_USER_RATE_LIMIT,
                    timedelta(seconds=settings.AETHER_USER_RATE_WINDOW_SECONDS),
                ),
            ]
        )
        if not limits.allowed:
            raise HTTPException(
                429,
                "Please wait before sending another request.",
                headers={"Retry-After": str(max(1, int(limits.retry_after)))},
            )

        # Raw message is inspected locally only for deterministic clinical refusals.
        if body.message and SAFETY.search(body.message):
            if not await assistant_enabled():
                raise HTTPException(503, "Assistant is temporarily unavailable.")
            try:
                await record_refused_request(
                    clinic_id=clinic_id,
                    user_id=user_id,
                    idempotency_key=body.idempotency_key,
                    request_hash=request_hash,
                )
            except ValueError as exc:
                raise HTTPException(
                    409, "This request key has already been used."
                ) from exc
            return _checked_answer(
                "I can’t provide diagnoses, clinical scores, severity classifications, or treatment decisions."
            )

        if not await assistant_enabled():
            raise HTTPException(503, "Assistant is temporarily unavailable.")
        tool_fields = {
            "section": body.section,
            "topic": body.topic,
            "date_from": body.date_from,
            "date_to": body.date_to,
        }
        if body.intent == "help" and not body.section:
            raise HTTPException(422, "A help section is required.")
        if body.intent == "pubmed" and not body.topic:
            raise HTTPException(422, "A supported evidence topic is required.")
        if body.intent == "appointments":
            if not body.date_from or not body.date_to:
                raise HTTPException(422, "Appointment dates are required.")
            try:
                start, end = (
                    date.fromisoformat(body.date_from),
                    date.fromisoformat(body.date_to),
                )
                if end < start or (end - start).days > 31:
                    raise ValueError
            except ValueError as exc:
                raise HTTPException(422, "Appointment date range is invalid.") from exc

        try:
            validate_provider_configuration()
        except RuntimeError as exc:
            raise HTTPException(503, "Assistant provider is not approved.") from exc

        # No request-scoped DB connection survives beyond this point.
        await db.commit()
        await db.close()
        result = await execute_tool(
            body.intent,
            clinic_id=clinic_id,
            user_id=user_id,
            role=identity.membership.role.value,
            scope=identity.effective_scope("appointments.view"),
            fields=tool_fields,
        )
        if not await assistant_enabled():
            raise HTTPException(503, "Assistant is temporarily unavailable.")
        payload = {
            "messages": [
                {
                    "role": "system",
                    "content": "Answer only the supplied normalized task and tool result. Do not diagnose, score risk, classify severity, recommend treatment, or request identifying information.",
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "intent": body.intent,
                            "section": body.section,
                            "topic": body.topic,
                            "result": result,
                        },
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                },
            ]
        }
        try:
            prepared_request = prepare_provider_request(payload)
        except RuntimeError as exc:
            # Unverified provider profiles fail closed before a reservation or
            # network request can be made.
            raise HTTPException(503, "Assistant provider is not approved.") from exc
        try:
            reservation = await reserve_tokens(
                clinic_id=clinic_id,
                user_id=user_id,
                idempotency_key=body.idempotency_key,
                request_hash=request_hash,
                call_index=0,
                reserved_tokens=prepared_request.reserved_tokens,
            )
            reservation_id = reservation.id
        except ValueError as exc:
            raise HTTPException(409, "This request key has already been used.") from exc
        except RuntimeError as exc:
            if str(exc) == "budget_exhausted":
                raise HTTPException(
                    429, "The clinic assistant usage limit has been reached."
                ) from exc
            if str(exc) == "accounting_uncertain":
                raise HTTPException(
                    503, "Assistant usage accounting requires reconciliation."
                ) from exc
            raise HTTPException(503, "Assistant is temporarily unavailable.") from exc

        lease_id = await acquire_provider_lease(
            body.idempotency_key,
            timeout_seconds=settings.AETHER_PROVIDER_TIMEOUT_SECONDS,
        )
        if lease_id is None:
            await release_pre_send(reservation_id)
            reservation_id = None
            raise HTTPException(503, "Assistant is busy. Please try again shortly.")
        if not await assistant_enabled():
            await release_pre_send(reservation_id)
            reservation_id = None
            raise HTTPException(503, "Assistant is temporarily unavailable.")
        request_sent = True
        try:
            provider_result = await _complete_with_kill_switch(prepared_request)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            await release_pre_send(reservation_id)
            reservation_id = None
            raise HTTPException(
                503, "Assistant could not connect. Please retry with a new request key."
            )
        except asyncio.CancelledError:
            await asyncio.shield(mark_uncertain(reservation_id))
            reservation_id = None
            raise
        except Exception:
            await mark_uncertain(reservation_id)
            reservation_id = None
            raise HTTPException(
                503,
                "Assistant could not complete this request. Please use a new request key.",
            )
        if not await settle_tokens(
            reservation_id, provider_result.input_tokens, provider_result.output_tokens
        ):
            reservation_id = None
            raise HTTPException(
                503, "Assistant usage accounting requires reconciliation."
            )
        reservation_id = None
        if not await assistant_enabled():
            raise HTTPException(503, "Assistant is temporarily unavailable.")
        return _checked_answer(provider_result.text)
    except HTTPException:
        raise
    except asyncio.CancelledError:
        if reservation_id:
            try:
                await asyncio.shield(
                    mark_uncertain(reservation_id)
                    if request_sent
                    else release_pre_send(reservation_id)
                )
            except Exception:
                pass
        raise
    except Exception as exc:
        # Storage failure after a provider send is conservatively recorded uncertain.
        if reservation_id:
            if request_sent:
                try:
                    await mark_uncertain(reservation_id)
                except Exception:
                    pass
            else:
                try:
                    await release_pre_send(reservation_id)
                except Exception:
                    pass
        raise HTTPException(503, "Assistant is temporarily unavailable.") from exc
    finally:
        if lease_id:
            try:
                await asyncio.shield(release_provider_lease(lease_id))
            except Exception:
                pass
        try:
            await asyncio.shield(
                release_conversation(clinic_id, user_id, body.conversation_id, turn_id)
            )
        except Exception:
            pass


class RuntimeControlBody(BaseModel):
    enabled: bool


@platform_router.put("/aether/runtime", response_model=dict)
async def update_runtime_control(
    body: RuntimeControlBody,
    db: SessionDep,
    operator: PlatformOperator = Depends(
        require_platform_permission("platform.aether.manage")
    ),
):
    row = await db.get(AetherRuntimeControl, 1)
    if row is None:
        raise HTTPException(503, "Assistant runtime control is unavailable.")
    row.enabled = body.enabled
    row.updated_by = operator.id
    from sqlalchemy import func

    row.updated_at = func.now()
    await db.flush()
    return {"enabled": row.enabled}
