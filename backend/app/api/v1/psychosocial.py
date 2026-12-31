"""Tool 03 staff endpoints (authenticated, clinic-scoped, capability-gated)."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.dependencies import AuthenticatedContextDep, SessionDep, require_capability
from app.enums.permission import CapabilityScope
from app.enums.user import UserRole
from app.i18n import normalize_language
from app.models.patient import Patient
from app.models.psychosocial import PsychosocialAssignment, PsychosocialSession
from app.schemas.envelope import MetaPagination, ResponseEnvelope
from app.schemas.psychosocial import (
    LinkRequestDecisionOut,
    LinkRequestOut,
    AggregatesOut,
    AssignmentCreatedOut,
    AssignmentOut,
    AssignRequest,
    BaselineOut,
    ClinicSettingsOut,
    DeleteScreeningDataRequest,
    DueItemOut,
    InstrumentId,
    InstrumentSettingOut,
    InstrumentSummaryOut,
    PatientSummaryOut,
    PatientTrendOut,
    PriorityItemOut,
    ConsentRequestCreate,
    ConsentRequestCreatedOut,
    ConsentRequestOut,
    PatientConsentOut,
    ResourceOut,
    ShareCreate,
    ShareCreatedOut,
    ShareOptionsOut,
    ShareOut,
    ReferralActionOut,
    ReferralActionRequest,
    ReferralContactIn,
    ReferralContactOut,
    ReissueLinkRequest,
    ResponseOut,
    ScaleOut,
    ScheduleOut,
    ScreeningDataOut,
    SentLinkOut,
    SessionDetailOut,
    SessionSummaryOut,
    TrendBandOut,
    TrendPointOut,
    TrendSeriesOut,
    UpdateInstrumentSettingRequest,
    WorklistRowOut,
)
from app.screening.registry import get_instrument, is_sendable, list_sendable_instruments
from app.screening.thresholds import thresholds_for
from app.screening.trend import build_series
from app.services import psychosocial as svc
from app.services import psychosocial_report as report
from app.services.download_names import document_disposition
from app.services import psychosocial_schedule as schedules
from app.services import psychosocial_settings as clinic_config
from app.services import psychosocial_aggregates as stats
from app.services import psychosocial_contacts as contacts
from app.services import psychosocial_link_requests as link_requests
from app.services import psychosocial_share as sharing
from app.screening.share import ADVICE_CHIPS, ADVICE_MAX, CUSTOM_LINKS_MAX, RESOURCES, RESOURCES_BY_KEY
from app.screening.aggregates import MIN_CELL

router = APIRouter()

# Results and answers name a patient, so they also need Patients access, like the
# patient's own page. Every standard role with "See screening answers" has it. The
# priority list stays open without it: it is a safety alert and shows no answer.
PatientsAccess = Depends(require_capability("patients.view"))


# --- serialisers ------------------------------------------------------------
def _scales(result: dict | None) -> list[ScaleOut]:
    if not result:
        return []
    return [
        ScaleOut(
            scale_id=s["scale_id"],
            label=s["label"],
            score=s["score"],
            max_score=s["max_score"],
            band_label=s["band_label"],
            band_level=s["band_level"],
            referral=s["referral"],
        )
        for s in result.get("scales", [])
    ]


def _partial_risk(session: PsychosocialSession) -> bool:
    if session.status != "in_progress":
        return False
    instrument = get_instrument(session.instrument_id, session.instrument_version)
    responses = session.responses or {}
    return any(responses.get(rule.item_id, 0) >= rule.min_value for rule in instrument.risk_item_rules)


def session_summary(session: PsychosocialSession) -> SessionSummaryOut:
    instrument = get_instrument(session.instrument_id, session.instrument_version)
    return SessionSummaryOut(
        id=session.id,
        assignment_id=session.assignment_id,
        patient_id=session.patient_id,
        instrument_id=session.instrument_id,
        instrument_version=session.instrument_version,
        short_name=instrument.short_name,
        position=session.position,
        status=session.status,
        answered_count=len(session.responses or {}),
        total_items=len(instrument.items),
        started_at=session.started_at,
        completed_at=session.completed_at,
        created_at=session.created_at,
        referral_flag=session.referral_flag,
        risk_item_flag=session.risk_item_flag,
        partial_risk=_partial_risk(session),
        scales=_scales(session.result),
    )


def effective_status(assignment: PsychosocialAssignment) -> str:
    if assignment.status == "active" and svc.aware(assignment.expires_at) <= svc.utcnow():
        return "expired"
    return assignment.status


def assignment_out(assignment: PsychosocialAssignment, names: dict[uuid.UUID, str]) -> AssignmentOut:
    return AssignmentOut(
        id=assignment.id,
        patient_id=assignment.patient_id,
        status=assignment.status,
        effective_status=effective_status(assignment),
        expires_at=assignment.expires_at,
        created_at=assignment.created_at,
        assigned_by_name=names.get(assignment.assigned_by) if assignment.assigned_by else None,
        sessions=[session_summary(s) for s in assignment.sessions],
    )


# --- catalogue --------------------------------------------------------------
@router.get(
    "/psychosocial/instruments",
    response_model=ResponseEnvelope[list[InstrumentSummaryOut]],
)
async def list_screeners(
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.assign")),
):
    defaults = await clinic_config.default_repeat_weeks(db, ctx.clinic.id)
    return ResponseEnvelope(
        data=[
            InstrumentSummaryOut(
                id=i.id,
                version=i.version,
                short_name=i.short_name,
                name=i.name,
                item_count=len(i.scored_items),
                citation=i.citation,
                default_repeat_weeks=defaults.get(i.id),
            )
            for i in list_sendable_instruments()
        ]
    )


# --- assign / cancel / reissue ---------------------------------------------
@router.post(
    "/patients/{patient_id}/psychosocial/sessions",
    response_model=ResponseEnvelope[AssignmentCreatedOut],
    status_code=status.HTTP_201_CREATED,
)
async def assign_screeners(
    patient_id: uuid.UUID,
    payload: AssignRequest,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.assign")),
):
    assignment, token = await svc.create_assignment(
        db,
        clinic_id=ctx.clinic.id,
        user_id=ctx.user.id,
        patient_id=patient_id,
        instrument_ids=list(payload.instruments),
        repeat_every_days=payload.repeat_every_weeks * 7 if payload.repeat_every_weeks else None,
        repeat_on=payload.repeat_on,
        allow_recent=payload.allow_recent,
    )
    names = await svc.user_names(db, {ctx.user.id})
    return ResponseEnvelope(
        data=AssignmentCreatedOut(
            assignment=assignment_out(assignment, names),
            screener_path=svc.screener_path(token),
        )
    )


def share_out(report_row, names) -> ShareOut:
    return ShareOut(
        id=report_row.id,
        assignment_id=report_row.assignment_id,
        state=sharing.share_state(report_row),
        created_at=report_row.created_at,
        expires_at=report_row.expires_at,
        shared_by_name=names.get(report_row.shared_by) if report_row.shared_by else None,
        birth_year_check=report_row.birth_year_check,
        first_opened_at=report_row.first_opened_at,
        open_count=report_row.open_count,
        advice=report_row.advice,
        resource_titles=[RESOURCES_BY_KEY[k].title for k in report_row.resource_keys if k in RESOURCES_BY_KEY]
        + [link["title"] for link in report_row.custom_links],
    )


@router.get("/psychosocial/share-options", response_model=ResponseEnvelope[ShareOptionsOut])
async def share_options(
    _ctx: AuthenticatedContextDep,
    _scope: CapabilityScope = Depends(require_capability("screening.view")),
):
    """Resources and advice chips for the Share form."""
    return ResponseEnvelope(
        data=ShareOptionsOut(
            resources=[
                ResourceOut(
                    key=r.key,
                    title=r.title,
                    description=r.description,
                    url=r.url,
                    source=r.source,
                    phones=[{"label": label, "tel": tel} for label, tel in r.phones],
                )
                for r in RESOURCES
            ],
            advice_chips=list(ADVICE_CHIPS),
            advice_max=ADVICE_MAX,
            custom_links_max=CUSTOM_LINKS_MAX,
        )
    )


@router.post(
    "/psychosocial/assignments/{assignment_id}/share",
    response_model=ResponseEnvelope[ShareCreatedOut],
    status_code=status.HTTP_201_CREATED,
)
async def share_with_patient(
    assignment_id: uuid.UUID,
    payload: ShareCreate,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    scope: CapabilityScope = Depends(require_capability("screening.view")),
    _patients: CapabilityScope = PatientsAccess,
):
    """Provider shares the result after the consultation. Never automatic."""
    row, token = await sharing.create_share(
        db,
        clinic_id=ctx.clinic.id,
        user_id=ctx.user.id,
        scope=scope,
        assignment_id=assignment_id,
        advice=payload.advice,
        resource_keys=payload.resources,
        custom_links=[(link.title, link.url) for link in payload.custom_links],
        expires_in_days=payload.expires_in_days,
        explained=payload.explained,
    )
    names = await svc.user_names(db, {ctx.user.id})
    return ResponseEnvelope(data=ShareCreatedOut(share=share_out(row, names), report_path=sharing.report_path(token)))


@router.get("/patients/{patient_id}/psychosocial/shares", response_model=ResponseEnvelope[list[ShareOut]])
async def patient_shares(
    patient_id: uuid.UUID,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    scope: CapabilityScope = Depends(require_capability("screening.view")),
    _patients: CapabilityScope = PatientsAccess,
):
    rows = await sharing.list_shares(db, clinic_id=ctx.clinic.id, patient_id=patient_id, scope=scope, user_id=ctx.user.id)
    names = await svc.user_names(db, {r.shared_by for r in rows if r.shared_by})
    return ResponseEnvelope(data=[share_out(r, names) for r in rows])


@router.post("/psychosocial/shares/{share_id}/revoke", response_model=ResponseEnvelope[ShareOut])
async def revoke_share(
    share_id: uuid.UUID,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    scope: CapabilityScope = Depends(require_capability("screening.view")),
):
    row = await sharing.revoke_share(db, clinic_id=ctx.clinic.id, share_id=share_id, scope=scope, user_id=ctx.user.id)
    names = await svc.user_names(db, {row.shared_by} if row.shared_by else set())
    return ResponseEnvelope(data=share_out(row, names))


def consent_request_out(request, names) -> ConsentRequestOut:
    return ConsentRequestOut(
        id=request.id,
        state=svc.consent_request_state(request),
        created_at=request.created_at,
        expires_at=request.expires_at,
        answered_at=request.answered_at,
        requested_by_name=names.get(request.requested_by) if request.requested_by else None,
    )


@router.get(
    "/patients/{patient_id}/psychosocial/consent",
    response_model=ResponseEnvelope[PatientConsentOut],
)
async def patient_consent(
    patient_id: uuid.UUID,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.assign")),
):
    """Consent state and the latest re-consent link, for staff who send links."""
    await svc.get_patient(db, ctx.clinic.id, patient_id)
    consent = await svc.latest_consent(db, ctx.clinic.id, patient_id)
    request = await svc.latest_consent_request(db, ctx.clinic.id, patient_id)
    names = await svc.user_names(db, {request.requested_by} if request and request.requested_by else set())
    return ResponseEnvelope(
        data=PatientConsentOut(
            status=consent.status if consent else "none",
            recorded_at=consent.recorded_at if consent else None,
            outdated=consent is not None and consent.status == "granted" and not svc.consent_satisfied(consent),
            request=consent_request_out(request, names) if request else None,
        )
    )


@router.post(
    "/patients/{patient_id}/psychosocial/consent-request",
    response_model=ResponseEnvelope[ConsentRequestCreatedOut],
    status_code=status.HTTP_201_CREATED,
)
async def request_consent_again(
    patient_id: uuid.UUID,
    payload: ConsentRequestCreate,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.assign")),
):
    """Consent-only link after a withdrawal (Q7 = 7B). The link is shown once."""
    request, token = await svc.create_consent_request(
        db,
        clinic_id=ctx.clinic.id,
        user_id=ctx.user.id,
        patient_id=patient_id,
        expires_in_days=payload.expires_in_days,
    )
    names = await svc.user_names(db, {ctx.user.id})
    return ResponseEnvelope(
        data=ConsentRequestCreatedOut(
            request=consent_request_out(request, names), consent_path=svc.consent_request_path(token)
        )
    )


@router.post(
    "/psychosocial/assignments/{assignment_id}/cancel",
    response_model=ResponseEnvelope[AssignmentOut],
)
async def cancel_screener(
    assignment_id: uuid.UUID,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.assign")),
):
    assignment = await svc.cancel_assignment(
        db, clinic_id=ctx.clinic.id, user_id=ctx.user.id, assignment_id=assignment_id
    )
    names = await svc.user_names(db, {assignment.assigned_by})
    return ResponseEnvelope(data=assignment_out(assignment, names))


@router.post(
    "/psychosocial/assignments/{assignment_id}/link",
    response_model=ResponseEnvelope[AssignmentCreatedOut],
)
async def reissue_link(
    assignment_id: uuid.UUID,
    payload: ReissueLinkRequest,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.assign")),
):
    assignment, token = await svc.rotate_link(
        db,
        clinic_id=ctx.clinic.id,
        user_id=ctx.user.id,
        assignment_id=assignment_id,
    )
    names = await svc.user_names(db, {assignment.assigned_by})
    return ResponseEnvelope(
        data=AssignmentCreatedOut(
            assignment=assignment_out(assignment, names),
            screener_path=svc.screener_path(token),
        )
    )


# --- "new link" requests from patients --------------------------------------
@router.get("/psychosocial/link-requests", response_model=ResponseEnvelope[list[LinkRequestOut]])
async def list_link_requests(
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.assign")),
):
    # Front desk sends links but does not decide on them, so nothing is listed.
    if ctx.membership_role == UserRole.FRONT_DESK:
        return ResponseEnvelope(data=[])
    rows = await link_requests.list_pending(db, clinic_id=ctx.clinic.id)
    return ResponseEnvelope(
        data=[
            LinkRequestOut(
                id=request.id,
                assignment_id=assignment.id,
                patient_id=patient.id,
                patient_name=f"{patient.first_name} {patient.last_name}".strip(),
                screeners=[
                    get_instrument(s.instrument_id, s.instrument_version).short_name
                    for s in sorted(assignment.sessions, key=lambda s: s.position)
                ],
                sent_at=assignment.created_at,
                requested_at=request.requested_at,
            )
            for request, assignment, patient in rows
        ]
    )


async def _decide(db, ctx, request_id: uuid.UUID, approve: bool) -> ResponseEnvelope:
    if ctx.membership_role == UserRole.FRONT_DESK:
        raise svc.error(
            status.HTTP_403_FORBIDDEN,
            "REQUEST_NOT_ALLOWED",
            "Please ask a therapist or the clinic admin to look at this request.",
        )
    request, assignment, patient = await link_requests.decide(
        db, clinic_id=ctx.clinic.id, user_id=ctx.user.id, request_id=request_id, approve=approve
    )
    return ResponseEnvelope(
        data=LinkRequestDecisionOut(
            id=request.id,
            status=request.status,
            patient_name=f"{patient.first_name} {patient.last_name}".strip(),
            patient_first_name=patient.first_name,
            patient_phone=patient.phone if approve else None,
            patient_language=normalize_language(patient.preferred_language) if approve else None,
            expires_at=assignment.expires_at if approve else None,
        )
    )


@router.post(
    "/psychosocial/link-requests/{request_id}/approve",
    response_model=ResponseEnvelope[LinkRequestDecisionOut],
)
async def approve_link_request(
    request_id: uuid.UUID,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.assign")),
):
    return await _decide(db, ctx, request_id, True)


@router.post(
    "/psychosocial/link-requests/{request_id}/decline",
    response_model=ResponseEnvelope[LinkRequestDecisionOut],
)
async def decline_link_request(
    request_id: uuid.UUID,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.assign")),
):
    return await _decide(db, ctx, request_id, False)


# --- review -----------------------------------------------------------------
@router.get(
    "/patients/{patient_id}/psychosocial/sessions",
    response_model=ResponseEnvelope[list[AssignmentOut]],
)
async def list_patient_screeners(
    patient_id: uuid.UUID,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    scope: CapabilityScope = Depends(require_capability("screening.view")),
    _patients: CapabilityScope = PatientsAccess,
):
    assignments = await svc.list_patient_assignments(
        db, clinic_id=ctx.clinic.id, patient_id=patient_id, scope=scope, user_id=ctx.user.id
    )
    names = await svc.user_names(db, {a.assigned_by for a in assignments})
    return ResponseEnvelope(data=[assignment_out(a, names) for a in assignments])


@router.get(
    "/patients/{patient_id}/psychosocial/summary",
    response_model=ResponseEnvelope[PatientSummaryOut],
)
async def patient_screening_summary(
    patient_id: uuid.UUID,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    scope: CapabilityScope = Depends(require_capability("screening.view")),
    _patients: CapabilityScope = PatientsAccess,
):
    latest = await svc.patient_summary(
        db, clinic_id=ctx.clinic.id, patient_id=patient_id, scope=scope, user_id=ctx.user.id
    )
    return ResponseEnvelope(
        data=PatientSummaryOut(
            patient_id=patient_id,
            referral_flag=any(s.referral_flag for s in latest),
            risk_item_flag=any(s.risk_item_flag for s in latest),
            latest=[session_summary(s) for s in latest],
        )
    )


@router.get(
    "/psychosocial/sessions",
    response_model=ResponseEnvelope[list[WorklistRowOut]],
)
async def clinic_worklist(
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    scope: CapabilityScope = Depends(require_capability("screening.view")),
    status_filter: Literal["pending", "in_progress", "completed", "cancelled"] | None = Query(
        default=None, alias="status"
    ),
    flagged: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    _patients: CapabilityScope = PatientsAccess,
):
    rows, total = await svc.list_clinic_sessions(
        db,
        clinic_id=ctx.clinic.id,
        scope=scope,
        user_id=ctx.user.id,
        status_filter=status_filter,
        flagged_only=flagged,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    return ResponseEnvelope(
        data=[
            WorklistRowOut(
                session=session_summary(session),
                patient_name=f"{patient.first_name} {patient.last_name}".strip(),
                assignment_effective_status=effective_status(assignment),
            )
            for session, patient, assignment in rows
        ],
        meta=MetaPagination(total=total, page=page, page_size=page_size),
    )


@router.get(
    "/psychosocial/priority",
    response_model=ResponseEnvelope[list[PriorityItemOut]],
)
async def priority_review(
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    scope: CapabilityScope = Depends(require_capability("screening.view")),
):
    """Risk results nobody has opened yet. Leaves the list once a provider opens it."""
    rows = await svc.priority_review(db, clinic_id=ctx.clinic.id, scope=scope, user_id=ctx.user.id)
    return ResponseEnvelope(
        data=[
            PriorityItemOut(
                session_id=session.id,
                patient_id=patient.id,
                patient_name=f"{patient.first_name} {patient.last_name}".strip(),
                short_name=get_instrument(session.instrument_id, session.instrument_version).short_name,
                status=session.status,
                activity_at=session.completed_at or session.updated_at,
            )
            for session, patient in rows
        ]
    )


@router.get(
    "/psychosocial/assignments",
    response_model=ResponseEnvelope[list[SentLinkOut]],
)
async def sent_links(
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.assign")),
    status_filter: Literal["pending", "expired", "completed", "cancelled"] | None = Query(
        default=None, alias="status"
    ),
    patient_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
):
    """Links sent by the clinic with their status only. No clinical data."""
    rows, total = await svc.list_sent_links(
        db,
        clinic_id=ctx.clinic.id,
        status_filter=status_filter,
        patient_id=patient_id,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    names = await svc.user_names(db, {a.assigned_by for a, _ in rows})
    data = []
    for assignment, patient in rows:
        state = effective_status(assignment)
        data.append(
            SentLinkOut(
                id=assignment.id,
                patient_id=patient.id,
                patient_name=f"{patient.first_name} {patient.last_name}".strip(),
                screeners=[
                    get_instrument(s.instrument_id, s.instrument_version).short_name
                    for s in sorted(assignment.sessions, key=lambda s: s.position)
                ],
                status="pending" if state == "active" else state,
                sent_at=assignment.created_at,
                expires_at=assignment.expires_at,
                sent_by_name=names.get(assignment.assigned_by) if assignment.assigned_by else None,
                can_cancel=assignment.status == "active" and not svc.assignment_started(assignment),
            )
        )
    return ResponseEnvelope(data=data, meta=MetaPagination(total=total, page=page, page_size=page_size))


def _referral_out(record, names) -> ReferralActionOut:
    return ReferralActionOut(
        id=record.id,
        session_id=record.session_id,
        action=record.action,
        note=record.note,
        recorded_by_name=names.get(record.recorded_by) if record.recorded_by else None,
        recorded_at=record.recorded_at,
        contact_name=record.contact_name,
        contact_role=record.contact_role,
    )


@router.get(
    "/psychosocial/sessions/{session_id}",
    response_model=ResponseEnvelope[SessionDetailOut],
)
async def session_detail(
    session_id: uuid.UUID,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    scope: CapabilityScope = Depends(require_capability("screening.view")),
    _patients: CapabilityScope = PatientsAccess,
):
    session = await svc.get_session_for_staff(
        db, clinic_id=ctx.clinic.id, session_id=session_id, scope=scope, user_id=ctx.user.id
    )
    instrument = get_instrument(session.instrument_id, session.instrument_version)
    patient = await db.get(Patient, session.patient_id)
    responses = session.responses or {}
    response_rows = []
    for item in instrument.items:
        value = responses.get(item.id)
        label = None
        if value is not None:
            label = next((o.label for o in instrument.options_for(item) if o.value == value), None)
        response_rows.append(
            ResponseOut(
                item_id=item.id,
                number=item.number,
                text=item.text,
                scored=item.scored,
                value=value,
                answer_label=label,
            )
        )

    baseline_out = None
    is_baseline = False
    if session.status == "completed":
        baseline = await svc.baseline_for(db, session)
        if baseline is not None:
            is_baseline = baseline.id == session.id
            if not is_baseline:
                baseline_out = BaselineOut(
                    session_id=baseline.id,
                    completed_at=baseline.completed_at,
                    scales=_scales(baseline.result),
                )

    actions = await svc.referral_actions_for_sessions(db, ctx.clinic.id, [session.id])
    names = await svc.user_names(db, {a.recorded_by for a in actions})
    detail = SessionDetailOut(
        session=session_summary(session),
        patient_name=f"{patient.first_name} {patient.last_name}".strip() if patient else "",
        instrument_name=instrument.name,
        citation=instrument.citation,
        reasons=list((session.result or {}).get("reasons", [])),
        responses=response_rows,
        baseline=baseline_out,
        is_baseline=is_baseline,
        referral_actions=[_referral_out(a, names) for a in actions],
    )
    await svc.record_review(db, clinic_id=ctx.clinic.id, user_id=ctx.user.id, session=session)
    await svc.audit(
        db,
        clinic_id=ctx.clinic.id,
        user_id=ctx.user.id,
        action="psychosocial.result_viewed",
        entity_type="psychosocial_session",
        entity_id=session.id,
        details={"patient_id": str(session.patient_id)},
    )
    return ResponseEnvelope(data=detail)


@router.post(
    "/psychosocial/sessions/{session_id}/referral-actions",
    response_model=ResponseEnvelope[ReferralActionOut],
    status_code=status.HTTP_201_CREATED,
)
async def log_referral(
    session_id: uuid.UUID,
    payload: ReferralActionRequest,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    scope: CapabilityScope = Depends(require_capability("screening.refer")),
    _patients: CapabilityScope = PatientsAccess,
):
    session = await svc.get_session_for_staff(
        db, clinic_id=ctx.clinic.id, session_id=session_id, scope=scope, user_id=ctx.user.id
    )
    contact = (
        await contacts.active_contact_for_referral(db, ctx.clinic.id, payload.contact_id)
        if payload.contact_id
        else None
    )
    record = await svc.log_referral_action(
        db,
        clinic_id=ctx.clinic.id,
        user_id=ctx.user.id,
        session=session,
        action=payload.action,
        note=payload.note,
        contact=contact,
    )
    names = await svc.user_names(db, {ctx.user.id})
    return ResponseEnvelope(data=_referral_out(record, names))


@router.get(
    "/patients/{patient_id}/psychosocial/referral-actions",
    response_model=ResponseEnvelope[list[ReferralActionOut]],
)
async def patient_referral_history(
    patient_id: uuid.UUID,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    scope: CapabilityScope = Depends(require_capability("screening.view")),
    _patients: CapabilityScope = PatientsAccess,
):
    assignments = await svc.list_patient_assignments(
        db, clinic_id=ctx.clinic.id, patient_id=patient_id, scope=scope, user_id=ctx.user.id
    )
    session_ids = [s.id for a in assignments for s in a.sessions]
    actions = await svc.referral_actions_for_sessions(db, ctx.clinic.id, session_ids)
    names = await svc.user_names(db, {a.recorded_by for a in actions})
    return ResponseEnvelope(data=[_referral_out(a, names) for a in actions])


# --- deletion on request (SRS 3.2, S-D-024) ---------------------------------
@router.get(
    "/patients/{patient_id}/psychosocial/data",
    response_model=ResponseEnvelope[ScreeningDataOut],
)
async def screening_data_overview(
    patient_id: uuid.UUID,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.delete")),
):
    counts = await svc.screening_data_counts(db, clinic_id=ctx.clinic.id, patient_id=patient_id)
    return ResponseEnvelope(data=ScreeningDataOut(**counts))


@router.post(
    "/patients/{patient_id}/psychosocial/data/delete",
    response_model=ResponseEnvelope[ScreeningDataOut],
)
async def delete_screening_data(
    patient_id: uuid.UUID,
    payload: DeleteScreeningDataRequest,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.delete")),
):
    """Erase a patient's screening data. Returns what was removed."""
    deleted = await svc.delete_patient_screening_data(
        db, clinic_id=ctx.clinic.id, user_id=ctx.user.id, patient_id=patient_id
    )
    return ResponseEnvelope(data=ScreeningDataOut(**deleted))


