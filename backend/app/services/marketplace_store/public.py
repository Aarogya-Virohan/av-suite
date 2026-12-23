"""What a visitor without a login may read. Only published and active rows."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.exceptions import BaseAppException
from app.models.marketplace_store import (
    ContentPost,
    StoreBrand,
    StoreCategory,
    StoreProduct,
    StoreSiteItem,
    StoreToolPage,
)
from app.schemas.marketplace_store import SLUG_PATTERN
from app.services.marketplace_store.content import public_blocks, public_image


def _not_found() -> BaseAppException:
    return BaseAppException("Not found", "NOT_FOUND", 404)


def _check_slug(slug: str) -> None:
    # A value that can never be a slug (for example with a NUL character, which
    # Postgres refuses) must not reach the database.
    if not re.fullmatch(SLUG_PATTERN, slug):
        raise _not_found()


async def list_tools(db: AsyncSession) -> list[dict[str, Any]]:
    rows = await db.scalars(
        select(StoreToolPage)
        .where(StoreToolPage.state.in_(("live", "coming_soon")))
        .order_by(StoreToolPage.sort_order, StoreToolPage.name)
    )
    return [
        {
            "slug": t.slug,
            "product_key": t.product_key,
            "name": t.name,
            "group": t.tool_group,
            "verb": t.verb,
            "summary": t.summary,
            "outcomes": t.outcomes,
            "image": public_image(t.image_path, t.name),
            "dark": t.is_dark,
            "state": t.state,
            "seo_title": t.seo_title,
            "seo_description": t.seo_description,
        }
        for t in rows
    ]


def _products():
    """Published products of an active category, with the brand only when it is active."""
    return (
        select(StoreProduct, StoreCategory.slug, StoreBrand.slug)
        .join(StoreCategory, StoreCategory.id == StoreProduct.category_id)
        .outerjoin(
            StoreBrand, and_(StoreBrand.id == StoreProduct.brand_id, StoreBrand.is_active.is_(True))
        )
        .where(StoreProduct.is_published.is_(True), StoreCategory.is_active.is_(True))
    )


def _product(p: StoreProduct, category: str, brand: str | None) -> dict[str, Any]:
    first = p.images[0] if p.images else {}
    return {
        "slug": p.slug,
        "name": p.name,
        "category": category,
        "brand": brand,
        "summary": p.summary,
        "image": public_image(first.get("path"), first.get("alt")),
        "price_paise": p.price_paise,
        "gst_rate": p.gst_rate,
        "total_paise": p.total_paise,
        "currency": p.currency,
        "stock_state": p.stock_state,
        "can_order": False,  # until ordering exists
    }


async def get_equipment(db: AsyncSession) -> dict[str, Any]:
    categories = await db.scalars(
        select(StoreCategory)
        .where(StoreCategory.is_active.is_(True))
        .order_by(StoreCategory.sort_order, StoreCategory.name)
    )
    brands = await db.scalars(
        select(StoreBrand)
        .where(StoreBrand.is_active.is_(True))
        .order_by(StoreBrand.sort_order, StoreBrand.name)
    )
    products = await db.execute(_products().order_by(StoreProduct.sort_order, StoreProduct.name))
    return {
        "categories": [{"slug": c.slug, "name": c.name} for c in categories],
        "brands": [
            {
                "slug": b.slug,
                "name": b.name,
                "origin": None
                if not b.country_code
                else ("indian" if b.country_code == "IN" else "international"),
            }
            for b in brands
        ],
        "products": [_product(*row) for row in products],
    }


async def get_product(db: AsyncSession, slug: str) -> dict[str, Any]:
    _check_slug(slug)
    row = (await db.execute(_products().where(StoreProduct.slug == slug))).first()
    if row is None:
        raise _not_found()
    p = row[0]
    return {
        **_product(*row),
        "description": p.description,
        "images": [public_image(i["path"], i.get("alt")) for i in p.images],
        "specs": p.specs,
        "seo_title": p.seo_title,
        "seo_description": p.seo_description,
    }


def _post(p: ContentPost) -> dict[str, Any]:
    return {
        "slug": p.slug,
        "kind": p.kind,
        "title": p.title,
        "summary": p.summary,
        "topic": p.topic,
        "reader": p.reader,
        "author_name": p.author_name,
        "minutes": p.read_minutes,
        "image": public_image(p.cover_image_path, p.cover_alt),
        "published_at": p.published_at,
    }


async def list_posts(db: AsyncSession, kind: str | None) -> list[dict[str, Any]]:
    query = select(ContentPost).where(ContentPost.status == "published")
    if kind:
        query = query.where(ContentPost.kind == kind)
    rows = await db.scalars(query.order_by(ContentPost.published_at.desc(), ContentPost.id))
    return [_post(p) for p in rows]


async def get_post(db: AsyncSession, slug: str) -> dict[str, Any]:
    _check_slug(slug)
    p = await db.scalar(
        select(ContentPost).where(ContentPost.slug == slug, ContentPost.status == "published")
    )
    if p is None:
        raise _not_found()
    return {
        **_post(p),
        "blocks": public_blocks(p.blocks),
        "questions": p.questions,
        "seo_title": p.seo_title,
        "seo_description": p.seo_description,
    }


async def get_site_items(db: AsyncSession) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    rows = await db.scalars(
        select(StoreSiteItem)
        .where(
            StoreSiteItem.is_active.is_(True),
            or_(StoreSiteItem.starts_at.is_(None), StoreSiteItem.starts_at <= now),
            or_(StoreSiteItem.ends_at.is_(None), StoreSiteItem.ends_at > now),
        )
        .order_by(StoreSiteItem.sort_order, StoreSiteItem.created_at, StoreSiteItem.id)
    )
    answer: dict[str, Any] = {"websites": [], "banners": []}
    for item in rows:
        answer["websites" if item.kind == "website" else "banners"].append(
            {"title": item.title, "text": item.text, "url": item.url, "button_label": item.button_label}
        )
    return answer
