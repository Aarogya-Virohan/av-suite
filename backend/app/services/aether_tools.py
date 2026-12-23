from __future__ import annotations

from datetime import date, datetime, time, timezone
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
import re
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.enums.permission import CapabilityScope
from app.models.appointment import Appointment
from app.models.aether import AetherRuntimeControl
from app.models.product import WorkspaceProduct
from app.models.user_permission import UserPermission
from app.core.rbac import resolve_capability_scope
from app.enums.product import EntitlementStatus

DISCLAIMER = "This information is general and is not a substitute for professional clinical judgment."
APPOINTMENT_TRUNCATION_NOTICE = "Showing the first 20 appointments only. Additional appointments may exist."
HELP = {
    "appointments": "Use Appointments to review scheduled visits. Access follows your clinic permissions.",
    "patients": "Use Patients to manage patient records. This assistant does not search patient records.",
    "exercises": "Use Exercise Library to browse approved exercise resources.",
    "billing": "Use Billing to review invoices and payments.",
}
PUBMED_TERMS = {
    "low_back_pain": "(low back pain) AND (rehabilitation OR physical therapy)",
    "knee_osteoarthritis": "(knee osteoarthritis) AND (exercise OR rehabilitation)",
    "shoulder_pain": "(shoulder pain) AND (rehabilitation OR exercise)",
    "stroke_rehabilitation": "(stroke rehabilitation) AND (physical therapy)",
}
_VALID_PMID = re.compile(r"[1-9][0-9]{0,11}\Z")
PUBMED_BASE_URL = "https://pubmed.ncbi.nlm.nih.gov/"


def format_pubmed_results(rows: dict[str, Any], ids: list[str]) -> dict[str, Any]:
    articles = []
    for result_id in ids:
        row = rows.get(result_id)
        if not isinstance(row, dict):
            continue
        raw_pmid = row.get("uid")
        pmid = str(raw_pmid) if isinstance(raw_pmid, (str, int)) and not isinstance(raw_pmid, bool) else None
        if pmid is not None and not _VALID_PMID.fullmatch(pmid):
            pmid = None
        article = {
            "title": str(row.get("title", ""))[:500],
            "year": str(row.get("pubdate", ""))[:12],
            "source": "PubMed",
            "pmid": pmid,
            "url": f"{PUBMED_BASE_URL}{pmid}/" if pmid else None,
        }
        if pmid is None:
            article["citation_note"] = "PMID unavailable; PubMed link omitted."
        articles.append(article)
    return {"articles": articles}


def pubmed_citation_lines(result: dict[str, Any]) -> list[str]:
    """Build user-visible citations only from validated tool-result identifiers."""
    citations = []
    for article in result.get("articles", []):
        title = str(article.get("title", "Untitled PubMed result"))
        pmid = article.get("pmid")
        if isinstance(pmid, str) and _VALID_PMID.fullmatch(pmid):
            url = f"{PUBMED_BASE_URL}{pmid}/"
            citations.append(f"- {title} (PMID: {pmid}) — {url}")
        else:
            citations.append(f"- {title} (PMID unavailable; PubMed link omitted.)")
    return citations


def format_appointment_time(value: datetime) -> str:
    """Format stored UTC appointment timestamps explicitly in India time."""
    utc_value = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
    local_value = utc_value.astimezone(ZoneInfo("Asia/Kolkata"))
    return f"{local_value.strftime('%Y-%m-%d %I:%M %p')} IST"


def format_appointment_results(rows: list[Any]) -> dict[str, Any]:
    truncated = len(rows) > 20
    result: dict[str, Any] = {
        "appointments": [
            {
                "scheduled_at": format_appointment_time(row.scheduled_at),
                "duration_minutes": row.duration_minutes,
                "status": row.status.value
                if hasattr(row.status, "value")
                else str(row.status),
            }
            for row in rows[:20]
        ]
    }
    if truncated:
        result["truncated"] = True
        result["truncation_notice"] = APPOINTMENT_TRUNCATION_NOTICE
    return result


async def recheck_tool_access(
    clinic_id: UUID, user_id: UUID, role: str, capability: str
) -> CapabilityScope:
    async with AsyncSessionLocal() as db:
        enabled = await db.scalar(
            select(WorkspaceProduct.product_id).where(
                WorkspaceProduct.clinic_id == clinic_id,
                WorkspaceProduct.product_id == "crm",
                WorkspaceProduct.status == EntitlementStatus.ENABLED,
            )
        )
        if not enabled:
            raise PermissionError("entitlement")
        explicit = await db.scalar(
            select(UserPermission.scope).where(
                UserPermission.clinic_id == clinic_id,
                UserPermission.user_id == user_id,
                UserPermission.capability_key == capability,
            )
        )
        scope = resolve_capability_scope(
            role=role,
            capability_key=capability,
            user_permissions={capability: explicit} if explicit is not None else {},
        )
        if scope == CapabilityScope.NONE:
            raise PermissionError("capability")
        return scope


async def execute_tool(
    intent: str,
    *,
    clinic_id: UUID,
    user_id: UUID,
    role: str,
    scope: CapabilityScope,
    fields: dict[str, Any],
) -> dict[str, Any]:
    if not await _enabled():
        raise PermissionError("disabled")
    await recheck_tool_access(clinic_id, user_id, role, "assistant.use")
    if intent == "help":
        section = fields["section"]
        if section not in HELP:
            raise ValueError("invalid_help_section")
        return {"section": section, "guidance": HELP[section]}
    if intent == "pubmed":
        topic = fields["topic"]
        term = PUBMED_TERMS.get(topic)
        if not term:
            raise ValueError("invalid_topic")
        async with httpx.AsyncClient(timeout=10.0) as client:
            search = await client.get(
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
                params={"db": "pubmed", "term": term, "retmode": "json", "retmax": "5"},
            )
            search.raise_for_status()
            ids = search.json().get("esearchresult", {}).get("idlist", [])
            if not ids:
                return {"topic": topic, "articles": []}
            summary = await client.get(
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi",
                params={"db": "pubmed", "id": ",".join(ids), "retmode": "json"},
            )
            summary.raise_for_status()
            rows = summary.json().get("result", {})
        return {"topic": topic, **format_pubmed_results(rows, ids)}
    if intent == "appointments":
        scope = await recheck_tool_access(clinic_id, user_id, role, "appointments.view")
        start = datetime.combine(
            date.fromisoformat(fields["date_from"]),
            time.min,
            tzinfo=ZoneInfo("Asia/Kolkata"),
        ).astimezone(timezone.utc)
        end = datetime.combine(
            date.fromisoformat(fields["date_to"]),
            time.max,
            tzinfo=ZoneInfo("Asia/Kolkata"),
        ).astimezone(timezone.utc)
        async with AsyncSessionLocal() as db:
            stmt = select(Appointment).where(
                Appointment.clinic_id == clinic_id,
                Appointment.deleted_at.is_(None),
                Appointment.scheduled_at >= start,
                Appointment.scheduled_at <= end,
            )
            if scope == CapabilityScope.OWN:
                stmt = stmt.where(Appointment.therapist_id == user_id)
            appointments = (
                await db.scalars(stmt.order_by(Appointment.scheduled_at).limit(21))
            ).all()
            return format_appointment_results(appointments)
    raise ValueError("invalid_intent")


async def _enabled() -> bool:
    async with AsyncSessionLocal() as db:
        return bool(
            await db.scalar(
                select(AetherRuntimeControl.enabled).where(AetherRuntimeControl.id == 1)
            )
        )