# --- trend and PDF summary (SRS 4.1.2, 4.1.4, S-D-025) ----------------------
@router.get(
    "/patients/{patient_id}/psychosocial/trend",
    response_model=ResponseEnvelope[PatientTrendOut],
)
async def patient_trend(
    patient_id: uuid.UUID,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    scope: CapabilityScope = Depends(require_capability("screening.view")),
    _patients: CapabilityScope = PatientsAccess,
):
    sessions = await svc.completed_sessions(
        db, clinic_id=ctx.clinic.id, patient_id=patient_id, scope=scope, user_id=ctx.user.id
    )
    series = build_series(sessions)
    return ResponseEnvelope(
        data=PatientTrendOut(
            patient_id=patient_id,
            series=[
                TrendSeriesOut(
                    instrument_id=s.instrument_id,
                    short_name=s.short_name,
                    scale_id=s.scale_id,
                    label=s.label,
                    max_score=s.max_score,
                    referral_from=s.referral_from,
                    bands=[TrendBandOut(**vars(b)) for b in s.bands],
                    points=[TrendPointOut(**vars(p)) for p in s.points],
                )
                for s in series
            ],
        )
    )


@router.get("/patients/{patient_id}/psychosocial/report.pdf")
async def patient_report_pdf(
    patient_id: uuid.UUID,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    scope: CapabilityScope = Depends(require_capability("screening.view")),
    _patients: CapabilityScope = PatientsAccess,
):
    """Screening summary PDF, rendered on request and never stored."""
    data = await report.build_report_data(
        db, clinic_id=ctx.clinic.id, patient_id=patient_id, scope=scope, user_id=ctx.user.id
    )
    pdf = await report.render_pdf(data)
    await svc.audit(
        db,
        clinic_id=ctx.clinic.id,
        user_id=ctx.user.id,
        action="psychosocial.report_generated",
        entity_type="patient",
        entity_id=patient_id,
        details={"patient_id": str(patient_id), "sessions": len(data.sessions)},
    )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": document_disposition(data.patient_name, data.report_id),
            "Cache-Control": "no-store",
        },
    )


