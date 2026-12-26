"""Buying and renewing AV Suite (roadmap 4.2).

Public routes and the webhook have their own narrow prefixes in clinic_gate.py.
Clinic routes are for the clinic admin, with no product gate, so a clinic whose
plan has ended can still renew. The clinic always comes from the token.
"""

from __future__ import annotations

import math
from datetime import timedelta
from typing import Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from fastapi.responses import JSONResponse

from app.core.client_ip import trusted_client_ip
from app.core.dependencies import AuthenticatedContextDep, SessionDep, require_roles
from app.enums.user import UserRole
from app.exceptions import BaseAppException
from app.schemas.envelope import ResponseEnvelope
from app.schemas.subscriptions import (
    CartQuote,
    ClinicCheckoutBody,
    ConfirmBody,
    NewClinicCheckoutBody,
    PublicPlan,
    QuoteBody,
    ToolPrice,
)
from app.services.platform_rate_limit import consume_limits
from app.services.subscriptions import cart, checkout, plans, webhooks
from app.services.subscriptions.settings import require_config

# Every route answers 503 PAYMENTS_NOT_AVAILABLE while payments are off.
router = APIRouter(dependencies=[Depends(require_config)])

WINDOW = timedelta(minutes=15)
LIMIT_PLANS_IP = 120
LIMIT_PRICES_IP = 120
LIMIT_QUOTE_IP = 120
LIMIT_CHECKOUT_IP = 10
LIMIT_CHECKOUT_EMAIL = 5
LIMIT_CONFIRM_IP = 30
LIMIT_STATUS_IP = 120
LIMIT_SEND_LOGIN_IP = 10
LIMIT_SEND_LOGIN_CHECKOUT = 3
LIMIT_CLINIC = 20


async def _limit(*keys: tuple[str, str, int]) -> None:
    result = await consume_limits([(scope, value, limit, WINDOW) for scope, value, limit in keys])
    if not result.allowed:
        raise BaseAppException(
            "Too many attempts. Please wait a few minutes and try again.",
            "RATE_LIMITED",
            429,
            {"retry_after": max(1, math.ceil(result.retry_after))},
        )


@router.get("/public/plans", response_model=ResponseEnvelope[list[PublicPlan]])
async def public_plans(request: Request, db: SessionDep):
    await _limit(("sub-plans-ip", trusted_client_ip(request), LIMIT_PLANS_IP))
    out = []
    for plan in await plans.sellable_plans(db):
        out.append(
            PublicPlan(
                id=plan.id,
                slug=plan.slug,
                name=plan.name,
                billing_period=plan.billing_period,
                billing_interval=plan.billing_interval,
                price_paise=plan.price_paise,
                gst_rate=float(plan.gst_rate),
                total_paise=plan.total_paise,
                currency=plan.currency,
                tools=await plans.tools_of(db, list(plan.product_ids)),
            )
        )
    return {"data": out, "meta": {}}


@router.get("/public/tool-prices", response_model=ResponseEnvelope[list[ToolPrice]])
async def public_tool_prices(request: Request, db: SessionDep):
    await _limit(("sub-prices-ip", trusted_client_ip(request), LIMIT_PRICES_IP))
    return {"data": await cart.price_list(db), "meta": {}}


@router.post("/public/quote", response_model=ResponseEnvelope[CartQuote])
async def public_quote(body: QuoteBody, request: Request, db: SessionDep):
    await _limit(("sub-quote-ip", trusted_client_ip(request), LIMIT_QUOTE_IP))
    quote = await cart.price_cart(db, body.tools, body.billing_period)
    return {"data": quote.view(), "meta": {}}


@router.post("/public/checkout", response_model=ResponseEnvelope[dict[str, Any]], status_code=201)
async def public_checkout(body: NewClinicCheckoutBody, request: Request):
    await _limit(
        ("sub-checkout-ip", trusted_client_ip(request), LIMIT_CHECKOUT_IP),
        ("sub-checkout-email", str(body.email).strip().lower(), LIMIT_CHECKOUT_EMAIL),
    )
    return {"data": await checkout.start_new_clinic(body), "meta": {}}


@router.post(
    "/public/checkout/{checkout_id}/confirm", response_model=ResponseEnvelope[dict[str, Any]]
)
async def public_confirm(checkout_id: UUID, body: ConfirmBody, request: Request):
    await _limit(("sub-confirm-ip", trusted_client_ip(request), LIMIT_CONFIRM_IP))
    data = await checkout.confirm(
        checkout_id, payment_id=body.razorpay_payment_id, signature=body.razorpay_signature
    )
    return {"data": data, "meta": {}}


