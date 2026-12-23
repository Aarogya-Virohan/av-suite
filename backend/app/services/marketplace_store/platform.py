"""Control Center writes: checks against the stored row, save, audit details."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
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
from app.models.product import Product
from app.services.marketplace_store.content import image_url, platform_blocks, read_minutes

# Tools that are not sold on their own (same two as the public catalog hides).
NEVER_LIVE = frozenset({"exercise-prescription", "clinical-decision-support"})
# Only the name of these is audited, never the content.
LONG_FIELDS = frozenset(
    {"summary", "description", "text", "outcomes", "images", "specs", "blocks", "questions", "seo_description"}
)
SHORT_TEXT_MAX = 255


def _error(message: str, status: int = 422) -> BaseAppException:
    code = {404: "NOT_FOUND", 409: "CONFLICT", 422: "VALIDATION_ERROR"}[status]
    return BaseAppException(message, code, status)


def columns(row: Any) -> dict[str, Any]:
    return {attr.key: getattr(row, attr.key) for attr in inspect(type(row)).column_attrs}


def admin_out(row: Any) -> dict[str, Any]:
    """The stored row as the platform answers show it: every path with its url."""
    data = columns(row)
    if isinstance(row, StoreToolPage):
        data["image_url"] = image_url(row.image_path) if row.image_path else None
    elif isinstance(row, StoreProduct):
        data["images"] = [{"alt": "", **i, "url": image_url(i["path"])} for i in row.images]
    elif isinstance(row, ContentPost):
        data["cover_image_url"] = image_url(row.cover_image_path) if row.cover_image_path else None
        data["blocks"] = platform_blocks(row.blocks)
    return data


def sent_values(body: BaseModel, *, partial: bool) -> dict[str, Any]:
    values = body.model_dump(exclude_unset=partial)
    values.pop("read_minutes", None)  # always computed here
    if _has_nul(values):
        raise _error("The text contains a character that cannot be saved.")
    return values


def _has_nul(value: Any) -> bool:
    if isinstance(value, str):
        return "\x00" in value
    if isinstance(value, dict):
        return any(_has_nul(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_nul(v) for v in value)
    return False


async def get_row(db: AsyncSession, model: type, row_id: UUID, *, lock: bool = False) -> Any:
    query = select(model).where(model.id == row_id)
    if lock:  # the checks below compare with the stored row, so nobody may change it meanwhile
        query = query.with_for_update().execution_options(populate_existing=True)
    row = await db.scalar(query)
    if row is None:
        raise _error("Not found", 404)
    return row


async def _check(db: AsyncSession, model: type, final: dict[str, Any], sent: dict[str, Any]) -> None:
    """final = the row as it will be, sent = only what the caller changed."""
    if model is StoreToolPage:
        key = final["product_key"]
        if key is not None and "product_key" in sent and await db.get(Product, key) is None:
            raise _error("This product does not exist")
        if final["state"] == "live":
            if key is None:
                raise _error("A live tool needs a product")
            if key in NEVER_LIVE:
                raise _error("This product cannot be shown as live")
    elif model is StoreProduct:
        if "category_id" in sent and await db.get(StoreCategory, final["category_id"]) is None:
            raise _error("This category does not exist")
        if sent.get("brand_id") is not None and await db.get(StoreBrand, final["brand_id"]) is None:
            raise _error("This brand does not exist")
    elif model is StoreSiteItem:
        starts, ends = final["starts_at"], final["ends_at"]
        if starts is not None and ends is not None and ends <= starts:
            raise _error("ends_at must be after starts_at")


def _clash(exc: IntegrityError) -> BaseAppException:
    """Last safety net for two operators saving at the same moment."""
    found = re.search(r'constraint "(\w+)"', str(exc.orig))
    name = found.group(1) if found else ""
    if name.endswith("_slug"):
        return _error("Slug already in use", 409)
    if name.endswith("_product_key") and name.startswith("uq_"):
        return _error("Another tool already uses this product", 409)
    return _error("These values cannot be saved together")


async def _save(db: AsyncSession, row: Any, values: dict[str, Any]) -> None:
    try:
        async with db.begin_nested():
            for name, value in values.items():
                setattr(row, name, value)
            db.add(row)
            await db.flush()
    except IntegrityError as exc:
        raise _clash(exc) from None
    await db.refresh(row)


def _post_values(final: dict[str, Any]) -> dict[str, Any]:
    values: dict[str, Any] = {"read_minutes": read_minutes(final["blocks"], final["questions"])}
    if final["status"] == "published" and final.get("published_at") is None:
        values["published_at"] = datetime.now(timezone.utc)
    return values


async def create_row(db: AsyncSession, model: type, body: BaseModel, **extra: Any) -> Any:
    values = {**sent_values(body, partial=False), **extra}
    await _check(db, model, values, values)
    if model is ContentPost:
        values.update(_post_values(values))
    row = model()
    await _save(db, row, values)
    return row


async def update_row(
    db: AsyncSession, model: type, row_id: UUID, body: BaseModel
) -> tuple[Any, dict[str, Any], dict[str, Any]]:
    """Returns the row, the old values and the new values of the changed fields."""
    row = await get_row(db, model, row_id, lock=True)
    old = columns(row)
    sent = sent_values(body, partial=True)
    final = {**old, **sent}
    await _check(db, model, final, sent)
    if model is ContentPost:
        final.update(_post_values(final))
    after = {name: value for name, value in final.items() if value != old[name]}
    if after:
        await _save(db, row, after)
    return row, {name: old[name] for name in after}, after


async def delete_post(db: AsyncSession, post_id: UUID) -> dict[str, Any]:
    row = await get_row(db, ContentPost, post_id, lock=True)
    if row.status == "published":
        raise _error("Unpublish this post before you delete it", 409)
    return await _delete(db, row)


async def delete_site_item(db: AsyncSession, item_id: UUID) -> dict[str, Any]:
    return await _delete(db, await get_row(db, StoreSiteItem, item_id, lock=True))


async def _delete(db: AsyncSession, row: Any) -> dict[str, Any]:
    old = columns(row)
    await db.delete(row)
    await db.flush()
    return old


def audit_details(before: dict[str, Any] | None, after: dict[str, Any] | None) -> dict[str, Any]:
    """Names of all changed fields; the values only when they are short."""
    names = sorted((set(before or {}) | set(after or {})) - {"id", "created_at", "updated_at"})
    short = [
        name
        for name in names
        if name not in LONG_FIELDS
        and all(
            not (isinstance(side.get(name), str) and len(side[name]) > SHORT_TEXT_MAX)
            for side in (before or {}, after or {})
        )
    ]

    def pick(side: dict[str, Any] | None) -> dict[str, Any] | None:
        return None if side is None else {name: side[name] for name in short if name in side}

    return jsonable_encoder({"changed": names, "before": pick(before), "after": pick(after)})
