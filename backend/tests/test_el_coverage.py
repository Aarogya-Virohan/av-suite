"""GET /exercises/categories: per group "tagged" and "total" (L-EL-MAP, 10 Dec 2026).

total  = exercises the clinic can see (its own and global, not HIDDEN).
tagged = those of them with at least one active value of the group.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.exercise import Exercise
from app.models.exercise_category import ExerciseCategory
from app.services.exercise_categories import category_id
from tests.test_exercise_categories import _clinic, _exercise, _seed

pytestmark = pytest.mark.asyncio
API = settings.API_V1_PREFIX

KNEE = category_id("joint_region", "Knee")
HIPS = category_id("joint_region", "Hips")
STANDING = category_id("position", "Standing")
BEGINNER = category_id("difficulty", "Beginner")
DOMAIN = category_id("domain", "Coverage test domain")


async def _groups(client: AsyncClient, headers: dict) -> dict[str, dict]:
    res = await client.get(f"{API}/exercises/categories", headers=headers)
    assert res.status_code == 200, res.text
    return {g["key"]: g for g in res.json()["data"]}


async def test_tagged_and_total_per_group(client: AsyncClient, db_session: AsyncSession) -> None:
    await _seed(db_session)
    clinic, headers = await _clinic(db_session)
    other, _ = await _clinic(db_session)
    db_session.add(ExerciseCategory(id=DOMAIN, group_key="domain", name="Coverage test domain", sort_order=0))
    await db_session.commit()
    base = (await _groups(client, headers))["joint_region"]["total"]  # exercises other tests left

    await _exercise(db_session, None, "Global knee standing", KNEE, STANDING)
    await _exercise(db_session, None, "Global knee hips", KNEE, HIPS)
    await _exercise(db_session, None, "Global plain", DOMAIN)
    await _exercise(db_session, clinic, "Own beginner", BEGINNER)
    await _exercise(db_session, clinic, "Own plain")
    hidden = await _exercise(db_session, None, "Hidden knee", KNEE, STANDING, BEGINNER)
    await db_session.execute(update(Exercise).where(Exercise.id == hidden).values(rx_mode="HIDDEN"))
    await _exercise(db_session, other, "Other clinic knee", KNEE, STANDING, BEGINNER)
    await db_session.commit()

    groups = await _groups(client, headers)
    # Visible: 3 global + 2 own. Hidden and the other clinic's do not count.
    assert {g["total"] for g in groups.values()} == {base + 5}
    assert groups["domain"]["tagged"] == 1
    # Two values of one group on one exercise count once.
    assert groups["joint_region"]["tagged"] == 2
    assert groups["position"]["tagged"] == 1
    assert groups["difficulty"]["tagged"] == 1
    assert groups["equipment"]["tagged"] == 0
    # Existing fields unchanged.
    region = {v["name"]: v["count"] for v in groups["joint_region"]["values"]}
    assert region["Knee"] == 2 and region["Hips"] == 1
    assert set(groups["joint_region"]) == {"key", "label", "values", "tagged", "total"}

    # Links to a value that is switched off do not count as tagged.
    await db_session.execute(update(ExerciseCategory).where(ExerciseCategory.id == HIPS).values(is_active=False))
    await db_session.execute(update(ExerciseCategory).where(ExerciseCategory.id == STANDING).values(is_active=False))
    await db_session.commit()
    groups = await _groups(client, headers)
    assert groups["joint_region"]["tagged"] == 2  # both still have Knee
    assert groups["position"]["tagged"] == 0

