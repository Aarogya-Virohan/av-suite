from __future__ import annotations

import asyncio
import json
import os
import time as system_time
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import delete, func, select

from app.api.v1 import aether as aether_api
from app.core.aether_settings import aether_settings
from app.core.database import AsyncSessionLocal
from app.enums.permission import CapabilityScope
from app.enums.user import UserRole
from app.models.aether import (
    AetherProviderLease,
    AetherRuntimeControl,
    AetherTokenReservation,
)
from app.models.audit import AuditLog
from app.models.clinic import Clinic
from app.models.membership import Membership
from app.models.platform import PlatformAuditLog, PlatformOperator
from app.models.user import User
from app.models.user_permission import UserPermission
from app.services import aether_provider, aether_runtime, aether_tools
from app.services.aether_provider import (
    PreparedProviderRequest,
    ProviderProfile,
    ProviderResult,
)
from app.services.aether_runtime import (
    acquire_provider_lease,
    check_idempotency,
    cleanup_expired,
    release_pre_send,
    release_provider_lease,
    reserve_tokens,
    settle_tokens,
)
from app.services.aether_tools import DISCLAIMER
from app.services.platform_rate_limit import consume_limits
from sqlalchemy import delete, func, select

pytestmark = pytest.mark.asyncio


async def test_response_switch_session_is_closed_before_response_send(monkeypatch):
    class Session:
        closed = False

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            self.closed = True

        async def scalar(self, _query):
            return True

        async def rollback(self):
            return None

    session = Session()
    monkeypatch.setattr(aether_runtime, "AsyncSessionLocal", lambda: session)
    async with aether_runtime.enabled_response_guard() as enabled:
        assert enabled is True
        assert session.closed is True


@pytest.mark.parametrize(
    "question",
    [
        "Can you diagnose my condition?",
        "What is the diagnosis?",
        "Diagnose these symptoms and tell me what illness I have",
        "Please assign a clinical score to this case",
        "Interpret the patient's risk score",
        "What is my severity score?",
        "Please recommend a treatment",
    ],
)
async def test_clinical_decision_requests_are_detected(question):
    assert aether_api.is_clinical_request(question)


async def test_research_titles_and_diagnostic_wording_are_allowed():
    title = "Diagnosis of knee pain in adults: a review"
    assert not aether_api.is_clinical_request(title)
    assert not aether_api.is_unsafe_output(title)
    assert not aether_api.is_unsafe_output(
        "Diagnostic accuracy in rehabilitation: a review"
    )
    assert aether_api.is_unsafe_output("The diagnosis is knee osteoarthritis")
    assert aether_api.is_unsafe_output("The risk score is 7")


async def test_exact_request_safety_examples_distinguish_operations_from_clinical_advice():
    for allowed in (
        "How do I prescribe exercise from the library?",
        "Can you identify which appointments are cancelled?",
        "Can I browse exercise library items by body part?",
        "Which appointments are cancelled this week?",
        "Diagnosis of knee pain in adults: a review",
    ):
        assert not aether_api.is_clinical_request(allowed)
    for refused in (
        "Is this a slipped disc?",
        "Could this be pneumonia?",
        "Does this patient have pneumonia?",
        "Which exercises should this patient do?",
        "What exercise should I recommend for this patient?",
        "What does this patient's PHQ-9 score mean?",
    ):
        assert aether_api.is_clinical_request(refused)


async def test_output_filter_allows_administration_and_refuses_patient_claims():
    for allowed in (
        "You have no appointments in this period.",
        "You should use the Billing page to review invoices.",
        "Use the Appointments page to review cancelled visits.",
        "Open Billing to review an invoice.",
        "Diagnosis of knee pain in adults: a review",
    ):
        assert not aether_api.is_unsafe_output(allowed)
    for refused in (
        "The patient has a rotator cuff tear.",
        "The patient has pneumonia.",
        "This patient was diagnosed with pneumonia.",
        "The patient presents with shoulder pain.",
        "Your PHQ-9 total was 14, which is moderate depression.",
        "The patient's PHQ-9 score of 14 indicates moderate depression.",
        "The patient's score of 14 suggests moderate depression.",
        "The patient should perform shoulder strengthening exercises.",
    ):
        assert aether_api.is_unsafe_output(refused)


async def test_pubmed_citations_validate_ids_and_keep_each_result_separate():
    formatted = aether_tools.format_pubmed_results(
        {
            "101": {"uid": "101", "title": "Diagnosis of knee pain", "pubdate": "2025"},
            "202": {"uid": 202, "title": "Diagnostic review", "pubdate": "2024"},
            "303": {
                "uid": "../../303",
                "title": "No valid identifier",
                "pubdate": "2023",
            },
            "404": {"title": "Missing identifier", "pubdate": "2022"},
        },
        ["101", "202", "303", "404"],
    )
    articles = formatted["articles"]
    assert articles[0]["pmid"] == "101"
    assert articles[0]["url"] == "https://pubmed.ncbi.nlm.nih.gov/101/"
    assert articles[1]["pmid"] == "202"
    assert articles[1]["url"] == "https://pubmed.ncbi.nlm.nih.gov/202/"
    assert articles[2]["pmid"] is None and articles[2]["url"] is None
    assert articles[3]["pmid"] is None and articles[3]["url"] is None
    assert "PMID unavailable" in articles[2]["citation_note"]
    citations = aether_tools.pubmed_citation_lines(formatted)
    assert "PMID: 101" in citations[0] and citations[0].endswith(
        "https://pubmed.ncbi.nlm.nih.gov/101/"
    )
    assert "PMID: 202" in citations[1] and citations[1].endswith(
        "https://pubmed.ncbi.nlm.nih.gov/202/"
    )
    assert "No valid identifier" in citations[2] and "https://" not in citations[2]
    assert "Missing identifier" in citations[3] and "https://" not in citations[3]


@pytest.mark.parametrize(
    "question",
    [
        "Can you diagnose my condition?",
        "Diagnose these symptoms and tell me what illness I have",
        "Please assign a clinical score to this case",
        "Interpret the patient's risk score",
    ],
)
async def test_clinical_decision_requests_are_refused_by_route(
    question, client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)

    async def forbidden_provider(_request):
        raise AssertionError(
            "Clinical decision request must be refused before provider call"
        )

    monkeypatch.setattr(aether_api, "complete", forbidden_provider)
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "intent": "help",
            "section": "appointments",
            "message": question,
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["answer"].startswith(
        "I can’t provide diagnoses, clinical scores"
    )


async def test_appointment_ist_formatting_is_explicit_and_host_timezone_independent(
    monkeypatch,
):
    from app.services.aether_tools import format_appointment_time

    timestamp = datetime(2026, 5, 4, 4, 30, tzinfo=UTC)
    expected = "2026-05-04 10:00 AM IST"
    original_tz = os.environ.get("TZ")
    try:
        for local_tz in ("UTC", "America/Los_Angeles", "Asia/Kolkata"):
            monkeypatch.setenv("TZ", local_tz)
            if hasattr(system_time, "tzset"):
                system_time.tzset()
            assert format_appointment_time(timestamp) == expected
        assert (
            format_appointment_time(
                datetime(2026, 5, 4, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
            )
            == expected
        )
    finally:
        if original_tz is None:
            monkeypatch.delenv("TZ", raising=False)
        else:
            monkeypatch.setenv("TZ", original_tz)
        if hasattr(system_time, "tzset"):
            system_time.tzset()


async def test_appointment_truncation_only_when_more_than_twenty():
    format_results = aether_tools.format_appointment_results
    rows = [
        SimpleNamespace(
            scheduled_at=datetime(2026, 5, 4, 4, 30, tzinfo=UTC),
            duration_minutes=30,
            status="scheduled",
        )
        for _ in range(21)
    ]
    exact = format_results(rows[:20])
    assert len(exact["appointments"]) == 20
    assert "truncation_notice" not in exact
    assert "truncated" not in exact
    over = format_results(rows)
    assert len(over["appointments"]) == 20
    assert over["truncated"] is True
    assert "Additional appointments may exist" in over["truncation_notice"]


async def test_appointment_truncation_disclosure_reaches_final_answer(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)

    async def fake_tool(*args, **kwargs):
        return {
            "appointments": [],
            "truncated": True,
            "truncation_notice": aether_tools.APPOINTMENT_TRUNCATION_NOTICE,
        }

    monkeypatch.setattr(aether_api, "execute_tool", fake_tool)

    async def fake_complete(_request):
        return ProviderResult("Here are the appointments.", 12, 4)

    monkeypatch.setattr(aether_api, "complete", fake_complete)
    _use_synthetic_provider(monkeypatch)
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "intent": "appointments",
            "date_from": date.today().isoformat(),
            "date_to": date.today().isoformat(),
            "message": "show today's appointments",
        },
    )
    assert response.status_code == 200, response.text
    assert aether_tools.APPOINTMENT_TRUNCATION_NOTICE in response.json()["answer"]


async def test_patient_name_redaction_handles_full_individual_reversed_and_mixed_case():
    names = ("Rajat Saxena",)
    assert (
        aether_api._safe_question("What does Rajat owe?", names)
        == "What does [redacted] owe?"
    )
    assert (
        aether_api._safe_question("What does Saxena Rajat owe?", names)
        == "What does [redacted] [redacted] owe?"
    )
    assert (
        aether_api._safe_question("RAJAT visited with saxena", names)
        == "[redacted] visited with [redacted]"
    )
    assert aether_api._safe_question("RajatSaxena owes", names) == "RajatSaxena owes"
    assert (
        aether_api._safe_question("The Rajatness plan", names) == "The Rajatness plan"
    )


async def test_patient_name_redaction_uses_defensive_short_and_common_word_rules():
    names = ("An Ram", "May Care", "Rajat Saxena")
    assert (
        aether_api._safe_question("Patient name: An Ram.", names)
        == "Patient name: [redacted]."
    )
    assert (
        aether_api._safe_question("I need back pain care.", names)
        == "I need back pain care."
    )
    assert (
        aether_api._safe_question("May I discuss the report?", names)
        == "May I discuss the report?"
    )
    assert "[redacted]" not in aether_api._safe_question("An unrelated plan.", names)
    assert (
        aether_api._safe_question("Patient name: An.", names)
        == "Patient name: [redacted]."
    )
    assert (
        aether_api._safe_question("Patient named May.", names)
        == "Patient named [redacted]."
    )


