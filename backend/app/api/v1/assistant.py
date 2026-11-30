from __future__ import annotations

import logging
import os
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.dependencies import (
    AuthenticatedContextDep,
    PermissionContextDep,
    SessionDep,
    TokenDep,
    require_capability,
)
from app.models.audit import AuditLog
from app.repositories.audit import AuditLogRepository
from app.schemas.assistant import (
    AssistantClearResponse,
    AssistantRequest,
    AssistantResponse,
)
from app.services.assistant.api_client import FixedRouteApiClient
from app.services.assistant.conversations import conversation_store
from app.services.assistant.errors import (
    AssistantNotEnabled,
    AssistantNotReady,
    AuditPersistenceFailed,
    InvalidToolCall,
    ParallelToolCallsRejected,
    ProviderUnavailable,
    SessionExpired,
    SessionNotFound,
    SessionOwnershipError,
    ToolAuthorizationDenied,
    ToolExecutionFailed,
)
from app.services.assistant.orchestrator import BoundedOrchestrator
from app.services.assistant.providers.openai_compatible import OpenAICompatibleProvider
from app.services.assistant.tools import ToolContext, ToolRegistry
from app.services.assistant.tool_handlers import build_tool_registry
from app.services.audit import AuditLogService
from app.services.usage_events import record_usage

logger = logging.getLogger(__name__)
router = APIRouter()

tool_registry = build_tool_registry()


def _demo_access_allowed(user_id: str, clinic_id: str) -> bool:
    """Require explicit development mode, feature enablement, and ID allowlists."""

    if (
        settings.ENVIRONMENT.strip().lower() != "development"
        or not settings.AETHER_ENABLED
        or not settings.AETHER_DEMO_ENABLED
        or user_id.lower() not in settings.aether_demo_user_ids
        or clinic_id.lower() not in settings.aether_demo_clinic_ids
    ):
        return False
    worker_count = os.getenv("WEB_CONCURRENCY", "1").strip()
    try:
        if int(worker_count) != 1:
            return False
    except ValueError:
        return False
    return True


def _require_demo_access(user_id: str, clinic_id: str) -> None:
    if not _demo_access_allowed(user_id, clinic_id):
        raise AssistantNotEnabled("Aether is not enabled for this demo user and clinic.")


def _orchestrator() -> BoundedOrchestrator:
    if settings.AETHER_PROVIDER_TYPE != "openai_compatible" or not settings.AETHER_MODEL:
        raise AssistantNotReady("Aether provider configuration is incomplete.")
    return BoundedOrchestrator(
        OpenAICompatibleProvider(
            base_url=settings.AETHER_PROVIDER_BASE_URL,
            model=settings.AETHER_MODEL,
            api_key=settings.AETHER_API_KEY.get_secret_value() if settings.AETHER_API_KEY else None,
            timeout_seconds=settings.AETHER_PROVIDER_TIMEOUT_SECONDS,
            temperature=settings.AETHER_TEMPERATURE,
            max_output_tokens=settings.AETHER_MAX_OUTPUT_TOKENS,
            max_input_bytes=settings.AETHER_MAX_INPUT_BYTES,
            max_retries=settings.AETHER_PROVIDER_MAX_RETRIES,
            retry_backoff_seconds=settings.AETHER_PROVIDER_RETRY_BACKOFF_SECONDS,
        ),
        tool_registry,
    )


