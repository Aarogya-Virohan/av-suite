"""DASS-21 is removed from the product (it was retired on 7 Nov 2026, S-D-031).

- Sending it to the assign and settings routes is refused and creates nothing.
- The instruments, settings and aggregates responses hold only PHQ-9 and GAD-7.
- The name does not come back in the backend or frontend source.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.models.psychosocial import (
    PsychosocialAssignment,
    PsychosocialClinicSetting,
    PsychosocialSchedule,
    PsychosocialSession,
)
from app.screening import registry
from tests.screening.conftest import API, make_patient
from tests.screening.test_aggregates import fresh  # noqa: F401 (fixture)
from tests.screening.test_api import assign

REMOVED = "dass21"
ONLY = ["phq9", "gad7"]
REPO = Path(__file__).resolve().parents[3]
THIS_FILE = Path(__file__).resolve().relative_to(REPO).as_posix()


async def count(db, model, *where) -> int:
    return await db.scalar(select(func.count()).select_from(model).where(*where)) or 0


def test_registry_has_only_phq9_and_gad7_and_retires_none():
    assert [i.id for i in registry.list_instruments()] == ONLY
    assert [i.id for i in registry.list_sendable_instruments()] == ONLY
    assert registry.RETIRED == frozenset()
    assert not registry.is_sendable(REMOVED)
    with pytest.raises(KeyError):
        registry.get_instrument(REMOVED)


@pytest.mark.asyncio
async def test_removed_instrument_is_refused_and_creates_nothing(
    client, db_session, env, therapist_auth_headers, auth_headers
):
    clinic_id = env["clinic"].id
    patient = await make_patient(db_session, clinic_id)
    before_settings = await count(
        db_session, PsychosocialClinicSetting, PsychosocialClinicSetting.clinic_id == clinic_id
    )

    for instruments in ([REMOVED], ["phq9", REMOVED], ["phq9", "gad7", REMOVED]):
        res = await assign(client, therapist_auth_headers, patient.id, instruments)
        assert res.status_code == 422, res.text
        res = await assign(client, therapist_auth_headers, patient.id, instruments, repeat_every_days=28)
        assert res.status_code == 422, res.text

    res = await client.put(
        f"{API}/psychosocial/settings/{REMOVED}", json={"default_repeat_weeks": 4}, headers=auth_headers
    )
    assert res.status_code == 422, res.text

    for model in (PsychosocialAssignment, PsychosocialSession, PsychosocialSchedule):
        assert await count(db_session, model, model.patient_id == patient.id) == 0
    assert await count(db_session, PsychosocialSession, PsychosocialSession.instrument_id == REMOVED) == 0
    assert await count(db_session, PsychosocialSchedule, PsychosocialSchedule.instrument_id == REMOVED) == 0
    assert (
        await count(db_session, PsychosocialClinicSetting, PsychosocialClinicSetting.clinic_id == clinic_id)
        == before_settings
    )
    assert (
        await count(db_session, PsychosocialClinicSetting, PsychosocialClinicSetting.instrument_id == REMOVED)
        == 0
    )

    # PHQ-9 and GAD-7 still go out.
    ok = await assign(client, therapist_auth_headers, patient.id, ONLY)
    assert ok.status_code == 201, ok.text


@pytest.mark.asyncio
async def test_responses_hold_only_phq9_and_gad7(client, env, therapist_auth_headers, fresh):  # noqa: F811
    listed = await client.get(f"{API}/psychosocial/instruments", headers=therapist_auth_headers)
    assert listed.status_code == 200, listed.text
    assert [i["id"] for i in listed.json()["data"]] == ONLY

    settings = await client.get(f"{API}/psychosocial/settings", headers=fresh["headers"])
    assert settings.status_code == 200, settings.text
    assert [i["instrument_id"] for i in settings.json()["data"]["instruments"]] == ONLY

    stats = await client.get(f"{API}/psychosocial/aggregates", headers=fresh["headers"])
    assert stats.status_code == 200, stats.text
    assert [i["instrument_id"] for i in stats.json()["data"]["instruments"]] == ONLY
    refused = await client.get(
        f"{API}/psychosocial/aggregates", params={"instrument": REMOVED}, headers=fresh["headers"]
    )
    assert refused.status_code == 422, refused.text

    csv = await client.get(f"{API}/psychosocial/aggregates.csv", headers=fresh["headers"])
    assert csv.status_code == 200
    for body in (listed.text, settings.text, stats.text, csv.text):
        assert not re.search("dass", body, re.IGNORECASE)


def test_name_does_not_come_back_in_source():
    """Fails if the removed questionnaire is named again in backend/app or frontend/*/src."""
    out = subprocess.run(
        ["git", "grep", "-n", "-i", "-I", "dass", "--", "backend/app", "frontend/*/src", f":!{THIS_FILE}"],
        cwd=REPO,
        capture_output=True,
        text=True,
    )
    if out.returncode not in (0, 1):  # no git checkout: walk the files instead
        hits = [
            f"{path.relative_to(REPO)}"
            for root in [REPO / "backend" / "app", *sorted((REPO / "frontend").glob("*/src"))]
            for path in root.rglob("*")
            if path.is_file()
            and path.resolve() != Path(__file__).resolve()
            and "node_modules" not in path.parts
            and re.search(rb"dass", path.read_bytes(), re.IGNORECASE)
        ]
        assert not hits, hits
        return
    assert out.stdout == "", out.stdout