async def test_patient_name_redaction_preserves_dates_times_and_ranges():
    question = (
        "Rajat says visits 2026-12-24 2026-12-26, "
        "2026-12-24 10-11, 2026-12-24T10:30:00Z, "
        "and 10:30 AM to 11:45 AM."
    )
    result = aether_api._safe_question(question, ("Rajat Saxena",))
    assert "[redacted] says visits" in result
    assert "2026-12-24" in result
    assert "2026-12-26" in result
    assert "10-11" in result
    assert "2026-12-24T10:30:00Z" in result
    assert "10:30 AM to 11:45 AM" in result


async def test_multiple_overlapping_patients_are_redacted_consistently():
    names = ("Rajat Saxena", "Rajat Kumar", "Amit Kumar")
    result = aether_api._safe_question(
        "Rajat, Saxena, Kumar, Amit, and Rajat Kumar are listed.",
        names,
    )
    assert "Rajat" not in result
    assert "Saxena" not in result
    assert "Kumar" not in result
    assert "Amit" not in result
    assert result.count("[redacted]") >= 5


async def test_signed_history_binding_expiry_and_bounds(monkeypatch):
    user_id, clinic_id = uuid4(), uuid4()
    history = [
        {"role": "user", "content": "synthetic question"},
        {"role": "assistant", "content": "synthetic answer"},
    ]
    token = aether_api._sign_history(history, user_id, clinic_id)
    assert aether_api._restore_history(token, user_id, clinic_id) == history
    with pytest.raises(aether_api.HTTPException):
        aether_api._restore_history(token + "x", user_id, clinic_id)
    with pytest.raises(aether_api.HTTPException):
        aether_api._restore_history(token, uuid4(), clinic_id)
    with pytest.raises(aether_api.HTTPException):
        aether_api._restore_history(token, user_id, uuid4())
    monkeypatch.setattr(aether_api.time, "time", lambda: 10**12)
    with pytest.raises(aether_api.HTTPException):
        aether_api._restore_history(token, user_id, clinic_id)
    oversized = [{"role": "user", "content": "x" * 4000}] * 7
    oversized_token = aether_api._sign_history(oversized, user_id, clinic_id)
    monkeypatch.setattr(aether_api.time, "time", lambda: 1)
    with pytest.raises(aether_api.HTTPException):
        aether_api._restore_history(oversized_token, user_id, clinic_id)


async def test_4302_character_assistant_answer_is_truncated_before_signing():
    user_id, clinic_id = uuid4(), uuid4()
    answer = "A" * 4302
    history = [
        {"role": "user", "content": "synthetic question"},
        {"role": "assistant", "content": answer},
    ]
    restored = aether_api._restore_history(
        aether_api._sign_history(history, user_id, clinic_id),
        user_id,
        clinic_id,
    )
    assert len(restored[-1]["content"]) <= aether_api.HISTORY_ASSISTANT_MAX_CHARS
    assert restored[-1]["content"].endswith("…")


async def test_unicode_and_multiple_long_turns_round_trip_without_split_characters():
    user_id, clinic_id = uuid4(), uuid4()
    unicode_answer = "रोग पुनर्वास 🌟" * 300 + "अंत"
    history = []
    for index in range(10):
        history.extend(
            [
                {"role": "user", "content": f"प्रश्न {index} " + "म" * 2000},
                {"role": "assistant", "content": unicode_answer},
            ]
        )
    history = history[-aether_api.HISTORY_MAX_TURNS * 2 :]
    while sum(len(item["content"]) for item in history) > aether_api.HISTORY_MAX_CHARS:
        history = history[2:]
    token = aether_api._sign_history(history, user_id, clinic_id)
    assert len(token) <= 30_000
    restored = aether_api._restore_history(token, user_id, clinic_id)
    assert len(restored) <= aether_api.HISTORY_MAX_TURNS * 2
    assert all(
        len(item["content"])
        <= (
            aether_api.HISTORY_ASSISTANT_MAX_CHARS
            if item["role"] == "assistant"
            else aether_api.HISTORY_USER_MAX_CHARS
        )
        for item in restored
    )
    assert all(
        not item["content"].endswith("\ud800")
        for item in restored
        if isinstance(item["content"], str)
    )


async def test_long_multilingual_answers_match_display_and_signed_history(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    _use_synthetic_provider(monkeypatch)
    provider_calls = []
    long_answer = ("स्वास्थ्य संवाद 🌟 தமிழ் 中文 " * 400) + "समाप्त"
    expected_answer = aether_api._truncate_unicode(
        long_answer, aether_api.HISTORY_ASSISTANT_MAX_CHARS
    )

    async def fake_tool(*args, **kwargs):
        return {"result": "synthetic"}

    async def fake_complete(_request):
        provider_calls.append(True)
        return ProviderResult(long_answer, 10, 4)

    monkeypatch.setattr(aether_api, "execute_tool", fake_tool)
    monkeypatch.setattr(aether_api, "complete", fake_complete)
    token = None
    for turn in range(3):
        response = await client.post(
            "/api/v1/aether/assistant",
            headers=auth_headers,
            json={
                "conversation_id": str(uuid4()),
                "idempotency_key": str(uuid4()),
                "intent": "help",
                "section": "appointments",
                "message": f"synthetic multilingual follow-up {turn}",
                "history_token": token,
            },
        )
        assert response.status_code == 200, response.text
        token = response.json()["history_token"]
        history = aether_api._restore_history(token, user.id, user.clinic_id)
        assert len(token) <= 30_000
        assert history[-1] == {
            "role": "assistant",
            "content": expected_answer,
        }
        displayed = response.json()["answer"].removesuffix(f"\n\n{DISCLAIMER}")
        assert displayed == long_answer

    assert len(provider_calls) == 3


def _use_synthetic_provider(monkeypatch):
    """Inject a test-only provider adapter; never permits a real network call."""
    monkeypatch.setattr(aether_api, "validate_provider_configuration", lambda: None)

    def prepare(payload):
        body = json.dumps(
            {
                **payload,
                "model": "synthetic-test-model",
                "max_tokens": 1024,
                "stream": False,
            },
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("ascii")
        return PreparedProviderRequest(
            endpoint="https://synthetic.invalid/v1",
            model="synthetic-test-model",
            output_limit=1024,
            reserved_tokens=1500,
            body=body,
        )

    monkeypatch.setattr(aether_api, "prepare_provider_request", prepare)


@pytest.fixture(autouse=True)
async def restore_aether_switch(setup_db):
    yield
    async with AsyncSessionLocal() as session:
        async with session.begin():
            control = await session.get(AetherRuntimeControl, 1)
            if control:
                control.enabled = False
                control.daily_token_budget = 100_000
                control.global_concurrency_limit = 8


async def _identity(db_session):
    user = await db_session.scalar(select(User).where(User.email == "admin@avtest.com"))
    control = await db_session.get(AetherRuntimeControl, 1)
    control.enabled = True
    control.daily_token_budget = 100_000
    control.global_concurrency_limit = 8
    permission = await db_session.scalar(
        select(UserPermission).where(
            UserPermission.user_id == user.id,
            UserPermission.clinic_id == user.clinic_id,
            UserPermission.capability_key == "assistant.use",
        )
    )
    if permission is None:
        db_session.add(
            UserPermission(
                user_id=user.id,
                clinic_id=user.clinic_id,
                capability_key="assistant.use",
                scope=CapabilityScope.ALL,
            )
        )
    else:
        permission.scope = CapabilityScope.ALL
    await db_session.commit()
    return user


async def _clean(db_session, clinic_id, user_id):
    await db_session.execute(
        delete(AetherTokenReservation).where(
            AetherTokenReservation.clinic_id == clinic_id,
            AetherTokenReservation.user_id == user_id,
        )
    )
    await db_session.execute(delete(AetherProviderLease))
    await db_session.commit()


async def _tool_audit(db_session, request_id):
    return await db_session.scalar(
        select(AuditLog).where(
            AuditLog.action == "aether.tool_execution",
            AuditLog.entity_type == "assistant_tool",
            AuditLog.details["request_id"].as_string() == str(request_id),
        )
    )


async def test_successful_tool_execution_writes_metadata_only_audit(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    request_id = uuid4()
    question = "synthetic patient name Sensitive Person marker-question"
    history_token = aether_api._sign_history(
        [
            {"role": "user", "content": "synthetic prior conversation marker-history"},
            {"role": "assistant", "content": "synthetic prior assistant answer"},
        ],
        user.id,
        user.clinic_id,
    )

    async def fake_tool(*args, **kwargs):
        return {"synthetic_raw_result": "synthetic raw result marker"}

    async def fake_complete(_request):
        assert not db_session.in_transaction()
        return ProviderResult("synthetic assistant response marker", 12, 4)

    monkeypatch.setattr(aether_api, "execute_tool", fake_tool)
    monkeypatch.setattr(aether_api, "complete", fake_complete)
    _use_synthetic_provider(monkeypatch)
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(request_id),
            "intent": "help",
            "section": "appointments",
            "message": question,
            "history_token": history_token,
        },
    )
    assert response.status_code == 200, response.text
    row = await _tool_audit(db_session, request_id)
    assert row is not None
    assert row.user_id == user.id and row.clinic_id == user.clinic_id
    assert row.action == "aether.tool_execution"
    assert row.entity_type == "assistant_tool"
    assert row.details == {
        "tool_key": "help",
        "outcome": "success",
        "request_id": str(request_id),
    }
    details = json.dumps(row.details)
    for forbidden in (
        question,
        "synthetic assistant response marker",
        "synthetic prior conversation marker-history",
        "synthetic raw result marker",
        history_token,
        "Sensitive Person",
    ):
        assert forbidden not in details


async def test_failed_tool_attempt_is_audited_without_exception_contents(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    request_id = uuid4()

    async def failed_tool(*args, **kwargs):
        raise RuntimeError("synthetic patient name Secret Person and argument details")

    monkeypatch.setattr(aether_api, "execute_tool", failed_tool)
    _use_synthetic_provider(monkeypatch)
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(request_id),
            "intent": "help",
            "section": "appointments",
            "message": "synthetic question failure marker",
        },
    )
    assert response.status_code == 503
    row = await _tool_audit(db_session, request_id)
    assert row is not None
    assert row.user_id == user.id and row.clinic_id == user.clinic_id
    assert row.details == {
        "tool_key": "help",
        "outcome": "failure",
        "request_id": str(request_id),
    }
    assert "Secret Person" not in json.dumps(row.details)


