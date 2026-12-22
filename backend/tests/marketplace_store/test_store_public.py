"""Public reads and the newsletter (/marketplace/public/store)."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.v1 import marketplace_store
from app.models.marketplace_store import NewsletterSignup
from app.services.marketplace_store import newsletter
from app.services.marketplace_store.content import image_url

from .conftest import PUBLIC, slug

pytestmark = pytest.mark.asyncio
NOW = datetime.now(timezone.utc)
HOUR = timedelta(hours=1)


async def _data(client, path):
    res = await client.get(PUBLIC + path)
    assert res.status_code == 200, res.text
    assert res.headers["Cache-Control"] == "public, max-age=300"
    return res.json()["data"]


async def test_tools_show_live_and_coming_soon_but_never_hidden(client, make):
    live = await make("tool", state="live", product_key="crm", image_path="/store/crmw.webp", sort_order=1)
    soon = await make("tool", state="coming_soon", sort_order=2)
    hidden = await make("tool", state="hidden")
    tools = await _data(client, "/tools")
    assert [t["slug"] for t in tools] == [live.slug, soon.slug]
    assert hidden.slug not in json.dumps(tools)
    assert tools[0]["image"]["url"] == "/store/crmw.webp" and tools[1]["image"] is None


async def test_equipment_rules(client, make):
    category, closed = await make("category"), await make("category", is_active=False)
    brand = await make("brand", country_code="IN")
    foreign, plain = await make("brand", country_code="DE"), await make("brand")
    off = await make("brand", is_active=False)
    shown = await make(
        "product", category_id=category.id, brand_id=brand.id, sort_order=1,
        images=[{"path": "2026/a b.webp", "alt": "x"}], price_paise=100, gst_rate=18, total_paise=118,
    )
    no_brand = await make("product", category_id=category.id, brand_id=off.id, sort_order=2)
    unpublished = await make("product", category_id=category.id, is_published=False)
    in_closed = await make("product", category_id=closed.id)

    data = await _data(client, "/equipment")
    assert [(p["slug"], p["brand"]) for p in data["products"]] == [(shown.slug, brand.slug), (no_brand.slug, None)]
    assert all(p["can_order"] is False for p in data["products"])
    assert data["products"][0]["image"]["url"].endswith("/storage/v1/object/public/marketplace/2026/a%20b.webp")
    assert [c["slug"] for c in data["categories"]] == [category.slug]
    assert {b["slug"]: b["origin"] for b in data["brands"]} == {
        brand.slug: "indian", foreign.slug: "international", plain.slug: None,
    }

    detail = await _data(client, f"/equipment/{shown.slug}")
    assert detail["can_order"] is False and detail["total_paise"] == 118 and len(detail["images"]) == 1
    assert (await _data(client, f"/equipment/{no_brand.slug}"))["brand"] is None
    for bad in (unpublished.slug, in_closed.slug, slug(), "Not_A_Slug", "a%00b"):
        assert (await client.get(f"{PUBLIC}/equipment/{bad}")).status_code == 404, bad


async def test_posts_are_published_only_and_newest_first(client, make):
    old = await make("post", status="published", published_at=NOW - HOUR)
    new = await make("post", status="published", published_at=NOW, kind="newsletter", blocks=[
        {"type": "text", "text": "hello"}, {"type": "image", "path": "2026/x.webp", "alt": "y"},
    ])
    # Unpublished again: it still has its first publish time.
    unpublished = await make("post", published_at=NOW)
    assert [p["slug"] for p in await _data(client, "/posts")] == [new.slug, old.slug]
    assert [p["slug"] for p in await _data(client, "/posts?kind=article")] == [old.slug]
    assert (await client.get(f"{PUBLIC}/posts?kind=other")).status_code == 422
    blocks = (await _data(client, f"/posts/{new.slug}"))["blocks"]
    assert blocks[1] == {"type": "image", "url": image_url("2026/x.webp"), "alt": "y"}
    for bad in (unpublished.slug, slug(), "a%00b"):
        assert (await client.get(f"{PUBLIC}/posts/{bad}")).status_code == 404, bad


async def test_site_items_are_active_and_inside_their_dates(client, make):
    always = await make("site", sort_order=1)
    inside = await make("site", sort_order=2, starts_at=NOW - HOUR, ends_at=NOW + HOUR)
    site = await make("site", kind="website", url="https://example.in")
    await make("site", starts_at=NOW + HOUR)
    await make("site", ends_at=NOW - HOUR)
    await make("site", is_active=False)
    data = await _data(client, "/site-items")
    assert [i["title"] for i in data["banners"]] == [always.title, inside.title]
    assert [i["title"] for i in data["websites"]] == [site.title]


async def test_public_answers_hold_nothing_private(client, make, owner, db_session):
    secret = f"{uuid.uuid4().hex}@example.com"
    db_session.add(NewsletterSignup(email=secret, consent_at=NOW, unsubscribe_token=slug()))
    operator_id = uuid.UUID(owner["X-Operator-Id"])
    category = await make("category")
    await make("tool", image_path="2026/t.webp", state="live", product_key="crm")
    product = await make("product", category_id=category.id, images=[{"path": "2026/p.webp", "alt": ""}])
    hidden = await make("product", category_id=category.id, is_published=False, name="unpublished-row")
    post = await make(
        "post", status="published", published_at=NOW, created_by_operator_id=operator_id,
        cover_image_path="2026/c.webp", blocks=[{"type": "image", "path": "2026/b.webp", "alt": ""}],
    )
    await make("post", title="unpublished-row")
    await make("site")

    def keys(value):
        if isinstance(value, dict):
            return set(value) | set().union(*map(keys, value.values()), set())
        return set().union(*map(keys, value), set()) if isinstance(value, list) else set()

    for path in ("/tools", "/equipment", f"/equipment/{product.slug}", "/posts", f"/posts/{post.slug}", "/site-items"):
        data = await _data(client, path)
        text = json.dumps(data)
        assert "@" not in text and str(operator_id) not in text and "unpublished-row" not in text
        assert hidden.slug not in text
        found = keys(data)
        assert not {k for k in found if "path" in k or "operator" in k or k in ("id", "email", "status")}, path


async def test_reads_have_their_exact_limit_and_answer_429(client, monkeypatch):
    m = marketplace_store
    assert (m.READ_LIMIT, m.READ_WINDOW) == (600, timedelta(minutes=5))
    assert (m.SIGNUP_IP_LIMIT, m.SIGNUP_EMAIL_LIMIT, m.UNSUBSCRIBE_IP_LIMIT) == (10, 5, 20)
    assert m.NEWSLETTER_WINDOW == timedelta(minutes=15)
    monkeypatch.setattr(m, "READ_LIMIT", 1)
    for path in ("/tools", "/equipment", "/equipment/none", "/posts", "/posts/none", "/site-items"):
        assert (await client.get(PUBLIC + path)).status_code in (200, 404)
        blocked = await client.get(PUBLIC + path)
        assert blocked.status_code == 429, path
        assert blocked.json()["detail"]["code"] == "RATE_LIMITED" and int(blocked.headers["retry-after"]) >= 1


# --- newsletter ----------------------------------------------------------------------


def _email() -> str:
    return f"N-{uuid.uuid4().hex}@Example.com"


async def _sign_up(client, email):
    return await client.post(f"{PUBLIC}/newsletter", json={"email": email, "consent": True})


async def _row(db_session, email):
    return await db_session.scalar(
        select(NewsletterSignup).where(NewsletterSignup.email == email.lower()).execution_options(populate_existing=True)
    )


async def test_sign_up_unsubscribe_and_sign_up_again(client, db_session):
    email = _email()
    answers = [await _sign_up(client, email)]
    row = await _row(db_session, email)
    first, token = row.consent_at, row.unsubscribe_token
    assert row.unsubscribed_at is None and len(token) >= 43

    answers.append(await _sign_up(client, email.lower()))
    assert (await _row(db_session, email)).consent_at == first

    url = f"{PUBLIC}/newsletter/unsubscribe"
    answers.append(await client.post(url, json={"token": token}))
    assert (await _row(db_session, email)).unsubscribed_at is not None
    for other in ("unknown", "a\x00b", token):
        answers.append(await client.post(url, json={"token": other}))

    answers.append(await _sign_up(client, email))
    row = await _row(db_session, email)
    assert row.unsubscribed_at is None and row.consent_at > first and row.unsubscribe_token == token
    assert {(a.status_code, a.text) for a in answers} == {(200, '{"data":null,"meta":null}')}


async def test_newsletter_limits(client):
    email = _email()
    codes = [(await _sign_up(client, email)).status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]  # per email, in any letter case
    codes = [(await _sign_up(client, _email())).status_code for _ in range(5)]
    assert codes == [200] * 4 + [429]  # per IP: 6 + 4 = 10
    url = f"{PUBLIC}/newsletter/unsubscribe"
    codes = [(await client.post(url, json={"token": "x"})).status_code for _ in range(21)]
    assert codes == [200] * 20 + [429]


async def test_two_sign_ups_at_the_same_moment(sessionmaker, setup_db):
    email = _email()

    async def one():
        async with sessionmaker() as db:
            await newsletter.sign_up(db, email)
            await asyncio.sleep(0.05)  # both are inside their transaction
            await db.commit()

    await asyncio.gather(*(one() for _ in range(5)))
    async with sessionmaker() as db:
        rows = (await db.scalars(select(NewsletterSignup).where(NewsletterSignup.email == email.lower()))).all()
        assert len(rows) == 1
        await db.execute(delete(NewsletterSignup).where(NewsletterSignup.email == email.lower()))
        await db.commit()


async def test_the_email_is_never_logged(client, db_session, monkeypatch, caplog):
    email = _email()
    caplog.set_level(logging.DEBUG)
    # DEBUG=true: SQLAlchemy prints every statement with its values.
    loud = create_async_engine(db_session.bind.url, echo=True)
    async with async_sessionmaker(loud)() as db:
        await newsletter.sign_up(db, email)
        await db.rollback()
    await loud.dispose()
    assert "INSERT INTO newsletter_signups" in caplog.text and "[removed]" in caplog.text

    real = db_session.execute

    async def broken(statement, *args, **kwargs):
        if getattr(statement, "is_insert", False):
            raise DBAPIError("INSERT", {"email": email.lower()}, Exception(email.lower()))
        return await real(statement, *args, **kwargs)

    monkeypatch.setattr(db_session, "execute", broken)
    res = await _sign_up(client, email)
    assert res.status_code == 503 and email.lower() not in res.text.lower()
    assert email.lower() not in caplog.text.lower()
