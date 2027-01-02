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
from typing import NoReturn
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select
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
from app.models.membership import Membership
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
from app.core.tool_access import entitled_tools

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

# Status route: shares availability logic with entitled_tools(). Any error
# (missing config, invalid settings, failed provider validation) means
# unavailable. No Aether availability is added to /auth/me.


async def _aether_available(db, clinic_id: UUID) -> bool:
    """Share availability logic with entitled_tools(); any error means unavailable."""
    try:
        validate_provider_configuration()
        return bool(
            (
                await entitled_tools(db, clinic_id)
            ).get("ai-assistant")
        )
    except Exception:
        return False


@router.get("/status", response_model=dict)
async def aether_status(
    db: SessionDep,
    perm_ctx: PermissionContextDep,
    _scope=_ASSISTANT_USE_DEPENDENCY,
) -> dict:
    """Availability of the Aether assistant, without exposing internal details."""
    available = await _aether_available(db, perm_ctx.clinic.id)
    return {"available": available, "max_question_characters": 1000}


def aether_error(code: str, message: str, status_code: int, headers: dict | None = None) -> NoReturn:
    """Raise a structured Aether error: {"code": ..., "message": ...}."""
    raise HTTPException(
        status_code,
        detail={"code": code, "message": message},
        headers=headers,
    )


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
    message: str | None = Field(default=None)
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
# Keep JSON-escaped history below the request's 30,000-character token limit.
HISTORY_MAX_CHARS = 3_000
HISTORY_USER_MAX_CHARS = 2_000
HISTORY_ASSISTANT_MAX_CHARS = 1_000

_COMMON_NAME_WORDS = frozenset(
    {
        "an",
        "at",
        "back",
        "bill",
        "day",
        "care",
        "hope",
        "june",
        "lane",
        "clinic",
        "date",
        "do",
        "doctor",
        "may",
        "medical",
        "me",
        "pain",
        "patient",
        "plan",
        "ram",
        "report",
        "risk",
        "summer",
        "visit",
        "will",
        "pay",
    }
)

_CLINICAL_NAME_TERMS = frozenset(
    {
        "back",
        "blood",
        "care",
        "chest",
        "clinical",
        "diagnosis",
        "exercise",
        "fever",
        "heart",
        "knee",
        "lung",
        "medical",
        "pain",
        "patient",
        "plan",
        "rehabilitation",
        "report",
        "risk",
        "shoulder",
        "therapy",
        "treatment",
    }
)


