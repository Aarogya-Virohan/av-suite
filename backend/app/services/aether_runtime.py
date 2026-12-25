from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import hashlib
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import case, delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.aether_settings import aether_settings
from app.core.database import AsyncSessionLocal
from app.models.aether import (
    AetherProviderLease,
    AetherRuntimeControl,
    AetherTokenReservation,
)

BUDGET_TZ = ZoneInfo("Asia/Kolkata")
CLEANUP_GRACE = timedelta(hours=24)
GLOBAL_LOCK = (0x41455448, 1)


def _lock_key(value: str) -> int:
    return int.from_bytes(
        hashlib.sha256(value.encode()).digest()[:4], "big", signed=True
    )


async def advisory_lock(session: AsyncSession, first: int, second: int) -> None:
    if session.get_bind().dialect.name == "postgresql":
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:a, :b)"), {"a": first, "b": second}
        )


async def set_aether_rls_scope(
    session: AsyncSession, clinic_id: UUID, user_id: UUID
) -> None:
    """Set transaction-local tenant context used by Aether ledger policies."""
    if session.get_bind().dialect.name == "postgresql":
        await session.execute(
            text(
                "SELECT set_config('app.aether_clinic_id', :clinic_id, true), "
                "set_config('app.aether_user_id', :user_id, true)"
            ),
            {"clinic_id": str(clinic_id), "user_id": str(user_id)},
        )


async def assistant_enabled() -> bool:
    async with AsyncSessionLocal() as session:
        return bool(
            await session.scalar(
                select(AetherRuntimeControl.enabled).where(AetherRuntimeControl.id == 1)
            )
        )


@asynccontextmanager
async def enabled_response_guard() -> AsyncIterator[bool]:
    """Check the switch then close the database session before response send."""
    async with AsyncSessionLocal() as session:
        enabled = await session.scalar(
            select(AetherRuntimeControl.enabled).where(AetherRuntimeControl.id == 1)
        )
        await session.rollback()
    yield bool(enabled)


async def reserve_tokens(
    *,
    clinic_id: UUID,
    user_id: UUID,
    idempotency_key: UUID,
    request_hash: str,
    call_index: int,
    reserved_tokens: int,
    now: datetime | None = None,
) -> AetherTokenReservation:
    current = now or datetime.now(timezone.utc)
    budget_day = current.astimezone(BUDGET_TZ).date()
    async with AsyncSessionLocal() as session:
        async with session.begin():
            await set_aether_rls_scope(session, clinic_id, user_id)
            await advisory_lock(
                session,
                _lock_key(f"idempotency:{clinic_id}:{user_id}"),
                _lock_key(str(idempotency_key)),
            )
            await advisory_lock(
                session,
                _lock_key(str(clinic_id)),
                _lock_key(f"{clinic_id}:{budget_day}"),
            )
            duplicate = await session.scalar(
                select(AetherTokenReservation)
                .where(
                    AetherTokenReservation.clinic_id == clinic_id,
                    AetherTokenReservation.user_id == user_id,
                    AetherTokenReservation.idempotency_key == idempotency_key,
                )
                .limit(1)
            )
            if duplicate:
                raise ValueError(
                    "idempotency_reuse_mismatch"
                    if duplicate.request_hash != request_hash
                    else "duplicate_idempotency"
                )
            control = await session.get(AetherRuntimeControl, 1)
            if control is None or not control.enabled:
                raise RuntimeError("assistant_disabled")
            if call_index == 0:
                questions_today = await session.scalar(
                    select(func.count(func.distinct(AetherTokenReservation.idempotency_key)))
                    .where(
                        AetherTokenReservation.clinic_id == clinic_id,
                        AetherTokenReservation.budget_day == budget_day,
                        AetherTokenReservation.call_index == 0,
                        AetherTokenReservation.state.in_(
                            ("reserved", "settled", "uncertain", "refused")
                        ),
                    )
                ) or 0
                if questions_today >= aether_settings.AETHER_DAILY_QUESTION_LIMIT:
                    raise RuntimeError("question_budget_exhausted")
            usage = (
                await session.scalar(
                    select(
                        func.coalesce(
                            func.sum(
                                case(
                                    (
                                        AetherTokenReservation.state == "settled",
                                        AetherTokenReservation.actual_input_tokens
                                        + AetherTokenReservation.actual_output_tokens,
                                    ),
                                    (AetherTokenReservation.state.in_(
                                        ("reserved", "uncertain")
                                    ),
                                        AetherTokenReservation.reserved_tokens,
                                    ),
                                    else_=0,
                                )
                            ),
                            0,
                        )
                    ).where(
                        AetherTokenReservation.clinic_id == clinic_id,
                        AetherTokenReservation.budget_day == budget_day,
                    )
                )
                or 0
            )
            if usage + reserved_tokens > control.daily_token_budget:
                raise RuntimeError("budget_exhausted")
            await session.execute(
                delete(AetherTokenReservation).where(
                    AetherTokenReservation.clinic_id == clinic_id,
                    AetherTokenReservation.created_at < current - timedelta(days=400),
                    AetherTokenReservation.state.in_(
                        ("settled", "released", "refused")
                    ),
                )
            )
            reservation = AetherTokenReservation(
                clinic_id=clinic_id,
                user_id=user_id,
                idempotency_key=idempotency_key,
                call_index=call_index,
                budget_day=budget_day,
                request_hash=request_hash,
                reserved_tokens=reserved_tokens,
                state="reserved",
            )
            session.add(reservation)
            await session.flush()
            return reservation