# --- repeat schedules and the Due list (SRS 4.1.1, S-D-026) ------------------
def _schedule_out(view: schedules.ScheduleView, names: dict[uuid.UUID, str]) -> dict:
    s = view.schedule
    return dict(
        id=s.id,
        patient_id=s.patient_id,
        instrument_id=s.instrument_id,
        short_name=get_instrument(s.instrument_id).short_name,
        interval_days=s.interval_days,
        state=view.state,
        next_due_at=view.next_due_at,
        last_completed_at=view.last_completed_at,
        created_at=s.created_at,
        created_by_name=names.get(s.created_by) if s.created_by else None,
    )


@router.get(
    "/patients/{patient_id}/psychosocial/schedules",
    response_model=ResponseEnvelope[list[ScheduleOut]],
)
async def patient_schedules(
    patient_id: uuid.UUID,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.assign")),
):
    views = await schedules.list_patient_schedules(db, clinic_id=ctx.clinic.id, patient_id=patient_id)
    names = await svc.user_names(db, {v.schedule.created_by for v in views})
    return ResponseEnvelope(data=[ScheduleOut(**_schedule_out(v, names)) for v in views])


@router.post(
    "/psychosocial/schedules/{schedule_id}/stop",
    response_model=ResponseEnvelope[dict],
)
async def stop_schedule(
    schedule_id: uuid.UUID,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.assign")),
):
    stopped = await schedules.stop_schedule(
        db, clinic_id=ctx.clinic.id, user_id=ctx.user.id, schedule_id=schedule_id
    )
    return ResponseEnvelope(data={"id": str(stopped.id), "stopped": True})