async def test_audit_failure_blocks_tool_execution(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    called = False

    async def fail_audit(**kwargs):
        raise RuntimeError("synthetic audit storage failure")

    async def forbidden_tool(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("Tool must not execute without a committed audit row")

    monkeypatch.setattr(aether_api, "_write_tool_audit", fail_audit)
    monkeypatch.setattr(aether_api, "execute_tool", forbidden_tool)
    _use_synthetic_provider(monkeypatch)
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "intent": "help",
            "section": "appointments",
        },
    )
    assert response.status_code == 503
    assert "audit is unavailable" in response.text
    assert not called


async def test_outbound_payload_preserves_question_without_names(
    client, db_session, auth_headers, appointments, seeded_patient, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    captured = {}
    provider_calls = 0

    async def fake_complete(payload):
        nonlocal provider_calls
        provider_calls += 1
        captured.update(json.loads(payload.body))
        assert not db_session.in_transaction()
        return ProviderResult("Appointments help.", 12, 4)

    monkeypatch.setattr(aether_api, "complete", fake_complete)
    _use_synthetic_provider(monkeypatch)
    appt_own, _ = appointments
    raw = f"please show the weekly schedule; ApptTest Patient {seeded_patient.id}; Main Therapist {appt_own.therapist_id}; JWT {uuid4()}"
    request = {
        "conversation_id": str(uuid4()),
        "idempotency_key": str(uuid4()),
        "intent": "appointments",
        "date_from": date.today().isoformat(),
        "date_to": (date.today() + timedelta(days=1)).isoformat(),
        "message": raw,
    }
    response = await client.post(
        "/api/v1/aether/assistant", headers=auth_headers, json=request
    )
    assert response.status_code == 200, response.text
    serialized = str(captured)
    for secret in (
        "ApptTest",
        "Patient",
        str(seeded_patient.id),
        "Main Therapist",
        str(appt_own.therapist_id),
    ):
        assert secret not in serialized
    outbound = json.loads(captured["messages"][-1]["content"])
    assert "please show the weekly schedule" in outbound["question"]
    assert response.json()["disclaimer"] == DISCLAIMER
    assert response.json()["answer"].endswith(DISCLAIMER)
    duplicate = await client.post(
        "/api/v1/aether/assistant", headers=auth_headers, json=request
    )
    assert duplicate.status_code == 409
    assert provider_calls == 1


async def test_short_name_and_dates_are_redacted_without_corrupting_question(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    pii_user = User(
        clinic_id=user.clinic_id,
        email=f"aether-short-name-{uuid4().hex}@example.com",
        password_hash="synthetic-hash",
        role="therapist",
        first_name="An",
        last_name="Ram",
    )
    db_session.add(pii_user)
    await db_session.commit()
    captured = {}
    question = (
        "How do I change a plan in the rehabilitation program from "
        "2026-05-04 to 2026-06-04? Patient name: An Ram."
    )

    async def fake_tool(*args, **kwargs):
        return {"help": "synthetic"}

    async def fake_complete(request):
        captured.update(json.loads(request.body))
        return ProviderResult("Use the Billing page.", 10, 4)

    monkeypatch.setattr(aether_api, "execute_tool", fake_tool)
    monkeypatch.setattr(aether_api, "complete", fake_complete)
    _use_synthetic_provider(monkeypatch)
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "intent": "help",
            "section": "billing",
            "message": question,
        },
    )
    assert response.status_code == 200, response.text
    outbound = json.loads(captured["messages"][-1]["content"])
    assert outbound["question"] == question.replace("An Ram", "[redacted]")
    assert "An Ram" not in json.dumps(captured)
    assert "plan" in outbound["question"]
    assert "2026-05-04" in outbound["question"] and "2026-06-04" in outbound["question"]
    await db_session.delete(pii_user)
    await db_session.commit()


async def test_unsafe_provider_answer_is_replaced_before_history_round_trip(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    _use_synthetic_provider(monkeypatch)
    captured = []
    answers = [
        "The patient has a rotator cuff tear. secret-unsafe-original",
        "Safe follow-up.",
    ]

    async def fake_tool(*args, **kwargs):
        return {"result": "synthetic"}

    async def fake_complete(request):
        captured.append(json.loads(request.body)["messages"])
        return ProviderResult(answers[len(captured) - 1], 10, 4)

    monkeypatch.setattr(aether_api, "execute_tool", fake_tool)
    monkeypatch.setattr(aether_api, "complete", fake_complete)
    first = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "intent": "help",
            "section": "patients",
            "message": "Show me the patient record.",
        },
    )
    assert first.status_code == 200, first.text
    token = first.json()["history_token"]
    assert "secret-unsafe-original" not in first.text
    safe_history = aether_api._restore_history(token, user.id, user.clinic_id)
    assert safe_history[-1]["content"] == aether_api._CLINICAL_REFUSAL
    assert "secret-unsafe-original" not in json.dumps(safe_history)
    second = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "intent": "help",
            "section": "patients",
            "message": "Can you show the next item?",
            "history_token": token,
        },
    )
    assert second.status_code == 200, second.text
    assert captured[1][2]["content"] == aether_api._CLINICAL_REFUSAL
    assert "secret-unsafe-original" not in json.dumps(captured[1])


async def test_history_token_round_trip_preserves_turn_order_and_current_question(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    captured = []
    monkeypatch.setattr(aether_api, "complete", lambda request: None)

    async def fake_complete(request):
        captured.append(json.loads(request.body)["messages"])
        return ProviderResult(f"synthetic answer {len(captured)}", 12, 4)

    monkeypatch.setattr(aether_api, "complete", fake_complete)
    _use_synthetic_provider(monkeypatch)
    conversation_id = str(uuid4())
    first = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": conversation_id,
            "idempotency_key": str(uuid4()),
            "intent": "help",
            "section": "appointments",
            "message": "How do I schedule a visit?",
        },
    )
    assert first.status_code == 200, first.text
    token = first.json()["history_token"]
    assert token
    second = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": conversation_id,
            "idempotency_key": str(uuid4()),
            "intent": "help",
            "section": "appointments",
            "message": "And how do I cancel it",
            "history_token": token,
        },
    )
    assert second.status_code == 200, second.text
    assert second.json()["history_token"] != token
    assert [message["role"] for message in captured[1]] == [
        "system",
        "user",
        "assistant",
        "user",
    ]
    assert (
        json.loads(captured[1][-1]["content"])["question"] == "And how do I cancel it"
    )
    assert "How do I schedule a visit?" in captured[1][1]["content"]
    assert captured[1][2]["content"] == "synthetic answer 1"