async def record_refused_request(
    *,
    clinic_id: UUID,
    user_id: UUID,
    idempotency_key: UUID,
    request_hash: str,
    now: datetime | None = None,
) -> None:
    current = now or datetime.now(timezone.utc)
    async with AsyncSessionLocal() as session:
        async with session.begin():
            await set_aether_rls_scope(session, clinic_id, user_id)
            await advisory_lock(
                session,
                _lock_key(f"idempotency:{clinic_id}:{user_id}"),
                _lock_key(str(idempotency_key)),
            )
            existing = await session.scalar(
                select(AetherTokenReservation)
                .where(
                    AetherTokenReservation.clinic_id == clinic_id,
                    AetherTokenReservation.user_id == user_id,
                    AetherTokenReservation.idempotency_key == idempotency_key,
                )
                .limit(1)
            )
            if existing:
                raise ValueError(
                    "idempotency_reuse_mismatch"
                    if existing.request_hash != request_hash
                    else "duplicate_idempotency"
                )
            current = now or datetime.now(timezone.utc)
            budget_day = current.astimezone(BUDGET_TZ).date()
            await advisory_lock(
                session,
                _lock_key(str(clinic_id)),
                _lock_key(f"{clinic_id}:{budget_day}"),
            )
            questions_today = await session.scalar(
                select(func.count(func.distinct(AetherTokenReservation.idempotency_key)))
                .where(
                    AetherTokenReservation.clinic_id == clinic_id,
                    AetherTokenReservation.budget_day == budget_day,
                    AetherTokenReservation.call_index == 0,
                    AetherTokenReservation.state.in_(
                        ("reserved", "settled", "uncertain", "refused")
                    ),
                )
            ) or 0
            if questions_today >= aether_settings.AETHER_DAILY_QUESTION_LIMIT:
                raise RuntimeError("question_budget_exhausted")
            session.add(
                AetherTokenReservation(
                    clinic_id=clinic_id,
                    user_id=user_id,
                    idempotency_key=idempotency_key,
                    call_index=0,
                    budget_day=budget_day,
                    request_hash=request_hash,
                    reserved_tokens=0,
                    state="refused",
                )
            )


async def settle_tokens(
    reservation_id: UUID,
    input_tokens: int | None,
    output_tokens: int | None,
    *,
    clinic_id: UUID,
    user_id: UUID,
) -> bool:
    async with AsyncSessionLocal() as session:
        async with session.begin():
            await set_aether_rls_scope(session, clinic_id, user_id)
            reservation = await session.scalar(
                select(AetherTokenReservation)
                .where(AetherTokenReservation.id == reservation_id)
                .with_for_update()
            )
            if reservation is None or reservation.state != "reserved":
                return False
            if (
                input_tokens is None
                or output_tokens is None
                or input_tokens < 0
                or output_tokens < 0
                or input_tokens + output_tokens > reservation.reserved_tokens
            ):
                reservation.state = "uncertain"
                return False
            reservation.actual_input_tokens = input_tokens
            reservation.actual_output_tokens = output_tokens
            reservation.state = "settled"
            reservation.settled_at = datetime.now(timezone.utc)
            return True