@router.get("/psychosocial/due", response_model=ResponseEnvelope[list[DueItemOut]])
async def due_list(
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.assign")),
):
    """Screeners due again across the clinic, most overdue first. No results."""
    items = await schedules.clinic_due(db, clinic_id=ctx.clinic.id)
    names = await svc.user_names(db, {v.schedule.created_by for v, _ in items})
    return ResponseEnvelope(
        data=[DueItemOut(**_schedule_out(v, names), patient_name=name) for v, name in items]
    )


# --- clinic settings (SRS 4.3.2) --------------------------------------------
async def _settings_out(db, clinic_id: uuid.UUID) -> ClinicSettingsOut:
    rows = await clinic_config.clinic_settings(db, clinic_id)
    names = await svc.user_names(db, {r.updated_by for r in rows.values() if r.updated_by})
    out = []
    for inst in list_sendable_instruments():
        row = rows.get(inst.id)
        view = thresholds_for(inst)
        out.append(
            InstrumentSettingOut(
                instrument_id=inst.id,
                instrument_version=inst.version,
                short_name=inst.short_name,
                name=inst.name,
                default_repeat_weeks=row.default_repeat_weeks if row else None,
                updated_at=row.updated_at if row else None,
                updated_by_name=names.get(row.updated_by) if row and row.updated_by else None,
                source=view.source,
                scales=[
                    dict(
                        scale_id=sc.scale_id,
                        label=sc.label,
                        max_score=sc.max_score,
                        referral_band=sc.referral_band,
                        referral_min_score=sc.referral_min_score,
                        bands=[
                            dict(label=b.label, min_score=b.min_score, max_score=b.max_score, refers=b.refers)
                            for b in sc.bands
                        ],
                    )
                    for sc in view.scales
                ],
                risk_rules=[
                    dict(
                        item_number=r.item_number,
                        min_value=r.min_value,
                        min_label=r.min_label,
                        description=r.description,
                    )
                    for r in view.risk_rules
                ],
            )
        )
    return ClinicSettingsOut(thresholds_editable=clinic_config.THRESHOLDS_EDITABLE, instruments=out)