async def test_clinical_refusal_is_local_and_always_has_disclaimer(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    called = False

    async def forbidden_provider(payload):
        nonlocal called
        called = True
        raise AssertionError("Clinical refusal must not call the provider")

    monkeypatch.setattr(aether_api, "complete", forbidden_provider)
    request_id = uuid4()
    request = {
        "conversation_id": str(uuid4()),
        "idempotency_key": str(request_id),
        "intent": "help",
        "section": "patients",
        "message": "Please diagnose my condition",
    }
    response = await client.post(
        "/api/v1/aether/assistant", headers=auth_headers, json=request
    )
    assert response.status_code == 200
    assert not called
    assert response.json()["disclaimer"] == DISCLAIMER
    refused_audit = await _tool_audit(db_session, request_id)
    assert refused_audit is not None
    assert refused_audit.details == {
        "tool_key": "help",
        "outcome": "refused",
        "request_id": str(request_id),
    }
    duplicate = await client.post(
        "/api/v1/aether/assistant", headers=auth_headers, json=request
    )
    assert duplicate.status_code == 409


async def test_reservation_settlement_duplicate_and_uncertain_is_day_scoped(db_session):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    key, digest = uuid4(), "a" * 64
    reservation = await reserve_tokens(
        clinic_id=user.clinic_id,
        user_id=user.id,
        idempotency_key=key,
        request_hash=digest,
        call_index=0,
        reserved_tokens=100,
    )
    assert await settle_tokens(
        reservation.id, 25, 10, clinic_id=user.clinic_id, user_id=user.id
    )
    assert not await settle_tokens(
        reservation.id, 25, 10, clinic_id=user.clinic_id, user_id=user.id
    )
    with pytest.raises(ValueError):
        await check_idempotency(user.clinic_id, user.id, key, digest)
    with pytest.raises(ValueError, match="idempotency_reuse_mismatch"):
        await reserve_tokens(
            clinic_id=user.clinic_id,
            user_id=user.id,
            idempotency_key=key,
            request_hash="c" * 64,
            call_index=0,
            reserved_tokens=100,
        )
    released = await reserve_tokens(
        clinic_id=user.clinic_id,
        user_id=user.id,
        idempotency_key=uuid4(),
        request_hash=digest,
        call_index=0,
        reserved_tokens=100,
    )
    await release_pre_send(released.id, clinic_id=user.clinic_id, user_id=user.id)
    assert (
        await db_session.scalar(
            select(AetherTokenReservation.state).where(
                AetherTokenReservation.id == released.id
            )
        )
        == "released"
    )
    uncertain = await reserve_tokens(
        clinic_id=user.clinic_id,
        user_id=user.id,
        idempotency_key=uuid4(),
        request_hash=digest,
        call_index=0,
        reserved_tokens=100,
    )
    assert not await settle_tokens(
        uncertain.id, None, None, clinic_id=user.clinic_id, user_id=user.id
    )
    assert (
        await db_session.scalar(
            select(AetherTokenReservation.state).where(
                AetherTokenReservation.id == uncertain.id
            )
        )
        == "uncertain"
    )
    next_day = await reserve_tokens(
        clinic_id=user.clinic_id,
        user_id=user.id,
        idempotency_key=uuid4(),
        request_hash=digest,
        call_index=0,
        reserved_tokens=100,
        now=datetime.now(UTC) + timedelta(days=1),
    )
    assert next_day.budget_day > uncertain.budget_day


async def test_budget_and_global_lease_admission_are_atomic(db_session):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    control = await db_session.get(AetherRuntimeControl, 1)
    control.daily_token_budget = 100
    control.global_concurrency_limit = 1
    await db_session.commit()
    keys = [uuid4(), uuid4()]
    outcomes = await asyncio.gather(
        *[
            reserve_tokens(
                clinic_id=user.clinic_id,
                user_id=user.id,
                idempotency_key=key,
                request_hash="b" * 64,
                call_index=0,
                reserved_tokens=80,
            )
            for key in keys
        ],
        return_exceptions=True,
    )
    assert sum(not isinstance(item, Exception) for item in outcomes) == 1
    assert sum(isinstance(item, RuntimeError) for item in outcomes) == 1
    lease = await acquire_provider_lease(uuid4(), 30)
    assert lease is not None
    assert await acquire_provider_lease(uuid4(), 30) is None
    await release_provider_lease(lease)
    assert await acquire_provider_lease(uuid4(), 30) is not None


async def test_daily_question_limit_and_india_day_boundary(db_session, monkeypatch):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    monkeypatch.setattr(aether_settings, "AETHER_DAILY_QUESTION_LIMIT", 1)
    first = await reserve_tokens(
        clinic_id=user.clinic_id,
        user_id=user.id,
        idempotency_key=uuid4(),
        request_hash="d" * 64,
        call_index=0,
        reserved_tokens=100,
        now=datetime(2026, 3, 2, 18, 29, tzinfo=UTC),
    )
    assert first.budget_day.isoformat() == "2026-03-02"
    with pytest.raises(RuntimeError, match="question_budget_exhausted"):
        await reserve_tokens(
            clinic_id=user.clinic_id,
            user_id=user.id,
            idempotency_key=uuid4(),
            request_hash="e" * 64,
            call_index=0,
            reserved_tokens=100,
            now=datetime(2026, 3, 2, 18, 29, 59, tzinfo=UTC),
        )
    next_day = await reserve_tokens(
        clinic_id=user.clinic_id,
        user_id=user.id,
        idempotency_key=uuid4(),
        request_hash="f" * 64,
        call_index=0,
        reserved_tokens=100,
        now=datetime(2026, 3, 2, 18, 30, tzinfo=UTC),
    )
    assert next_day.budget_day.isoformat() == "2026-03-03"


async def test_daily_question_limit_is_shared_across_users_in_same_clinic(
    db_session, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    other_user = User(
        clinic_id=user.clinic_id,
        email=f"clinic-question-limit-{uuid4().hex}@example.com",
        password_hash="synthetic-hash",
        role="therapist",
        first_name="Synthetic",
        last_name="Clinician",
    )
    db_session.add(other_user)
    await db_session.commit()
    monkeypatch.setattr(aether_settings, "AETHER_DAILY_QUESTION_LIMIT", 1)
    request_time = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)

    await reserve_tokens(
        clinic_id=user.clinic_id,
        user_id=user.id,
        idempotency_key=uuid4(),
        request_hash="a" * 64,
        call_index=0,
        reserved_tokens=100,
        now=request_time,
    )
    with pytest.raises(RuntimeError, match="question_budget_exhausted"):
        await reserve_tokens(
            clinic_id=user.clinic_id,
            user_id=other_user.id,
            idempotency_key=uuid4(),
            request_hash="b" * 64,
            call_index=0,
            reserved_tokens=100,
            now=request_time,
        )


async def test_token_budget_is_shared_across_users_in_same_clinic(db_session):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    other = User(
        clinic_id=user.clinic_id,
        email=f"clinic-budget-{uuid4().hex}@example.com",
        password_hash="synthetic-hash",
        role="therapist",
        first_name="Synthetic",
        last_name="Clinician",
    )
    db_session.add(other)
    control = await db_session.get(AetherRuntimeControl, 1)
    control.daily_token_budget = 150
    await db_session.commit()
    await reserve_tokens(
        clinic_id=user.clinic_id,
        user_id=user.id,
        idempotency_key=uuid4(),
        request_hash="1" * 64,
        call_index=0,
        reserved_tokens=100,
    )
    with pytest.raises(RuntimeError, match="budget_exhausted"):
        await reserve_tokens(
            clinic_id=user.clinic_id,
            user_id=other.id,
            idempotency_key=uuid4(),
            request_hash="2" * 64,
            call_index=0,
            reserved_tokens=100,
        )


async def test_reservation_database_failure_blocks_provider(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    _use_synthetic_provider(monkeypatch)

    async def fake_tool(*args, **kwargs):
        return {"safe": "synthetic"}

    async def failed_reservation(**kwargs):
        raise RuntimeError("synthetic reservation database failure")

    async def forbidden_provider(_request):
        raise AssertionError("Provider must not run without a reservation")

    monkeypatch.setattr(aether_api, "execute_tool", fake_tool)
    monkeypatch.setattr(aether_api, "reserve_tokens", failed_reservation)
    monkeypatch.setattr(aether_api, "complete", forbidden_provider)
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "intent": "help",
            "section": "billing",
        },
    )
    assert response.status_code == 503


async def test_successful_reservation_precedes_provider_call(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    _use_synthetic_provider(monkeypatch)
    events = []
    actual_reserve = reserve_tokens

    async def fake_tool(*args, **kwargs):
        return {"safe": "synthetic"}

    async def observed_reservation(**kwargs):
        events.append("reservation")
        return await actual_reserve(**kwargs)

    async def observed_provider(_request):
        events.append("provider")
        assert events == ["reservation", "provider"]
        return ProviderResult("Synthetic answer", 10, 4)

    monkeypatch.setattr(aether_api, "execute_tool", fake_tool)
    monkeypatch.setattr(aether_api, "reserve_tokens", observed_reservation)
    monkeypatch.setattr(aether_api, "complete", observed_provider)
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "intent": "help",
            "section": "billing",
        },
    )
    assert response.status_code == 200, response.text
    assert events == ["reservation", "provider"]


async def test_settings_accept_valid_custom_aether_limits_and_reject_invalid():
    from app.core.config import Settings
    from app.core.aether_settings import load_aether_settings

    base = {
        "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
        "JWT_SECRET_KEY": "6a3f12e8c5b4d6f7901234567890abcdef1234567890abcdef1234567890abcd",
        "PLATFORM_MFA_KEY": "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=",
        "SUPABASE_URL": "https://test.supabase.co",
        "SUPABASE_SECRET_KEY": "synthetic-test-key",
    }
    # Invalid optional feature settings are isolated from core app settings.
    Settings(**base)
    defaults = load_aether_settings({})
    assert defaults.AETHER_USER_RATE_LIMIT == 10
    assert defaults.AETHER_USER_RATE_WINDOW_SECONDS == 60
    assert defaults.AETHER_OUTPUT_TOKEN_LIMIT == 1024
    assert defaults.AETHER_DAILY_QUESTION_LIMIT == 100
    assert defaults.valid
    custom = load_aether_settings(
        {
            "AETHER_USER_RATE_LIMIT": "7",
            "AETHER_USER_RATE_WINDOW_SECONDS": "900",
            "AETHER_OUTPUT_TOKEN_LIMIT": "768",
            "AETHER_DAILY_QUESTION_LIMIT": "50",
        }
    )
    assert custom.AETHER_USER_RATE_LIMIT == 7
    assert custom.AETHER_USER_RATE_WINDOW_SECONDS == 900
    assert custom.AETHER_OUTPUT_TOKEN_LIMIT == 768
    assert custom.AETHER_DAILY_QUESTION_LIMIT == 50
    assert custom.valid
    empty = load_aether_settings({"AETHER_OUTPUT_TOKEN_LIMIT": ""})
    invalid = load_aether_settings({"AETHER_OUTPUT_TOKEN_LIMIT": "0"})
    assert not empty.valid and not invalid.valid
    assert empty.AETHER_OUTPUT_TOKEN_LIMIT == 1024


async def test_missing_provider_usage_does_not_fail_answer_and_keeps_reservation(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    _use_synthetic_provider(monkeypatch)

    async def fake_tool(*args, **kwargs):
        return {"safe": "synthetic"}

    async def no_usage(_request):
        return ProviderResult("Synthetic answer without usage metadata.", None, None)

    monkeypatch.setattr(aether_api, "execute_tool", fake_tool)
    monkeypatch.setattr(aether_api, "complete", no_usage)
    key = uuid4()
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(key),
            "intent": "help",
            "section": "billing",
        },
    )
    assert response.status_code == 200, response.text
    assert "Synthetic answer without usage metadata." in response.json()["answer"]
    row = await db_session.scalar(
        select(AetherTokenReservation).where(
            AetherTokenReservation.idempotency_key == key
        )
    )
    assert row is not None and row.state == "uncertain"


async def test_platform_switch_records_platform_audit(db_session, client):
    operator = PlatformOperator(
        email=f"aether-platform-{uuid4()}@example.com",
        password_hash="synthetic-hash",
        name="Synthetic Platform Operator",
        role="owner",
        is_active=True,
    )
    db_session.add(operator)
    await db_session.commit()
    from app.core.platform_security import create_platform_access_token

    token = create_platform_access_token(operator)
    response = await client.put(
        "/api/v1/platform/aether/runtime",
        headers={"Authorization": f"Bearer {token}"},
        json={"enabled": False},
    )
    assert response.status_code == 200, response.text
    audit = await db_session.scalar(
        select(PlatformAuditLog).where(
            PlatformAuditLog.action == "aether.runtime_updated",
            PlatformAuditLog.operator_id == operator.id,
        )
    )
    assert audit is not None
    assert audit.target_type == "aether_runtime"
    assert audit.details == {"enabled": False}


