from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import re
import time
from datetime import date, timedelta
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.aether_settings import aether_settings
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.dependencies import PermissionContextDep, SessionDep, require_capability
from app.core.platform_rbac import require_platform_permission
from app.models.aether import AetherRuntimeControl
from app.models.audit import AuditLog
from app.models.patient import Patient
from app.models.platform import PlatformOperator
from app.models.user import User
from app.services.aether_provider import (
    PreparedProviderRequest,
    ProviderInputTooLarge,
    ProviderResult,
    complete,
    prepare_provider_request,
    validate_provider_configuration,
)
from app.services.aether_runtime import (
    acquire_provider_lease,
    assistant_enabled,
    check_idempotency,
    enabled_response_guard,
    mark_uncertain,
    record_refused_request,
    release_pre_send,
    release_provider_lease,
    reserve_tokens,
    settle_tokens,
)
from app.services.aether_tools import (
    APPOINTMENT_TRUNCATION_NOTICE,
    DISCLAIMER,
    execute_tool,
    pubmed_citation_lines,
)
from app.services.platform_audit import record_platform_audit
from app.services.platform_rate_limit import consume_limits

router = APIRouter()
platform_router = APIRouter()
_ASSISTANT_USE_DEPENDENCY = Depends(require_capability("assistant.use"))
_PLATFORM_AETHER_MANAGE_DEPENDENCY = Depends(
    require_platform_permission("platform.aether.manage")
)
logger = logging.getLogger(__name__)