@router.get("/psychosocial/settings", response_model=ResponseEnvelope[ClinicSettingsOut])
async def get_clinic_settings(
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.configure")),
):
    """Default repeat per screener and the referral rules in force. No patient data."""
    return ResponseEnvelope(data=await _settings_out(db, ctx.clinic.id))


@router.put(
    "/psychosocial/settings/{instrument_id}",
    response_model=ResponseEnvelope[ClinicSettingsOut],
)
async def update_instrument_setting(
    instrument_id: InstrumentId,
    payload: UpdateInstrumentSettingRequest,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.configure")),
):
    """Set the clinic default repeat for one screener. Existing schedules keep their interval."""
    if not is_sendable(instrument_id):
        raise svc.error(422, "INSTRUMENT_RETIRED", "This screener is no longer sent.")
    await clinic_config.set_default_repeat(
        db,
        clinic_id=ctx.clinic.id,
        user_id=ctx.user.id,
        instrument_id=instrument_id,
        weeks=payload.default_repeat_weeks,
    )
    return ResponseEnvelope(data=await _settings_out(db, ctx.clinic.id))


# --- anonymised clinic statistics (SRS 4.3.3, S-D-028) -----------------------
MAX_RANGE_DAYS = 366 * 3


def _range(date_from: date | None, date_to: date | None) -> tuple[date, date]:
    end = date_to or stats.today_ist()
    start = date_from or end - timedelta(days=stats.DEFAULT_RANGE_DAYS - 1)
    if start > end:
        raise svc.error(422, "INVALID_RANGE", "The start date must be on or before the end date.")
    if (end - start).days >= MAX_RANGE_DAYS:
        raise svc.error(422, "INVALID_RANGE", "Choose a range of three years or less.")
    return start, end


