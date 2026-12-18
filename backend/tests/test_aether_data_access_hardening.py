from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import delete, func, select

from app.api.v1 import aether as aether_api
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.enums.permission import CapabilityScope
from app.models.aether import (
    AetherConversation,
    AetherProviderLease,
    AetherRuntimeControl,
    AetherTokenReservation,
)
from app.models.clinic import Clinic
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
    admit_conversation,
    check_idempotency,
    cleanup_expired,
    release_conversation,
    release_pre_send,
    release_provider_lease,
    reserve_tokens,
    settle_tokens,
)
from app.services.aether_tools import DISCLAIMER
from app.services.platform_rate_limit import consume_limits

pytestmark = pytest.mark.asyncio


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
            tokenizer="synthetic-test-tokenizer",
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
                control.active_conversation_limit = 5
                control.conversation_idle_seconds = 1800


async def _identity(db_session):
    user = await db_session.scalar(select(User).where(User.email == "admin@avtest.com"))
    control = await db_session.get(AetherRuntimeControl, 1)
    control.enabled = True
    control.daily_token_budget = 100_000
    control.global_concurrency_limit = 8
    control.active_conversation_limit = 5
    control.conversation_idle_seconds = 1800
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
    await db_session.execute(
        delete(AetherConversation).where(
            AetherConversation.clinic_id == clinic_id,
            AetherConversation.user_id == user_id,
        )
    )
    await db_session.execute(delete(AetherProviderLease))
    await db_session.commit()


async def test_outbound_payload_excludes_raw_input_and_database_identity(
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
    raw = f"ApptTest Patient {seeded_patient.id}; Main Therapist {appt_own.therapist_id}; JWT raw-user-message-{uuid4()}"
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
        "JWT",
        "raw-user-message",
    ):
        assert secret not in serialized
    assert response.json()["disclaimer"] == DISCLAIMER
    assert response.json()["answer"].endswith(DISCLAIMER)
    duplicate = await client.post(
        "/api/v1/aether/assistant", headers=auth_headers, json=request
    )
    assert duplicate.status_code == 409
    assert provider_calls == 1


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
    request = {
        "conversation_id": str(uuid4()),
        "idempotency_key": str(uuid4()),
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
    duplicate = await client.post(
        "/api/v1/aether/assistant", headers=auth_headers, json=request
    )
    assert duplicate.status_code == 409


async def test_reservation_settlement_duplicate_and_uncertain_block(db_session):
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
    assert await settle_tokens(reservation.id, 25, 10)
    assert not await settle_tokens(reservation.id, 25, 10)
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
    await release_pre_send(released.id)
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
    assert not await settle_tokens(uncertain.id, None, None)
    assert (
        await db_session.scalar(
            select(AetherTokenReservation.state).where(
                AetherTokenReservation.id == uncertain.id
            )
        )
        == "uncertain"
    )
    with pytest.raises(RuntimeError, match="accounting_uncertain"):
        await reserve_tokens(
            clinic_id=user.clinic_id,
            user_id=user.id,
            idempotency_key=uuid4(),
            request_hash=digest,
            call_index=0,
            reserved_tokens=100,
        )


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

    now = datetime.now(timezone.utc)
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
            .where(AetherProviderLease.expires_at > datetime.now(timezone.utc))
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
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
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


async def test_expired_lease_and_conversation_cleanup(db_session):
    from datetime import datetime, timezone

    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    expired_lease = AetherProviderLease(
        request_key=uuid4(),
        acquired_at=datetime.now(timezone.utc) - timedelta(days=2),
        expires_at=datetime.now(timezone.utc) - timedelta(days=2),
    )
    expired_conversation = AetherConversation(
        clinic_id=user.clinic_id,
        user_id=user.id,
        conversation_id=uuid4(),
        created_at=datetime.now(timezone.utc) - timedelta(days=2),
        last_activity_at=datetime.now(timezone.utc) - timedelta(days=2),
        expires_at=datetime.now(timezone.utc) - timedelta(days=2),
    )
    db_session.add_all([expired_lease, expired_conversation])
    await db_session.commit()
    counts = await cleanup_expired()
    assert counts["leases"] >= 1 and counts["conversations"] >= 1


async def test_conversation_admission_and_turn_lock(db_session, monkeypatch):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)
    control = await db_session.get(AetherRuntimeControl, 1)
    control.active_conversation_limit = 1
    await db_session.commit()
    monkeypatch.setattr(settings, "AETHER_PROVIDER_TIMEOUT_SECONDS", 700)
    conversation_id, turn_id = uuid4(), uuid4()
    await admit_conversation(user.clinic_id, user.id, conversation_id, turn_id)
    conversation = await db_session.scalar(
        select(AetherConversation).where(
            AetherConversation.clinic_id == user.clinic_id,
            AetherConversation.user_id == user.id,
            AetherConversation.conversation_id == conversation_id,
        )
    )
    assert (
        conversation.turn_lease_expires_at - conversation.last_activity_at
        == timedelta(seconds=820)
    )
    assert conversation.expires_at >= conversation.turn_lease_expires_at
    with pytest.raises(RuntimeError, match="conversation_busy"):
        await admit_conversation(user.clinic_id, user.id, conversation_id, uuid4())
    with pytest.raises(RuntimeError, match="conversation_limit"):
        await admit_conversation(user.clinic_id, user.id, uuid4(), uuid4())
    await release_conversation(user.clinic_id, user.id, conversation_id, turn_id)
    await admit_conversation(user.clinic_id, user.id, conversation_id, uuid4())


