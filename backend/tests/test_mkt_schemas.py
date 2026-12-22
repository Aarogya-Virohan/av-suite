"""Marketplace contract (roadmap 1.12): schema rules, permissions, routes."""

from __future__ import annotations

import pytest
from pydantic import TypeAdapter, ValidationError

from app.api.v1 import marketplace_store, platform_store
from app.core.platform_rbac import PLATFORM_PERMISSION_REGISTRY, ROLE_PERMISSIONS
from app.schemas.marketplace_store import (
    ImagePath,
    LinkBlock,
    NewsletterSignupIn,
    NewsletterUnsubscribeIn,
    PublicBlock,
    WebUrl,
)
from app.schemas.platform_store import (
    BlockIn,
    ContentPostCreate,
    ContentPostUpdate,
    StoreCategoryCreate,
    StoreProductCreate,
    StoreProductUpdate,
    StoreSiteItemCreate,
    StoreToolUpdate,
)

url = TypeAdapter(WebUrl)
path = TypeAdapter(ImagePath)
block_in = TypeAdapter(BlockIn)
public_block = TypeAdapter(PublicBlock)

BAD_URLS = [
    "javascript:alert(1)",
    "JavaScript:alert(1)",
    " javascript:alert(1)",
    "data:text/html;base64,PHNjcmlwdD4=",
    "ftp://example.in/a",
    "//example.in/a",
    "/relative",
    "https://",
    "https://exa mple.in",
    "http://example.in\\@evil.test",
    "java\tscript:alert(1)",
]


@pytest.mark.parametrize("value", ["http://example.in", "https://example.in/a?b=1#c"])
def test_web_urls_are_accepted(value):
    assert url.validate_python(value) == value


@pytest.mark.parametrize("value", BAD_URLS)
def test_other_urls_are_rejected_everywhere(value):
    with pytest.raises(ValidationError):
        url.validate_python(value)
    with pytest.raises(ValidationError):
        LinkBlock(type="link", text="t", url=value)
    with pytest.raises(ValidationError):
        StoreSiteItemCreate(kind="website", title="t", url=value)


@pytest.mark.parametrize("value", ["/store/bed.webp", "products/ab12/bed 1.webp", "bed.webp"])
def test_image_paths_are_accepted(value):
    assert path.validate_python(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "",
        "/etc/passwd",
        "/store/",
        "/store/a/b.webp",
        "../secret.webp",
        "a/../b.webp",
        "/store/..",
        "a\\b.webp",
        "https://evil.test/a.webp",
        "javascript:alert(1)",
        "data:image/png;base64,AAAA",
        "a/%2e%2e/b.webp",
        "a//b.webp",
        "./a.webp",
        "a.webp?x=1",
        " a.webp",
        "a\n.webp",
    ],
)
def test_bad_image_paths_are_rejected(value):
    with pytest.raises(ValidationError):
        path.validate_python(value)


def test_blocks_are_a_union_on_type():
    for value in (
        {"type": "heading", "text": "a"},
        {"type": "text", "text": "a"},
        {"type": "list", "items": ["a"]},
        {"type": "note", "title": "a", "text": "b"},
        {"type": "image", "path": "a.webp", "alt": "a"},
        {"type": "link", "text": "a", "url": "https://example.in"},
    ):
        assert block_in.validate_python(value).type == value["type"]
    assert public_block.validate_python({"type": "image", "url": "/store/a.webp", "alt": ""}).url
    for bad in ({"type": "html", "text": "<b>a</b>"}, {"type": "video"}, {"text": "a"}):
        with pytest.raises(ValidationError):
            block_in.validate_python(bad)
        with pytest.raises(ValidationError):
            public_block.validate_python(bad)


def test_limits():
    post = dict(kind="article", slug="a-1", title="T", summary="s", topic="x")
    block = {"type": "text", "text": "a"}
    ContentPostCreate(**post, blocks=[block] * 100)
    for bad in (
        {"blocks": [block] * 101},
        {"blocks": [{"type": "text", "text": "a" * 5001}]},
        {"blocks": [{"type": "list", "items": ["a"] * 51}]},
        {"slug": "Not A Slug"},
        {"slug": "a--b"},
        {"slug": "a\n"},
        {"read_minutes": 0},
    ):
        with pytest.raises(ValidationError):
            ContentPostCreate(**{**post, **bad})