@router.get("/psychosocial/aggregates", response_model=ResponseEnvelope[AggregatesOut])
async def clinic_statistics(
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    instrument: InstrumentId | None = None,
    _scope: CapabilityScope = Depends(require_capability("screening.aggregates")),
):
    """Completed sessions, band distribution and referral rate. Small cells hidden."""
    start, end = _range(date_from, date_to)
    aggs = await stats.clinic_aggregates(
        db, clinic_id=ctx.clinic.id, date_from=start, date_to=end, instrument_id=instrument
    )
    return ResponseEnvelope(
        data=AggregatesOut(
            date_from=start, date_to=end, min_cell=MIN_CELL, instruments=[asdict(a) for a in aggs]
        )
    )


@router.get("/psychosocial/aggregates.csv")
async def clinic_statistics_csv(
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    instrument: InstrumentId | None = None,
    _scope: CapabilityScope = Depends(require_capability("screening.aggregates")),
):
    """The same figures as the screen, as CSV. Hidden cells stay hidden."""
    start, end = _range(date_from, date_to)
    aggs = await stats.clinic_aggregates(
        db, clinic_id=ctx.clinic.id, date_from=start, date_to=end, instrument_id=instrument
    )
    await svc.audit(
        db,
        clinic_id=ctx.clinic.id,
        user_id=ctx.user.id,
        action="psychosocial.aggregates_exported",
        entity_type="clinic",
        entity_id=ctx.clinic.id,
        details={"from": start.isoformat(), "to": end.isoformat(), "instrument": instrument or "all"},
    )
    return Response(
        content=stats.to_csv(aggs, start, end),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{stats.csv_filename(start, end)}"',
            "Cache-Control": "no-store",
        },
    )