async def test_postgres_competing_workers_respect_conversation_caps_by_identity(
    db_session, other_therapist
):
    if AsyncSessionLocal.kw["bind"].dialect.name != "postgresql":
        pytest.skip("PostgreSQL advisory-lock contention test requires PostgreSQL")

    user = await _identity(db_session)
    control = await db_session.get(AetherRuntimeControl, 1)
    control.active_conversation_limit = 5
    base_clinic = await db_session.get(Clinic, user.clinic_id)
    second_clinic = Clinic(
        name=f"Synthetic Aether Concurrency {uuid4()}",
        organization_id=base_clinic.organization_id,
        branding_color="#008080",
        is_partner_clinic=False,
    )
    db_session.add(second_clinic)
    await db_session.commit()
    await db_session.refresh(second_clinic)

    identity_pairs = [
        (user.clinic_id, user.id),
        (user.clinic_id, other_therapist.id),
        (second_clinic.id, user.id),
    ]
    for clinic_id, user_id in identity_pairs:
        await db_session.execute(
            delete(AetherConversation).where(
                AetherConversation.clinic_id == clinic_id,
                AetherConversation.user_id == user_id,
            )
        )
    await db_session.commit()
    per_identity_ids = {pair: [uuid4() for _ in range(20)] for pair in identity_pairs}
    all_workers = [
        (clinic_id, user_id, conversation_id, uuid4())
        for (clinic_id, user_id), conversation_ids in per_identity_ids.items()
        for conversation_id in conversation_ids
    ]
    ready = 0
    all_ready = asyncio.Event()
    start = asyncio.Event()

    async def worker(clinic_id, user_id, conversation_id, turn_id):
        nonlocal ready
        ready += 1
        if ready == len(all_workers):
            all_ready.set()
        await start.wait()
        try:
            await admit_conversation(clinic_id, user_id, conversation_id, turn_id)
            return clinic_id, user_id, conversation_id, turn_id, None
        except RuntimeError as exc:
            return clinic_id, user_id, conversation_id, turn_id, str(exc)

    tasks = [asyncio.create_task(worker(*args)) for args in all_workers]
    await asyncio.wait_for(all_ready.wait(), timeout=5)
    start.set()
    outcomes = await asyncio.gather(*tasks)

    for pair, conversation_ids in per_identity_ids.items():
        pair_results = [row for row in outcomes if row[:2] == pair]
        admitted = [row for row in pair_results if row[4] is None]
        rejected = [row for row in pair_results if row[4] == "conversation_limit"]
        assert len(admitted) == 5
        assert len(rejected) == 15
        assert len({row[2] for row in admitted}) == 5
        assert not [
            row for row in pair_results if row[4] not in (None, "conversation_limit")
        ]

    admitted_ids = [row[2] for row in outcomes if row[4] is None]
    rejected_ids = [row[2] for row in outcomes if row[4] == "conversation_limit"]
    rows = (
        await db_session.scalars(
            select(AetherConversation).where(
                AetherConversation.conversation_id.in_(admitted_ids + rejected_ids)
            )
        )
    ).all()
    assert len(rows) == 15
    assert {row.conversation_id for row in rows} == set(admitted_ids)
    assert all(row.turn_lease_id is not None for row in rows)

    now = datetime.now(timezone.utc)
    for row in rows:
        row.expires_at = now - timedelta(hours=25)
        row.turn_lease_id = None
        row.turn_lease_expires_at = None
    await db_session.commit()
    counts = await cleanup_expired()
    assert counts["conversations"] >= 15
    for clinic_id, user_id in identity_pairs:
        assert (
            await db_session.scalar(
                select(func.count())
                .select_from(AetherConversation)
                .where(
                    AetherConversation.clinic_id == clinic_id,
                    AetherConversation.user_id == user_id,
                )
            )
            == 0
        )
    await db_session.delete(second_clinic)
    await db_session.commit()


