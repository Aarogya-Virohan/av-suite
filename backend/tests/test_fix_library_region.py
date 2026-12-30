"""LIVE-E8: an exercise on a saved prescription carries the same region as in the library."""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.exercise import Exercise
from app.models.exercise_category import ExerciseCategory, exercise_category_links
from tests.test_fix_library_words import _with_library

pytestmark = pytest.mark.asyncio
API = settings.API_V1_PREFIX


async def test_saved_prescription_has_the_region_of_the_library(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    _clinic, patient, exercise, headers = await _with_library(db_session)
    exercise_id = str(exercise.id)
    lumbar = ExerciseCategory(id=uuid.uuid4(), group_key="joint_region", name=f"Lumbar {uuid.uuid4().hex[:4]}", sort_order=1)
    db_session.add(lumbar)
    await db_session.flush()
    await db_session.execute(
        insert(exercise_category_links), [{"exercise_id": exercise.id, "category_id": lumbar.id}]
    )
    await db_session.commit()
    name = lumbar.name

    def region(rx: dict) -> list[str]:
        assert rx["items"][0]["exercise"]["body_part"] == "Hip"  # the data itself is untouched
        return [c["name"] for c in rx["items"][0]["exercise"]["categories"]]

    library = (await client.get(f"{API}/exercises/{exercise_id}", headers=headers)).json()["data"]
    assert [c["name"] for c in library["categories"]] == [name]

    body = {"patient_id": str(patient.id), "items": [{"exercise_id": exercise_id}]}
    made = (await client.post(f"{API}/prescriptions", headers=headers, json=body)).json()["data"]
    assert region(made) == [name]
    url = f"{API}/prescriptions/{made['id']}"
    assert region((await client.get(url, headers=headers)).json()["data"]) == [name]
    changed = await client.patch(url, headers=headers, json={"items": [{"exercise_id": exercise_id, "sets": 2}]})
    assert region(changed.json()["data"]) == [name]
    listed = await client.get(f"{API}/prescriptions", headers=headers, params={"patient_id": body["patient_id"]})
    assert region(listed.json()["data"][0]) == [name]
    assert listed.json()["meta"]["total"] == 1
    assert (await db_session.scalar(select(Exercise.body_part).where(Exercise.id == exercise.id))) == "Hip"
