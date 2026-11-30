from __future__ import annotations

import re
import secrets
from datetime import date, timedelta, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.timezone import CLINIC_TZ
from app.services.assistant.errors import ToolExecutionFailed
from app.services.assistant.pubmed import PubMedClient, validate_research_query
from app.services.assistant.tools import ToolContext, ToolDefinition, ToolRegistry

MAX_PATIENT_REFERENCES = 50
_UUID_OR_ID = re.compile(r"\b(?:[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}|[A-Za-z]{0,4}[-_ ]?\d{5,})\b", re.I)
_PHONE_LIKE = re.compile(r"(?<!\w)\+?\d[\d\s().-]{7,}\d(?!\w)")
_LABELED_ID = re.compile(r"\b(?:id|mrn|record|patient|case)\s*#?[-_ ]*\d+\b", re.I)
_DATE_LIKE = re.compile(r"\b(?:19|20)\d{2}[-/]\d{1,2}(?:[-/]\d{1,2})?\b")


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AppointmentArgs(StrictInput):
    timeframe: Literal["today", "tomorrow", "this_week", "custom"]
    start_date: str | None = Field(default=None, min_length=10, max_length=10)
    end_date: str | None = Field(default=None, min_length=10, max_length=10)
    status: Literal["scheduled", "completed", "cancelled", "no_show"] | None = None
    limit: int = Field(default=10, ge=1, le=10)
    offset: int = Field(default=0, ge=0, le=500)

    @model_validator(mode="after")
    def validate_dates(self):
        if self.timeframe == "custom":
            if not self.start_date or not self.end_date:
                raise ValueError("custom timeframe requires start and end dates")
            start, end = _parse_date(self.start_date), _parse_date(self.end_date)
            if end == date.max or start > end or (end - start).days > 30:
                raise ValueError("custom appointment range must be at most 31 days")
        elif self.start_date is not None or self.end_date is not None:
            raise ValueError("date fields are allowed only for a custom timeframe")
        return self