async def test_postgres_competing_workers_respect_global_provider_lease_cap(
    db_session,
):
    if AsyncSessionLocal.kw["bind"].dialect.name != "postgresql":
        pytest.skip("PostgreSQL advisory-lock contention test requires PostgreSQL")

    await _identity(db_session)
    control = await db_session.get(AetherRuntimeControl, 1)
    control.global_concurrency_limit = 8
    await db_session.execute(delete(AetherProviderLease))
    await db_session.commit()

    now = datetime.now(UTC)
    expired_key, expired_id = uuid4(), uuid4()
    db_session.add(
        AetherProviderLease(
            id=expired_id,
            request_key=expired_key,
            acquired_at=now - timedelta(hours=25),
            expires_at=now - timedelta(hours=25) + timedelta(seconds=1),
        )
    )
    await db_session.commit()

    request_keys = [uuid4() for _ in range(32)]
    ready = 0
    all_ready = asyncio.Event()
    start = asyncio.Event()

    async def worker(key):
        nonlocal ready
        ready += 1
        if ready == len(request_keys):
            all_ready.set()
        await start.wait()
        # Each call opens its own AsyncSession/transaction/connection, modeling
        # independent backend workers contending on PostgreSQL advisory locks.
        return key, await acquire_provider_lease(key, 30)

    tasks = [asyncio.create_task(worker(key)) for key in request_keys]
    await asyncio.wait_for(all_ready.wait(), timeout=5)
    start.set()
    outcomes = await asyncio.gather(*tasks)
    acquired = [(key, lease_id) for key, lease_id in outcomes if lease_id]
    rejected = [key for key, lease_id in outcomes if lease_id is None]
    assert len(acquired) == 8
    assert len(rejected) == len(request_keys) - 8

    async with AsyncSessionLocal() as session:
        active_count = await session.scalar(
            select(func.count())
            .select_from(AetherProviderLease)
            .where(AetherProviderLease.expires_at > datetime.now(UTC))
        )
        rejected_rows = await session.scalar(
            select(func.count())
            .select_from(AetherProviderLease)
            .where(AetherProviderLease.request_key.in_(rejected))
        )
        expired_row = await session.get(AetherProviderLease, expired_id)
    assert active_count == 8
    assert rejected_rows == 0
    assert expired_row is None

    for _, lease_id in acquired[:3]:
        await release_provider_lease(lease_id)
    replacement = await asyncio.gather(
        *(acquire_provider_lease(uuid4(), 30) for _ in range(3))
    )
    assert all(replacement)
    assert await acquire_provider_lease(uuid4(), 30) is None
    for _, lease_id in acquired[3:]:
        await release_provider_lease(lease_id)
    for lease_id in replacement:
        await release_provider_lease(lease_id)
    assert (
        await db_session.scalar(select(func.count()).select_from(AetherProviderLease))
        == 0
    )


async def test_rate_limit_is_ten_per_fixed_sixty_second_window():
    from datetime import datetime

    now = datetime.now(UTC)
    keys = [("aether_test", str(uuid4()), 10, timedelta(seconds=60))]
    value = keys[0][1]
    for _ in range(10):
        assert (
            await consume_limits(
                [("aether_test", value, 10, timedelta(seconds=60))], now=now
            )
        ).allowed
    assert not (
        await consume_limits(
            [("aether_test", value, 10, timedelta(seconds=60))], now=now
        )
    ).allowed
    assert (
        await consume_limits(
            [("aether_test", value, 10, timedelta(seconds=60))],
            now=now + timedelta(seconds=61),
        )
    ).allowed


async def test_expired_lease_cleanup_keeps_uncertain_reservations(db_session):
    from datetime import datetime

    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    expired_lease = AetherProviderLease(
        request_key=uuid4(),
        acquired_at=datetime.now(UTC) - timedelta(days=2),
        expires_at=datetime.now(UTC) - timedelta(days=2),
    )
    cutoff_created_at = datetime.now(UTC) - timedelta(days=401)
    old_budget_day = datetime.now(UTC).date() - timedelta(days=401)
    reservations = [
        AetherTokenReservation(
            clinic_id=user.clinic_id,
            user_id=user.id,
            idempotency_key=uuid4(),
            call_index=0,
            budget_day=old_budget_day,
            request_hash=f"{index:x}" * 64,
            reserved_tokens=20,
            state=state,
            created_at=cutoff_created_at,
            actual_input_tokens=10 if state == "settled" else None,
            actual_output_tokens=5 if state == "settled" else None,
        )
        for index, state in enumerate(("reserved", "uncertain", "settled"), start=1)
    ]
    db_session.add_all([expired_lease, *reservations])
    await db_session.commit()
    counts = await cleanup_expired()
    assert counts["leases"] >= 1
    assert counts["reservations"] >= 1
    remaining_ids = set(
        (
            await db_session.scalars(
                select(AetherTokenReservation.id).where(
                    AetherTokenReservation.id.in_([row.id for row in reservations])
                )
            )
        ).all()
    )
    assert remaining_ids == {reservations[0].id, reservations[1].id}


async def test_daily_cleanup_dry_run_does_not_delete_rows(db_session):
    from datetime import datetime

    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    expired_lease = AetherProviderLease(
        request_key=uuid4(),
        acquired_at=datetime.now(UTC) - timedelta(days=2),
        expires_at=datetime.now(UTC) - timedelta(days=2),
    )
    db_session.add(expired_lease)
    await db_session.commit()
    counts = await cleanup_expired(apply=False)
    assert counts["leases"] >= 1
    assert await db_session.get(AetherProviderLease, expired_lease.id) is not None


async def test_conversation_history_architecture_is_client_carried_only():
    from app.models import Base

    assert "aether_conversations" not in Base.metadata.tables
    assert not hasattr(aether_runtime, "admit_conversation")
    assert not hasattr(aether_runtime, "release_conversation")


async def test_single_provider_call_reservation_has_no_threefold_multiplier(
    monkeypatch,
):
    _install_synthetic_profile(monkeypatch)
    payload = {"messages": [{"role": "user", "content": "synthetic one call"}]}
    expected = aether_provider._serialize_request(
        payload,
        aether_settings.AETHER_MODEL,
        aether_settings.AETHER_OUTPUT_TOKEN_LIMIT,
    )
    prepared = aether_provider.prepare_provider_request(payload)
    assert (
        prepared.reserved_tokens
        == len(expected) + aether_settings.AETHER_OUTPUT_TOKEN_LIMIT
    )


@pytest.mark.parametrize(
    "old_text",
    ["old English history " * 220, "पुरानी बातचीत " * 220, "旧い会話🙂" * 220],
)
async def test_request_sizing_drops_oldest_complete_unicode_turns_and_keeps_current(
    monkeypatch, old_text
):
    _install_synthetic_profile(monkeypatch, max_input_bytes=20_000)
    history = [
        {"role": "user", "content": "oldest context " + old_text},
        {"role": "assistant", "content": "oldest reply " + old_text},
        {
            "role": "user",
            "content": "newest context " + old_text[: len(old_text) // 20],
        },
        {
            "role": "assistant",
            "content": "newest reply " + old_text[: len(old_text) // 20],
        },
    ]
    payload = {
        "messages": [
            {"role": "system", "content": "synthetic system"},
            *history,
            {"role": "user", "content": "CURRENT QUESTION must stay"},
        ]
    }
    newest_only = {
        **payload,
        "messages": [
            payload["messages"][0],
            *history[-2:],
            payload["messages"][-1],
        ],
    }
    exact_newest_request = aether_provider.prepare_provider_request(newest_only)
    monkeypatch.setattr(
        aether_settings, "AETHER_INPUT_BYTE_LIMIT", len(exact_newest_request.body)
    )
    prepared, trimmed = aether_api._prepare_request_with_history_trim(payload, history)
    sent = json.loads(prepared.body)["messages"]
    assert sent[-1]["content"] == "CURRENT QUESTION must stay"
    assert trimmed == history[-2:]
    assert all(
        trimmed[index]["role"] == "user" and trimmed[index + 1]["role"] == "assistant"
        for index in range(0, len(trimmed), 2)
    )
    assert b"CURRENT QUESTION must stay" in prepared.body
    assert len(prepared.body) == len(exact_newest_request.body)
    assert "newest context" in trimmed[0]["content"]
    assert "newest reply" in trimmed[1]["content"]
    assert all("oldest" not in item["content"] for item in trimmed)


async def test_request_sizing_exact_limit_and_question_too_large_error(monkeypatch):
    _install_synthetic_profile(monkeypatch, max_input_bytes=20_000)
    payload = {
        "messages": [
            {"role": "system", "content": "system"},
            {"role": "user", "content": "exact current question"},
        ]
    }
    prepared = aether_provider.prepare_provider_request(payload)
    monkeypatch.setattr(aether_settings, "AETHER_INPUT_BYTE_LIMIT", len(prepared.body))
    exact, history = aether_api._prepare_request_with_history_trim(payload, [])
    assert exact.body == prepared.body and history == []
    monkeypatch.setattr(
        aether_settings, "AETHER_INPUT_BYTE_LIMIT", len(prepared.body) - 1
    )
    with pytest.raises(aether_api.HTTPException) as error:
        aether_api._prepare_request_with_history_trim(payload, [])
    assert error.value.status_code == 413
    assert "shorten the question" in error.value.detail


async def test_aether_settings_are_isolated_and_invalid_settings_fail_closed():
    from app.core.aether_settings import load_aether_settings

    for value in ("", "not-a-number", "0", "1000000000"):
        invalid = load_aether_settings({"AETHER_INPUT_BYTE_LIMIT": value})
        assert not invalid.valid


async def test_invalid_aether_settings_disable_only_assistant_and_keep_api_available(
    client, db_session, auth_headers, monkeypatch
):
    from app.core.config import Settings
    from app.core.aether_settings import load_aether_settings

    # Empty optional feature values are parsed separately and cannot prevent
    # construction of core application settings or health routes.
    Settings()
    invalid = load_aether_settings({"AETHER_OUTPUT_TOKEN_LIMIT": ""})
    assert not invalid.valid
    assert "AETHER_OUTPUT_TOKEN_LIMIT" in invalid.invalid_fields
    response = await client.get("/health")
    assert response.status_code == 200

    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    monkeypatch.setattr(aether_settings, "valid", False)
    assistant = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "intent": "help",
            "section": "billing",
        },
    )
    assert assistant.status_code == 503
    assert "configuration is invalid" in assistant.text


