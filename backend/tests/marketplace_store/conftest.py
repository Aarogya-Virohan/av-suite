from __future__ import annotations

import uuid

import pytest

from app.core.platform_security import create_platform_access_token
from app.models.marketplace_store import (
    ContentPost,
    StoreBrand,
    StoreCategory,
    StoreProduct,
    StoreSiteItem,
    StoreToolPage,
)
from app.models.platform import PlatformOperator
from app.services.product_entitlements import ensure_canonical_products

PUBLIC = "/api/v1/marketplace/public/store"
PLATFORM = "/api/v1/platform/store"


def slug(prefix: str = "s") -> str:
    return f"{prefix}-{uuid.uuid4().hex}"


async def _operator_headers(db_session, role: str) -> dict[str, str]:
    row = PlatformOperator(
        email=f"store-{uuid.uuid4()}@example.com", password_hash="x", name="Store Operator",
        role=role, is_active=True, mfa_enabled=True, mfa_secret="encrypted-test-secret",
    )
    db_session.add(row)
    await db_session.flush()
    return {"Authorization": f"Bearer {create_platform_access_token(row)}", "X-Operator-Id": str(row.id)}


@pytest.fixture
async def owner(client, db_session):
    return await _operator_headers(db_session, "owner")


@pytest.fixture
async def support(client, db_session):
    return await _operator_headers(db_session, "support")


@pytest.fixture
async def make(db_session):
    """Add one row of a store table straight to the test transaction."""
    await ensure_canonical_products(db_session)
    await db_session.flush()

    async def _make(kind: str, /, **values):
        if kind == "product" and "category_id" not in values:
            values["category_id"] = (await _make("category")).id
        model, defaults = {
            "tool": (StoreToolPage, dict(slug=slug(), name="T", tool_group="clinical", summary="s")),
            "category": (StoreCategory, dict(slug=slug(), name="C")),
            "brand": (StoreBrand, dict(slug=slug(), name="B")),
            "product": (StoreProduct, dict(slug=slug(), name="P", is_published=True)),
            "post": (ContentPost, dict(slug=slug(), kind="article", title="A", summary="s", topic="t")),
            "site": (StoreSiteItem, dict(kind="banner", title=slug(), is_active=True)),
        }[kind]
        row = model(**{**defaults, **values})
        db_session.add(row)
        await db_session.flush()
        return row

    return _make
