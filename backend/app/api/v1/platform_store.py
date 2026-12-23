"""Control Center store API (/platform/store).

Contract: docs/marketplace/API_CONTRACT.md. Schemas: app/schemas/platform_store.py.
Every write adds its audit row in the same transaction as the change.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import SessionDep, get_client_ip
from app.core.platform_rbac import require_platform_permission
from app.core.upload_limits import read_capped, reject_oversized_request
from app.models.marketplace_store import (
    ContentPost,
    StoreBrand,
    StoreCategory,
    StoreProduct,
    StoreSiteItem,
    StoreToolPage,
)
from app.models.platform import PlatformOperator
from app.schemas.envelope import ResponseEnvelope
from app.schemas.platform_store import (
    ContentPostAdminOut,
    ContentPostCreate,
    ContentPostUpdate,
    ImageUploadOut,
    NewsletterCountOut,
    StoreBrandAdminOut,
    StoreBrandCreate,
    StoreBrandUpdate,
    StoreCategoryAdminOut,
    StoreCategoryCreate,
    StoreCategoryUpdate,
    StoreProductAdminOut,
    StoreProductCreate,
    StoreProductUpdate,
    StoreSiteItemAdminOut,
    StoreSiteItemCreate,
    StoreSiteItemUpdate,
    StoreToolAdminOut,
    StoreToolUpdate,
)
from app.services.marketplace_store import images, newsletter, platform as store
from app.services.platform_audit import record_platform_audit

router = APIRouter()

Reader = Annotated[PlatformOperator, Depends(require_platform_permission("platform.store.read"))]
Manager = Annotated[PlatformOperator, Depends(require_platform_permission("platform.store.manage"))]
Page = Annotated[int, Query(ge=1, le=1_000_000)]
PageSize = Annotated[int, Query(ge=1, le=100)]

# The middle part of the audit action, and the audit target type.
TARGETS = {
    StoreToolPage: "store_tool",
    StoreCategory: "store_category",
    StoreBrand: "store_brand",
    StoreProduct: "store_product",
    ContentPost: "store_post",
    StoreSiteItem: "store_site_item",
}


def _audit(
    db: AsyncSession, request: Request, actor: PlatformOperator, target: str, verb: str, target_id: Any, details: dict
) -> None:
    record_platform_audit(
        db,
        operator_id=actor.id,
        action=f"{target}.{verb}",
        target_type=target,
        target_id=target_id,
        ip=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
        details=details,
    )


async def _list(db: AsyncSession, model: type, *order: Any) -> dict[str, Any]:
    rows = await db.scalars(select(model).order_by(*order))
    return {"data": [store.admin_out(row) for row in rows], "meta": {}}


async def _list_page(db: AsyncSession, model: type, page: int, page_size: int, *order: Any) -> dict[str, Any]:
    total = await db.scalar(select(func.count(model.id))) or 0
    rows = await db.scalars(select(model).order_by(*order).offset((page - 1) * page_size).limit(page_size))
    return {
        "data": [store.admin_out(row) for row in rows],
        "meta": {"total": total, "page": page, "page_size": page_size},
    }


async def _get(db: AsyncSession, model: type, row_id: UUID) -> dict[str, Any]:
    return {"data": store.admin_out(await store.get_row(db, model, row_id)), "meta": {}}


async def _create(
    db: AsyncSession, request: Request, actor: PlatformOperator, model: type, body: BaseModel, **extra: Any
) -> dict[str, Any]:
    row = await store.create_row(db, model, body, **extra)
    details = store.audit_details(None, store.columns(row))
    _audit(db, request, actor, TARGETS[model], "created", row.id, details)
    return {"data": store.admin_out(row), "meta": {}}


async def _update(
    db: AsyncSession, request: Request, actor: PlatformOperator, model: type, row_id: UUID, body: BaseModel
) -> dict[str, Any]:
    row, before, after = await store.update_row(db, model, row_id, body)
    if after:  # nothing was written when every sent value was already stored
        _audit(db, request, actor, TARGETS[model], "updated", row.id, store.audit_details(before, after))
    return {"data": store.admin_out(row), "meta": {}}


# --- tools -------------------------------------------------------------------------


@router.get("/tools", response_model=ResponseEnvelope[list[StoreToolAdminOut]])
async def list_tools(db: SessionDep, _: Reader):
    return await _list(db, StoreToolPage, StoreToolPage.sort_order, StoreToolPage.name)


@router.patch("/tools/{tool_id}", response_model=ResponseEnvelope[StoreToolAdminOut])
async def update_tool(tool_id: UUID, body: StoreToolUpdate, request: Request, db: SessionDep, actor: Manager):
    return await _update(db, request, actor, StoreToolPage, tool_id, body)


# --- categories and brands -----------------------------------------------------------


@router.get("/categories", response_model=ResponseEnvelope[list[StoreCategoryAdminOut]])
async def list_categories(db: SessionDep, _: Reader):
    return await _list(db, StoreCategory, StoreCategory.sort_order, StoreCategory.name)


@router.post("/categories", response_model=ResponseEnvelope[StoreCategoryAdminOut])
async def create_category(body: StoreCategoryCreate, request: Request, db: SessionDep, actor: Manager):
    return await _create(db, request, actor, StoreCategory, body)


@router.patch("/categories/{category_id}", response_model=ResponseEnvelope[StoreCategoryAdminOut])
async def update_category(
    category_id: UUID, body: StoreCategoryUpdate, request: Request, db: SessionDep, actor: Manager
):
    return await _update(db, request, actor, StoreCategory, category_id, body)


@router.get("/brands", response_model=ResponseEnvelope[list[StoreBrandAdminOut]])
async def list_brands(db: SessionDep, _: Reader):
    return await _list(db, StoreBrand, StoreBrand.sort_order, StoreBrand.name)


@router.post("/brands", response_model=ResponseEnvelope[StoreBrandAdminOut])
async def create_brand(body: StoreBrandCreate, request: Request, db: SessionDep, actor: Manager):
    return await _create(db, request, actor, StoreBrand, body)


@router.patch("/brands/{brand_id}", response_model=ResponseEnvelope[StoreBrandAdminOut])
async def update_brand(brand_id: UUID, body: StoreBrandUpdate, request: Request, db: SessionDep, actor: Manager):
    return await _update(db, request, actor, StoreBrand, brand_id, body)


# --- equipment -----------------------------------------------------------------------


@router.get("/products", response_model=ResponseEnvelope[list[StoreProductAdminOut]])
async def list_products(db: SessionDep, _: Reader, page: Page = 1, page_size: PageSize = 20):
    return await _list_page(
        db, StoreProduct, page, page_size, StoreProduct.sort_order, StoreProduct.name, StoreProduct.id
    )


@router.post("/products", response_model=ResponseEnvelope[StoreProductAdminOut])
async def create_product(body: StoreProductCreate, request: Request, db: SessionDep, actor: Manager):
    return await _create(db, request, actor, StoreProduct, body)


@router.get("/products/{product_id}", response_model=ResponseEnvelope[StoreProductAdminOut])
async def get_product(product_id: UUID, db: SessionDep, _: Reader):
    return await _get(db, StoreProduct, product_id)


@router.patch("/products/{product_id}", response_model=ResponseEnvelope[StoreProductAdminOut])
async def update_product(
    product_id: UUID, body: StoreProductUpdate, request: Request, db: SessionDep, actor: Manager
):
    return await _update(db, request, actor, StoreProduct, product_id, body)


# --- articles and newsletter issues ---------------------------------------------------


@router.get("/posts", response_model=ResponseEnvelope[list[ContentPostAdminOut]])
async def list_posts(db: SessionDep, _: Reader, page: Page = 1, page_size: PageSize = 20):
    return await _list_page(db, ContentPost, page, page_size, ContentPost.created_at.desc(), ContentPost.id)


@router.post("/posts", response_model=ResponseEnvelope[ContentPostAdminOut])
async def create_post(body: ContentPostCreate, request: Request, db: SessionDep, actor: Manager):
    return await _create(db, request, actor, ContentPost, body, created_by_operator_id=actor.id)


@router.get("/posts/{post_id}", response_model=ResponseEnvelope[ContentPostAdminOut])
async def get_post(post_id: UUID, db: SessionDep, _: Reader):
    return await _get(db, ContentPost, post_id)


@router.patch("/posts/{post_id}", response_model=ResponseEnvelope[ContentPostAdminOut])
async def update_post(post_id: UUID, body: ContentPostUpdate, request: Request, db: SessionDep, actor: Manager):
    return await _update(db, request, actor, ContentPost, post_id, body)


@router.delete("/posts/{post_id}", response_model=ResponseEnvelope[None])
async def delete_post(post_id: UUID, request: Request, db: SessionDep, actor: Manager):
    old = await store.delete_post(db, post_id)
    _audit(db, request, actor, TARGETS[ContentPost], "deleted", post_id, store.audit_details(old, None))
    return {"data": None, "meta": {}}


# --- site items ------------------------------------------------------------------------


@router.get("/site-items", response_model=ResponseEnvelope[list[StoreSiteItemAdminOut]])
async def list_site_items(db: SessionDep, _: Reader):
    return await _list(
        db, StoreSiteItem, StoreSiteItem.kind, StoreSiteItem.sort_order, StoreSiteItem.created_at, StoreSiteItem.id
    )


@router.post("/site-items", response_model=ResponseEnvelope[StoreSiteItemAdminOut])
async def create_site_item(body: StoreSiteItemCreate, request: Request, db: SessionDep, actor: Manager):
    return await _create(db, request, actor, StoreSiteItem, body)


@router.patch("/site-items/{item_id}", response_model=ResponseEnvelope[StoreSiteItemAdminOut])
async def update_site_item(
    item_id: UUID, body: StoreSiteItemUpdate, request: Request, db: SessionDep, actor: Manager
):
    return await _update(db, request, actor, StoreSiteItem, item_id, body)


@router.delete("/site-items/{item_id}", response_model=ResponseEnvelope[None])
async def delete_site_item(item_id: UUID, request: Request, db: SessionDep, actor: Manager):
    old = await store.delete_site_item(db, item_id)
    _audit(db, request, actor, TARGETS[StoreSiteItem], "deleted", item_id, store.audit_details(old, None))
    return {"data": None, "meta": {}}


# --- images and newsletter ---------------------------------------------------------------


@router.post("/images", response_model=ResponseEnvelope[ImageUploadOut])
async def upload_image(request: Request, db: SessionDep, actor: Manager, file: UploadFile = File(...)):
    reject_oversized_request(request, images.MAX_IMAGE_BYTES, "The picture")
    raw = await read_capped(file, images.MAX_IMAGE_BYTES, "The picture")
    saved = await images.save_image(raw)
    _audit(db, request, actor, "store_image", "uploaded", saved["path"], {"changed": ["path"]})
    return {"data": saved, "meta": {}}


@router.get("/newsletter", response_model=ResponseEnvelope[NewsletterCountOut])
async def newsletter_counts(db: SessionDep, _: Reader):
    """Numbers only: the addresses are never shown here."""
    return {"data": await newsletter.counts(db), "meta": {}}