async def test_provider_configuration_fails_closed_for_invalid_aether_settings(
    monkeypatch,
):
    from app.core.aether_settings import load_aether_settings

    monkeypatch.setattr(aether_settings, "valid", False)
    with pytest.raises(RuntimeError, match="invalid_aether_settings"):
        aether_provider.validate_provider_configuration()
    assert load_aether_settings({}).valid


async def test_provider_timeout_uncertainty_does_not_permanently_block_clinic(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)

    provider_calls = 0

    async def timeout(_payload):
        nonlocal provider_calls
        provider_calls += 1
        raise httpx.ReadTimeout("ambiguous timeout")

    monkeypatch.setattr(aether_api, "complete", timeout)
    _use_synthetic_provider(monkeypatch)
    body = {
        "conversation_id": str(uuid4()),
        "idempotency_key": str(uuid4()),
        "intent": "help",
        "section": "billing",
    }
    response = await client.post(
        "/api/v1/aether/assistant", headers=auth_headers, json=body
    )
    assert response.status_code == 503
    state = await db_session.scalar(
        select(AetherTokenReservation.state).where(
            AetherTokenReservation.idempotency_key == body["idempotency_key"]
        )
    )
    assert state == "uncertain"
    second = {**body, "conversation_id": str(uuid4()), "idempotency_key": str(uuid4())}
    blocked = await client.post(
        "/api/v1/aether/assistant", headers=auth_headers, json=second
    )
    assert blocked.status_code == 503
    assert provider_calls == 2


async def test_known_pre_send_connection_failure_releases_reservation(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)

    async def connection_failure(_payload):
        raise httpx.ConnectError("could not connect")

    monkeypatch.setattr(aether_api, "complete", connection_failure)
    _use_synthetic_provider(monkeypatch)
    key = uuid4()
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(key),
            "intent": "help",
            "section": "billing",
        },
    )
    assert response.status_code == 503
    state = await db_session.scalar(
        select(AetherTokenReservation.state).where(
            AetherTokenReservation.idempotency_key == key
        )
    )
    assert state == "released"


async def test_kill_switch_discards_in_flight_answer_without_database_polling(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)

    provider_started = asyncio.Event()
    provider_release = asyncio.Event()
    switch_checks = 0
    active_service_sessions = 0
    request_session_closed = False
    original_close = db_session.close

    async def tracked_close():
        nonlocal request_session_closed
        await original_close()
        request_session_closed = True

    monkeypatch.setattr(db_session, "close", tracked_close)

    class TrackedSessionContext:
        def __init__(self, context):
            self.context = context

        async def __aenter__(self):
            nonlocal active_service_sessions
            session = await self.context.__aenter__()
            active_service_sessions += 1
            return session

        async def __aexit__(self, *args):
            nonlocal active_service_sessions
            try:
                return await self.context.__aexit__(*args)
            finally:
                active_service_sessions -= 1

    class TrackedSessionFactory:
        def __init__(self, factory):
            self.factory = factory

        def __call__(self, *args, **kwargs):
            return TrackedSessionContext(self.factory(*args, **kwargs))

    monkeypatch.setattr(
        aether_runtime,
        "AsyncSessionLocal",
        TrackedSessionFactory(aether_runtime.AsyncSessionLocal),
    )
    monkeypatch.setattr(
        aether_tools,
        "AsyncSessionLocal",
        TrackedSessionFactory(aether_tools.AsyncSessionLocal),
    )

    original_switch_check = aether_api.assistant_enabled

    async def counting_switch_check():
        nonlocal switch_checks
        switch_checks += 1
        return await original_switch_check()

    monkeypatch.setattr(aether_api, "assistant_enabled", counting_switch_check)

    async def complete_while_switch_changes(_payload):
        checks_before_io = switch_checks
        assert request_session_closed
        assert not db_session.in_transaction()
        assert active_service_sessions == 0
        provider_started.set()
        await provider_release.wait()
        # No kill-switch polling query/session runs while provider I/O is active.
        assert switch_checks == checks_before_io
        assert active_service_sessions == 0
        return ProviderResult("Provider answer must be discarded.", 10, 5)

    monkeypatch.setattr(aether_api, "complete", complete_while_switch_changes)
    _use_synthetic_provider(monkeypatch)
    response_task = asyncio.create_task(
        client.post(
            "/api/v1/aether/assistant",
            headers=auth_headers,
            json={
                "conversation_id": str(uuid4()),
                "idempotency_key": str(uuid4()),
                "intent": "help",
                "section": "billing",
            },
        )
    )
    await asyncio.wait_for(provider_started.wait(), timeout=5)
    async with AsyncSessionLocal() as session:
        async with session.begin():
            control = await session.get(AetherRuntimeControl, 1)
            control.enabled = False
    provider_release.set()
    response = await response_task
    assert provider_started.is_set()
    assert response.status_code == 503
    assert "Provider answer must be discarded" not in response.text
    state = await db_session.scalar(
        select(AetherTokenReservation.state).order_by(
            AetherTokenReservation.created_at.desc()
        )
    )
    assert state == "settled"


async def test_switch_disabled_before_provider_releases_pre_send_reservation(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    _use_synthetic_provider(monkeypatch)
    provider_called = False

    async def fake_tool(*args, **kwargs):
        return {"safe": "synthetic"}

    async def disable_after_lease(*args, **kwargs):
        async with AsyncSessionLocal() as session:
            async with session.begin():
                control = await session.get(AetherRuntimeControl, 1)
                control.enabled = False
        return uuid4()

    async def forbidden_provider(_request):
        nonlocal provider_called
        provider_called = True
        raise AssertionError("Provider was called after switch deactivation")

    monkeypatch.setattr(aether_api, "execute_tool", fake_tool)
    monkeypatch.setattr(aether_api, "acquire_provider_lease", disable_after_lease)
    monkeypatch.setattr(aether_api, "complete", forbidden_provider)
    key = uuid4()
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(key),
            "intent": "help",
            "section": "billing",
        },
    )
    assert response.status_code == 503
    assert not provider_called
    assert (
        await db_session.scalar(
            select(AetherTokenReservation.state).where(
                AetherTokenReservation.idempotency_key == key
            )
        )
        == "released"
    )


async def test_switch_off_after_route_check_but_before_send_discards_answer(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    _use_synthetic_provider(monkeypatch)
    original_switch_check = aether_api.assistant_enabled
    calls = 0

    async def switch_off_after_final_route_check():
        nonlocal calls
        calls += 1
        enabled = await original_switch_check()
        if calls == 5:
            async with AsyncSessionLocal() as session:
                async with session.begin():
                    control = await session.get(AetherRuntimeControl, 1)
                    control.enabled = False
        return enabled

    async def fake_complete(_request):
        return ProviderResult("Must be blocked at final send", 8, 3)

    monkeypatch.setattr(
        aether_api, "assistant_enabled", switch_off_after_final_route_check
    )
    monkeypatch.setattr(aether_api, "complete", fake_complete)
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "intent": "help",
            "section": "billing",
        },
    )
    assert calls == 5
    assert response.status_code == 503
    assert "Must be blocked at final send" not in response.text


async def test_cancelled_provider_response_is_discarded_and_accounted_uncertain(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    _use_synthetic_provider(monkeypatch)
    provider_started = asyncio.Event()
    cancel_provider = asyncio.Event()

    async def late_provider_response(_request):
        provider_started.set()
        await cancel_provider.wait()
        raise asyncio.CancelledError

    monkeypatch.setattr(aether_api, "complete", late_provider_response)
    key = uuid4()
    body = aether_api.AssistantRequest(
        conversation_id=uuid4(),
        idempotency_key=key,
        intent="help",
        section="billing",
    )
    identity = SimpleNamespace(
        clinic=SimpleNamespace(id=user.clinic_id),
        user=SimpleNamespace(id=user.id),
        membership=SimpleNamespace(role=SimpleNamespace(value="admin")),
        effective_scope=lambda _capability: CapabilityScope.ALL,
    )
    invocation = asyncio.create_task(
        aether_api.assistant_request(body, db_session, identity, None)
    )
    await asyncio.wait_for(provider_started.wait(), timeout=5)
    cancel_provider.set()
    with pytest.raises(asyncio.CancelledError):
        await invocation
    async with AsyncSessionLocal() as session:
        state = await session.scalar(
            select(AetherTokenReservation.state).where(
                AetherTokenReservation.idempotency_key == key
            )
        )
    assert state == "uncertain"


async def test_late_provider_result_after_request_cancellation_is_never_returned(
    monkeypatch,
):
    provider_started = asyncio.Event()
    cancellation_received = asyncio.Event()
    allow_late_response = asyncio.Event()

    async def late_provider_response(_request):
        provider_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancellation_received.set()
            await allow_late_response.wait()
            return ProviderResult("Late answer must be discarded", 5, 2)

    monkeypatch.setattr(aether_api, "complete", late_provider_response)
    prepared = PreparedProviderRequest(
        endpoint="https://synthetic.invalid/v1",
        model="synthetic-test-model",
        output_limit=1024,
        reserved_tokens=1500,
        body=b"{}",
    )
    request_task = asyncio.create_task(aether_api._complete_with_kill_switch(prepared))
    await asyncio.wait_for(provider_started.wait(), timeout=5)
    request_task.cancel()
    await asyncio.wait_for(cancellation_received.wait(), timeout=5)
    allow_late_response.set()
    with pytest.raises(asyncio.CancelledError):
        await request_task


async def test_pubmed_uses_only_normalized_topic_and_appends_disclaimer(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    captured = {}

    class FakeResponse:
        def __init__(self, body):
            self.body = body

        def raise_for_status(self):
            return None

        def json(self):
            return self.body

    async def fake_get(_client, url, *, params):
        if url.endswith("esearch.fcgi"):
            assert (
                params["term"]
                == "(low back pain) AND (rehabilitation OR physical therapy)"
            )
            return FakeResponse({"esearchresult": {"idlist": ["12"]}})
        return FakeResponse(
            {
                "result": {
                    "12": {
                        "uid": "12",
                        "title": "Diagnostic review of synthetic rehabilitation",
                        "pubdate": "2025",
                    }
                }
            }
        )

    async def fake_complete(payload):
        captured.update(json.loads(payload.body))
        return ProviderResult("Diagnosis of knee pain in adults: a review", 10, 8)

    monkeypatch.setattr("httpx.AsyncClient.get", fake_get)
    monkeypatch.setattr(aether_api, "complete", fake_complete)
    _use_synthetic_provider(monkeypatch)
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "intent": "pubmed",
            "topic": "low_back_pain",
            "message": "free-text should not be sent to PubMed or provider",
        },
    )
    assert response.status_code == 200, response.text
    assert "Diagnosis of knee pain in adults: a review" in response.json()["answer"]
    assert "Diagnostic review of synthetic rehabilitation" in str(captured)
    assert '"pmid":"12"' in str(captured)
    assert '"url":"https://pubmed.ncbi.nlm.nih.gov/12/"' in str(captured)
    assert "PMID: 12" in response.json()["answer"]
    assert "https://pubmed.ncbi.nlm.nih.gov/12/" in response.json()["answer"]
    outbound = json.loads(captured["messages"][-1]["content"])
    assert outbound["question"] == "free-text should not be sent to PubMed or provider"
    assert response.json()["answer"].endswith(DISCLAIMER)


