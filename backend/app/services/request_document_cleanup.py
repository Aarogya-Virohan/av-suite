"""Delete form files that nobody accepted or declined within 30 days.

Only the files go (storage first, then the database rows). The request itself
stays. Accept and decline in booking.py do the same work for one request; this
is the same order for requests that were never answered.

Everything here reports counts only: no names, phones, file names or storage keys.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.booking import AppointmentRequest, RequestDocument
from app.models.document import PatientDocument
from app.services import booking_documents as files

logger = logging.getLogger(__name__)

MAX_AGE_DAYS = 30
MAX_REQUESTS_PER_RUN = 200

DeleteFiles = Callable[[list[str]], Awaitable[None]]


@dataclass
class CleanupResult:
    requests_found: int = 0
    documents_found: int = 0
    requests_in_run: int = 0
    requests_cleaned: int = 0
    documents_deleted: int = 0
    requests_skipped_locked: int = 0
    documents_skipped_shared: int = 0
    requests_failed: int = 0

    def as_counts(self) -> dict[str, int]:
        return dict(vars(self))


def _old(cutoff: datetime):
    return RequestDocument.created_at < cutoff


async def run_cleanup(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    apply: bool,
    now: datetime | None = None,
    delete_files: DeleteFiles = files.delete_strict,
    max_requests: int = MAX_REQUESTS_PER_RUN,
    max_age_days: int = MAX_AGE_DAYS,
) -> CleanupResult:
    """Dry run (apply=False) only counts. With apply=True it deletes."""

    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=max_age_days)
    result = CleanupResult()

    async with session_factory() as session:
        totals = (
            await session.execute(
                select(func.count(func.distinct(RequestDocument.request_id)), func.count(RequestDocument.id)).where(
                    _old(cutoff)
                )
            )
        ).one()
        result.requests_found, result.documents_found = int(totals[0]), int(totals[1])
        batch = (
            await session.execute(
                select(RequestDocument.clinic_id, RequestDocument.request_id)
                .where(_old(cutoff))
                .group_by(RequestDocument.clinic_id, RequestDocument.request_id)
                .order_by(func.min(RequestDocument.created_at), RequestDocument.request_id)
                .limit(max_requests)
            )
        ).all()
    result.requests_in_run = len(batch)

    if apply:
        for clinic_id, request_id in batch:
            try:
                outcome = await _clean_one(session_factory, clinic_id, request_id, cutoff, delete_files)
            except Exception as exc:  # one request never stops the others; it stays for the next run
                # Only the kind of error is logged: its text could hold a storage key.
                logger.warning("Form file clean-up failed for one request (%s)", type(exc).__name__)
                result.requests_failed += 1
                continue
            if outcome is None:
                result.requests_skipped_locked += 1
                continue
            deleted, shared = outcome
            result.documents_deleted += deleted
            result.documents_skipped_shared += shared
            if deleted:
                result.requests_cleaned += 1

    logger.info(
        "Form file clean-up (%s): %s",
        "apply" if apply else "dry run",
        " ".join(f"{k}={v}" for k, v in result.as_counts().items()),
    )
    return result


async def _clean_one(
    session_factory: async_sessionmaker[AsyncSession],
    clinic_id: UUID,
    request_id: UUID,
    cutoff: datetime,
    delete_files: DeleteFiles,
) -> tuple[int, int] | None:
    """One request, one transaction. None = the request is locked by someone else."""

    async with session_factory() as session:
        async with session.begin():
            locked = await session.scalar(
                select(AppointmentRequest.id)
                .where(AppointmentRequest.id == request_id, AppointmentRequest.clinic_id == clinic_id)
                .with_for_update(skip_locked=True)
            )
            if locked is None:
                return None

            # Read again under the lock: accept or decline may have finished first.
            documents = list(
                (
                    await session.scalars(
                        select(RequestDocument)
                        .where(
                            RequestDocument.request_id == request_id,
                            RequestDocument.clinic_id == clinic_id,
                            _old(cutoff),
                        )
                        .order_by(RequestDocument.created_at, RequestDocument.id)
                    )
                ).all()
            )
            if not documents:
                return 0, 0

            # A key a patient record also uses (including a removed record) is never deleted.
            in_use = set(
                (
                    await session.scalars(
                        select(PatientDocument.file_url).where(
                            PatientDocument.file_url.in_([d.storage_key for d in documents])
                        )
                    )
                ).all()
            )
            removable = [d for d in documents if d.storage_key not in in_use]
            shared = len(documents) - len(removable)
            if not removable:
                return 0, shared

            # Storage first. If it fails the exception rolls back and every row stays.
            await delete_files([d.storage_key for d in removable])
            await session.execute(delete(RequestDocument).where(RequestDocument.id.in_([d.id for d in removable])))
            return len(removable), shared
