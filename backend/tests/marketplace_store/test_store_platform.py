"""Control Center store API (/platform/store): access, checks, audit."""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import select

from app.models.marketplace_store import ContentPost, NewsletterSignup, StoreProduct
from app.models.platform import PlatformAuditLog
from app.services.marketplace_store.platform import NEVER_LIVE

from .conftest import PLATFORM, slug

pytestmark = pytest.mark.asyncio
ID = "00000000-0000-0000-0000-000000000001"
READS = [
    "/tools", "/categories", "/brands", "/products", f"/products/{ID}", "/posts", f"/posts/{ID}",
    "/site-items", "/newsletter",
]
WRITES = [
    ("PATCH", f"/tools/{ID}"), ("POST", "/categories"), ("PATCH", f"/categories/{ID}"), ("POST", "/brands"),
    ("PATCH", f"/brands/{ID}"), ("POST", "/products"), ("PATCH", f"/products/{ID}"), ("POST", "/posts"),
    ("PATCH", f"/posts/{ID}"), ("DELETE", f"/posts/{ID}"), ("POST", "/site-items"), ("PATCH", f"/site-items/{ID}"),
    ("DELETE", f"/site-items/{ID}"), ("POST", "/images"),
]


async def _call(client, headers, method, path, body=None, status=200):
    res = await client.request(method, PLATFORM + path, headers=headers, json=body)
    assert res.status_code == status, res.text
    return res.json()["data"] if status == 200 else res.json()["meta"]["error"]


async def _audits(db_session, target_id):
    await db_session.flush()
    rows = await db_session.scalars(
        select(PlatformAuditLog).where(PlatformAuditLog.target_id == str(target_id)).order_by(PlatformAuditLog.created_at)
    )
    return rows.all()


def _post(**values):
    return {"kind": "article", "slug": slug(), "title": "T", "summary": "s", "topic": "x", **values}


# --- access -----------------------------------------------------------------------------


async def test_support_reads_but_gets_403_on_every_write(client, support):
    for path in READS:
        expected = 404 if ID in path else 200
        assert (await client.get(PLATFORM + path, headers=support)).status_code == expected, path
    for method, path in WRITES:
        res = await client.request(method, PLATFORM + path, headers=support, json={})
        assert res.status_code == 403, (method, path)


async def test_clinic_token_and_no_token_get_401(client, auth_headers):
    for method, path in [("GET", p) for p in READS] + WRITES:
        assert (await client.request(method, PLATFORM + path, headers=auth_headers)).status_code == 401, path
        assert (await client.request(method, PLATFORM + path)).status_code == 401, path


async def test_unknown_ids_are_404(client, owner):
    for method, path in WRITES:
        if ID in path:
            await _call(client, owner, method, path, {} if method == "PATCH" else None, 404)


# --- checks against the stored row ----------------------------------------------------------


async def test_slug_clash_is_409_everywhere(client, owner, make):
    category = await make("category")
    taken = {k: (await make(k)).slug for k in ("tool", "category", "brand", "product", "post")}
    create = {
        "category": ("/categories", {"name": "C"}),
        "brand": ("/brands", {"name": "B"}),
        "product": ("/products", {"name": "P", "category_id": str(category.id)}),
        "post": ("/posts", _post()),
    }
    paths = {k: v[0] for k, v in create.items()} | {"tool": "/tools"}
    for kind, (path, body) in create.items():
        error = await _call(client, owner, "POST", path, {**body, "slug": taken[kind]}, 409)
        assert error["message"] == "Slug already in use"
    for kind, path in paths.items():
        other = await make(kind)
        error = await _call(client, owner, "PATCH", f"{path}/{other.id}", {"slug": taken[kind]}, 409)
        assert error["message"] == "Slug already in use"


async def test_unknown_category_or_brand_is_422(client, owner, make):
    product = await make("product")
    path = f"/products/{product.id}"
    for body in ({"category_id": ID}, {"brand_id": ID}):
        await _call(client, owner, "PATCH", path, body, 422)
        await _call(
            client, owner, "POST", "/products",
            {"slug": slug(), "name": "P", "category_id": str(product.category_id), **body}, 422,
        )
    assert (await _call(client, owner, "PATCH", path, {"brand_id": None}))["brand_id"] is None