class AppointmentItem(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    scheduled_at: str = Field(max_length=40)
    duration_minutes: int = Field(ge=1, le=1440)
    status: Literal["scheduled", "completed", "cancelled", "no_show"]
    patient_name: str | None = Field(default=None, max_length=201)
    therapist_name: str | None = Field(default=None, max_length=201)


class AppointmentResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    appointments: list[AppointmentItem] = Field(max_length=10)


class PatientSearchArgs(StrictInput):
    query: str = Field(min_length=2, max_length=80)
    status: Literal["active", "inactive", "discharged"] | None = None
    page: int = Field(default=1, ge=1, le=1000)

    @model_validator(mode="after")
    def validate_query(self):
        query = " ".join(self.query.split())
        if (
            query.isdecimal()
            or not any(char.isalpha() for char in query)
            or _UUID_OR_ID.search(query)
            or _LABELED_ID.search(query)
            or _DATE_LIKE.search(query)
            or _PHONE_LIKE.search(query)
            or "@" in query
        ):
            raise ValueError("patient search accepts names only")
        self.query = query
        return self


class PatientItem(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    patient_ref: str = Field(min_length=20, max_length=64)
    display_number: int = Field(ge=0)
    name: str = Field(min_length=1, max_length=201)
    status: str = Field(min_length=1, max_length=30)


class PatientResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    patients: list[PatientItem] = Field(max_length=5)


class AnalyticsArgs(StrictInput):
    period: Literal["today", "week", "month", "year", "custom"] = "month"
    start_date: str | None = Field(default=None, min_length=10, max_length=10)
    end_date: str | None = Field(default=None, min_length=10, max_length=10)

    @model_validator(mode="after")
    def validate_range(self):
        if self.period == "custom":
            if not self.start_date or not self.end_date:
                raise ValueError("custom period requires start and end dates")
            start, end = _parse_date(self.start_date), _parse_date(self.end_date)
            if end == date.max or start > end or (end - start).days > 364:
                raise ValueError("custom analytics range must be at most 365 days")
        elif self.start_date is not None or self.end_date is not None:
            raise ValueError("date fields are allowed only for a custom period")
        return self


class AnalyticsResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    today_appointments: int = Field(ge=0)
    appointments_in_period: int = Field(ge=0)
    completed_appointments_this_month: int = Field(ge=0)
    completed_appointments_in_period: int = Field(ge=0)
    cancelled_appointments_this_month: int = Field(ge=0)
    cancelled_appointments_in_period: int = Field(ge=0)
    patients_seen_this_month: int = Field(ge=0)
    patients_seen_in_period: int = Field(ge=0)


class PubMedArgs(StrictInput):
    query: str = Field(min_length=3, max_length=160)

    @model_validator(mode="after")
    def validate_query(self):
        self.query = validate_research_query(self.query)
        return self


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    pmid: str = Field(pattern=r"^\d{1,12}$")
    title: str = Field(max_length=300)
    authors: list[str] = Field(max_length=3)
    journal: str = Field(max_length=200)
    year: str | None = Field(default=None, pattern=r"^(19|20)\d{2}$")
    doi: str | None = Field(default=None, max_length=100)
    abstract_excerpt: str = Field(max_length=800)
    url: str = Field(pattern=r"^https://pubmed\.ncbi\.nlm\.nih\.gov/\d{1,12}/$")


class PubMedResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    citations: list[Citation] = Field(max_length=3)


def _parse_date(value: str) -> date:
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
        return parsed
    except ValueError as exc:
        raise ValueError("dates must use YYYY-MM-DD") from exc


def _unwrap_data(payload: Any) -> Any:
    if isinstance(payload, dict) and "data" in payload:
        return payload["data"]
    return payload


async def list_appointments(args: AppointmentArgs, context: ToolContext) -> dict[str, Any]:
    today = datetime.now(CLINIC_TZ).date()
    query: dict[str, Any] = {"limit": args.limit, "offset": args.offset, "order": "asc"}
    if args.status:
        query["status"] = args.status
    if args.timeframe == "today":
        query["date"] = today.isoformat()
    elif args.timeframe == "tomorrow":
        query["date"] = (today + timedelta(days=1)).isoformat()
    else:
        if args.timeframe == "this_week":
            start = today - timedelta(days=today.weekday())
            end = start + timedelta(days=6)
        else:
            start, end = _parse_date(args.start_date or ""), _parse_date(args.end_date or "")
        query["start_date"] = start.isoformat()
        query["end_date"] = end.isoformat()
    response = await context.api_client.get(
        "appointments.list", user_token=context.user_token, params=query
    )
    payload = _unwrap_data(response)
    rows = payload.get("items", []) if isinstance(payload, dict) else None
    if not isinstance(rows, list) or len(rows) > args.limit:
        raise ToolExecutionFailed("Appointment data could not be safely projected.")
    projected = []
    for row in rows:
        if not isinstance(row, dict):
            raise ToolExecutionFailed("Appointment data could not be safely projected.")
        projected.append({
            "scheduled_at": row.get("scheduled_at"),
            "duration_minutes": row.get("duration_minutes"),
            "status": row.get("status"),
            "patient_name": row.get("patient_name"),
            "therapist_name": row.get("therapist_name"),
        })
    return {"appointments": projected}


async def search_patients(args: PatientSearchArgs, context: ToolContext) -> dict[str, Any]:
    response = await context.api_client.get(
        "patients.search",
        user_token=context.user_token,
        params={"search": args.query, "page": args.page, "page_size": 5, **({"status": args.status} if args.status else {})},
    )
    rows = _unwrap_data(response)
    if not isinstance(rows, list) or len(rows) > 5:
        raise ToolExecutionFailed("Patient data could not be safely projected.")
    if len(context.patient_refs) + len(rows) > MAX_PATIENT_REFERENCES:
        raise ToolExecutionFailed("Patient references for this session reached their limit.")
    patients = []
    for row in rows:
        if not isinstance(row, dict):
            raise ToolExecutionFailed("Patient data could not be safely projected.")
        patient_id = row.get("id")
        if not isinstance(patient_id, str) or not patient_id:
            raise ToolExecutionFailed("Patient data could not be safely projected.")
        patient_ref = secrets.token_urlsafe(24)
        while patient_ref in context.patient_refs:
            patient_ref = secrets.token_urlsafe(24)
        context.patient_refs[patient_ref] = patient_id
        name = " ".join(str(row.get(field) or "").strip() for field in ("first_name", "last_name")).strip()
        patients.append({
            "patient_ref": patient_ref,
            "display_number": row.get("display_number"),
            "name": name,
            "status": row.get("status") or "unknown",
        })
    return {"patients": patients}


async def get_my_analytics(args: AnalyticsArgs, context: ToolContext) -> dict[str, Any]:
    params: dict[str, Any] = {"period": args.period}
    if args.period == "custom":
        params.update(start_date=args.start_date, end_date=args.end_date)
    response = await context.api_client.get(
        "analytics.my_performance", user_token=context.user_token, params=params
    )
    envelope = response if isinstance(response, dict) else {}
    payload = _unwrap_data(envelope)
    if not isinstance(payload, dict):
        raise ToolExecutionFailed("Analytics data could not be safely projected.")
    allowed = AnalyticsResult.model_fields.keys()
    return {key: payload[key] for key in allowed if key in payload}


_PUBMED_CLIENT: PubMedClient | None = None


def _pubmed_client() -> PubMedClient:
    global _PUBMED_CLIENT
    if _PUBMED_CLIENT is None:
        from app.core.config import settings

        _PUBMED_CLIENT = PubMedClient(email=settings.AETHER_NCBI_EMAIL)
    return _PUBMED_CLIENT


def build_tool_registry(pubmed_client: PubMedClient | None = None) -> ToolRegistry:
    async def pubmed_handler(args: PubMedArgs, context: ToolContext):
        citations = await (pubmed_client or _pubmed_client()).search(args.query, max_results=3)
        return {"citations": [
            {"pmid": c.pmid, "title": c.title, "authors": c.authors, "journal": c.journal,
             "year": c.year, "doi": c.doi, "abstract_excerpt": c.abstract_excerpt, "url": c.url}
            for c in citations
        ]}

    return ToolRegistry([
        ToolDefinition("list_appointments", "List up to 10 appointments in an approved date range.", AppointmentArgs, AppointmentResult, "appointments.view", list_appointments),
        ToolDefinition("search_patients", "Search authorized patients by name, returning limited fields.", PatientSearchArgs, PatientResult, "patients.view", search_patients),
        ToolDefinition("get_my_analytics", "Retrieve personal appointment and patient aggregate metrics.", AnalyticsArgs, AnalyticsResult, "analytics.my_performance", get_my_analytics),
        ToolDefinition("search_pubmed", "Search PubMed for research citations; provide a research topic, not patient information.", PubMedArgs, PubMedResult, "assistant.use", pubmed_handler),
    ])
