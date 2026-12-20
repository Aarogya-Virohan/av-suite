"""Tool 03 public patient screener.

No login: the link token authorises the request. Every route is in the
ClinicGate public allowlist and goes through the in-process rate limiter.
Responses never contain patient identity, the session database ids, or
any score.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query

from app.core.dependencies import SessionDep
from app.i18n import normalize_language
from app.schemas.envelope import ResponseEnvelope
from app.schemas.psychosocial import (
    AnswerOut,
    AnswerRequest,
    ConsentOut,
    ConsentRequest,
    InstrumentOut,
    NewLinkRequestedOut,
    ReconsentAnswer,
    ReportGateOut,
    ReportLineOut,
    ReportLinkOut,
    ReportOpen,
    ReportOut,
    ReconsentOut,
    ItemOut,
    OptionOut,
    ScreenerInstrumentOut,
    ScreenerOut,
    SubmitOut,
    SubmitRequest,
)
from app.screening.consent import consent_for
from app.screening.rate_limit import enforce_screener_rate_limit
from app.screening.instruments.translations import localized
from app.screening.registry import get_instrument
from app.screening.types import Instrument
from app.services import psychosocial as svc
from app.services import psychosocial_link_requests as link_requests
from app.services import psychosocial_share as sharing
from app.screening.share import RESOURCES_BY_KEY, link_domain, resource_texts

router = APIRouter(prefix="/screener", dependencies=[Depends(enforce_screener_rate_limit)])

TokenPath = Path(min_length=20, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")

# The language the patient picked on the page. Without it the patient's saved
# language is used, and without that, English. Only changes wording.
LangQuery = Query(default=None, max_length=10)


def wanted_language(lang: str | None, preferred: str | None) -> str:
    return normalize_language(lang) or normalize_language(preferred) or "en"


def instrument_out(instrument: Instrument, lang: str | None = None) -> InstrumentOut:
    instrument, served = localized(instrument, lang)
    return InstrumentOut(
        language=served,
        id=instrument.id,
        version=instrument.version,
        short_name=instrument.short_name,
        name=instrument.name,
        instructions=instrument.instructions,
        options=[OptionOut(value=o.value, label=o.label) for o in instrument.options],
        items=[
            ItemOut(
                id=item.id,
                number=item.number,
                text=item.text,
                scored=item.scored,
                options=(
                    [OptionOut(value=o.value, label=o.label) for o in item.options]
                    if item.options is not None
                    else None
                ),
            )
            for item in instrument.items
        ],
        licence_note=instrument.licence_note,
    )


def consent_out(required: bool, lang: str | None = None) -> ConsentOut:
    served, version, text = consent_for(lang)
    return ConsentOut(
        required=required,
        text_version=version,
        title=text.title,
        paragraphs=list(text.paragraphs),
        language=served,
    )


# Re-consent link (Q7 = 7B, S-D-037). Two path segments, so it never clashes
# with GET /{token}.
@router.get("/reconsent/{token}", response_model=ResponseEnvelope[ReconsentOut])
async def open_reconsent(db: SessionDep, token: str = TokenPath, lang: str | None = LangQuery):
    request = await svc.resolve_consent_request(db, token)
    preferred = await svc.patient_language(db, request.clinic_id, request.patient_id)
    return ResponseEnvelope(
        data=ReconsentOut(
            clinic_name=await svc.clinic_name(db, request.clinic_id),
            state=svc.consent_request_state(request),
            expires_at=request.expires_at,
            consent=consent_out(True, wanted_language(lang, preferred)),
            preferred_language=preferred,
        )
    )


@router.post("/reconsent/{token}/answer", response_model=ResponseEnvelope[ReconsentOut])
async def answer_reconsent(
    payload: ReconsentAnswer, db: SessionDep, token: str = TokenPath, lang: str | None = LangQuery
):
    request = await svc.answer_consent_request(db, token, accept=payload.accept, text_version=payload.text_version)
    preferred = await svc.patient_language(db, request.clinic_id, request.patient_id)
    return ResponseEnvelope(
        data=ReconsentOut(
            clinic_name=await svc.clinic_name(db, request.clinic_id),
            state=svc.consent_request_state(request),
            expires_at=request.expires_at,
            consent=consent_out(True, wanted_language(lang, preferred)),
            preferred_language=preferred,
        )
    )


# Provider-shared report (S-D-039). Two path segments, like the re-consent link.
@router.get("/report/{token}", response_model=ResponseEnvelope[ReportGateOut])
async def report_gate(db: SessionDep, token: str = TokenPath):
    row = await sharing.resolve_share(db, token)
    return ResponseEnvelope(
        data=ReportGateOut(
            clinic_name=await svc.clinic_name(db, row.clinic_id),
            needs_birth_year=row.birth_year_check,
            preferred_language=await svc.patient_language(db, row.clinic_id, row.patient_id),
        )
    )


@router.post("/report/{token}/open", response_model=ResponseEnvelope[ReportOut])
async def report_open(
    payload: ReportOpen,
    db: SessionDep,
    token: str = TokenPath,
    lang: str | None = LangQuery,
    again: bool = False,
):
    # again=true: the open page asks for its texts in another language; not counted as a new open.
    opened = await sharing.open_share(db, token, payload.birth_year, lang, recount=not again)
    row = opened.report
    chosen = opened.language
    links = [
        ReportLinkOut(
            title=texts[0],
            description=texts[1],
            url=r.url,
            domain=link_domain(r.url) if r.url else None,
            phones=[{"label": label, "tel": tel} for label, tel in r.phones],
        )
        for r in (RESOURCES_BY_KEY[k] for k in row.resource_keys if k in RESOURCES_BY_KEY)
        for texts in (resource_texts(r, chosen),)
    ] + [
        ReportLinkOut(title=link["title"], description=None, url=link["url"], domain=link_domain(link["url"]), phones=[])
        for link in row.custom_links
    ]
    return ResponseEnvelope(
        data=ReportOut(
            clinic_name=opened.clinic_name,
            provider_name=opened.provider_name,
            shared_on=row.created_at,
            advice=row.advice,
            summary=[
                ReportLineOut(short_name=s.short_name, score=s.score, max_score=s.max_score, phrase=s.phrase)
                for s in opened.summary
            ],
            resources=links,
            clinic_phone=await svc.clinic_phone(db, row.clinic_id),
        )
    )


@router.get("/{token}", response_model=ResponseEnvelope[ScreenerOut])
async def open_screener(db: SessionDep, token: str = TokenPath, lang: str | None = LangQuery):
    assignment = await svc.resolve_token(db, token)
    consent = await svc.latest_consent(db, assignment.clinic_id, assignment.patient_id)
    current = svc.current_session(assignment)
    preferred = await svc.patient_language(db, assignment.clinic_id, assignment.patient_id)
    chosen = wanted_language(lang, preferred)
    return ResponseEnvelope(
        data=ScreenerOut(
            clinic_name=await svc.clinic_name(db, assignment.clinic_id),
            expires_at=assignment.expires_at,
            consent=consent_out(not svc.consent_satisfied(consent), chosen),
            preferred_language=preferred,
            questionnaires=[
                ScreenerInstrumentOut(
                    instrument=instrument_out(get_instrument(s.instrument_id, s.instrument_version), chosen),
                    status=s.status,
                    answers=dict(s.responses or {}),
                )
                for s in assignment.sessions
            ],
            current_instrument_id=current.instrument_id if current else None,
            clinic_phone=await svc.clinic_phone(db, assignment.clinic_id),
            show_support_contacts=svc.show_support(assignment.sessions),
        )
    )


@router.post("/{token}/request-link", response_model=ResponseEnvelope[NewLinkRequestedOut])
async def request_new_link(db: SessionDep, token: str = TokenPath):
    """The link stopped working before the answers were sent: ask the clinic."""
    await link_requests.ask(db, token)
    return ResponseEnvelope(data=NewLinkRequestedOut(requested=True))


@router.post("/{token}/consent", response_model=ResponseEnvelope[dict])
async def give_consent(payload: ConsentRequest, db: SessionDep, token: str = TokenPath):
    await svc.record_consent(db, token, payload.text_version)
    return ResponseEnvelope(data={"consent": "granted"})


@router.post("/{token}/withdraw", response_model=ResponseEnvelope[dict])
async def withdraw(db: SessionDep, token: str = TokenPath):
    await svc.withdraw_consent(db, token)
    return ResponseEnvelope(data={"consent": "withdrawn"})


@router.post("/{token}/answers", response_model=ResponseEnvelope[AnswerOut])
async def save_answer(payload: AnswerRequest, db: SessionDep, token: str = TokenPath):
    session = await svc.save_answer(db, token, payload.instrument_id, payload.item_id, payload.value)
    instrument = get_instrument(session.instrument_id, session.instrument_version)
    responses = session.responses or {}
    upcoming = svc.next_item(instrument, responses)
    return ResponseEnvelope(
        data=AnswerOut(
            instrument_id=session.instrument_id,
            answered_count=len(responses),
            total_items=len(instrument.items),
            next_item_id=upcoming.id if upcoming else None,
            ready_to_submit=svc.scored_complete(instrument, responses),
            show_support_contacts=await svc.show_support_for(db, session.assignment_id),
        )
    )


@router.post("/{token}/submit", response_model=ResponseEnvelope[SubmitOut])
async def submit(payload: SubmitRequest, db: SessionDep, token: str = TokenPath):
    assignment = await svc.submit_session(db, token, payload.instrument_id)
    nxt = svc.current_session(assignment) if assignment.status == "active" else None
    completed = [s for s in assignment.sessions if s.status == "completed"]
    return ResponseEnvelope(
        data=SubmitOut(
            instrument_id=payload.instrument_id,
            assignment_complete=assignment.status == "completed",
            next_instrument_id=nxt.instrument_id if nxt else None,
            show_referral_message=any(s.referral_flag for s in completed),
            show_support_contacts=any(s.risk_item_flag for s in completed),
        )
    )
