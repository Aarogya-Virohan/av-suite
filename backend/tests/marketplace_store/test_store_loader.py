"""app/scripts/load_store_content.py: content, repeat runs, target check."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.models.marketplace_store import (
    ContentPost,
    StoreBrand,
    StoreCategory,
    StoreProduct,
    StoreSiteItem,
    StoreToolPage,
)
from app.schemas.platform_store import ContentPostCreate, StoreProductUpdate, StoreSiteItemCreate, StoreToolUpdate
from app.scripts import store_content
from app.scripts.load_store_content import load

from .conftest import PUBLIC

pytestmark = pytest.mark.asyncio
BACKEND_DIR = Path(__file__).resolve().parents[2]
PICTURES = BACKEND_DIR.parent / "frontend" / "av-marketplace" / "public" / "store"
TABLES = (StoreToolPage, StoreSiteItem, StoreCategory, StoreBrand, StoreProduct, ContentPost)


async def _counts(db):
    return [await db.scalar(select(func.count()).select_from(t)) for t in TABLES]


async def test_content_follows_the_api_rules_and_pictures_exist():
    for tool in store_content.TOOLS:
        StoreToolUpdate(**tool)
    for site in store_content.WEBSITES:
        StoreSiteItemCreate(**site)
    for item in store_content.SAMPLE_PRODUCTS:
        StoreProductUpdate(**{k: v for k, v in item.items() if k not in ("category", "brand")})
    for post in store_content.SAMPLE_POSTS:
        ContentPostCreate(**post)
    paths = [t["image_path"] for t in store_content.TOOLS]
    paths += [i["images"][0]["path"] for i in store_content.SAMPLE_PRODUCTS]
    paths += [p["cover_image_path"] for p in store_content.SAMPLE_POSTS]
    for path in paths:
        assert path.startswith("/store/") and (PICTURES / path.removeprefix("/store/")).is_file(), path
    assert [p["kind"] for p in store_content.SAMPLE_POSTS].count("newsletter") == 1


async def test_tools_without_samples(client, db_session):
    await load(db_session, with_samples=False)
    assert await _counts(db_session) == [6, 2, 0, 0, 0, 0]
    tools = {t["slug"]: (t["product_key"], t["state"]) for t in (await client.get(f"{PUBLIC}/tools")).json()["data"]}
    assert tools == {
        "posture": ("posture-tool", "live"),
        "exercise-library": ("exercise-library", "live"),
        "psychosocial-screening": ("psycho-social-screening", "live"),
        "clinical-decision-support": (None, "coming_soon"),
        "digital-prescription": (None, "coming_soon"),
        "crm": ("crm", "live"),
    }


async def test_second_run_changes_nothing(client, db_session):
    assert await load(db_session, with_samples=True)
    before = await _counts(db_session)
    assert before == [6, 2, 5, 2, 8, 4]
    posts = (await client.get(f"{PUBLIC}/posts")).json()["data"]
    assert [p["slug"] for p in posts] == [p["slug"] for p in store_content.SAMPLE_POSTS]
    equipment = (await client.get(f"{PUBLIC}/equipment")).json()["data"]
    assert len(equipment["products"]) == 8
    assert [b["origin"] for b in equipment["brands"]] == ["indian", "international"]

    tool = await db_session.scalar(select(StoreToolPage).where(StoreToolPage.slug == "posture"))
    tool.summary = "Edited in the Control Center"
    renamed = await db_session.scalar(select(StoreToolPage).where(StoreToolPage.slug == "crm"))
    renamed.slug = renamed.name = "clinic-crm"
    await db_session.flush()
    assert await load(db_session, with_samples=True) == []
    assert await _counts(db_session) == before
    await db_session.refresh(tool)
    assert tool.summary == "Edited in the Control Center"


async def test_dry_run_is_the_default_and_writes_nothing(sessionmaker, setup_db):
    async with sessionmaker() as db:
        before = await _counts(db)
    done = subprocess.run(
        [sys.executable, "-m", "app.scripts.load_store_content", "--staging", "--with-samples"],
        cwd=BACKEND_DIR, env=dict(os.environ), capture_output=True, text=True,
    )
    assert done.returncode == 0, done.stderr
    assert "27 new row(s). Dry run: nothing written." in done.stdout
    async with sessionmaker() as db:
        assert await _counts(db) == before


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--staging"],
        ["--production"],
        ["--production", "--confirm-db", "postgres.other@db.example.com/postgres"],
        ["--staging", "--production", "--confirm-db", "postgres.twijgohkslvkeqeyntkm@pooler.example.com/postgres"],
    ],
)
async def test_production_is_refused_without_the_exact_confirm(args):
    code = (
        "import sys\n"
        "from app.scripts import load_store_content as m\n"
        "try:\n"
        "    m.main(sys.argv[1:])\n"
        "finally:\n"
        "    print('engine loaded:', 'app.core.database' in sys.modules)\n"
    )
    env = {
        **os.environ,
        "DATABASE_URL": "postgresql+asyncpg://postgres.twijgohkslvkeqeyntkm:pw@pooler.example.com/postgres",
    }
    done = subprocess.run(
        [sys.executable, "-c", code, *args, "--apply"], cwd=BACKEND_DIR, env=env, capture_output=True, text=True
    )
    assert done.returncode == 2, done.stderr
    assert "REFUSED" in done.stderr and "pw@" not in done.stderr
    assert "engine loaded: False" in done.stdout
