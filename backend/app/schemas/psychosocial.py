"""Request and response models for Tool 03."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.utils.phone import OptionalPhoneNumber
from app.models.psychosocial import (
    CONTACT_EMAIL_MAX,
    CONTACT_NAME_MAX,
    CONTACT_NOTE_MAX,
    CONTACT_ROLE_MAX,
    REFERRAL_ACTIONS,
)

InstrumentId = Literal["phq9", "gad7"]
ReferralAction = Literal[REFERRAL_ACTIONS]  # type: ignore[valid-type]


# --- instrument catalogue ---------------------------------------------------
class OptionOut(BaseModel):
    value: int
    label: str


class ItemOut(BaseModel):
    id: str
    number: int
    text: str
    scored: bool
    options: list[OptionOut] | None = None


class InstrumentSummaryOut(BaseModel):
    id: str
    version: str
    short_name: str
    name: str
    item_count: int
    citation: str
    # Clinic-wide default for the Repeat field (SRS 4.3.2). None = just once.
    default_repeat_weeks: int | None = None


class InstrumentOut(BaseModel):
    id: str
    version: str
    short_name: str
    name: str
    instructions: str
    options: list[OptionOut]
    items: list[ItemOut]
    licence_note: str
    # Language of the wording shown. "en" when there is no official translation yet.
    language: str = "en"


# --- staff ------------------------------------------------------------------
class AssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instruments: list[InstrumentId] = Field(min_length=1, max_length=2)
    # Ignored: a screener link always works for 24 hours. Still accepted so an
    # already open page does not fail while a new version is going live.
    expires_in_days: Any = Field(default=None, exclude=True, deprecated=True)
    # Repeat these screeners every N weeks (SRS 4.1.1). None = just once.
    repeat_every_weeks: int | None = Field(default=None, ge=1, le=52)
    # Or repeat from a picked date: after today, at most 12 months ahead.
    repeat_on: date | None = None
    # Send even when the same screener went out in the last 14 days (S-D-038).
    allow_recent: bool = False

    @model_validator(mode="after")
    def one_kind_of_repeat(self):
        if self.repeat_on is not None and self.repeat_every_weeks is not None:
            raise ValueError("Please choose either a repeat interval or a date, not both.")
        return self


class ReissueLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Ignored, see AssignRequest.expires_in_days.
    expires_in_days: Any = Field(default=None, exclude=True, deprecated=True)


class LinkRequestOut(BaseModel):
    """A pending "new link" request. No scores, answers or flags."""

    id: uuid.UUID
    assignment_id: uuid.UUID
    patient_id: uuid.UUID
    patient_name: str
    screeners: list[str]
    sent_at: datetime
    requested_at: datetime


class LinkRequestDecisionOut(BaseModel):
    id: uuid.UUID
    status: Literal["approved", "declined"]
    patient_name: str
    patient_first_name: str
    # Only on approval, to tell the patient on WhatsApp.
    patient_phone: str | None = None
    # Only to pick the WhatsApp wording. A language code, nothing else.
    patient_language: str | None = None
    expires_at: datetime | None = None


class NewLinkRequestedOut(BaseModel):
    requested: bool


class ScaleOut(BaseModel):
    scale_id: str
    label: str
    score: int
    max_score: int
    band_label: str
    band_level: int
    referral: bool


class SessionSummaryOut(BaseModel):
    id: uuid.UUID
    assignment_id: uuid.UUID
    patient_id: uuid.UUID
    instrument_id: str
    instrument_version: str
    short_name: str
    position: int
    status: str
    answered_count: int
    total_items: int
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    referral_flag: bool
    risk_item_flag: bool
    # In-progress session where a risk item (PHQ-9 item 9) is already
    # answered above zero. Shown before submit so an abandoned screener
    # cannot hide it (S-D-017).
    partial_risk: bool
    scales: list[ScaleOut]


class AssignmentOut(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    status: str
    effective_status: str  # active | expired | completed | cancelled
    expires_at: datetime
    created_at: datetime
    assigned_by_name: str | None
    sessions: list[SessionSummaryOut]


class AssignmentCreatedOut(BaseModel):
    assignment: AssignmentOut
    # Path only. The frontend that hosts the screener adds its own origin,
    # so the backend needs no knowledge of frontend URLs.
    screener_path: str


class WorklistRowOut(BaseModel):
    session: SessionSummaryOut
    patient_name: str
    assignment_effective_status: str


class PriorityItemOut(BaseModel):
    """A risk result no provider has opened yet (F4 = 4A). Providers only."""

    session_id: uuid.UUID
    patient_id: uuid.UUID
    patient_name: str
    short_name: str
    status: str  # completed | in_progress | cancelled
    activity_at: datetime


class SentLinkOut(BaseModel):
    """Operational view of one link (F3 = enhanced 3A).

    Deliberately has no scores, answers or flags: admins see this list.
    """

    id: uuid.UUID
    patient_id: uuid.UUID
    patient_name: str
    screeners: list[str]
    status: Literal["pending", "expired", "completed", "cancelled"]
    sent_at: datetime
    expires_at: datetime
    sent_by_name: str | None
    # Not started yet, so it can still be cancelled.
    can_cancel: bool


class ResponseOut(BaseModel):
    item_id: str
    number: int
    text: str
    scored: bool
    value: int | None
    answer_label: str | None


class ReferralActionOut(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID
    action: str
    note: str | None
    recorded_by_name: str | None
    recorded_at: datetime
    # Copied when the action was logged (S-D-029). None = no contact named.
    contact_name: str | None = None
    contact_role: str | None = None


class BaselineOut(BaseModel):
    session_id: uuid.UUID
    completed_at: datetime | None
    scales: list[ScaleOut]


class SessionDetailOut(BaseModel):
    session: SessionSummaryOut
    patient_name: str
    instrument_name: str
    citation: str
    reasons: list[str]
    responses: list[ResponseOut]
    baseline: BaselineOut | None
    is_baseline: bool
    referral_actions: list[ReferralActionOut]


class ReferralActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: ReferralAction
    note: str | None = Field(default=None, max_length=1000)
    # Optional contact from the clinic directory (SRS 4.3.1).
    contact_id: uuid.UUID | None = None


class TrendBandOut(BaseModel):
    min_score: int
    max_score: int
    label: str
    level: int


class TrendPointOut(BaseModel):
    session_id: uuid.UUID
    completed_at: datetime
    score: int
    band_label: str
    band_level: int
    referral: bool


class TrendSeriesOut(BaseModel):
    instrument_id: str
    short_name: str
    scale_id: str
    label: str
    max_score: int
    referral_from: int | None
    bands: list[TrendBandOut]
    points: list[TrendPointOut]


class PatientTrendOut(BaseModel):
    patient_id: uuid.UUID
    series: list[TrendSeriesOut]


ScheduleState = Literal["consent_withdrawn", "retired", "waiting", "due", "upcoming"]


class ScheduleOut(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    instrument_id: str
    short_name: str
    interval_days: int
    state: ScheduleState
    next_due_at: datetime | None
    last_completed_at: datetime | None
    created_at: datetime
    created_by_name: str | None


class DueItemOut(ScheduleOut):
    patient_name: str


class ScreeningDataOut(BaseModel):
    """Counts only. Never scores, bands or flags: admins use this (SRS 3.2)."""

    patient_id: uuid.UUID
    links: int
    screeners: int
    referral_actions: int
    schedules: int
    consent_records: int
    # True when the patient's latest consent decision is a withdrawal. That one
    # record is kept on deletion so no new screener can be sent without them.
    withdrawal_on_file: bool


class DeleteScreeningDataRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Typed by the admin in the UI. Guards against an accidental call.
    confirm: Literal["DELETE"]


class PatientSummaryOut(BaseModel):
    """CDSS read contract v1 (SRS 5.1). Supporting input only."""

    patient_id: uuid.UUID
    referral_flag: bool
    risk_item_flag: bool
    latest: list[SessionSummaryOut]


# --- public screener --------------------------------------------------------
class ConsentOut(BaseModel):
    required: bool
    text_version: str
    title: str
    paragraphs: list[str]
    # Language of this text. "en" when the approved text in the patient's language is not there yet.
    language: str = "en"


class ScreenerInstrumentOut(BaseModel):
    instrument: InstrumentOut
    status: str
    answers: dict[str, int]


class ScreenerOut(BaseModel):
    clinic_name: str
    expires_at: datetime
    consent: ConsentOut
    questionnaires: list[ScreenerInstrumentOut]
    current_instrument_id: str | None
    # The patient's saved language code, if any. Nothing else about the patient.
    preferred_language: str | None = None
    # The clinic's phone for the support message, spaced for reading (+91 98100 12345),
    # or None when the clinic has no usable number. The page builds the tel: link from it.
    clinic_phone: str | None = None
    # A saved risk answer: the support card shows from the next screen on. Boolean only.
    show_support_contacts: bool = False


class ConsentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text_version: str = Field(min_length=1, max_length=32)


class AnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instrument_id: InstrumentId
    item_id: str = Field(min_length=1, max_length=40)
    value: int = Field(ge=0, le=3, strict=True)


class AnswerOut(BaseModel):
    instrument_id: str
    answered_count: int
    total_items: int
    next_item_id: str | None
    ready_to_submit: bool
    # Same flag as ScreenerOut, from the saved answers (never says which answer).
    show_support_contacts: bool = False


class SubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instrument_id: InstrumentId


class SubmitOut(BaseModel):
    instrument_id: str
    assignment_complete: bool
    next_instrument_id: str | None
    # Booleans only: the patient never sees a score (SRS 4.2.2, flow step 2).
    show_referral_message: bool
    show_support_contacts: bool


# --- clinic settings (SRS 4.3.2) ------------------------------------------
class BandThresholdOut(BaseModel):
    label: str
    min_score: int
    max_score: int | None
    refers: bool


class ScaleThresholdOut(BaseModel):
    scale_id: str
    label: str
    max_score: int
    referral_band: str
    referral_min_score: int
    bands: list[BandThresholdOut]


class RiskRuleOut(BaseModel):
    item_number: int
    min_value: int
    min_label: str
    description: str


class InstrumentSettingOut(BaseModel):
    instrument_id: str
    instrument_version: str
    short_name: str
    name: str
    default_repeat_weeks: int | None
    updated_at: datetime | None
    updated_by_name: str | None
    source: str
    scales: list[ScaleThresholdOut]
    risk_rules: list[RiskRuleOut]


class ClinicSettingsOut(BaseModel):
    # False until the founders decide on clinic-level thresholds (S-D-027, P-13).
    thresholds_editable: bool
    instruments: list[InstrumentSettingOut]


class UpdateInstrumentSettingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Required, may be null (= just once). Same range the assign form accepts.
    default_repeat_weeks: int | None = Field(ge=1, le=52)


# --- anonymised statistics (SRS 4.3.3) -------------------------------------
class BandCountOut(BaseModel):
    label: str
    count: int | None
    suppressed: bool


class ScaleDistributionOut(BaseModel):
    scale_id: str
    label: str
    bands: list[BandCountOut]


class ReferralFigureOut(BaseModel):
    count: int | None
    rate_percent: float | None
    suppressed: bool


class InstrumentAggregateOut(BaseModel):
    instrument_id: str
    short_name: str
    completed: int
    too_few: bool
    referral: ReferralFigureOut
    scales: list[ScaleDistributionOut]


class AggregatesOut(BaseModel):
    date_from: date
    date_to: date
    min_cell: int
    instruments: list[InstrumentAggregateOut]


# --- referral contact directory (SRS 4.3.1) ---------------------------------
def _blank_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


class ReferralContactIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=CONTACT_NAME_MAX)
    role: str = Field(max_length=CONTACT_ROLE_MAX)
    phone: OptionalPhoneNumber = None
    email: EmailStr | None = Field(default=None, max_length=CONTACT_EMAIL_MAX)
    note: str | None = Field(default=None, max_length=CONTACT_NOTE_MAX)

    @field_validator("name", "role")
    @classmethod
    def _required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be empty")
        return value

    @field_validator("note", mode="before")
    @classmethod
    def _optional_text(cls, value):
        return _blank_to_none(value) if isinstance(value, str) or value is None else value

    @field_validator("email", mode="before")
    @classmethod
    def _optional_email(cls, value):
        return _blank_to_none(value) if isinstance(value, str) or value is None else value

    @model_validator(mode="after")
    def _reachable(self):
        if self.phone is None and self.email is None:
            raise ValueError("add a phone number or an email address")
        return self


class ReferralContactOut(BaseModel):
    id: uuid.UUID
    name: str
    role: str
    phone: str | None
    email: str | None
    note: str | None
    archived: bool
    updated_at: datetime
    updated_by_name: str | None


# --- re-consent after a withdrawal (Q7 = 7B, S-D-037) ----------------------
ConsentRequestState = Literal["pending", "granted", "declined", "cancelled", "expired"]


class ConsentRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expires_in_days: int = Field(default=7, ge=1, le=30)


class ConsentRequestOut(BaseModel):
    id: uuid.UUID
    state: ConsentRequestState
    created_at: datetime
    expires_at: datetime
    answered_at: datetime | None
    requested_by_name: str | None


class ConsentRequestCreatedOut(BaseModel):
    request: ConsentRequestOut
    # Shown once to staff, never stored.
    consent_path: str


class PatientConsentOut(BaseModel):
    """Consent state for staff who send links. No clinical data."""

    status: Literal["none", "granted", "withdrawn"]
    recorded_at: datetime | None
    # The current text needs a fresh yes on the next link.
    outdated: bool
    request: ConsentRequestOut | None


class ReconsentOut(BaseModel):
    """What the patient sees on the consent-only link. No identity, no scores."""

    clinic_name: str
    state: ConsentRequestState
    expires_at: datetime
    consent: "ConsentOut"
    # The patient's saved language code, if any. Nothing else about the patient.
    preferred_language: str | None = None


class ReconsentAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accept: bool
    text_version: str | None = Field(default=None, max_length=32)


# --- provider-shared report (F2 follow-up, S-D-039) ------------------------
class ResourceOut(BaseModel):
    key: str
    title: str
    description: str
    url: str | None
    source: str | None
    phones: list[dict[str, str]]


class ShareOptionsOut(BaseModel):
    resources: list[ResourceOut]
    advice_chips: list[str]
    advice_max: int
    custom_links_max: int


class CustomLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(max_length=200)
    url: str = Field(max_length=1000)


class ShareCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    advice: str | None = Field(default=None, max_length=4000)
    resources: list[str] = Field(default_factory=list, max_length=20)
    custom_links: list[CustomLinkIn] = Field(default_factory=list, max_length=10)
    expires_in_days: int = Field(default=30, ge=1, le=30)
    # The provider confirms they explained the result to the patient.
    explained: bool = False


class ShareOut(BaseModel):
    id: uuid.UUID
    assignment_id: uuid.UUID
    state: Literal["active", "expired", "revoked", "locked"]
    created_at: datetime
    expires_at: datetime
    shared_by_name: str | None
    birth_year_check: bool
    first_opened_at: datetime | None
    open_count: int
    advice: str | None
    resource_titles: list[str]


class ShareCreatedOut(BaseModel):
    share: ShareOut
    # Shown once to the provider, never stored.
    report_path: str


class ReportGateOut(BaseModel):
    """Before the patient unlocks the page: nothing clinical."""

    clinic_name: str
    needs_birth_year: bool
    # The patient's saved language code, if any. Nothing else about the patient.
    preferred_language: str | None = None


class ReportOpen(BaseModel):
    model_config = ConfigDict(extra="forbid")
    birth_year: int | None = Field(default=None, ge=1900, le=2100)


class ReportLineOut(BaseModel):
    short_name: str
    score: int
    max_score: int
    phrase: str


class ReportLinkOut(BaseModel):
    title: str
    description: str | None
    url: str | None
    domain: str | None
    phones: list[dict[str, str]]


class ReportOut(BaseModel):
    """What the patient sees. Never band names, flags or answers."""

    clinic_name: str
    provider_name: str | None
    shared_on: datetime
    advice: str | None
    summary: list[ReportLineOut]
    resources: list[ReportLinkOut]
    # The clinic's phone for the support message, spaced for reading (+91 98100 12345),
    # or None when the clinic has no usable number. The page builds the tel: link from it.
    clinic_phone: str | None = None
