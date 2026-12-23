"""Load the first marketplace content (tools and website links) into the database.

Run from backend/:

    python -m app.scripts.load_store_content --staging                      # dry run
    python -m app.scripts.load_store_content --staging --apply
    python -m app.scripts.load_store_content --production --confirm-db <user@host/db> --apply

Without --apply nothing is written: the same steps run and are rolled back.
--with-samples also adds the sample equipment and articles, published.
A row that is already there is never changed, so a second run does nothing.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts.safety import guard_or_exit  # noqa: E402

# Nothing else of the app is imported here: app.core.database opens the engine,
# and the target check in main() has to run first.


async def load(db: Any, *, with_samples: bool) -> list[str]:
    """Add what is missing to the session and return one line per new row. No commit."""
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import or_, select

    from app.models.marketplace_store import (
        ContentPost,
        StoreBrand,
        StoreCategory,
        StoreProduct,
        StoreSiteItem,
        StoreToolPage,
    )
    from app.scripts import store_content as content
    from app.services.marketplace_store.content import read_minutes
    from app.services.product_entitlements import ensure_canonical_products

    added: list[str] = []

    async def add(model: type, label: str, values: dict[str, Any], *same: Any) -> None:
        # Besides the slug, "same" finds a row whose slug was edited since the last run.
        if await db.scalar(select(model.id).where(or_(model.slug == values["slug"], *same)).limit(1)):
            return
        db.add(model(**values))
        await db.flush()
        added.append(f"{label}: {values['slug']}")

    await ensure_canonical_products(db)
    await db.flush()

    for tool in content.TOOLS:
        same = [StoreToolPage.name == tool["name"]]
        if tool["product_key"]:
            same.append(StoreToolPage.product_key == tool["product_key"])
        await add(StoreToolPage, "tool", tool, *same)

    # Links have no slug, so they are only added while there is no website link at all.
    if not await db.scalar(select(StoreSiteItem.id).where(StoreSiteItem.kind == "website").limit(1)):
        for site in content.WEBSITES:
            db.add(StoreSiteItem(**site))
            added.append(f"website: {site['title']}")
        await db.flush()

    if with_samples:
        for category in content.SAMPLE_CATEGORIES:
            await add(StoreCategory, "category", category)
        for brand in content.SAMPLE_BRANDS:
            await add(StoreBrand, "brand", brand)
        categories = dict((await db.execute(select(StoreCategory.slug, StoreCategory.id))).all())
        brands = dict((await db.execute(select(StoreBrand.slug, StoreBrand.id))).all())
        for item in content.SAMPLE_PRODUCTS:
            values = {k: v for k, v in item.items() if k not in ("category", "brand")}
            values |= {
                "category_id": categories[item["category"]],
                "brand_id": brands[item["brand"]],
                "is_published": True,
            }
            await add(StoreProduct, "equipment", values)
        now = datetime.now(timezone.utc)
        for position, post in enumerate(content.SAMPLE_POSTS):
            values = {
                **post,
                "read_minutes": read_minutes(post["blocks"], post["questions"]),
                "status": "published",
                "published_at": now - timedelta(minutes=position),  # keeps the order of the list
            }
            await add(ContentPost, "post", values)
    return added


async def run(*, apply: bool, with_samples: bool) -> list[str]:
    from app.core.database import AsyncSessionLocal, engine

    try:
        async with AsyncSessionLocal() as db:
            added = await load(db, with_samples=with_samples)
            if apply:
                await db.commit()
            else:
                await db.rollback()
            return added
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--staging", action="store_true", help="confirms a staging or local database")
    parser.add_argument("--production", action="store_true", help="needs --confirm-db with the exact target")
    parser.add_argument("--confirm-db", default="", help="user@host/db of the production database")
    parser.add_argument("--apply", action="store_true", help="write the rows (default: dry run)")
    parser.add_argument("--with-samples", action="store_true", help="also add sample equipment and articles")
    args = parser.parse_args(argv)

    target = guard_or_exit(
        staging_flag=args.staging,
        production_confirm=(args.confirm_db if args.production else None),
    )
    print(f"target database: {target.fingerprint}" + ("  [PRODUCTION]" if args.production else ""))

    added = asyncio.run(run(apply=args.apply, with_samples=args.with_samples))
    for line in added:
        print(f"  + {line}")
    print(f"{len(added)} new row(s). " + ("Saved." if args.apply else "Dry run: nothing written."))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