async def check_idempotency(
    clinic_id: UUID, user_id: UUID, key: UUID, request_hash: str
) -> None:
    async with AsyncSessionLocal() as session:
        await set_aether_rls_scope(session, clinic_id, user_id)
        row = await session.scalar(
            select(AetherTokenReservation)
            .where(
                AetherTokenReservation.clinic_id == clinic_id,
                AetherTokenReservation.user_id == user_id,
                AetherTokenReservation.idempotency_key == key,
            )
            .limit(1)
        )
        if row:
            raise ValueError(
                "idempotency_reuse_mismatch"
                if row.request_hash != request_hash
                else "duplicate_idempotency"
            )


async def release_pre_send(
    reservation_id: UUID, *, clinic_id: UUID, user_id: UUID
) -> None:
    async with AsyncSessionLocal() as session:
        async with session.begin():
            await set_aether_rls_scope(session, clinic_id, user_id)
            await session.execute(
                update(AetherTokenReservation)
                .where(
                    AetherTokenReservation.id == reservation_id,
                    AetherTokenReservation.state == "reserved",
                )
                .values(state="released", settled_at=datetime.now(timezone.utc))
            )


async def mark_uncertain(
    reservation_id: UUID, *, clinic_id: UUID, user_id: UUID
) -> None:
    async with AsyncSessionLocal() as session:
        async with session.begin():
            await set_aether_rls_scope(session, clinic_id, user_id)
            await session.execute(
                update(AetherTokenReservation)
                .where(
                    AetherTokenReservation.id == reservation_id,
                    AetherTokenReservation.state == "reserved",
                )
                .values(state="uncertain")
            )


async def acquire_provider_lease(
    request_key: UUID, timeout_seconds: int
) -> UUID | None:
    now = datetime.now(timezone.utc)
    lease_id = uuid4()
    async with AsyncSessionLocal() as session:
        async with session.begin():
            await advisory_lock(session, *GLOBAL_LOCK)
            await session.execute(
                delete(AetherProviderLease).where(
                    AetherProviderLease.expires_at < now - CLEANUP_GRACE
                )
            )
            control = await session.get(AetherRuntimeControl, 1)
            if not control or not control.enabled:
                raise RuntimeError("assistant_disabled")
            active = (
                await session.scalar(
                    select(func.count())
                    .select_from(AetherProviderLease)
                    .where(AetherProviderLease.expires_at > now)
                )
                or 0
            )
            if active >= control.global_concurrency_limit:
                return None
            session.add(
                AetherProviderLease(
                    id=lease_id,
                    request_key=request_key,
                    expires_at=now + timedelta(seconds=timeout_seconds + 60),
                )
            )
    return lease_id


async def release_provider_lease(lease_id: UUID) -> None:
    async with AsyncSessionLocal() as session:
        async with session.begin():
            await session.execute(
                delete(AetherProviderLease).where(AetherProviderLease.id == lease_id)
            )


async def cleanup_expired(*, apply: bool = True) -> dict[str, int]:
    cutoff = datetime.now(timezone.utc) - CLEANUP_GRACE
    async with AsyncSessionLocal() as session:
        async with session.begin():
            lease_stmt = delete(AetherProviderLease).where(
                AetherProviderLease.expires_at < cutoff
            )
            reservation_stmt = delete(AetherTokenReservation).where(
                AetherTokenReservation.created_at
                < datetime.now(timezone.utc) - timedelta(days=400),
                AetherTokenReservation.state.in_(
                    ("settled", "released", "refused")
                ),
            )
            if apply:
                leases = await session.execute(lease_stmt)
                token = await session.execute(reservation_stmt)
                lease_count = leases.rowcount or 0
                reservation_count = token.rowcount or 0
            else:
                lease_count = await session.scalar(
                    select(func.count()).select_from(AetherProviderLease).where(
                        AetherProviderLease.expires_at < cutoff
                    )
                ) or 0
                reservation_count = await session.scalar(
                    select(func.count()).select_from(AetherTokenReservation).where(
                        AetherTokenReservation.created_at
                        < datetime.now(timezone.utc) - timedelta(days=400),
                        AetherTokenReservation.state.in_(
                            ("settled", "released", "refused")
                        ),
                    )
                ) or 0
            return {
                "leases": lease_count,
                "reservations": reservation_count,
            }