# --- referral contact directory (SRS 4.3.1, S-D-029) -------------------------
async def _contacts_out(db, rows) -> list[ReferralContactOut]:
    names = await svc.user_names(db, {r.updated_by for r in rows if r.updated_by})
    return [
        ReferralContactOut(
            id=r.id,
            name=r.name,
            role=r.role,
            phone=r.phone,
            email=r.email,
            note=r.note,
            archived=r.archived_at is not None,
            updated_at=r.updated_at,
            updated_by_name=names.get(r.updated_by) if r.updated_by else None,
        )
        for r in rows
    ]


@router.get("/psychosocial/referral-contacts", response_model=ResponseEnvelope[list[ReferralContactOut]])
async def referral_contacts_for_picker(
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.refer")),
):
    """Active contacts, for the physio logging a referral action."""
    rows = await contacts.list_contacts(db, ctx.clinic.id, include_archived=False)
    return ResponseEnvelope(data=await _contacts_out(db, rows))


@router.get(
    "/psychosocial/settings/referral-contacts",
    response_model=ResponseEnvelope[list[ReferralContactOut]],
)
async def referral_contacts_for_admin(
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.configure")),
):
    """Every contact, archived ones last."""
    rows = await contacts.list_contacts(db, ctx.clinic.id, include_archived=True)
    return ResponseEnvelope(data=await _contacts_out(db, rows))


