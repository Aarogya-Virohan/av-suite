"""Public store API (/marketplace/public/store). No login.

Contract: docs/marketplace/API_CONTRACT.md. Schemas: app/schemas/marketplace_store.py.
"""

from __future__ import annotations

import math
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.core.client_ip import trusted_client_ip
from app.core.dependencies import SessionDep
from app.schemas.envelope import ResponseEnvelope
from app.schemas.marketplace_store import (
    NewsletterSignupIn,
    NewsletterUnsubscribeIn,
    PostKind,
    StoreEquipmentOut,
    StorePostDetailOut,
    StorePostOut,
    StoreProductDetailOut,
    StoreSiteItemsOut,
    StoreToolOut,
)
from app.services.marketplace_store import newsletter, public
from app.services.platform_rate_limit import consume_limits

router = APIRouter()

READ_LIMIT = 600
READ_WINDOW = timedelta(minutes=5)
SIGNUP_IP_LIMIT = 10
SIGNUP_EMAIL_LIMIT = 5
UNSUBSCRIBE_IP_LIMIT = 20
NEWSLETTER_WINDOW = timedelta(minutes=15)


async def _limit(*keys: tuple[str, str, int, timedelta]) -> None:
    result = await consume_limits(keys)
    if not result.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "RATE_LIMITED",
                "message": "Too many requests. Please wait a few minutes and try again.",
            },
            headers={"Retry-After": str(max(1, math.ceil(result.retry_after)))},
        )


def _public_read(name: str):
    """Every GET has its own counter per IP, and may be cached for five minutes."""

    async def dependency(request: Request, response: Response) -> None:
        await _limit((f"store-{name}-ip", trusted_client_ip(request), READ_LIMIT, READ_WINDOW))
        response.headers["Cache-Control"] = "public, max-age=300"

    return Depends(dependency)


@router.get("/tools", response_model=ResponseEnvelope[list[StoreToolOut]], dependencies=[_public_read("tools")])
async def get_tools(db: SessionDep):
    return {"data": await public.list_tools(db)}


@router.get(
    "/equipment", response_model=ResponseEnvelope[StoreEquipmentOut], dependencies=[_public_read("equipment")]
)
async def get_equipment(db: SessionDep):
    return {"data": await public.get_equipment(db)}


@router.get(
    "/equipment/{slug}",
    response_model=ResponseEnvelope[StoreProductDetailOut],
    dependencies=[_public_read("equipment-item")],
)
async def get_equipment_item(slug: str, db: SessionDep):
    return {"data": await public.get_product(db, slug)}


@router.get("/posts", response_model=ResponseEnvelope[list[StorePostOut]], dependencies=[_public_read("posts")])
async def get_posts(db: SessionDep, kind: PostKind | None = None):
    return {"data": await public.list_posts(db, kind)}


@router.get(
    "/posts/{slug}",
    response_model=ResponseEnvelope[StorePostDetailOut],
    dependencies=[_public_read("post")],
)
async def get_post(slug: str, db: SessionDep):
    return {"data": await public.get_post(db, slug)}


@router.get(
    "/site-items", response_model=ResponseEnvelope[StoreSiteItemsOut], dependencies=[_public_read("site-items")]
)
async def get_site_items(db: SessionDep):
    return {"data": await public.get_site_items(db)}


@router.post("/newsletter", response_model=ResponseEnvelope[None])
async def newsletter_sign_up(body: NewsletterSignupIn, request: Request, db: SessionDep):
    """The answer is the same for a new, an active and an unsubscribed email."""
    await _limit(
        ("store-newsletter-ip", trusted_client_ip(request), SIGNUP_IP_LIMIT, NEWSLETTER_WINDOW),
        ("store-newsletter-email", body.email, SIGNUP_EMAIL_LIMIT, NEWSLETTER_WINDOW),
    )
    await newsletter.sign_up(db, body.email)
    return {"data": None}


@router.post("/newsletter/unsubscribe", response_model=ResponseEnvelope[None])
async def newsletter_unsubscribe(body: NewsletterUnsubscribeIn, request: Request, db: SessionDep):
    """The answer is the same for a known and an unknown token."""
    await _limit(
        ("store-unsubscribe-ip", trusted_client_ip(request), UNSUBSCRIBE_IP_LIMIT, NEWSLETTER_WINDOW)
    )
    await newsletter.unsubscribe(db, body.token)
    return {"data": None}
