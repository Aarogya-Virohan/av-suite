"""Form files nobody accepted or declined within 30 days are deleted (DOCS30).

Storage is always a fake here: nothing in this file can reach Supabase.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, func, select

from app.core.storage import StorageUnavailableError
from app.enums.booking import AppointmentRequestStatus
from app.enums.document import DocumentCategory
from app.models.booking import AppointmentRequest, RequestDocument
from app.models.clinic import Clinic
from app.models.document import PatientDocument
from app.models.patient import Patient
from app.scripts import daily_jobs
from app.services.request_document_cleanup import run_cleanup

NOW = datetime.now(timezone.utc)


class FakeStorage:
    """Stands in for Supabase. `fail_on` is a set of keys whose deletion fails."""

    def __init__(self, fail_on: set[str] | None = None, pause: float = 0):
        self.deleted: list[str] = []
        self.fail_on = fail_on or set()
        self.pause = pause

    async def delete(self, keys: list[str]) -> None:
        if self.pause:
            await asyncio.sleep(self.pause)
        for key in keys:
            if key in self.fail_on:
                raise StorageUnavailableError(f"cannot delete {key}")
            self.deleted.append(key)


@pytest.fixture(autouse=True)
async def clean_rows(sessionmaker, setup_db):
    async def wipe():
        async with sessionmaker() as s:
            await s.execute(delete(RequestDocument))
            await s.commit()

    await wipe()
    yield
    await wipe()


async def make_clinic(sessionmaker) -> uuid.UUID:
    async with sessionmaker() as s:
        clinic = Clinic(id=uuid.uuid4(), name="Cleanup Test Clinic", branding_color="#008080")
        s.add(clinic)
        await s.commit()
        return clinic.id


async def make_request(sessionmaker, clinic_id: uuid.UUID, docs: list[tuple[str, float]]) -> uuid.UUID:
    """docs = [(storage_key, age in days)]."""

    async with sessionmaker() as s:
        req = AppointmentRequest(
            id=uuid.uuid4(),
            clinic_id=clinic_id,
            name="Test Patient",
            phone="+919999900000",
            status=AppointmentRequestStatus.PENDING,
            preferred_date=date.today(),
        )
        s.add(req)
        await s.flush()
        for key, age in docs:
            s.add(
                RequestDocument(
                    clinic_id=clinic_id,
                    request_id=req.id,
                    category=DocumentCategory.MEDICAL_REPORT,
                    storage_key=key,
                    original_filename="scan.pdf",
                    file_type="application/pdf",
                    file_size=10,
                    created_at=NOW - timedelta(days=age),
                )
            )
        await s.commit()
        return req.id


async def make_patient_document(sessionmaker, clinic_id: uuid.UUID, key: str) -> uuid.UUID:
    async with sessionmaker() as s:
        patient = Patient(
            clinic_id=clinic_id,
            display_number=int(uuid.uuid4().int % 10**9),
            first_name="Test",
            last_name="Patient",
            phone="+919999900001",
        )
        s.add(patient)
        await s.flush()
        doc = PatientDocument(
            clinic_id=clinic_id,
            patient_id=patient.id,
            file_url=key,
            file_type="application/pdf",
            file_size=10,
            label="Report",
            category=DocumentCategory.MEDICAL_REPORT,
        )
        s.add(doc)
        await s.commit()
        return doc.id


async def request_keys(sessionmaker, request_id: uuid.UUID) -> set[str]:
    async with sessionmaker() as s:
        rows = await s.scalars(select(RequestDocument.storage_key).where(RequestDocument.request_id == request_id))
        return set(rows.all())


async def count(sessionmaker, model) -> int:
    async with sessionmaker() as s:
        return int(await s.scalar(select(func.count()).select_from(model)))


def key() -> str:
    return f"{uuid.uuid4()}/requests/{uuid.uuid4()}/{uuid.uuid4()}.pdf"


async def run(sessionmaker, storage: FakeStorage, *, apply: bool = True, **kw):
    return await run_cleanup(sessionmaker, apply=apply, now=NOW, delete_files=storage.delete, **kw)


@pytest.mark.parametrize(
    "age_days, deleted",
    [(29, False), (30, False), (31, True)],
)
async def test_only_files_older_than_30_days_go(sessionmaker, age_days, deleted):
    clinic = await make_clinic(sessionmaker)
    k = key()
    request_id = await make_request(sessionmaker, clinic, [(k, age_days)])
    storage = FakeStorage()

    result = await run(sessionmaker, storage)

    assert (await request_keys(sessionmaker, request_id) == set()) is deleted
    assert (storage.deleted == [k]) is deleted
    assert result.documents_deleted == (1 if deleted else 0)
    # The request itself always stays, untouched.
    async with sessionmaker() as s:
        req = await s.get(AppointmentRequest, request_id)
        assert req is not None and req.status == AppointmentRequestStatus.PENDING


async def test_a_new_file_on_the_same_request_stays(sessionmaker):
    clinic = await make_clinic(sessionmaker)
    old, new = key(), key()
    request_id = await make_request(sessionmaker, clinic, [(old, 40), (new, 2)])
    storage = FakeStorage()

    await run(sessionmaker, storage)

    assert storage.deleted == [old]
    assert await request_keys(sessionmaker, request_id) == {new}


async def test_dry_run_only_counts(sessionmaker):
    clinic = await make_clinic(sessionmaker)
    await make_request(sessionmaker, clinic, [(key(), 45), (key(), 46)])
    await make_request(sessionmaker, clinic, [(key(), 50)])
    storage = FakeStorage()

    result = await run(sessionmaker, storage, apply=False)

    assert (result.requests_found, result.documents_found, result.requests_in_run) == (2, 3, 2)
    assert result.documents_deleted == 0 and result.requests_cleaned == 0
    assert storage.deleted == []
    assert await count(sessionmaker, RequestDocument) == 3


async def test_storage_failure_keeps_the_rows_and_others_go_on(sessionmaker, caplog):
    clinic = await make_clinic(sessionmaker)
    bad_key, good_key, bad_second = key(), key(), key()
    bad = await make_request(sessionmaker, clinic, [(bad_second, 40), (bad_key, 40)])
    good = await make_request(sessionmaker, clinic, [(good_key, 41)])
    storage = FakeStorage(fail_on={bad_key})

    with caplog.at_level(logging.DEBUG):
        result = await run(sessionmaker, storage)

    assert result.requests_failed == 1
    assert result.requests_cleaned == 1
    # The failing request keeps every row, so the next run tries it again.
    assert await request_keys(sessionmaker, bad) == {bad_key, bad_second}
    assert await request_keys(sessionmaker, good) == set()
    # Logs hold counts only.
    for secret in (bad_key, good_key, "scan.pdf", "+919999900000", "Test Patient"):
        assert secret not in caplog.text

    storage.fail_on.clear()
    again = await run(sessionmaker, storage)
    assert again.requests_failed == 0
    assert await request_keys(sessionmaker, bad) == set()


async def test_a_locked_request_is_skipped(sessionmaker):
    clinic = await make_clinic(sessionmaker)
    k = key()
    request_id = await make_request(sessionmaker, clinic, [(k, 40)])
    storage = FakeStorage()

    # Staff are accepting or declining it right now: they hold the row lock.
    async with sessionmaker() as holder:
        async with holder.begin():
            await holder.scalar(
                select(AppointmentRequest.id).where(AppointmentRequest.id == request_id).with_for_update()
            )
            result = await run(sessionmaker, storage)
            assert result.requests_skipped_locked == 1
            assert result.requests_failed == 0
            assert storage.deleted == []
            assert await request_keys(sessionmaker, request_id) == {k}

    again = await run(sessionmaker, storage)
    assert again.documents_deleted == 1
    assert await request_keys(sessionmaker, request_id) == set()


async def test_a_second_run_finds_nothing(sessionmaker):
    clinic = await make_clinic(sessionmaker)
    await make_request(sessionmaker, clinic, [(key(), 40), (key(), 40)])
    storage = FakeStorage()

    first = await run(sessionmaker, storage)
    second = await run(sessionmaker, storage)

    assert first.documents_deleted == 2
    assert (second.requests_found, second.documents_found, second.documents_deleted) == (0, 0, 0)
    assert len(storage.deleted) == 2


async def test_two_runs_at_once_delete_each_file_once(sessionmaker):
    clinic = await make_clinic(sessionmaker)
    keys = [key() for _ in range(6)]
    for k in keys:
        await make_request(sessionmaker, clinic, [(k, 40)])
    storage = FakeStorage(pause=0.05)

    a, b = await asyncio.gather(run(sessionmaker, storage), run(sessionmaker, storage))

    assert sorted(storage.deleted) == sorted(keys)
    assert a.documents_deleted + b.documents_deleted == 6
    assert a.requests_failed == b.requests_failed == 0
    assert await count(sessionmaker, RequestDocument) == 0


async def test_at_most_the_limit_of_requests_per_run(sessionmaker):
    clinic = await make_clinic(sessionmaker)
    for _ in range(3):
        await make_request(sessionmaker, clinic, [(key(), 40)])
    storage = FakeStorage()

    first = await run(sessionmaker, storage, max_requests=2)
    assert (first.requests_found, first.requests_in_run, first.requests_cleaned) == (3, 2, 2)
    assert await count(sessionmaker, RequestDocument) == 1

    second = await run(sessionmaker, storage, max_requests=2)
    assert second.requests_cleaned == 1
    assert await count(sessionmaker, RequestDocument) == 0


async def test_a_key_a_patient_also_uses_is_skipped_and_reported(sessionmaker):
    clinic = await make_clinic(sessionmaker)
    shared, own = key(), key()
    request_id = await make_request(sessionmaker, clinic, [(shared, 40), (own, 40)])
    patient_doc = await make_patient_document(sessionmaker, clinic, shared)
    storage = FakeStorage()

    result = await run(sessionmaker, storage)

    assert result.documents_skipped_shared == 1
    assert result.documents_deleted == 1
    assert storage.deleted == [own]
    assert await request_keys(sessionmaker, request_id) == {shared}
    async with sessionmaker() as s:
        assert (await s.get(PatientDocument, patient_doc)).file_url == shared


async def test_patient_documents_are_never_changed(sessionmaker):
    clinic = await make_clinic(sessionmaker)
    await make_request(sessionmaker, clinic, [(key(), 40)])
    await make_patient_document(sessionmaker, clinic, key())
    await make_patient_document(sessionmaker, clinic, key())
    before = await count(sessionmaker, PatientDocument)
    async with sessionmaker() as s:
        snapshot = sorted((await s.execute(select(PatientDocument.id, PatientDocument.file_url, PatientDocument.deleted_at))).all())

    await run(sessionmaker, FakeStorage())

    assert await count(sessionmaker, PatientDocument) == before
    async with sessionmaker() as s:
        assert sorted((await s.execute(select(PatientDocument.id, PatientDocument.file_url, PatientDocument.deleted_at))).all()) == snapshot


async def test_every_clinic_is_cleaned_and_only_old_files(sessionmaker):
    clinic_a, clinic_b = await make_clinic(sessionmaker), await make_clinic(sessionmaker)
    old_a, old_b, new_b = key(), key(), key()
    req_a = await make_request(sessionmaker, clinic_a, [(old_a, 40)])
    req_b = await make_request(sessionmaker, clinic_b, [(old_b, 40), (new_b, 5)])
    other_clinic_patient_doc = await make_patient_document(sessionmaker, clinic_b, key())
    storage = FakeStorage()

    await run(sessionmaker, storage)

    assert sorted(storage.deleted) == sorted([old_a, old_b])
    assert await request_keys(sessionmaker, req_a) == set()
    assert await request_keys(sessionmaker, req_b) == {new_b}
    async with sessionmaker() as s:
        assert await s.get(PatientDocument, other_clinic_patient_doc) is not None
        assert await s.get(AppointmentRequest, req_a) is not None
        assert await s.get(AppointmentRequest, req_b) is not None


# --- the job runner -------------------------------------------------------


def _job(name, calls, *, failed=0, boom=False):
    async def run(apply: bool):
        calls.append((name, apply))
        if boom:
            raise RuntimeError("secret detail")
        return daily_jobs.JobOutcome({"x": 1}, failed=failed)

    return daily_jobs.Job(name, run)


def test_the_real_job_is_registered():
    assert [j.name for j in daily_jobs.JOBS] == [
        "request_document_cleanup",
        "aether_cleanup",
        "subscription_reconciliation",
        "login_details_mail",
        "save_once_cleanup",
    ]


@pytest.mark.asyncio
async def test_aether_cleanup_job_invokes_runtime_cleanup(monkeypatch):
    calls = []

    async def cleanup(*, apply):
        calls.append(apply)
        return {"leases": 2, "reservations": 3}

    monkeypatch.setattr(daily_jobs, "cleanup_expired", cleanup)
    outcome = await next(job for job in daily_jobs.JOBS if job.name == "aether_cleanup").run(True)
    assert calls == [True]
    assert outcome.counts == {"leases": 2, "reservations": 3}


def test_default_is_a_dry_run_and_apply_is_explicit(monkeypatch):
    calls: list = []
    monkeypatch.setattr(daily_jobs, "JOBS", [_job("one", calls)])
    assert daily_jobs.main([]) == 0
    assert daily_jobs.main(["--apply"]) == 0
    assert calls == [("one", False), ("one", True)]


def test_exit_code_is_1_if_anything_failed_and_other_jobs_still_run(monkeypatch, caplog):
    calls: list = []
    monkeypatch.setattr(
        daily_jobs,
        "JOBS",
        [_job("crash", calls, boom=True), _job("partial", calls, failed=2), _job("fine", calls)],
    )
    with caplog.at_level(logging.DEBUG):
        assert daily_jobs.main(["--apply"]) == 1
    assert [c[0] for c in calls] == ["crash", "partial", "fine"]
    assert "secret detail" not in caplog.text


@pytest.mark.parametrize(("args", "mode"), [([], "dry run"), (["--apply"], "apply")])
def test_the_log_line_shows_counts_and_the_mode(monkeypatch, caplog, args, mode):
    async def run(apply: bool):
        return daily_jobs.JobOutcome({"requests_found": 7, "documents_deleted": 3}, failed=0)

    monkeypatch.setattr(daily_jobs, "JOBS", [daily_jobs.Job("one", run)])
    with caplog.at_level(logging.INFO, logger=daily_jobs.logger.name):
        assert daily_jobs.main(args) == 0
    lines = [r.getMessage() for r in caplog.records if r.name == daily_jobs.logger.name]
    assert lines == [f"Job one done ({mode}): failed=0 requests_found=7 documents_deleted=3"]