def _truncate_unicode(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    content_limit = max(1, limit - 1)
    truncated = text[:content_limit]
    if truncated and __import__("unicodedata").category(truncated[-1]).startswith("M"):
        truncated = truncated[:-1]
    return truncated.rstrip() + "…"


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _sign_history(history: list[dict[str, str]], user_id: UUID, clinic_id: UUID) -> str:
    history = [
        {
            **item,
            "content": (
                _truncate_unicode(item["content"], HISTORY_ASSISTANT_MAX_CHARS)
                if item.get("role") == "assistant"
                else _truncate_unicode(item["content"], HISTORY_USER_MAX_CHARS)
            ),
        }
        for item in history[-HISTORY_MAX_TURNS * 2 :]
    ]
    while history and sum(len(item["content"]) for item in history) > HISTORY_MAX_CHARS:
        history = history[2:] if len(history) > 1 else history[1:]
    payload = json.dumps(
        {
            "u": str(user_id),
            "c": str(clinic_id),
            "exp": int(time.time()) + HISTORY_TTL_SECONDS,
            "h": history,
        },
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8", errors="backslashreplace")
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
            or (
                item.get("role") == "assistant"
                and len(item["content"]) > HISTORY_ASSISTANT_MAX_CHARS
            )
            or (
                item.get("role") == "user"
                and len(item["content"]) > HISTORY_USER_MAX_CHARS
            )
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
    except Exception:
        aether_error("CONVERSATION_EXPIRED", "Conversation history token is invalid or expired.", 400)


def _safe_question(text: str | None, names: tuple[str, ...] = ()) -> str:
    if not text:
        return ""
    # Preserve date/time expressions before identifier matching.
    protected: list[str] = []

    def protect(match: re.Match[str]) -> str:
        token = f"\ue000{len(protected)}\ue001"
        protected.append(match.group(0))
        return token

    text = re.sub(
        r"\b\d{4}-\d{2}-\d{2}[T ]"
        r"(?:[01]?\d|2[0-3]):[0-5]\d"
        r"(?::[0-5]\d(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?\b",
        protect,
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\b\d{4}-\d{2}-\d{2}\b",
        protect,
        text,
    )
    text = re.sub(
        r"\b(?:[01]?\d|2[0-3]):[0-5]\d"
        r"(?:\:[0-5]\d(?:\.\d+)?)?"
        r"(?:\s*(?:AM|PM|IST|UTC|GMT|[+-]\d{2}:?\d{2}))?\b",
        protect,
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\b\d{1,2}(?::[0-5]\d)?\s*(?:-|–|to)\s*\d{1,2}(?::[0-5]\d)?\b",
        protect,
        text,
        flags=re.IGNORECASE,
    )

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
    unique_full_names: set[str] = set()
    individual_names: set[str] = set()
    for name in names:
        normalized = re.sub(r"\s+", " ", name.strip())
        if not normalized:
            continue
        parts = normalized.split(" ")
        if len(parts) > 1:
            unique_full_names.add(normalized)
        elif len(normalized) >= 3:
            folded = normalized.casefold()
            if folded not in _COMMON_NAME_WORDS and folded not in _CLINICAL_NAME_TERMS:
                unique_full_names.add(normalized)
        if len(parts) == 1:
            individual_names.add(parts[0])
        else:
            individual_names.update(part for part in parts if part)

    for name in sorted(unique_full_names, key=len, reverse=True):
        pattern = r"(?<!\w)" + re.escape(name).replace(r"\ ", r"\s+") + r"(?!\w)"
        text = re.sub(pattern, "[redacted]", text, flags=re.IGNORECASE)

    for name in sorted(individual_names, key=len, reverse=True):
        folded = name.casefold()
        name_pattern = r"(?<!\w)" + re.escape(name) + r"(?!\w)"
        if (
            len(name) < 3
            or folded in _COMMON_NAME_WORDS
            or folded in _CLINICAL_NAME_TERMS
        ):
            context_pattern = (
                r"\b(?:patient\s+(?:name\s*(?:is|:|=)|named|called)"
                r"|patient\s*[:=]|name\s*(?:is|:|=))\s*" + name_pattern
            )
            text = re.sub(
                context_pattern,
                lambda match, pattern=name_pattern: re.sub(
                    pattern, "[redacted]", match.group(0), flags=re.IGNORECASE
                ),
                text,
                flags=re.IGNORECASE,
            )
            continue
        text = re.sub(name_pattern, "[redacted]", text, flags=re.IGNORECASE)

    for index, original in enumerate(protected):
        text = text.replace(f"\ue000{index}\ue001", original)
    return text


def _answer(text: str) -> AssistantResponse:
    text = safe_output_text(text)
    return AssistantResponse(
        answer=f"{text.strip()}\n\n{DISCLAIMER}", disclaimer=DISCLAIMER
    )


class SwitchCheckedJSONResponse(JSONResponse):
    """Check the global switch and send the answer or a temporary-unavailability response."""

    async def __call__(self, scope, receive, send) -> None:
        try:
            async with enabled_response_guard() as enabled:
                if enabled:
                    await super().__call__(scope, receive, send)
                else:
                    await JSONResponse(
                        status_code=503,
                        content={"detail": {"code": "ASSISTANT_UNAVAILABLE", "message": "Assistant is temporarily unavailable."}},
                    )(scope, receive, send)
        except SQLAlchemyError:
            # If the uncached switch cannot be read/locked, fail closed.
            await JSONResponse(
                status_code=503,
                content={"detail": {"code": "ASSISTANT_UNAVAILABLE", "message": "Assistant is temporarily unavailable."}},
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
        additions_text = "\n\n".join(additions)
        response["answer"] = (
            f"{answer_without_disclaimer}\n\n{additions_text}\n\n{DISCLAIMER}"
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
    if body.message is not None and len(body.message) > 1000:
        aether_error("QUESTION_TOO_LONG", "Question is too long. Maximum 1,000 characters.", 413)
    if not await assistant_enabled():
        aether_error("ASSISTANT_UNAVAILABLE", "Assistant is temporarily unavailable.", 503)
    if not aether_settings.valid:
        aether_error("ASSISTANT_UNAVAILABLE", "Assistant configuration is invalid.", 503)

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
            aether_error(
                "RATE_LIMITED",
                "Please wait before sending another request.",
                429,
                headers={"Retry-After": str(max(1, int(limits.retry_after)))},
            )
        # Raw message is inspected locally only for deterministic clinical refusals.
        if is_clinical_request(body.message):
            if not await assistant_enabled():
                aether_error("ASSISTANT_UNAVAILABLE", "Assistant is temporarily unavailable.", 503)
            try:
                await _write_tool_audit(
                    clinic_id=clinic_id,
                    user_id=user_id,
                    tool_key=body.intent,
                    outcome="refused",
                    request_id=body.idempotency_key,
                )
            except Exception:
                aether_error("ASSISTANT_UNAVAILABLE", "Assistant audit is unavailable.", 503)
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
                    aether_error(
                        "ASSISTANT_DAILY_LIMIT",
                        "The clinic assistant daily question limit has been reached.",
                        429,
                    )
                aether_error("ASSISTANT_UNAVAILABLE", "Assistant is temporarily unavailable.", 503)
            return _checked_answer(
                "I can’t provide diagnoses, clinical scores, severity classifications, or treatment decisions.",
                body.history_token,
            )

        if not await assistant_enabled():
            aether_error("ASSISTANT_UNAVAILABLE", "Assistant is temporarily unavailable.", 503)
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
        except RuntimeError:
            aether_error("ASSISTANT_UNAVAILABLE", "Assistant provider is not approved.", 503)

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
                    or_(
                        User.clinic_id == clinic_id,
                        User.id.in_(select(Membership.user_id).where(Membership.clinic_id == clinic_id)),
                    )
                )
            )
        ).all()
        names = tuple(
            part
            for row in (*patient_names, *clinician_names)
            for part in (
                " ".join(value for value in row if value).strip(),
                *(str(value).strip() for value in row if value),
            )
            if part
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
            aether_error("ASSISTANT_UNAVAILABLE", "Assistant audit is unavailable.", 503)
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
            aether_error(
                "ASSISTANT_UNAVAILABLE",
                "Assistant tool could not complete this request.",
                503,
            )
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
                aether_error(
                    "ASSISTANT_UNAVAILABLE",
                    "Assistant usage accounting is unavailable.",
                    503,
                )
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
            aether_error("ASSISTANT_UNAVAILABLE", "Assistant is temporarily unavailable.", 503)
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
                        ensure_ascii=False,
                    ),
                },
            ]
        }
        try:
            prepared_request, history = _prepare_request_with_history_trim(
                payload, history
            )
        except RuntimeError:
            aether_error("ASSISTANT_UNAVAILABLE", "Assistant provider is not approved.", 503)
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
                aether_error(
                    "ASSISTANT_DAILY_LIMIT", "The clinic assistant usage limit has been reached.", 429
                )
            if str(exc) == "question_budget_exhausted":
                aether_error(
                    "ASSISTANT_DAILY_LIMIT",
                    "The clinic assistant daily question limit has been reached.",
                    429,
                )
            if str(exc) == "accounting_uncertain":
                aether_error(
                    "ASSISTANT_UNAVAILABLE",
                    "Assistant usage accounting requires reconciliation.",
                    503,
                )
            aether_error(
                "ASSISTANT_UNAVAILABLE", "Assistant is temporarily unavailable.", 503
            )

        lease_id = await acquire_provider_lease(
            body.idempotency_key,
            timeout_seconds=aether_settings.AETHER_PROVIDER_TIMEOUT_SECONDS,
        )
        if lease_id is None:
            await release_pre_send(reservation_id, clinic_id=clinic_id, user_id=user_id)
            reservation_id = None
            aether_error("ASSISTANT_BUSY", "Assistant is busy. Please try again shortly.", 503)
        if not await assistant_enabled():
            await release_pre_send(reservation_id, clinic_id=clinic_id, user_id=user_id)
            reservation_id = None
            aether_error("ASSISTANT_UNAVAILABLE", "Assistant is temporarily unavailable.", 503)
        request_sent = True
        try:
            provider_result = await _complete_with_kill_switch(prepared_request)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            await release_pre_send(reservation_id, clinic_id=clinic_id, user_id=user_id)
            reservation_id = None
            aether_error(
                "ASSISTANT_UNAVAILABLE",
                "Assistant could not connect. Please retry with a new request key.",
                503,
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
            aether_error(
                "ASSISTANT_UNAVAILABLE",
                "Assistant could not complete this request. Please use a new request key.",
                503,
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
            aether_error("ASSISTANT_UNAVAILABLE", "Assistant is temporarily unavailable.", 503)
        full_answer = safe_output_text(provider_result.text)
        safe_provider_answer = _truncate_unicode(full_answer, HISTORY_ASSISTANT_MAX_CHARS)
        updated_history = (
            history
            + [
                {
                    "role": "user",
                    "content": _truncate_unicode(
                        _safe_question(body.message, names), HISTORY_USER_MAX_CHARS
                    ),
                },
                {"role": "assistant", "content": safe_provider_answer},
            ]
        )[-HISTORY_MAX_TURNS * 2 :]
        while sum(len(item["content"]) for item in updated_history) > HISTORY_MAX_CHARS:
            updated_history = updated_history[2:]
        return _checked_answer(
            full_answer,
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
        aether_error("ASSISTANT_UNAVAILABLE", "Assistant is temporarily unavailable.", 503)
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