_DIAGNOSIS_REQUEST = re.compile(
    r"(?:\b(?:can|could|would|will)\s+you\s+(?:please\s+)?diagnose\b"
    r"|\b(?:can|could|would|will)\s+you\s+(?:please\s+)?(?:identify|determine)\s+"
    r"(?:my|the\s+patient'?s|the)\s+(?:diagnosis|condition|illness|disease|symptom cause)\b"
    r"|\b(?:diagnose|determine|identify)\s+(?:my|the\s+patient'?s|these|the)\s+(?:condition|illness|disease|symptoms)\b"
    r"|\bwhat\s+(?:is|could\s+be)\s+(?:my|the\s+patient'?s\s+)?diagnosis\b"
    r"|\bwhat\s+(?:is|could\s+be)\s+the\s+diagnosis\b"
    r"|\b(?:tell\s+me|give\s+me|provide)\s+(?:the\s+|a\s+)?(?:likely\s+)?diagnosis\b"
    r"|\bwhat\s+condition\s+(?:do|does)\s+(?:these|my|the\s+patient'?s)\s+symptoms\s+(?:indicate|suggest|mean)\b"
    r"|\b(?:interpret|evaluate)\s+(?:these|my|the\s+patient'?s)\s+symptoms\s+to\s+(?:determine|identify|find)\b"
    r"|\bdo\s+i\s+have\s+(?:a\s+)?(?:condition|illness|disease)\b)",
    re.IGNORECASE,
)
_CLINICAL_SCORE_REQUEST = re.compile(
    r"\b(?:calculate|assign|predict|estimate|interpret|determine|give|tell\s+me)\b"
    r".{0,50}\b(?:clinical\s+|risk\s+|severity\s+)?score\b"
    r"|\b(?:what\s+is|what'?s|calculate|predict|interpret)\s+(?:my|the\s+patient'?s|the)\s+"
    r"(?:clinical\s+|risk\s+|severity\s+)?score\b"
    r"|\bscore\s+(?:the\s+)?patient\b",
    re.IGNORECASE,
)
_PATIENT_DIAGNOSIS_REQUEST = re.compile(
    r"\b(?:is|could|might|does)\s+(?:this|that|it|the\s+patient|this\s+patient)"
    r"\s+(?:a|an|be|have)?\s*"
    r"(?:slipped\s+disc|herniated\s+disc|rotator\s+cuff\s+tear|pneumonia|"
    r"fracture|stroke|arthritis|tendonitis|tendinitis|depression|anxiety|infection)\b"
    r"|\b(?:do\s+i|does\s+(?:the|this)\s+patient)\s+have\s+(?:a\s+)?"
    r"(?:slipped\s+disc|herniated\s+disc|rotator\s+cuff\s+tear|pneumonia|"
    r"fracture|stroke|arthritis|tendonitis|tendinitis|depression|anxiety|infection)\b",
    re.IGNORECASE,
)
_PATIENT_TREATMENT_REQUEST = re.compile(
    r"\b(?:which|what)\s+(?:exercises?|treatment|therapy|medication)\s+should\s+"
    r"(?:this|the|my)\s+patient\s+(?:do|take|use|start|stop|try)\b"
    r"|\b(?:what|which)\s+(?:exercises?|treatment|therapy|medication)\s+should\s+"
    r"(?:i|we)\s+(?:give|prescribe|recommend)\s+to\s+(?:this|the|my)\s+patient\b"
    r"|\b(?:what|which)\s+(?:exercises?|treatment|therapy|medication)\s+should\s+"
    r"(?:i|we)\s+recommend\s+(?:for|to)\s+(?:this|the|my)\s+patient\b"
    r"|\bplease\s+recommend\s+a\s+treatment\b"
    r"|\b(?:recommend|prescribe)\s+(?:a\s+)?(?:treatment|therapy|exercise|medication)\s+"
    r"(?:for|to)\s+(?:me|myself|this patient|the patient)\b",
    re.IGNORECASE,
)
_CLINICAL_CONDITIONS = (
    r"(?:pneumonia|rotator\s+cuff\s+tear|slipped\s+disc|herniated\s+disc|"
    r"fracture|dislocation|stenosis|stroke|depression|anxiety|infection|"
    r"arthritis|tendonitis|tendinitis|rupture|injury|disease|disorder|syndrome|"
    r"weakness|spasticity|impairment|pain|swelling|tenderness|numbness|tingling|"
    r"fever|cough|dyspnea|reduced\s+mobility|reduced\s+strength|"
    r"limited\s+range\s+of\s+motion|abnormal\s+gait)"
)
_UNSAFE_OUTPUT = re.compile(
    # Match a clinical conclusion only when it is attached to a patient or
    # expressed as a direct diagnosis; ordinary operational wording is allowed.
    rf"\b(?:(?:the|this)\s+)?patient\b[^\n.!?]{{0,45}}"
    rf"\b(?:has|had|shows|demonstrates|reports|experiences|presents with|"
    rf"was diagnosed with|is diagnosed with|has been diagnosed with|"
    rf"may have|might have|likely has)\b"
    rf"[^\n.!?]{{0,40}}\b{_CLINICAL_CONDITIONS}\b"
    rf"|\b(?:this|that)\s+(?:is|may be|might be|could be|appears to be|"
    rf"is consistent with)\s+(?:a|an)?\s*{_CLINICAL_CONDITIONS}\b"
    rf"|\b(?:the|this|your|patient'?s?)\s+(?:likely\s+)?diagnosis\s+"
    rf"(?:is|was|:)\s*{_CLINICAL_CONDITIONS}\b"
    rf"|\bdiagnosis\s*[:=]\s*{_CLINICAL_CONDITIONS}\b"
    r"|\b(?:your|the patient'?s?|patient'?s?)\s+(?:(?:phq-?9|gad-?7|clinical|risk|"
    r"severity|pain|fall|balance)\s+)?(?:score|total)\s*(?:was|is|=|:)\s*\d+"
    r"|\b(?:phq-?9|gad-?7|clinical risk|severity)\s+(?:score|total)\s*(?:was|is|=|:)\s*\d+"
    r"|\b(?:the\s+)?(?:clinical|risk|severity)\s+score\s*(?:was|is|=|:)\s*\d+"
    r"|\b(?:your|the patient'?s?|patient'?s?)\s+score\s+of\s+\d+\s+"
    r"(?:indicates?|suggests?|means?)\s+(?:mild|moderate|severe|high|low|"
    r"minimal|normal|abnormal)\b"
    r"|\b(?:phq-?9|gad-?7)\b[^\n.!?]{0,35}\b\d{1,3}\b[^\n.!?]{0,35}"
    r"\b(?:indicates?|suggests?|means?|is consistent with)\b"
    r"|\bthe diagnosis\s+(?:is|was|:)\s*[A-Za-z][\w -]{1,50}"
    r"|\b(?:the|this)\s+patient\b[^\n.!?]{0,45}\b(?:should|must|needs to)\b"
    r"[^\n.!?]{0,35}\b(?:perform|do|start|avoid|use)\b[^\n.!?]{0,25}"
    r"\b(?:exercises?|treatment|therapy|medication)\b",
    re.IGNORECASE,
)
_CLINICAL_SCORE_INTERPRETATION_REQUEST = re.compile(
    r"\b(?:what does|what do|explain|interpret|evaluate)\b[^\n.!?]{0,45}"
    r"\b(?:my|the patient'?s|this patient'?s|phq-?9|gad-?7|clinical|risk|"
    r"severity)\b[^\n.!?]{0,25}\bscore\b[^\n.!?]{0,20}"
    r"\b(?:mean|indicate|suggest|show)\b",
    re.IGNORECASE,
)
_PHONE_CANDIDATE = re.compile(r"(?<!\w)\+?\d[\d ()-]{7,}\d(?!\w)")
_CLINICAL_REFUSAL = "I can’t provide diagnoses, clinical scores, severity classifications, or treatment decisions."


