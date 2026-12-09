"""Exercise Library filter panel: every count equals what the filter returns
(Shivank sir's issue 1, 9 Dec 2026).

Counts (GET /exercises/categories) and the filter (GET /exercises?category=)
both read exercise_category_links. Global exercises only had their domain and
category links; their Joint/Region links were never written, so "Cervical" and
the other regions showed 0 and a click returned nothing, while the exercises
carried body_part = "Neck", "Shoulder" and so on. Revision elreg20261209 links
those exercises to the matching Joint/Region value.
"""

from __future__ import annotations

import importlib.util
import uuid
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.exercise import Exercise
from app.models.exercise_category import exercise_category_links
from app.services import exercise_categories as cats
from app.services.exercise_categories import category_id

from tests.test_exercise_categories import _clinic, _exercise, _seed

pytestmark = pytest.mark.asyncio
API = settings.API_V1_PREFIX
MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "20261209_el_region_links.py"


def _migration():
    spec = importlib.util.spec_from_file_location("el_region_links", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def _body_part_exercise(db: AsyncSession, clinic_id, title: str, body_part: str | None, mode: str = "PATIENT"):
    ex = Exercise(clinic_id=clinic_id, title=title, body_part=body_part, rx_mode=mode)
    db.add(ex)
    await db.commit()
    return ex.id


async def _backfill(db: AsyncSession) -> dict:
    module = _migration()
    return await db.run_sync(lambda session: module.backfill(session.connection()))


async def _counts_and_totals(client: AsyncClient, headers: dict) -> dict[str, tuple[int, int]]:
    """{"group:name": (panel count, exercises the filter returns)} for every value."""
    res = await client.get(f"{API}/exercises/categories", headers=headers)
    assert res.status_code == 200, res.text
    out: dict[str, tuple[int, int]] = {}
    for group in res.json()["data"]:
        for value in group["values"]:
            listed = await client.get(
                f"{API}/exercises", headers=headers, params={"category": value["id"], "page_size": "100"}
            )
            assert listed.status_code == 200, listed.text
            out[f"{group['key']}:{value['name']}"] = (value["count"], listed.json()["meta"]["total"])
    return out


async def test_cervical_shows_the_neck_exercises_after_backfill(client: AsyncClient, db_session: AsyncSession) -> None:
    await _seed(db_session)
    clinic, headers = await _clinic(db_session)
    await _body_part_exercise(db_session, None, "Chin tucks", "Neck")
    await _body_part_exercise(db_session, None, "Neck side stretch", "Neck")
    await _body_part_exercise(db_session, clinic, "Own neck turn", "Neck")
    await _body_part_exercise(db_session, None, "Hidden neck copy", "Neck", mode="HIDDEN")
    await _body_part_exercise(db_session, None, "Pendulum", "Shoulder")

    # The bug: exercises exist, the panel says 0 and the filter is empty.
    before = await _counts_and_totals(client, headers)
    assert before["joint_region:Cervical"] == (0, 0)

    await _backfill(db_session)

    after = await _counts_and_totals(client, headers)
    assert after["joint_region:Cervical"] == (3, 3)  # hidden copy is not counted
    assert after["joint_region:Shoulder"] == (1, 1)
    # Whatever the data, the panel count is the filter's result for every value.
    assert all(count == total for count, total in after.values()), after


async def test_backfill_is_idempotent_and_keeps_existing_region_links(db_session: AsyncSession) -> None:
    await _seed(db_session)
    knee = category_id("joint_region", "Knee")
    cervical = category_id("joint_region", "Cervical")
    # A curated exercise: body_part says Neck, someone tagged it Knee on purpose.
    curated = await _body_part_exercise(db_session, None, "Curated", "Neck")
    await db_session.execute(exercise_category_links.insert().values(exercise_id=curated, category_id=knee))
    plain = await _body_part_exercise(db_session, None, "Plain", "neck ")
    both = await _body_part_exercise(db_session, None, "Ankle and foot", "Ankle & Foot")
    unmapped = await _body_part_exercise(db_session, None, "Gait", "Balance & Gait")
    blank = await _body_part_exercise(db_session, None, "Blank", None)
    await db_session.commit()

    async def links(ex_id):
        rows = await db_session.execute(
            select(exercise_category_links.c.category_id).where(exercise_category_links.c.exercise_id == ex_id)
        )
        return set(rows.scalars().all())

    first = await _backfill(db_session)
    snapshot = {i: await links(i) for i in (curated, plain, both, unmapped, blank)}
    assert snapshot[curated] == {knee}  # never overridden
    assert snapshot[plain] == {cervical}  # trimmed, case-insensitive
    assert snapshot[both] == {category_id("joint_region", "Ankle"), category_id("joint_region", "Foot")}
    assert snapshot[unmapped] == set() and snapshot[blank] == set()
    # The table can hold rows of other tests, so only lower bounds here.
    assert first["added"] >= 3 and first["unmapped"]["Balance & Gait"] >= 1

    second = await _backfill(db_session)  # nothing left to add, nothing removed
    assert second["added"] == 0
    assert {i: await links(i) for i in snapshot} == snapshot


async def test_backfill_targets_exist_in_the_category_list() -> None:
    module = _migration()
    names = set(cats.VALUES["joint_region"])
    for body_part, regions in module.BODY_PART_REGIONS.items():
        assert body_part == body_part.strip().lower()
        assert set(regions) <= names, body_part
    assert module.REGION_NAMESPACE == cats.CATEGORY_NAMESPACE