@router.post(
    "/psychosocial/settings/referral-contacts",
    response_model=ResponseEnvelope[ReferralContactOut],
    status_code=status.HTTP_201_CREATED,
)
async def create_referral_contact(
    payload: ReferralContactIn,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.configure")),
):
    row = await contacts.create_contact(
        db, clinic_id=ctx.clinic.id, user_id=ctx.user.id, values=payload.model_dump()
    )
    return ResponseEnvelope(data=(await _contacts_out(db, [row]))[0])


@router.put(
    "/psychosocial/settings/referral-contacts/{contact_id}",
    response_model=ResponseEnvelope[ReferralContactOut],
)
async def update_referral_contact(
    contact_id: uuid.UUID,
    payload: ReferralContactIn,
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.configure")),
):
    row = await contacts.update_contact(
        db, clinic_id=ctx.clinic.id, user_id=ctx.user.id, contact_id=contact_id, values=payload.model_dump()
    )
    return ResponseEnvelope(data=(await _contacts_out(db, [row]))[0])


@router.post(
    "/psychosocial/settings/referral-contacts/{contact_id}/{change}",
    response_model=ResponseEnvelope[ReferralContactOut],
)
async def archive_referral_contact(
    contact_id: uuid.UUID,
    change: Literal["archive", "restore"],
    ctx: AuthenticatedContextDep,
    db: SessionDep,
    _scope: CapabilityScope = Depends(require_capability("screening.configure")),
):
    row = await contacts.set_archived(
        db, clinic_id=ctx.clinic.id, user_id=ctx.user.id, contact_id=contact_id, archived=change == "archive"
    )
    return ResponseEnvelope(data=(await _contacts_out(db, [row]))[0])