async def _audit_tool_execution(
    db: AsyncSession,
    *,
    user_id: str,
    clinic_id: str,
    tool_name: str,
    outcome: str,
) -> bool:
    """Persist content-free tool audit data; callers fail closed on failure."""

    row = await AuditLogService(AuditLogRepository(db)).log_event(
        clinic_id=clinic_id,
        user_id=user_id,
        action="aether_tool_execution",
        entity_type="aether_tool",
        details={"tool": tool_name, "outcome": outcome},
    )
    return isinstance(row, AuditLog)


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, AssistantNotEnabled):
        return HTTPException(status_code=403, detail={"code": "AETHER_DISABLED", "message": str(exc)})
    if isinstance(exc, AssistantNotReady):
        return HTTPException(status_code=503, detail={"code": "AETHER_NOT_READY", "message": "Aether tools are not available yet."})
    if isinstance(exc, (SessionNotFound, SessionOwnershipError)):
        return HTTPException(status_code=404, detail={"code": "CONVERSATION_NOT_FOUND", "message": "Conversation was not found."})
    if isinstance(exc, SessionExpired):
        return HTTPException(status_code=410, detail={"code": "CONVERSATION_EXPIRED", "message": "Conversation has expired."})
    if isinstance(exc, (AuditPersistenceFailed, ProviderUnavailable)):
        return HTTPException(status_code=503, detail={"code": "AETHER_TEMPORARILY_UNAVAILABLE", "message": "Aether is temporarily unavailable."})
    if isinstance(exc, ToolExecutionFailed):
        return HTTPException(status_code=503, detail={"code": "AETHER_DATA_UNAVAILABLE", "message": "Aether could not retrieve the requested data."})
    if isinstance(exc, (InvalidToolCall, ParallelToolCallsRejected)):
        return HTTPException(status_code=502, detail={"code": "MODEL_RESPONSE_REJECTED", "message": "Aether could not safely complete this request."})
    if isinstance(exc, ToolAuthorizationDenied):
        return HTTPException(status_code=403, detail={"code": "TOOL_NOT_AUTHORIZED", "message": "You are not authorized to access that information."})
    return HTTPException(status_code=500, detail={"code": "AETHER_ERROR", "message": "Aether could not complete this request."})


@router.post("", response_model=AssistantResponse)
async def assistant_chat(
    payload: AssistantRequest,
    auth: AuthenticatedContextDep,
    permissions: PermissionContextDep,
    token: TokenDep,
    db: SessionDep,
    _scope=Depends(require_capability("assistant.use")),
) -> AssistantResponse:
    user_id = str(auth.user.id)
    clinic_id = str(auth.clinic.id)
    try:
        _require_demo_access(user_id, clinic_id)
        async with conversation_store.turn(
            conversation_id=payload.conversation_id,
            user_id=user_id,
            clinic_id=clinic_id,
        ) as session:
            context = ToolContext(
                user_id=user_id,
                clinic_id=clinic_id,
                user_token=token,
                permissions=permissions,
                api_client=FixedRouteApiClient(settings.AETHER_API_BASE_URL),
                conversation_id=session.id,
                patient_refs=session.patient_refs,
            )

            async def audit(tool_name: str, outcome: str) -> bool:
                return await _audit_tool_execution(
                    db,
                    user_id=user_id,
                    clinic_id=clinic_id,
                    tool_name=tool_name,
                    outcome=outcome,
                )

            answer = await _orchestrator().run(
                payload.message, list(session.messages), context, audit
            )
            conversation_store.append_exchange(session, payload.message, answer)
        # The existing usage service stores only user/clinic/product/event/time.
        await record_usage(db, auth.clinic, auth.user.id, "aether", "assistant_request")
        return AssistantResponse(conversation_id=session.id, answer=answer)
    except Exception as exc:
        if not isinstance(exc, (AssistantNotReady, AssistantNotEnabled, SessionNotFound,
                                SessionExpired, SessionOwnershipError, AuditPersistenceFailed,
                                ProviderUnavailable, InvalidToolCall, ToolAuthorizationDenied)):
            # Never log message text, tool results, tokens, or provider response bodies.
            logger.warning("Aether request failed (%s)", type(exc).__name__)
        raise _http_error(exc) from exc


@router.post("/sessions/{conversation_id}/clear", response_model=AssistantClearResponse)
async def clear_assistant_session(
    conversation_id: str,
    auth: AuthenticatedContextDep,
    permissions: PermissionContextDep,
    _scope=Depends(require_capability("assistant.use")),
) -> AssistantClearResponse:
    _ = permissions  # Resolve current entitlements and capability context per request.
    try:
        _require_demo_access(str(auth.user.id), str(auth.clinic.id))
        await conversation_store.clear(
            conversation_id=conversation_id,
            user_id=str(auth.user.id),
            clinic_id=str(auth.clinic.id),
        )
        return AssistantClearResponse(cleared=True)
    except Exception as exc:
        if not isinstance(exc, (AssistantNotEnabled, SessionNotFound, SessionExpired, SessionOwnershipError)):
            logger.warning("Aether session clear failed (%s)", type(exc).__name__)
        raise _http_error(exc) from exc