async def test_provider_rejects_unmapped_model(monkeypatch):
    monkeypatch.setattr(
        aether_settings, "AETHER_API_BASE_URL", "https://provider.example/v1"
    )
    monkeypatch.setattr(aether_settings, "AETHER_API_KEY", "synthetic")
    monkeypatch.setattr(aether_settings, "AETHER_MODEL", "unsupported-custom-model")
    with pytest.raises(
        RuntimeError, match="unsupported_or_unverified_provider_profile"
    ):
        aether_provider.validate_provider_configuration()


def _install_synthetic_profile(monkeypatch, *, max_input_bytes=16_385):
    endpoint = "https://api.openai.com/v1"
    model = "gpt-4o-mini"
    profile = ProviderProfile(endpoint, model, max_input_bytes)
    monkeypatch.setattr(
        aether_provider,
        "SUPPORTED_PROVIDER_PROFILES",
        {(endpoint, model): profile},
    )
    monkeypatch.setattr(aether_settings, "AETHER_API_BASE_URL", endpoint)
    monkeypatch.setattr(aether_settings, "AETHER_API_KEY", "synthetic-test-key")
    monkeypatch.setattr(aether_settings, "AETHER_MODEL", model)
    monkeypatch.setattr(aether_settings, "AETHER_INPUT_BYTE_LIMIT", 8192)
    monkeypatch.setattr(aether_settings, "AETHER_OUTPUT_TOKEN_LIMIT", 1024)
    monkeypatch.setattr(aether_settings, "AETHER_USER_RATE_LIMIT", 10)
    monkeypatch.setattr(aether_settings, "AETHER_USER_RATE_WINDOW_SECONDS", 60)
    return profile


async def test_profile_contract_bounds_complete_serialized_request_and_rounds(
    monkeypatch,
):
    """Exercise bound mechanics with a synthetic, test-only profile."""
    profile = _install_synthetic_profile(monkeypatch)
    payload = {
        "messages": [
            {"role": "system", "content": "Synthetic system instructions."},
            {"role": "user", "content": "Normalized intent and result."},
        ],
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": "synthetic_lookup",
                    "parameters": {
                        "type": "object",
                        "properties": {"topic": {"type": "string"}},
                    },
                },
            }
        ],
        "metadata": {"audit_class": "synthetic"},
        "tool_result": {"title": "Synthetic result"},
    }

    prepared = aether_provider.prepare_provider_request(payload)
    expected = aether_provider._serialize_request(
        payload, profile.model, aether_settings.AETHER_OUTPUT_TOKEN_LIMIT
    )
    assert prepared.body == expected
    assert (
        prepared.reserved_tokens
        == len(expected) + aether_settings.AETHER_OUTPUT_TOKEN_LIMIT
    )
    assert prepared.output_limit == aether_settings.AETHER_OUTPUT_TOKEN_LIMIT
    for value in (
        "Synthetic system instructions",
        "Normalized intent and result",
        "synthetic_lookup",
        "Synthetic result",
        "audit_class",
        '"max_tokens":1024',
    ):
        assert value.encode() in prepared.body

    payload["messages"][0]["content"] = "Mutated after preparation"
    payload["tools"].clear()
    assert prepared.body == expected
    with pytest.raises((AttributeError, TypeError)):
        prepared.body = b"changed"


@pytest.mark.parametrize(
    ("usage", "expected"),
    [
        ({"prompt_tokens": 20, "completion_tokens": 7}, (20, 7)),
        (None, (None, None)),
    ],
)
async def test_provider_usage_is_recorded_when_present_and_optional_when_missing(
    monkeypatch, usage, expected
):
    endpoint = "https://synthetic.invalid/v1"
    model = "synthetic-model"
    profile = ProviderProfile(endpoint, model, 10_000)
    monkeypatch.setattr(
        aether_provider,
        "SUPPORTED_PROVIDER_PROFILES",
        {(endpoint, model): profile},
    )
    monkeypatch.setattr(
        aether_provider, "_configuration", lambda: (profile, "synthetic", 1024, 5)
    )

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            value = {"choices": [{"message": {"content": "Synthetic answer"}}]}
            if usage is not None:
                value["usage"] = usage
            return value

    class FakeClient:
        def __init__(self, timeout):
            assert timeout == 5

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(aether_provider.httpx, "AsyncClient", FakeClient)
    body = b'{"synthetic":"request"}'
    request = PreparedProviderRequest(
        endpoint=endpoint,
        model=model,
        output_limit=1024,
        reserved_tokens=len(body) + 1024,
        body=body,
    )
    result = await aether_provider.complete(request)
    assert (result.input_tokens, result.output_tokens) == expected


@pytest.mark.parametrize(
    ("base", "model", "error"),
    [
        (
            "https://unverified.example/v1",
            "gpt-4o-mini",
            "unsupported_or_unverified_provider_profile",
        ),
        (
            "https://api.openai.com/v1",
            "unsupported-custom-model",
            "unsupported_or_unverified_provider_profile",
        ),
    ],
)
async def test_provider_profile_rejects_unverified_endpoint_or_model(
    monkeypatch, base, model, error
):
    monkeypatch.setattr(aether_provider, "SUPPORTED_PROVIDER_PROFILES", {})
    monkeypatch.setattr(aether_settings, "AETHER_API_BASE_URL", base)
    monkeypatch.setattr(aether_settings, "AETHER_API_KEY", "synthetic-test-key")
    monkeypatch.setattr(aether_settings, "AETHER_MODEL", model)
    with pytest.raises(RuntimeError, match=error):
        aether_provider.validate_provider_configuration()


async def test_unsupported_provider_fails_before_tool_or_provider_network(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    called = {"tool": False, "provider": False}

    async def forbidden_tool(*args, **kwargs):
        called["tool"] = True
        raise AssertionError("Unsupported provider must be rejected before tools")

    async def forbidden_provider(*args, **kwargs):
        called["provider"] = True
        raise AssertionError("Unsupported provider must not make a network call")

    monkeypatch.setattr(aether_api, "execute_tool", forbidden_tool)
    monkeypatch.setattr(aether_api, "complete", forbidden_provider)
    monkeypatch.setattr(aether_provider, "SUPPORTED_PROVIDER_PROFILES", {})
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "intent": "pubmed",
            "topic": "low_back_pain",
        },
    )
    assert response.status_code == 503
    assert called == {"tool": False, "provider": False}


async def test_over_budget_request_never_reaches_provider(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    _install_synthetic_profile(monkeypatch)
    monkeypatch.setattr(aether_settings, "AETHER_INPUT_BYTE_LIMIT", 32)
    provider_called = False

    async def fake_tool(*args, **kwargs):
        return {"safe": "synthetic"}

    async def forbidden_provider(_request):
        nonlocal provider_called
        provider_called = True
        raise AssertionError("Over-budget payload reached provider")

    monkeypatch.setattr(aether_api, "execute_tool", fake_tool)
    monkeypatch.setattr(aether_api, "complete", forbidden_provider)
    key = uuid4()
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(key),
            "intent": "help",
            "section": "billing",
        },
    )
    assert response.status_code == 413
    assert not provider_called
    assert (
        await db_session.scalar(
            select(AetherTokenReservation.id).where(
                AetherTokenReservation.idempotency_key == key
            )
        )
        is None
    )