async def test_live_tool_rules(client, owner, make):
    tool = await make("tool")
    path = f"/tools/{tool.id}"
    await _call(client, owner, "PATCH", path, {"state": "live"}, 422)
    await _call(client, owner, "PATCH", path, {"product_key": "no-such-product"}, 422)
    assert NEVER_LIVE == {"exercise-prescription", "clinical-decision-support"}
    for key in NEVER_LIVE:
        await _call(client, owner, "PATCH", path, {"state": "live", "product_key": key}, 422)
        await _call(client, owner, "PATCH", path, {"product_key": key})  # fine while it is not live
        await _call(client, owner, "PATCH", path, {"state": "live"}, 422)
    data = await _call(client, owner, "PATCH", path, {"state": "live", "product_key": "crm"})
    assert data["state"] == "live"
    await _call(client, owner, "PATCH", path, {"product_key": None}, 422)
    other = await make("tool")
    error = await _call(client, owner, "PATCH", f"/tools/{other.id}", {"product_key": "crm"}, 409)
    assert error["message"] == "Another tool already uses this product"


async def test_banner_dates_are_checked_when_only_one_is_sent(client, owner):
    body = {"kind": "banner", "title": "B", "starts_at": "2026-12-20T10:00:00+05:30"}
    item = await _call(client, owner, "POST", "/site-items", body)
    path = f"/site-items/{item['id']}"
    await _call(client, owner, "PATCH", path, {"ends_at": "2026-12-20T10:00:00+05:30"}, 422)
    await _call(client, owner, "PATCH", path, {"ends_at": "2026-12-21T10:00:00+05:30"})
    await _call(client, owner, "PATCH", path, {"starts_at": "2026-12-22T10:00:00+05:30"}, 422)
    await _call(client, owner, "PATCH", path, {"starts_at": None})


async def test_nul_character_is_422(client, owner, make):
    post = await make("post")
    await _call(client, owner, "PATCH", f"/posts/{post.id}", {"title": "a\x00b"}, 422)
    await _call(client, owner, "PATCH", f"/posts/{post.id}", {"blocks": [{"type": "text", "text": "a\x00b"}]}, 422)


# --- posts --------------------------------------------------------------------------------


async def test_publish_time_is_set_once_and_published_posts_stay(client, owner, db_session):
    post = await _call(client, owner, "POST", "/posts", _post())
    path = f"/posts/{post['id']}"
    assert post["published_at"] is None and post["created_by_operator_id"] == owner["X-Operator-Id"]
    first = (await _call(client, owner, "PATCH", path, {"status": "published"}))["published_at"]
    assert first
    await _call(client, owner, "DELETE", path, status=409)
    assert (await _call(client, owner, "PATCH", path, {"status": "draft"}))["published_at"] == first
    assert (await _call(client, owner, "PATCH", path, {"status": "published"}))["published_at"] == first
    await _call(client, owner, "PATCH", path, {"status": "draft"})
    await _call(client, owner, "DELETE", path)
    assert await db_session.get(ContentPost, uuid.UUID(post["id"])) is None
    assert (await _call(client, owner, "POST", "/posts", _post(status="published")))["published_at"]


async def test_read_minutes_come_from_the_text(client, owner):
    words = "word " * 150
    blocks = [{"type": "text", "text": words}, {"type": "list", "items": ["word " * 50]}]
    post = await _call(client, owner, "POST", "/posts", _post(read_minutes=99, blocks=blocks))
    assert post["read_minutes"] == 1  # 200 words
    path = f"/posts/{post['id']}"
    questions = [{"question": "one", "answer": "two"}]
    assert (await _call(client, owner, "PATCH", path, {"questions": questions}))["read_minutes"] == 2
    assert (await _call(client, owner, "PATCH", path, {"read_minutes": 50}))["read_minutes"] == 2
    assert (await _call(client, owner, "PATCH", path, {"blocks": [], "questions": []}))["read_minutes"] == 1


# --- audit --------------------------------------------------------------------------------