def test_updates_are_partial_and_strict():
    assert ContentPostUpdate().model_dump(exclude_unset=True) == {}
    assert StoreToolUpdate(verb=None).model_dump(exclude_unset=True) == {"verb": None}
    for bad in (
        lambda: StoreToolUpdate(name=None),
        lambda: StoreToolUpdate(unknown=1),
        lambda: ContentPostUpdate(blocks=None),
        lambda: ContentPostUpdate(published_at="2026-12-23T00:00:00Z"),
        lambda: StoreProductUpdate(category_id=None),
    ):
        with pytest.raises(ValidationError):
            bad()


def test_price_is_all_or_nothing():
    base = dict(slug="p", name="P", category_id="00000000-0000-0000-0000-000000000001")
    price = dict(price_paise=100, gst_rate="18", total_paise=118)
    StoreProductCreate(**base)
    StoreProductCreate(**base, **price)
    StoreProductUpdate(**price)
    StoreProductUpdate(price_paise=None, gst_rate=None, total_paise=None)
    for bad in (
        {"price_paise": 100},
        {**price, "total_paise": 99},
        {**price, "price_paise": 0},
        {**price, "gst_rate": "101"},
    ):
        with pytest.raises(ValidationError):
            StoreProductCreate(**base, **bad)
        with pytest.raises(ValidationError):
            StoreProductUpdate(**bad)


def test_site_item_window_and_category_slug():
    with pytest.raises(ValidationError):
        StoreSiteItemCreate(
            kind="banner", title="t",
            starts_at="2026-12-23T10:00:00+05:30", ends_at="2026-12-23T09:00:00+05:30",
        )
    with pytest.raises(ValidationError):
        StoreSiteItemCreate(kind="banner", title="t", starts_at="2026-12-23T10:00:00")
    with pytest.raises(ValidationError):
        StoreCategoryCreate(name="C", slug="C_1")


def test_newsletter_needs_consent():
    assert NewsletterSignupIn(email="A@Example.IN", consent=True).email == "a@example.in"
    for consent in (False, 1, "true", None):
        with pytest.raises(ValidationError):
            NewsletterSignupIn(email="a@example.in", consent=consent)
    with pytest.raises(ValidationError):
        NewsletterSignupIn(email="a@example.in")
    with pytest.raises(ValidationError):
        NewsletterSignupIn(email="not-an-email", consent=True)
    with pytest.raises(ValidationError):
        NewsletterUnsubscribeIn(token="a" * 65)


def test_support_reads_the_store_but_cannot_manage_it():
    assert {"platform.store.read", "platform.store.manage"} <= PLATFORM_PERMISSION_REGISTRY
    assert {"platform.store.read", "platform.store.manage"} <= ROLE_PERMISSIONS["owner"]
    assert "platform.store.read" in ROLE_PERMISSIONS["support"]
    assert "platform.store.manage" not in ROLE_PERMISSIONS["support"]


def test_new_prefixes_have_their_routes():
    """MKT-API filled both routers: exactly the routes of the contract, nothing else."""

    def routes(router):
        return {f"{method} {route.path}" for route in router.routes for method in route.methods}

    assert routes(marketplace_store.router) == {
        "GET /tools", "GET /equipment", "GET /equipment/{slug}", "GET /posts", "GET /posts/{slug}",
        "GET /site-items", "POST /newsletter", "POST /newsletter/unsubscribe",
    }
    assert routes(platform_store.router) == {
        "GET /tools", "PATCH /tools/{tool_id}",
        "GET /categories", "POST /categories", "PATCH /categories/{category_id}",
        "GET /brands", "POST /brands", "PATCH /brands/{brand_id}",
        "GET /products", "POST /products", "GET /products/{product_id}", "PATCH /products/{product_id}",
        "GET /posts", "POST /posts", "GET /posts/{post_id}", "PATCH /posts/{post_id}", "DELETE /posts/{post_id}",
        "GET /site-items", "POST /site-items", "PATCH /site-items/{item_id}", "DELETE /site-items/{item_id}",
        "POST /images", "GET /newsletter",
    }