async def test_provider_timeout_uncertainty_blocks_clinic_until_reconciliation(
    client, db_session, auth_headers, monkeypatch
):
    user = await _identity(db_session)
    await _clean(db_session, user.clinic_id, user.id)

    async def timeout(_payload):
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
        tokenizer="synthetic-test-tokenizer",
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
                    "12": {"title": "Synthetic rehabilitation study", "pubdate": "2025"}
                }
            }
        )

    async def fake_complete(payload):
        captured.update(json.loads(payload.body))
        return ProviderResult("Found one PubMed article.", 10, 8)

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
    assert "free-text" not in str(captured)
    assert response.json()["answer"].endswith(DISCLAIMER)


async def test_tokenizer_rejects_unmapped_model(monkeypatch):
    monkeypatch.setattr(settings, "AETHER_API_BASE_URL", "https://provider.example/v1")
    monkeypatch.setattr(settings, "AETHER_API_KEY", "synthetic")
    monkeypatch.setattr(settings, "AETHER_MODEL", "unsupported-custom-model")
    monkeypatch.setattr(settings, "AETHER_TOKENIZER", "cl100k_base")
    with pytest.raises(RuntimeError, match="unsupported_model_tokenizer"):
        aether_provider.validate_provider_configuration()


def _install_synthetic_profile(monkeypatch, *, context_window=16_385):
    endpoint = "https://api.openai.com/v1"
    model = "gpt-4o-mini"
    tokenizer = "o200k_base"
    profile = ProviderProfile(endpoint, model, tokenizer, context_window)
    monkeypatch.setattr(
        aether_provider,
        "SUPPORTED_PROVIDER_PROFILES",
        {(endpoint, model, tokenizer): profile},
    )
    monkeypatch.setattr(settings, "AETHER_API_BASE_URL", endpoint)
    monkeypatch.setattr(settings, "AETHER_API_KEY", "synthetic-test-key")
    monkeypatch.setattr(settings, "AETHER_MODEL", model)
    monkeypatch.setattr(settings, "AETHER_TOKENIZER", tokenizer)
    monkeypatch.setattr(settings, "AETHER_INPUT_TOKEN_LIMIT", 8192)
    monkeypatch.setattr(settings, "AETHER_OUTPUT_TOKEN_LIMIT", 1024)
    monkeypatch.setattr(settings, "AETHER_USER_RATE_LIMIT", 10)
    monkeypatch.setattr(settings, "AETHER_USER_RATE_WINDOW_SECONDS", 60)
    return profile


async def test_profile_contract_reserves_exact_immutable_request_and_full_context(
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
    expected = aether_provider._serialize_request(payload, profile.model, 1024)
    assert prepared.body == expected
    assert prepared.reserved_tokens == profile.context_window
    assert prepared.output_limit == 1024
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
    ("base", "model", "tokenizer", "error"),
    [
        (
            "https://unverified.example/v1",
            "gpt-4o-mini",
            "o200k_base",
            "unsupported_or_unverified_provider_profile",
        ),
        (
            "https://api.openai.com/v1",
            "unsupported-custom-model",
            "cl100k_base",
            "unsupported_model_tokenizer",
        ),
        (
            "https://api.openai.com/v1",
            "gpt-4o-mini",
            "cl100k_base",
            "model_tokenizer_mismatch",
        ),
        (
            "https://api.openai.com/v1",
            "gpt-3.5-turbo-0125",
            "cl100k_base",
            "unsupported_or_unverified_provider_profile",
        ),
    ],
)
async def test_provider_profile_rejects_unverified_endpoint_or_model(
    monkeypatch, base, model, tokenizer, error
):
    monkeypatch.setattr(aether_provider, "SUPPORTED_PROVIDER_PROFILES", {})
    monkeypatch.setattr(settings, "AETHER_API_BASE_URL", base)
    monkeypatch.setattr(settings, "AETHER_API_KEY", "synthetic-test-key")
    monkeypatch.setattr(settings, "AETHER_MODEL", model)
    monkeypatch.setattr(settings, "AETHER_TOKENIZER", tokenizer)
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
    monkeypatch.setattr(settings, "AETHER_INPUT_TOKEN_LIMIT", 32)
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
    assert response.status_code == 503
    assert not provider_called
    assert (
        await db_session.scalar(
            select(AetherTokenReservation.id).where(
                AetherTokenReservation.idempotency_key == key
            )
        )
        is None
    )