@router.get("/public/checkout/{checkout_id}", response_model=ResponseEnvelope[dict[str, Any]])
async def public_status(checkout_id: UUID, request: Request):
    await _limit(("sub-status-ip", trusted_client_ip(request), LIMIT_STATUS_IP))
    return {"data": await checkout.status(checkout_id), "meta": {}}


@router.post(
    "/public/checkout/{checkout_id}/send-login", response_model=ResponseEnvelope[dict[str, Any]]
)
async def public_send_login(checkout_id: UUID, request: Request):
    await _limit(
        ("sub-send-login-ip", trusted_client_ip(request), LIMIT_SEND_LOGIN_IP),
        ("sub-send-login-checkout", str(checkout_id), LIMIT_SEND_LOGIN_CHECKOUT),
    )
    return {"data": await checkout.send_login(checkout_id), "meta": {}}


@router.post("/webhooks/razorpay")
async def razorpay_webhook(request: Request, background: BackgroundTasks):
    config = require_config()
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > webhooks.MAX_BODY_BYTES:
            return JSONResponse(status_code=413, content={"received": False})
    raw = bytes(body)
    if not webhooks.signature_ok(
        raw, request.headers.get("x-razorpay-signature"), config.webhook_secret
    ):
        return JSONResponse(status_code=400, content={"received": False})
    event = webhooks.parse(raw)
    if event is None:
        return JSONResponse(status_code=400, content={"received": False})
    event_pk = await webhooks.store(raw, event, request.headers.get("x-razorpay-event-id"))
    if event_pk is not None:
        background.add_task(webhooks.process_delivery, event_pk)
    return {"received": True}


# --- clinic admin ------------------------------------------------------------

admin_only = [Depends(require_roles(UserRole.ADMIN))]


async def _identity(ctx, db) -> tuple[UUID, UUID]:
    """Read the ids, then give the request's connection back to the pool: the
    services below open their own and call Razorpay."""
    ids = ctx.clinic.id, ctx.user.id
    await db.commit()
    return ids


@router.get("/mine", response_model=ResponseEnvelope[dict[str, Any]], dependencies=admin_only)
async def my_subscriptions(ctx: AuthenticatedContextDep, db: SessionDep):
    clinic_id, _ = await _identity(ctx, db)
    return {"data": await checkout.mine(clinic_id), "meta": {}}


@router.post(
    "/checkout",
    response_model=ResponseEnvelope[dict[str, Any]],
    status_code=201,
    dependencies=admin_only,
)
async def clinic_checkout(
    body: ClinicCheckoutBody, request: Request, ctx: AuthenticatedContextDep, db: SessionDep
):
    clinic_id, user_id = await _identity(ctx, db)
    await _limit(("sub-checkout-clinic", str(clinic_id), LIMIT_CLINIC))
    return {"data": await checkout.start_for_clinic(clinic_id, user_id, body), "meta": {}}


@router.post(
    "/checkout/{checkout_id}/confirm",
    response_model=ResponseEnvelope[dict[str, Any]],
    dependencies=admin_only,
)
async def clinic_confirm(
    checkout_id: UUID, body: ConfirmBody, ctx: AuthenticatedContextDep, db: SessionDep
):
    clinic_id, _ = await _identity(ctx, db)
    await _limit(("sub-confirm-clinic", str(clinic_id), LIMIT_CLINIC))
    data = await checkout.confirm(
        checkout_id,
        payment_id=body.razorpay_payment_id,
        signature=body.razorpay_signature,
        clinic_id=clinic_id,
    )
    return {"data": data, "meta": {}}


@router.post(
    "/{subscription_id}/cancel",
    response_model=ResponseEnvelope[dict[str, Any]],
    dependencies=admin_only,
)
async def cancel_subscription(
    subscription_id: UUID, ctx: AuthenticatedContextDep, db: SessionDep
):
    clinic_id, user_id = await _identity(ctx, db)
    await _limit(("sub-cancel-clinic", str(clinic_id), LIMIT_CLINIC))
    return {"data": await checkout.cancel(clinic_id, user_id, subscription_id), "meta": {}}


@router.get(
    "/{subscription_id}/payment-link",
    response_model=ResponseEnvelope[dict[str, Any]],
    dependencies=admin_only,
)
async def payment_link(
    subscription_id: UUID, response: Response, ctx: AuthenticatedContextDep, db: SessionDep
):
    clinic_id, _ = await _identity(ctx, db)
    await _limit(("sub-payment-link-clinic", str(clinic_id), LIMIT_CLINIC))
    response.headers["Cache-Control"] = "no-store"
    return {"data": await checkout.payment_link(clinic_id, subscription_id), "meta": {}}