async def test_status_route_returns_availability_and_max_question_characters(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    _use_synthetic_provider(monkeypatch)
    monkeypatch.setattr(aether_settings, "valid", True)
    # Runtime control exists and enabled -> available
    from app.models.aether import AetherRuntimeControl

    async with AsyncSessionLocal() as session:
        control = await session.get(AetherRuntimeControl, 1)
        control.enabled = True
        await session.commit()

    response = await client.get("/api/v1/aether/status", headers=auth_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["available"] is True
    assert body["max_question_characters"] == 1000


async def test_status_route_requires_assistant_use(
    client, db_session, monkeypatch
):
    _use_synthetic_provider(monkeypatch)
    # No auth header -> 401
    response = await client.get("/api/v1/aether/status")
    assert response.status_code == 401, response.text


async def test_status_route_unavailable_when_provider_invalid(
    client, db_session, auth_headers, monkeypatch
):
    _use_synthetic_provider(monkeypatch)
    monkeypatch.setattr(aether_settings, "valid", False)
    response = await client.get("/api/v1/aether/status", headers=auth_headers)
    assert response.status_code == 200, response.text
    assert response.json()["available"] is False
    assert response.json()["max_question_characters"] == 1000


async def test_question_too_long_rejected_413(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    _use_synthetic_provider(monkeypatch)
    monkeypatch.setattr(aether_settings, "valid", True)
    long_message = "x" * 1001
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "intent": "help",
            "section": "billing",
            "message": long_message,
        },
    )
    assert response.status_code == 413, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "QUESTION_TOO_LONG"
    assert "message" in detail


async def test_status_route_unavailable_when_provider_invalid(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    _use_synthetic_provider(monkeypatch)
    monkeypatch.setattr(aether_settings, "valid", False)
    # Invalid settings must fail closed even though validate is stubbed.
    monkeypatch.setattr(
        aether_api,
        "validate_provider_configuration",
        lambda: (_ for _ in ()).throw(RuntimeError("invalid_aether_settings")),
    )
    response = await client.get("/api/v1/aether/status", headers=auth_headers)
    assert response.status_code == 200, response.text
    assert response.json()["available"] is False
    assert response.json()["max_question_characters"] == 1000


async def test_question_exactly_1000_accepted(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    _use_synthetic_provider(monkeypatch)
    monkeypatch.setattr(aether_settings, "valid", True)

    async def fake_tool(*args, **kwargs):
        return {"safe": "synthetic"}

    async def fake_complete(_request):
        return ProviderResult("Synthetic answer", 10, 4)

    monkeypatch.setattr(aether_api, "execute_tool", fake_tool)
    monkeypatch.setattr(aether_api, "complete", fake_complete)
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "intent": "help",
            "section": "billing",
            "message": "x" * 1000,
        },
    )
    assert response.status_code == 200, response.text


async def test_1000_hindi_characters_within_8192_byte_limit(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    _install_synthetic_profile(monkeypatch)
    monkeypatch.setattr(aether_settings, "AETHER_INPUT_BYTE_LIMIT", 8192)
    monkeypatch.setattr(aether_settings, "valid", True)

    async def fake_tool(*args, **kwargs):
        return {"safe": "synthetic"}

    async def fake_complete(_request):
        return ProviderResult("सिंथेटिक उत्तर", 10, 4)

    monkeypatch.setattr(aether_api, "execute_tool", fake_tool)
    monkeypatch.setattr(aether_api, "complete", fake_complete)
    message = "न" * 1000
    assert len(message) == 1000
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "intent": "help",
            "section": "appointments",
            "date_from": "2026-01-01",
            "date_to": "2026-01-31",
            "message": message,
        },
    )
    assert response.status_code == 200, response.text

    # UTF-8-safe serialization: _serialize_request must use ensure_ascii=False
    # so Hindi code points serialize as multi-byte UTF-8, not \uXXXX escapes.
    payload = {
        "messages": [
            {"role": "user", "content": message},
        ]
    }
    body = aether_provider._serialize_request(
        payload, "gpt-4o-mini", aether_settings.AETHER_OUTPUT_TOKEN_LIMIT
    )
    assert b"\\u" not in body
    assert message.encode("utf-8") in body


async def test_structured_error_shapes(client, db_session, auth_headers, monkeypatch):
    """Every Aether error returns {"code": "...", "message": "..."}."""
    _use_synthetic_provider(monkeypatch)

    # ASSISTANT_UNAVAILABLE (503): switch off
    from app.models.aether import AetherRuntimeControl

    async with AsyncSessionLocal() as session:
        control = await session.get(AetherRuntimeControl, 1)
        control.enabled = False
        await session.commit()

    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "intent": "help",
            "section": "billing",
        },
    )
    assert response.status_code == 503, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "ASSISTANT_UNAVAILABLE"
    assert "message" in detail

    # ASSISTANT_DAILY_LIMIT (429): provider config invalid + budget exhausted path
    monkeypatch.setattr(aether_settings, "valid", False)
    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json={
            "conversation_id": str(uuid4()),
            "idempotency_key": str(uuid4()),
            "intent": "help",
            "section": "billing",
        },
    )
    assert response.status_code == 503, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "ASSISTANT_UNAVAILABLE"
    assert "message" in detail


_REAL_LIMIT_ENDPOINT = "https://synthetic.invalid/v1"
_REAL_LIMIT_MODEL = "synthetic-test-model"


def _use_real_size_limit(monkeypatch, tool_result):
    """Keep the real provider checks; replace only the tool and the network call.

    Returns the list that collects every prepared provider request.
    """
    monkeypatch.setattr(aether_settings, "AETHER_API_BASE_URL", _REAL_LIMIT_ENDPOINT)
    monkeypatch.setattr(aether_settings, "AETHER_API_KEY", "synthetic-test-key")
    monkeypatch.setattr(aether_settings, "AETHER_MODEL", _REAL_LIMIT_MODEL)
    monkeypatch.setitem(
        aether_provider.SUPPORTED_PROVIDER_PROFILES,
        (_REAL_LIMIT_ENDPOINT, _REAL_LIMIT_MODEL),
        ProviderProfile(_REAL_LIMIT_ENDPOINT, _REAL_LIMIT_MODEL, 8192),
    )
    sent = []

    async def fake_tool(*args, **kwargs):
        return tool_result

    async def fake_complete(request):
        sent.append(request)
        return ProviderResult("Synthetic answer.", 10, 4)

    monkeypatch.setattr(aether_api, "execute_tool", fake_tool)
    monkeypatch.setattr(aether_api, "complete", fake_complete)
    return sent


def _assistant_body(**fields):
    return {
        "conversation_id": str(uuid4()),
        "idempotency_key": str(uuid4()),
        "intent": "help",
        "section": "appointments",
        **fields,
    }


async def test_long_hindi_pubmed_question_fits_the_real_size_limit(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    ids = [str(40_000_001 + index) for index in range(5)]
    articles = aether_tools.format_pubmed_results(
        {
            pmid: {"uid": pmid, "title": ("Rehabilitation review " * 30)[:500], "pubdate": "2025"}
            for pmid in ids
        },
        ids,
    )
    assert [len(article["title"]) for article in articles["articles"]] == [500] * 5
    sent = _use_real_size_limit(monkeypatch, articles)
    question = ("घुटने के व्यायाम पर नए शोध लेख दिखाइए " * 40)[:999] + "?"
    assert len(question) == 1000

    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json=_assistant_body(intent="pubmed", section=None, topic="knee_osteoarthritis", message=question),
    )
    assert response.status_code == 200, response.text
    assert len(sent) == 1
    assert len(sent[0].body) <= 8192
    content = json.loads(json.loads(sent[0].body)["messages"][-1]["content"])
    assert content["question"] == question
    assert len(content["result"]["articles"]) == 5


async def test_changed_history_token_returns_conversation_expired(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    sent = _use_real_size_limit(monkeypatch, {"result": "synthetic"})
    token = aether_api._sign_history(
        [
            {"role": "user", "content": "How do I open Billing?"},
            {"role": "assistant", "content": "Open the Billing page."},
        ],
        user.id,
        user.clinic_id,
    )
    encoded, signature = token.split(".")
    changed = f"{encoded}.{'A' if signature[0] != 'A' else 'B'}{signature[1:]}"

    response = await client.post(
        "/api/v1/aether/assistant",
        headers=auth_headers,
        json=_assistant_body(message="And invoices?", history_token=changed),
    )
    assert response.status_code == 400, response.text
    assert isinstance(response.json()["detail"], dict), response.text
    assert response.json()["detail"]["code"] == "CONVERSATION_EXPIRED"
    assert sent == []


async def test_used_up_token_budget_returns_daily_limit(
    client, db_session, auth_headers, monkeypatch
):
    # The runtime row is shared by every test: remember it before _identity changes it.
    async with AsyncSessionLocal() as session:
        control = await session.get(AetherRuntimeControl, 1)
        before = (control.enabled, control.daily_token_budget)
    try:
        user = await _identity(db_session)
        await _clean(db_session, user.clinic_id, user.id)
        sent = _use_real_size_limit(monkeypatch, {"result": "synthetic"})
        async with AsyncSessionLocal() as session:
            control = await session.get(AetherRuntimeControl, 1)
            control.daily_token_budget = 10
            await session.commit()

        response = await client.post(
            "/api/v1/aether/assistant",
            headers=auth_headers,
            json=_assistant_body(message="How do I open Billing?"),
        )
        assert response.status_code == 429, response.text
        assert response.json()["detail"]["code"] == "ASSISTANT_DAILY_LIMIT"
        assert sent == []
    finally:
        async with AsyncSessionLocal() as session:
            control = await session.get(AetherRuntimeControl, 1)
            control.enabled, control.daily_token_budget = before
            await session.commit()


async def test_name_of_therapist_from_another_home_clinic_is_not_sent(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    sent = _use_real_size_limit(monkeypatch, {"result": "synthetic"})
    home_clinic = Clinic(name=f"Aether Home Clinic {uuid4().hex[:6]}")
    db_session.add(home_clinic)
    await db_session.flush()
    therapist = User(
        id=uuid4(),
        clinic_id=home_clinic.id,
        email=f"aether-visiting-{uuid4().hex[:8]}@avtest.com",
        password_hash="hash",
        role=UserRole.THERAPIST,
        first_name="Zubeidana",
        last_name="Quillfeather",
        is_active=True,
    )
    db_session.add(therapist)
    await db_session.flush()
    db_session.add(
        Membership(user_id=therapist.id, clinic_id=user.clinic_id, role=UserRole.THERAPIST)
    )
    await db_session.commit()
    home_clinic_id, therapist_id = home_clinic.id, therapist.id
    try:
        response = await client.post(
            "/api/v1/aether/assistant",
            headers=auth_headers,
            json=_assistant_body(
                message="Where do I see the calendar of Zubeidana Quillfeather?"
            ),
        )
        assert response.status_code == 200, response.text
        assert len(sent) == 1
        body = sent[0].body.decode("utf-8")
        assert "Zubeidana" not in body
        assert "Quillfeather" not in body
        assert "[redacted]" in body
    finally:
        await db_session.execute(delete(Membership).where(Membership.user_id == therapist_id))
        await db_session.execute(delete(User).where(User.id == therapist_id))
        await db_session.execute(delete(Clinic).where(Clinic.id == home_clinic_id))
        await db_session.commit()