async def test_every_write_is_audited(client, owner, make, db_session):
    tool = await make("tool")
    category = await _call(client, owner, "POST", "/categories", {"name": "C", "slug": slug()})
    brand = await _call(client, owner, "POST", "/brands", {"name": "B", "slug": slug(), "country_code": "IN"})
    product = await _call(
        client, owner, "POST", "/products", {"name": "P", "slug": slug(), "category_id": category["id"]}
    )
    post = await _call(client, owner, "POST", "/posts", _post())
    item = await _call(client, owner, "POST", "/site-items", {"kind": "banner", "title": "B"})
    rename = {
        f"/tools/{tool.id}": {"name": "N"}, f"/categories/{category['id']}": {"name": "N"},
        f"/brands/{brand['id']}": {"name": "N"}, f"/products/{product['id']}": {"name": "N"},
        f"/posts/{post['id']}": {"title": "N"}, f"/site-items/{item['id']}": {"title": "N"},
    }
    for path, body in rename.items():
        await _call(client, owner, "PATCH", path, body)
        await _call(client, owner, "PATCH", path, body)  # nothing changes: no second row
    await _call(client, owner, "DELETE", f"/posts/{post['id']}")
    await _call(client, owner, "DELETE", f"/site-items/{item['id']}")

    expected = {
        str(tool.id): ("store_tool", {"updated"}),
        category["id"]: ("store_category", {"created", "updated"}),
        brand["id"]: ("store_brand", {"created", "updated"}),
        product["id"]: ("store_product", {"created", "updated"}),
        post["id"]: ("store_post", {"created", "updated", "deleted"}),
        item["id"]: ("store_site_item", {"created", "updated", "deleted"}),
    }
    for target_id, (target, verbs) in expected.items():
        rows = await _audits(db_session, target_id)
        assert sorted(r.action for r in rows) == sorted(f"{target}.{v}" for v in verbs)
        assert all(str(r.operator_id) == owner["X-Operator-Id"] and r.reason is None for r in rows)
        updated = next(r for r in rows if r.action.endswith("updated")).details
        name = "title" if target in ("store_post", "store_site_item") else "name"
        assert updated["changed"] == [name] and updated["after"] == {name: "N"}


async def test_audit_never_holds_the_article_text(client, owner, db_session):
    blocks = [{"type": "text", "text": "private-article-text"}]
    post = await _call(client, owner, "POST", "/posts", _post(blocks=blocks, summary="long-summary-text"))
    path = f"/posts/{post['id']}"
    await _call(client, owner, "PATCH", path, {"blocks": [*blocks, *blocks], "title": "New"})
    await _call(client, owner, "DELETE", path)
    rows = await _audits(db_session, post["id"])
    assert len(rows) == 3
    text = json.dumps([r.details for r in rows])
    assert "private-article-text" not in text and "long-summary-text" not in text
    updated = next(r for r in rows if r.action == "store_post.updated").details
    assert updated == {"changed": ["blocks", "title"], "before": {"title": "T"}, "after": {"title": "New"}}


async def test_a_refused_write_leaves_no_audit_and_no_change(client, owner, make, db_session):
    product = await make("product", name="Before")
    taken = await make("product")
    product_id = product.id
    await _call(client, owner, "PATCH", f"/products/{product_id}", {"name": "After", "slug": taken.slug}, 409)
    assert await _audits(db_session, product_id) == []
    stored = await db_session.scalar(select(StoreProduct.name).where(StoreProduct.id == product_id))
    assert stored == "Before"


# --- lists -----------------------------------------------------------------------------------


async def test_paths_urls_paging_and_newsletter_count(client, owner, make, db_session):
    for index in range(3):
        await make("product", sort_order=index, images=[{"path": "2026/a.webp", "alt": "a"}], is_published=False)
    res = await client.get(f"{PLATFORM}/products?page=2&page_size=2", headers=owner)
    assert res.json()["meta"] == {"total": 3, "page": 2, "page_size": 2}
    (row,) = res.json()["data"]
    assert row["images"][0]["path"] == "2026/a.webp" and row["images"][0]["url"].endswith("/marketplace/2026/a.webp")
    assert (await _call(client, owner, "GET", f"/products/{row['id']}"))["slug"] == row["slug"]
    for query in ("page=0", "page_size=101"):
        assert (await client.get(f"{PLATFORM}/posts?{query}", headers=owner)).status_code == 422

    tool = await make("tool", image_path="/store/bed.webp")
    data = await _call(client, owner, "GET", "/tools")
    assert [(t["id"], t["image_path"], t["image_url"]) for t in data] == [
        (str(tool.id), "/store/bed.webp", "/store/bed.webp")
    ]
    post = await make(
        "post", cover_image_path="2026/c.webp", blocks=[{"type": "image", "path": "2026/b.webp", "alt": "b"}]
    )
    data = await _call(client, owner, "GET", f"/posts/{post.id}")
    assert data["cover_image_url"].endswith("/2026/c.webp")
    assert data["blocks"][0]["path"] == "2026/b.webp" and data["blocks"][0]["url"].endswith("/2026/b.webp")

    for gone in (None, post.created_at):
        db_session.add(
            NewsletterSignup(
                email=f"{slug()}@example.com", consent_at=post.created_at, unsubscribe_token=slug(), unsubscribed_at=gone
            )
        )
    await db_session.flush()
    assert await _call(client, owner, "GET", "/newsletter") == {"total": 2, "active": 1}