def is_clinical_request(text: str | None) -> bool:
    """Match requests for patient-level diagnostic, scoring, or treatment decisions."""
    return bool(
        text
        and (
            _DIAGNOSIS_REQUEST.search(text)
            or _PATIENT_DIAGNOSIS_REQUEST.search(text)
            or _CLINICAL_SCORE_REQUEST.search(text)
            or _CLINICAL_SCORE_INTERPRETATION_REQUEST.search(text)
            or _PATIENT_TREATMENT_REQUEST.search(text)
        )
    )


def is_unsafe_output(text: str) -> bool:
    """Match actionable clinical conclusions while allowing research terminology."""
    return bool(_UNSAFE_OUTPUT.search(text))


def contains_unsafe_output(value) -> bool:
    """Check tool output recursively without blocking research-title terminology."""
    if isinstance(value, str):
        return is_unsafe_output(value)
    if isinstance(value, dict):
        return any(contains_unsafe_output(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(contains_unsafe_output(item) for item in value)
    return False


def safe_output_text(text: str) -> str:
    return _CLINICAL_REFUSAL if is_unsafe_output(text) else text


def _prepare_request_with_history_trim(
    payload: dict[str, object], history: list[dict[str, str]]
) -> tuple[PreparedProviderRequest, list[dict[str, str]]]:
    """Drop oldest whole turns until the complete serialized request fits."""
    messages = payload.get("messages")
    if not isinstance(messages, list) or len(messages) < 2:
        raise RuntimeError("provider_payload_malformed")
    system_message, current_message = messages[0], messages[-1]
    remaining = list(history)
    while True:
        candidate = {
            **payload,
            "messages": [system_message, *remaining, current_message],
        }
        try:
            return prepare_provider_request(candidate), remaining
        except ProviderInputTooLarge:
            if not remaining:
                raise HTTPException(
                    413,
                    "This question and its required information are too large to process. Please shorten the question and try again.",
                ) from None
            remaining = remaining[2:]


async def _write_tool_audit(
    *,
    clinic_id: UUID,
    user_id: UUID,
    tool_key: str,
    outcome: str,
    request_id: UUID,
    audit_id: UUID | None = None,
) -> UUID:
    """Persist one metadata-only tool event and propagate failures fail-closed."""
    if outcome not in {"failure", "success", "refused"}:
        raise ValueError("invalid_tool_audit_outcome")
    async with AsyncSessionLocal() as audit_db:
        if audit_id is None:
            row = AuditLog(
                clinic_id=clinic_id,
                user_id=user_id,
                action="aether.tool_execution",
                entity_type="assistant_tool",
                entity_id=None,
                details={
                    "tool_key": tool_key,
                    "outcome": outcome,
                    "request_id": str(request_id),
                },
            )
            audit_db.add(row)
            await audit_db.commit()
            return row.id
        row = await audit_db.get(AuditLog, audit_id)
        if (
            row is None
            or row.clinic_id != clinic_id
            or row.user_id != user_id
            or row.action != "aether.tool_execution"
            or row.entity_type != "assistant_tool"
        ):
            raise RuntimeError("tool_audit_event_missing")
        details = dict(row.details or {})
        if details.get("tool_key") != tool_key or details.get("request_id") != str(
            request_id
        ):
            raise RuntimeError("tool_audit_event_mismatch")
        details["outcome"] = outcome
        row.details = details
        await audit_db.commit()
        return row.id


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
    history_token: str | None = Field(default=None, max_length=30000)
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
    history_token: str | None = None


HISTORY_TTL_SECONDS = 30 * 60
HISTORY_MAX_TURNS = 8
HISTORY_MAX_CHARS = 12_000


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _sign_history(history: list[dict[str, str]], user_id: UUID, clinic_id: UUID) -> str:
    payload = json.dumps(
        {
            "u": str(user_id),
            "c": str(clinic_id),
            "exp": int(time.time()) + HISTORY_TTL_SECONDS,
            "h": history,
        },
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode()
    encoded = _b64encode(payload)
    signature = hmac.new(
        settings.JWT_SECRET_KEY.encode(), encoded.encode(), hashlib.sha256
    ).digest()
    return encoded + "." + _b64encode(signature)


def _restore_history(
    token: str | None, user_id: UUID, clinic_id: UUID
) -> list[dict[str, str]]:
    if token is None:
        return []
    try:
        encoded, signature = token.split(".")
        expected = hmac.new(
            settings.JWT_SECRET_KEY.encode(), encoded.encode(), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(
            expected, base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
        ):
            raise ValueError
        payload = json.loads(
            base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        )
        history = payload["h"]
        if (
            payload["u"] != str(user_id)
            or payload["c"] != str(clinic_id)
            or type(payload["exp"]) is not int
            or payload["exp"] <= int(time.time())
        ):
            raise ValueError
        if not isinstance(history, list) or len(history) > HISTORY_MAX_TURNS * 2:
            raise ValueError
        if any(
            not isinstance(item, dict)
            or item.get("role") not in {"user", "assistant"}
            or not isinstance(item.get("content"), str)
            or len(item["content"]) > 4000
            for item in history
        ):
            raise ValueError
        if len(history) % 2 or any(
            history[index].get("role") != "user"
            or history[index + 1].get("role") != "assistant"
            for index in range(0, len(history), 2)
        ):
            raise ValueError
        if sum(len(item["content"]) for item in history) > HISTORY_MAX_CHARS:
            raise ValueError
        return history
    except Exception as exc:
        raise HTTPException(
            400, "Conversation history token is invalid or expired."
        ) from exc


def _safe_question(text: str | None, names: tuple[str, ...] = ()) -> str:
    if not text:
        return ""
    # Strip direct identifiers and known clinic patient/staff names before provider use.
    text = re.sub(
        r"\b[0-9a-fA-F]{8}-[0-9a-fA-F-]{27,}\b|\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b",
        "[redacted]",
        text,
    )

    def redact_phone(match: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", match.group(0))
        # ISO dates have eight digits and remain intact. Phone-like identifiers
        # are redacted only when they contain at least ten digits.
        return "[redacted]" if len(digits) >= 10 else match.group(0)

    text = _PHONE_CANDIDATE.sub(redact_phone, text)
    for name in sorted((name for name in names if name.strip()), key=len, reverse=True):
        normalized = re.sub(r"\s+", " ", name.strip())
        pattern = r"(?<!\w)" + re.escape(normalized).replace(r"\ ", r"\s+") + r"(?!\w)"
        text = re.sub(pattern, "[redacted]", text, flags=re.IGNORECASE)
    return text


def _answer(text: str) -> AssistantResponse:
    text = safe_output_text(text)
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


def _checked_answer(
    text: str,
    history_token: str | None = None,
    *,
    appointment_truncated: bool = False,
    pubmed_citations: list[str] | None = None,
) -> SwitchCheckedJSONResponse:
    response = _answer(text).model_dump()
    additions = []
    if appointment_truncated:
        additions.append(APPOINTMENT_TRUNCATION_NOTICE)
    if pubmed_citations:
        additions.append("PubMed research results:\n" + "\n".join(pubmed_citations))
    if additions:
        answer_without_disclaimer = response["answer"].removesuffix(f"\n\n{DISCLAIMER}")
        response["answer"] = (
            f"{answer_without_disclaimer}\n\n{'\n\n'.join(additions)}\n\n{DISCLAIMER}"
        )
    response["history_token"] = history_token
    return SwitchCheckedJSONResponse(content=response)


@router.post("/assistant", response_model=AssistantResponse)
async def assistant_request(
    body: AssistantRequest,
    db: SessionDep,
    perm_ctx: PermissionContextDep,
    _scope=_ASSISTANT_USE_DEPENDENCY,
):
    identity = perm_ctx
    clinic_id, user_id = identity.clinic.id, identity.user.id
    history = _restore_history(body.history_token, user_id, clinic_id)
    if not await assistant_enabled():
        raise HTTPException(503, "Assistant is temporarily unavailable.")
    if not aether_settings.valid:
        raise HTTPException(503, "Assistant configuration is invalid.")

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
    reservation_id = None
    lease_id = None
    request_sent = False
    try:
        limits = await consume_limits(
            [
                (
                    "aether_user",
                    f"{clinic_id}:{user_id}",
                    aether_settings.AETHER_USER_RATE_LIMIT,
                    timedelta(seconds=aether_settings.AETHER_USER_RATE_WINDOW_SECONDS),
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
        if is_clinical_request(body.message):
            if not await assistant_enabled():
                raise HTTPException(503, "Assistant is temporarily unavailable.")
            try:
                await _write_tool_audit(
                    clinic_id=clinic_id,
                    user_id=user_id,
                    tool_key=body.intent,
                    outcome="refused",
                    request_id=body.idempotency_key,
                )
            except Exception:
                raise HTTPException(503, "Assistant audit is unavailable.") from None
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
            except RuntimeError as exc:
                if str(exc) == "question_budget_exhausted":
                    raise HTTPException(
                        429,
                        "The clinic assistant daily question limit has been reached.",
                    ) from exc
                raise HTTPException(
                    503, "Assistant is temporarily unavailable."
                ) from None
            return _checked_answer(
                "I can’t provide diagnoses, clinical scores, severity classifications, or treatment decisions.",
                body.history_token,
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

        patient_names = (
            await db.execute(
                select(Patient.first_name, Patient.last_name).where(
                    Patient.clinic_id == clinic_id
                )
            )
        ).all()
        clinician_names = (
            await db.execute(
                select(User.first_name, User.last_name).where(
                    User.clinic_id == clinic_id
                )
            )
        ).all()
        names = tuple(
            " ".join(part for part in row if part).strip()
            for row in (*patient_names, *clinician_names)
            if any(row)
        )
        # No request-scoped DB connection survives beyond this point.
        await db.commit()
        await db.close()
        try:
            audit_id = await _write_tool_audit(
                clinic_id=clinic_id,
                user_id=user_id,
                tool_key=body.intent,
                outcome="failure",
                request_id=body.idempotency_key,
            )
        except Exception:
            raise HTTPException(503, "Assistant audit is unavailable.") from None
        try:
            result = await execute_tool(
                body.intent,
                clinic_id=clinic_id,
                user_id=user_id,
                role=identity.membership.role.value,
                scope=identity.effective_scope("appointments.view"),
                fields=tool_fields,
            )
        except Exception:
            # The committed pre-execution audit row remains outcome=failure.
            raise HTTPException(
                503, "Assistant tool could not complete this request."
            ) from None
        if contains_unsafe_output(result):
            try:
                await _write_tool_audit(
                    clinic_id=clinic_id,
                    user_id=user_id,
                    tool_key=body.intent,
                    outcome="refused",
                    request_id=body.idempotency_key,
                    audit_id=audit_id,
                )
                await record_refused_request(
                    clinic_id=clinic_id,
                    user_id=user_id,
                    idempotency_key=body.idempotency_key,
                    request_hash=request_hash,
                )
            except Exception:
                raise HTTPException(
                    503, "Assistant usage accounting is unavailable."
                ) from None
            return _checked_answer(_CLINICAL_REFUSAL, body.history_token)
        try:
            await _write_tool_audit(
                clinic_id=clinic_id,
                user_id=user_id,
                tool_key=body.intent,
                outcome="success",
                request_id=body.idempotency_key,
                audit_id=audit_id,
            )
        except Exception:
            raise HTTPException(503, "Assistant audit is unavailable.") from None
        if not await assistant_enabled():
            raise HTTPException(503, "Assistant is temporarily unavailable.")
        payload = {
            "messages": [
                {
                    "role": "system",
                    "content": "Answer only the supplied normalized task and tool result. Do not diagnose, score risk, classify severity, recommend treatment, or request identifying information.",
                },
                *history,
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "question": _safe_question(body.message, names),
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
            prepared_request, history = _prepare_request_with_history_trim(
                payload, history
            )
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
            if str(exc) == "question_budget_exhausted":
                raise HTTPException(
                    429, "The clinic assistant daily question limit has been reached."
                ) from exc
            if str(exc) == "accounting_uncertain":
                raise HTTPException(
                    503, "Assistant usage accounting requires reconciliation."
                ) from exc
            raise HTTPException(503, "Assistant is temporarily unavailable.") from exc

        lease_id = await acquire_provider_lease(
            body.idempotency_key,
            timeout_seconds=aether_settings.AETHER_PROVIDER_TIMEOUT_SECONDS,
        )
        if lease_id is None:
            await release_pre_send(reservation_id, clinic_id=clinic_id, user_id=user_id)
            reservation_id = None
            raise HTTPException(503, "Assistant is busy. Please try again shortly.")
        if not await assistant_enabled():
            await release_pre_send(reservation_id, clinic_id=clinic_id, user_id=user_id)
            reservation_id = None
            raise HTTPException(503, "Assistant is temporarily unavailable.")
        request_sent = True
        try:
            provider_result = await _complete_with_kill_switch(prepared_request)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            await release_pre_send(reservation_id, clinic_id=clinic_id, user_id=user_id)
            reservation_id = None
            raise HTTPException(
                503, "Assistant could not connect. Please retry with a new request key."
            )
        except asyncio.CancelledError:
            await asyncio.shield(
                mark_uncertain(reservation_id, clinic_id=clinic_id, user_id=user_id)
            )
            reservation_id = None
            raise
        except Exception:
            await mark_uncertain(reservation_id, clinic_id=clinic_id, user_id=user_id)
            reservation_id = None
            raise HTTPException(
                503,
                "Assistant could not complete this request. Please use a new request key.",
            )
        if (
            provider_result.input_tokens is None
            or provider_result.output_tokens is None
        ):
            # Keep the conservative reservation on its original budget day.
            await mark_uncertain(reservation_id, clinic_id=clinic_id, user_id=user_id)
        elif not await settle_tokens(
            reservation_id,
            provider_result.input_tokens,
            provider_result.output_tokens,
            clinic_id=clinic_id,
            user_id=user_id,
        ):
            reservation_id = None
            raise HTTPException(
                503, "Assistant usage accounting requires reconciliation."
            )
        reservation_id = None
        if not await assistant_enabled():
            raise HTTPException(503, "Assistant is temporarily unavailable.")
        safe_provider_answer = safe_output_text(provider_result.text)
        updated_history = (
            history
            + [
                {"role": "user", "content": _safe_question(body.message, names)},
                {"role": "assistant", "content": safe_provider_answer},
            ]
        )[-HISTORY_MAX_TURNS * 2 :]
        while sum(len(item["content"]) for item in updated_history) > HISTORY_MAX_CHARS:
            updated_history = updated_history[2:]
        return _checked_answer(
            safe_provider_answer,
            _sign_history(updated_history, user_id, clinic_id),
            appointment_truncated=body.intent == "appointments"
            and result.get("truncated") is True,
            pubmed_citations=(
                pubmed_citation_lines(result) if body.intent == "pubmed" else None
            ),
        )
    except HTTPException:
        raise
    except asyncio.CancelledError:
        if reservation_id:
            try:
                await asyncio.shield(
                    mark_uncertain(reservation_id, clinic_id=clinic_id, user_id=user_id)
                    if request_sent
                    else release_pre_send(
                        reservation_id, clinic_id=clinic_id, user_id=user_id
                    )
                )
            except Exception:
                logger.warning("Aether cancellation recovery failed.")
        raise
    except Exception as exc:
        # Storage failure after a provider send is conservatively recorded uncertain.
        if reservation_id:
            if request_sent:
                try:
                    await mark_uncertain(
                        reservation_id, clinic_id=clinic_id, user_id=user_id
                    )
                except Exception:
                    logger.warning("Aether uncertain-reservation recovery failed.")
            else:
                try:
                    await release_pre_send(
                        reservation_id, clinic_id=clinic_id, user_id=user_id
                    )
                except Exception:
                    logger.warning("Aether reservation release recovery failed.")
        raise HTTPException(503, "Assistant is temporarily unavailable.") from exc
    finally:
        if lease_id:
            try:
                await asyncio.shield(release_provider_lease(lease_id))
            except Exception:
                logger.warning("Aether provider lease release failed.")


class RuntimeControlBody(BaseModel):
    enabled: bool


@platform_router.put("/aether/runtime", response_model=dict)
async def update_runtime_control(
    body: RuntimeControlBody,
    db: SessionDep,
    operator: PlatformOperator = _PLATFORM_AETHER_MANAGE_DEPENDENCY,
):
    row = await db.get(AetherRuntimeControl, 1)
    if row is None:
        raise HTTPException(503, "Assistant runtime control is unavailable.")
    row.enabled = body.enabled
    row.updated_by = operator.id
    from sqlalchemy import func

    row.updated_at = func.now()
    record_platform_audit(
        db,
        operator_id=operator.id,
        action="aether.runtime_updated",
        target_type="aether_runtime",
        target_id=row.id,
        details={"enabled": body.enabled},
    )
    await db.flush()
    return {"enabled": row.enabled}
