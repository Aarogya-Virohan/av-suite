"""Tool prices, quotes and checkout from a list of tools. All prices are test
values, not real prices."""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select, text

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.exceptions import BaseAppException
from app.models.clinic import Clinic
from app.models.platform import PlatformAuditLog
from app.models.product import Product
from app.models.subscription import (
    CheckoutSession,
    Subscription,
    SubscriptionInvoice,
    SubscriptionPayment,
    SubscriptionPlan,
    SubscriptionToolPrice,
)
from app.models.user import User
from app.schemas.subscriptions import NewClinicCheckoutBody
from app.scripts import load_tool_prices
from app.scripts.load_subscription_plans import LoadError as PlanLoadError
from app.scripts.load_subscription_plans import load as load_plans
from app.scripts.load_tool_prices import LoadError
from app.services.product_entitlements import ensure_canonical_products
from app.services.subscriptions import cart, checkout, plans, razorpay
from app.services.subscriptions.reconcile import reconcile
from app.services.subscriptions.settle import settle
from tests.subscriptions.conftest import API

DAY = 86400
POSTURE, CRM, EL, PSY = "posture-tool", "crm", "exercise-library", "psycho-social-screening"
RX, CDS = "exercise-prescription", "clinical-decision-support"
PRICES = {CRM: 200000, EL: 150000, POSTURE: 100000, PSY: 80000}  # test values


async def set_price(tool, paise, *, period="monthly", gst="18"):
    async with AsyncSessionLocal() as db, db.begin():
        rows = list(await db.scalars(select(SubscriptionToolPrice).where(
            SubscriptionToolPrice.tool_key == tool,
            SubscriptionToolPrice.billing_period == period)))
        for row in rows:
            row.is_active = False
        await db.flush()
        if paise is not None:
            db.add(SubscriptionToolPrice(
                tool_key=tool, billing_period=period, price_paise=paise, gst_rate=Decimal(gst),
                version=max((r.version for r in rows), default=0) + 1, is_active=True))


@pytest.fixture(autouse=True)
async def prices(shop):
    """Every test starts with the same four monthly prices and no cart plan in use."""
    async with AsyncSessionLocal() as db, db.begin():
        await ensure_canonical_products(db)
        await db.execute(delete(SubscriptionToolPrice))
    for tool, paise in PRICES.items():
        await set_price(tool, paise)


def total(*tools) -> int:
    return sum(PRICES[t] for t in tools) * 118 // 100


def choice(*tools, expect=None, period="monthly") -> dict:
    return {"tools": list(tools), "billing_period": period,
            "expected_total_paise": total(*tools) if expect is None else expect}


def form(shop, *tools, **extra) -> dict:
    body = shop.form(type("P", (), {"id": uuid.uuid4()}))
    body.pop("plan_id")
    return {**body, **choice(*tools), **extra}


async def sign_up(shop, *tools, **extra):
    return await shop.client.post(f"{API}/public/checkout", json=form(shop, *tools, **extra))


async def buy(shop, headers, *tools, **extra):
    return await shop.client.post(
        f"{API}/checkout", headers=headers, json={**choice(*tools), **extra})


async def quote(shop, *tools, period="monthly"):
    return await shop.client.post(
        f"{API}/public/quote", json={"tools": list(tools), "billing_period": period})


def error(response, status, code) -> dict:
    assert response.status_code == status, response.text
    found = response.json()["meta"]["error"]
    assert found["code"] == code, response.text
    return found["details"]


def ids(details) -> list[str]:
    return [t["id"] for t in details["tools"]]


async def plan_of(shop, checkout_id) -> SubscriptionPlan:
    session = await shop.session(checkout_id)
    [plan] = await shop.rows(SubscriptionPlan, SubscriptionPlan.id == session.plan_id)
    return plan


async def paid_cart(shop, fake, *tools, days_ago=30):
    """An existing clinic that bought these tools as a cart."""
    clinic, headers = await shop.clinic()
    response = await buy(shop, headers, *tools)
    assert response.status_code == 201, response.text
    sub_id = response.json()["data"]["razorpay_subscription_id"]
    fake.pay(sub_id, amount=total(*tools), start=int(time.time()) - days_ago * DAY)
    await settle(sub_id)
    return clinic, headers, sub_id


async def counts(shop) -> tuple[int, int, int]:
    return (await shop.count(CheckoutSession), await shop.count(SubscriptionPlan),
            len(shop.fake.plans))


# --- price list and quote -----------------------------------------------------


async def test_price_list(shop):
    await set_price(PSY, None)
    await set_price(POSTURE, 1000000, period="yearly")
    data = (await shop.client.get(f"{API}/public/tool-prices")).json()["data"]
    assert [(p["id"], p["billing_period"]) for p in data] == [
        (CRM, "monthly"), (EL, "monthly"), (POSTURE, "monthly"), (POSTURE, "yearly")]
    assert data[1] == {
        "id": EL, "name": "Exercise Library", "price_paise": 150000, "price_version": 1,
        "billing_period": "monthly", "billing_interval": 1, "gst_rate": 18.0,
        "gst_paise": 27000, "total_paise": 177000, "currency": "INR"}


async def test_quote_adds_up_in_one_order_with_no_discount(shop, fake):
    one, two = await quote(shop, POSTURE, EL), await quote(shop, EL, POSTURE)
    assert one.status_code == 200 and one.json() == two.json()
    data = one.json()["data"]
    assert ids(data) == [EL, POSTURE]  # the prescription is not a line of its own
    assert (data["price_paise"], data["discount_paise"], data["gst_paise"], data["total_paise"]) \
        == (250000, 0, 45000, 295000)
    assert not fake.calls


@pytest.mark.parametrize(
    "tools,code",
    [
        ([], "CART_EMPTY"),
        ([POSTURE, POSTURE], "CART_DUPLICATE_TOOL"),
        ([RX], "TOOL_NOT_FOR_SALE"),
        ([EL, RX], "TOOL_NOT_FOR_SALE"),
        ([CDS], "TOOL_NOT_FOR_SALE"),
        ([POSTURE, "nope"], "TOOL_NOT_FOR_SALE"),
    ],
)
async def test_refused_carts(shop, fake, tools, code):
    await set_price(CDS, 100000)  # even a price does not make these sellable
    await set_price(RX, 100000)
    before = await counts(shop)
    _, headers = await shop.clinic()
    error(await quote(shop, *tools), 422, code)
    cart_body = {"tools": tools, "expected_total_paise": 118000}
    error(await sign_up(shop, POSTURE, **cart_body), 422, code)
    error(await buy(shop, headers, POSTURE, **cart_body), 422, code)
    assert await counts(shop) == before and not fake.calls
    listed = (await shop.client.get(f"{API}/public/tool-prices")).json()["data"]
    assert not {RX, CDS} & {p["id"] for p in listed}


async def test_tool_without_an_active_price(shop):
    await set_price(PSY, None)
    assert error(await quote(shop, PSY, POSTURE), 422, "TOOL_PRICE_MISSING") == {"tools": [PSY]}
    error(await quote(shop, POSTURE, period="yearly"), 422, "TOOL_PRICE_MISSING")


async def test_switched_off_product_is_not_sold(shop):
    await shop.change(Product, POSTURE, is_active=False)
    try:
        error(await quote(shop, POSTURE), 422, "TOOL_NOT_FOR_SALE")
        await shop.change(Product, RX, is_active=False)
        error(await quote(shop, EL), 422, "CART_NOT_AVAILABLE")  # half of it is missing
    finally:
        for product in (POSTURE, RX):
            await shop.change(Product, product, is_active=True)


async def test_mixed_gst_is_refused(shop, fake):
    await set_price(POSTURE, 100000, gst="12")
    assert (await quote(shop, POSTURE)).status_code == 200
    error(await quote(shop, POSTURE, CRM), 422, "GST_RATES_DIFFER")
    error(await sign_up(shop, POSTURE, CRM), 422, "GST_RATES_DIFFER")
    assert not fake.calls


async def test_limit_of_15000_rupees(shop, fake):
    await set_price(CRM, 1171100)  # with Posture 12711 before, 14998.98 after GST
    assert (await quote(shop, CRM, POSTURE)).json()["data"]["total_paise"] == 1499898
    await set_price(CRM, 1171200)
    error(await quote(shop, CRM, POSTURE), 422, "CART_ABOVE_LIMIT")
    error(await sign_up(shop, CRM, POSTURE), 422, "CART_ABOVE_LIMIT")
    assert not fake.calls


async def test_odd_gst_cart_is_refused(shop):
    await set_price(POSTURE, 10100, gst="5")  # GST 505 paise does not split in two
    error(await quote(shop, POSTURE), 422, "CART_NOT_AVAILABLE")


# --- the body: a plan or tools --------------------------------------------------


async def test_never_both_never_neither(shop, fake):
    plan = await shop.plan()
    _, headers = await shop.clinic()
    full = choice(POSTURE)
    for body in ({}, {"plan_id": str(plan.id), **full}, {"tools": [POSTURE]},
                 {"plan_id": str(plan.id), "expected_total_paise": 118000},
                 {k: v for k, v in full.items() if k != "expected_total_paise"},
                 {k: v for k, v in full.items() if k != "billing_period"}):
        person = {k: v for k, v in form(shop, POSTURE).items() if k not in full}
        # An old client still sends a password.
        person["password"] = "Old-Client-Pass-42"
        response = await shop.client.post(f"{API}/public/checkout", json={**person, **body})
        error(response, 422, "CHECKOUT_CHOICE_INVALID")
        assert person["password"] not in response.text
        response = await shop.client.post(f"{API}/checkout", headers=headers, json=body)
        error(response, 422, "CHECKOUT_CHOICE_INVALID")
    assert not fake.calls


async def test_cart_plan_id_is_refused_as_plan_id(shop, fake):
    """An old cart plan still has its old price."""
    data = (await sign_up(shop, POSTURE)).json()["data"]
    plan = await plan_of(shop, data["checkout_id"])
    assert plan.origin == "cart" and plan.is_active
    await set_price(POSTURE, 500000)
    before = await counts(shop)
    _, headers = await shop.clinic()
    response = await shop.client.post(f"{API}/public/checkout", json=shop.form(plan))
    error(response, 404, "NOT_FOUND")
    error(await shop.buy(plan, headers), 404, "NOT_FOUND")
    assert await counts(shop) == before


async def test_public_plans_and_loader_leave_cart_plans_alone(shop, fake):
    by_hand = await shop.plan()
    data = (await sign_up(shop, CRM, PSY)).json()["data"]
    plan = await plan_of(shop, data["checkout_id"])
    response = await shop.client.get(f"{API}/public/plans")
    listed = {p["id"]: p for p in response.json()["data"]}
    assert str(by_hand.id) in listed and str(plan.id) not in listed
    assert set(listed[str(by_hand.id)]) == {
        "id", "slug", "name", "billing_period", "billing_interval", "price_paise", "gst_rate",
        "total_paise", "currency", "tools"}
    for slug in (plan.slug, "cart-x", "Cart-x"):
        with pytest.raises(PlanLoadError):
            await load_plans({"plans": [{
                "slug": slug, "name": "N", "products": [POSTURE], "billing_period": "monthly",
                "price_paise": 100000, "gst_rate": 18, "total_paise": 118000}]}, apply=True)


# --- the price the buyer saw ------------------------------------------------------


async def test_price_changed_between_quote_and_checkout(shop, fake):
    seen = (await quote(shop, POSTURE)).json()["data"]["total_paise"]
    clinic, headers = await shop.clinic()
    await set_price(POSTURE, 120000)
    before = await counts(shop)
    for response in (await sign_up(shop, POSTURE, expected_total_paise=seen),
                     await buy(shop, headers, POSTURE, expected_total_paise=seen)):
        new = error(response, 409, "PRICE_CHANGED")["quote"]
        assert new == (await quote(shop, POSTURE)).json()["data"]
        assert new["total_paise"] == 141600 and new["tools"][0]["price_version"] == 2
    assert await counts(shop) == before and not fake.calls
    data = (await buy(shop, headers, POSTURE, expected_total_paise=141600)).json()["data"]
    assert data["amount_paise"] == 141600


async def test_client_total_is_never_charged(shop, fake):
    for wrong in (1, 0, -5, total(POSTURE) - 1, total(POSTURE) + 1):
        error(await sign_up(shop, POSTURE, expected_total_paise=wrong), 409, "PRICE_CHANGED")
    assert not fake.calls


# --- the plan of a cart ------------------------------------------------------------


async def test_same_cart_one_plan_other_price_other_plan(shop, fake):
    await set_price(PSY, 90000)
    first = (await sign_up(shop, PSY, CRM, expected_total_paise=342200)).json()["data"]
    again = (await sign_up(shop, CRM, PSY, expected_total_paise=342200)).json()["data"]
    plan = await plan_of(shop, first["checkout_id"])
    assert (await plan_of(shop, again["checkout_id"])).id == plan.id
    assert len(fake.plans) == 1
    assert plan.slug.startswith("cart-") and plan.name == "CRM, Psychosocial Screening (monthly)"
    remote = fake.plans[plan.razorpay_plan_id]
    assert (remote["period"], remote["interval"], remote["item"]) == (
        "monthly", 1, {"name": plan.name, "amount": 342200, "currency": "INR"})

    await set_price(PSY, 95000)
    dearer = (await sign_up(shop, PSY, CRM, expected_total_paise=348100)).json()["data"]
    other = await plan_of(shop, dearer["checkout_id"])
    assert other.id != plan.id and len(fake.plans) == 2
    # The old plan still serves the checkout that was already open.
    session = await shop.session(first["checkout_id"])
    payment_id = fake.pay(session.razorpay_subscription_id, amount=342200)
    assert (await shop.confirm(session, payment_id)).json()["data"]["status"] == "ready"


async def test_identity_covers_period_and_gst():
    def q(period="monthly", gst="18.00", price=100000, tool=POSTURE):
        return cart.Quote(period, (cart.Line(tool, "T", price, 1),), Decimal(gst))

    slugs = [cart.plan_slug(x) for x in (q(), q(period="yearly"), q(gst="12"), q(price=100100),
                                         q(tool=CRM))]
    assert len(set(slugs)) == 5
    assert cart.plan_slug(q(gst="18")) == cart.plan_slug(q())


async def test_long_names_fit_the_invoice_line():
    lines = tuple(cart.Line(f"t{i}", "N" * 100, 100, 1) for i in range(5))
    name = cart.plan_name(cart.Quote("monthly", lines, Decimal("18")))
    assert len(f"AV Suite subscription: {name}") <= 255 and "3 more tools" in name


async def test_plan_switched_off_by_a_downgrade_is_used_again(shop, fake):
    data = (await sign_up(shop, POSTURE)).json()["data"]
    plan = await plan_of(shop, data["checkout_id"])
    await shop.change(SubscriptionPlan, plan.id, is_active=False)
    made = len(fake.plans)
    again = (await sign_up(shop, POSTURE)).json()["data"]
    same = await plan_of(shop, again["checkout_id"])
    assert same.id == plan.id and same.is_active and len(fake.plans) == made


async def fresh_posture_price() -> int:
    """A price no other test used, so that its plan does not exist yet."""
    async with AsyncSessionLocal() as db:
        top = await db.scalar(select(func.max(SubscriptionPlan.price_paise)).where(
            SubscriptionPlan.origin == "cart", SubscriptionPlan.price_paise < 1200000))
    paise = max(top or 0, 700000) + 100
    await set_price(POSTURE, paise)
    return paise * 118 // 100


async def test_two_buyers_at_the_same_moment(shop, fake, monkeypatch):
    amount = await fresh_posture_price()
    real, both = razorpay.create_plan, asyncio.Barrier(2)

    async def together(**kwargs):
        await asyncio.wait_for(both.wait(), 10)  # neither has written its row yet
        return await real(**kwargs)

    monkeypatch.setattr(razorpay, "create_plan", together)
    bodies = [NewClinicCheckoutBody(**form(shop, POSTURE, expected_total_paise=amount))
              for _ in range(2)]
    results = await asyncio.gather(*(checkout.start_new_clinic(b) for b in bodies))
    assert len(fake.plans) == 2  # one spare at Razorpay
    first, second = [await plan_of(shop, r["checkout_id"]) for r in results]
    assert first.id == second.id
    assert await shop.count(SubscriptionPlan, SubscriptionPlan.slug == first.slug) == 1
    for result in results:
        sub_id = result["razorpay_subscription_id"]
        assert fake.subs[sub_id]["plan_id"] == first.razorpay_plan_id
        fake.pay(sub_id, amount=amount)
        assert (await settle(sub_id)).status == "provisioned"


async def test_no_transaction_is_open_during_razorpay_calls(shop, fake, monkeypatch):
    amount = await fresh_posture_price()
    clinic, _ = await shop.clinic()
    seen = []

    def watch(name):
        real = getattr(razorpay, name)

        async def watched(**kwargs):
            async with AsyncSessionLocal() as db:
                seen.append((name, await db.scalar(text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                    " AND pid <> pg_backend_pid() AND state LIKE 'idle in transaction%'"))))
            return await real(**kwargs)

        monkeypatch.setattr(razorpay, name, watched)

    watch("create_plan")
    watch("create_subscription")
    from app.schemas.subscriptions import ClinicCheckoutBody
    await checkout.start_new_clinic(
        NewClinicCheckoutBody(**form(shop, POSTURE, expected_total_paise=amount)))
    amount = await fresh_posture_price()
    await checkout.start_for_clinic(
        clinic.id, None, ClinicCheckoutBody(**choice(POSTURE, expect=amount)))
    assert seen == [("create_plan", 0), ("create_subscription", 0)] * 2


async def test_razorpay_down_while_making_the_plan(shop, fake):
    amount = await fresh_posture_price()
    _, headers = await shop.clinic()
    person = form(shop, POSTURE, expected_total_paise=amount)
    before = await counts(shop)
    fake.fail.extend([("POST", "plans")] * 2)
    error(await shop.client.post(f"{API}/public/checkout", json=person),
          502, "PAYMENT_PROVIDER_UNAVAILABLE")
    error(await buy(shop, headers, POSTURE, expected_total_paise=amount),
          502, "PAYMENT_PROVIDER_UNAVAILABLE")
    assert await counts(shop) == before and fake.of("POST", "subscriptions") == 0
    assert (await shop.client.post(f"{API}/public/checkout", json=person)).status_code == 201
    assert (await buy(shop, headers, POSTURE, expected_total_paise=amount)).status_code == 201
    assert len(fake.plans) == 1


async def test_other_checks_come_before_the_plan(shop, fake):
    amount = await fresh_posture_price()
    kw = {"expected_total_paise": amount}
    error(await sign_up(shop, POSTURE, state="Narnia", **kw), 422, "STATE_INVALID")
    error(await sign_up(shop, POSTURE, email="ADMIN@avtest.com", **kw), 409, "EMAIL_TAKEN")
    clinic, headers = await shop.clinic(state="nowhere")
    error(await buy(shop, headers, POSTURE, **kw), 422, "BILLING_STATE_REQUIRED")
    await shop.change(Clinic, clinic.id, status="suspended", state="Delhi")
    assert (await buy(shop, headers, POSTURE, **kw)).status_code == 403
    clinic, headers = await shop.clinic()
    await shop.entitle(clinic.id, POSTURE)
    error(await buy(shop, headers, POSTURE, **kw), 409, "ALREADY_ACTIVE")
    assert not fake.plans


# --- an existing clinic -------------------------------------------------------------


@pytest.mark.parametrize("days,status", [(None, 409), (8, 409), (6, 201), (-1, 201)])
async def test_any_active_tool_is_refused(shop, days, status):
    clinic, headers = await shop.clinic()
    await shop.entitle(clinic.id, POSTURE, days=days, source="purchase")
    response = await buy(shop, headers, POSTURE, CRM)
    if status == 409:
        details = error(response, 409, "ALREADY_ACTIVE")
        assert details == {"tools": [{"id": POSTURE, "name": "Posture Analysis"}]}
    else:
        assert response.status_code == 201, response.text
        assert response.json()["data"]["already_active"] == ([POSTURE] if days == 6 else [])


async def test_exercise_library_is_active_only_as_a_pair(shop):
    clinic, headers = await shop.clinic()
    await shop.entitle(clinic.id, EL)
    assert (await buy(shop, headers, EL)).status_code == 201
    await shop.entitle(clinic.id, RX, days=30)
    assert ids(error(await buy(shop, headers, EL), 409, "ALREADY_ACTIVE")) == [EL]


async def test_tool_that_still_collects_is_refused(shop, fake):
    _, headers, sub_id = await paid_cart(shop, fake, POSTURE)  # ends now, 7 days of grace
    assert ids(error(await buy(shop, headers, CRM, POSTURE), 409, "ALREADY_ACTIVE")) == [POSTURE]
    fake.pay(sub_id, amount=total(POSTURE))  # a renewal nobody told us about
    error(await buy(shop, headers, CRM, POSTURE), 409, "PAYMENT_RECEIVED")
    assert fake.of("POST", "/cancel") == 0


async def test_money_guard_comes_before_the_cart_checks(shop, fake):
    _, headers, sub_id = await paid_cart(shop, fake, POSTURE)
    fake.pay(sub_id, amount=total(POSTURE))
    await set_price(POSTURE, None)
    error(await buy(shop, headers, POSTURE), 409, "PAYMENT_RECEIVED")
    error(await buy(shop, headers, POSTURE), 422, "TOOL_PRICE_MISSING")


@pytest.mark.parametrize("state", ["pending", "halted", "paused"])
async def test_halted_subscription_must_be_covered_as_a_whole(shop, fake, state):
    clinic, headers, old_id = await paid_cart(shop, fake, CRM, POSTURE)
    fake.subs[old_id]["status"] = state
    before = await counts(shop)
    details = error(await buy(shop, headers, POSTURE), 409, "TOOLS_MISSING")
    assert details == {"tools": [{"id": CRM, "name": "CRM"}]}
    error(await buy(shop, headers, POSTURE, PSY), 409, "TOOLS_MISSING")
    assert await counts(shop) == before

    # Covered, with one tool more: today's replacement.
    response = await buy(shop, headers, POSTURE, CRM, PSY)
    assert response.status_code == 201, response.text
    assert fake.of("POST", f"{old_id}/cancel") == 0  # nothing before the money
    new_id = response.json()["data"]["razorpay_subscription_id"]
    fake.pay(new_id, amount=total(POSTURE, CRM, PSY))
    await settle(new_id)
    await reconcile(apply=True)
    assert fake.subs[old_id]["status"] == "cancelled" and fake.of("POST", f"{old_id}/cancel") == 1
    assert set(await shop.products(clinic.id)) == {CRM, POSTURE, PSY}
    assert await shop.count(
        PlatformAuditLog, PlatformAuditLog.clinic_id == clinic.id,
        PlatformAuditLog.action == "subscription.old_left_running") == 0


async def test_halted_exercise_library_names_the_tool_not_its_half(shop, fake):
    _, headers, old_id = await paid_cart(shop, fake, EL, POSTURE)
    fake.subs[old_id]["status"] = "halted"
    assert ids(error(await buy(shop, headers, POSTURE), 409, "TOOLS_MISSING")) == [EL]


async def test_tool_opened_while_the_plan_is_being_made(shop, fake, monkeypatch):
    """The checks run again inside the checkout transaction."""
    amount = await fresh_posture_price() + PRICES[PSY] * 118 // 100
    clinic, headers = await shop.clinic()
    real = razorpay.create_plan

    async def slow(**kwargs):
        await shop.entitle(clinic.id, POSTURE)
        return await real(**kwargs)

    monkeypatch.setattr(razorpay, "create_plan", slow)
    response = await buy(shop, headers, POSTURE, PSY, expected_total_paise=amount)
    assert ids(error(response, 409, "ALREADY_ACTIVE")) == [POSTURE]
    assert await shop.count(CheckoutSession, CheckoutSession.clinic_id == clinic.id) == 0


async def test_adding_a_tool_is_a_separate_subscription(shop, fake):
    clinic, headers, old_id = await paid_cart(shop, fake, POSTURE)
    response = await buy(shop, headers, PSY)
    new_id = response.json()["data"]["razorpay_subscription_id"]
    fake.pay(new_id, amount=total(PSY))
    await settle(new_id)
    assert fake.subs[old_id]["status"] == "active" and fake.of("POST", "/cancel") == 0
    assert set(await shop.products(clinic.id)) == {POSTURE, PSY}
    assert await shop.count(Subscription, Subscription.clinic_id == clinic.id) == 2


async def test_double_click_and_changed_cart(shop, fake):
    _, headers = await shop.clinic()
    first = (await buy(shop, headers, POSTURE, PSY)).json()["data"]
    again = (await buy(shop, headers, PSY, POSTURE)).json()["data"]
    assert first["checkout_id"] == again["checkout_id"]
    other = (await buy(shop, headers, PSY)).json()["data"]
    assert other["checkout_id"] != first["checkout_id"]
    assert (await shop.session(first["checkout_id"])).status == "expired"


# --- free access with an end date -------------------------------------------------------


async def yearly_prices():
    for tool, paise in PRICES.items():
        await set_price(tool, paise, period="yearly")


@pytest.mark.parametrize("source", ["direct", "bundle"])
async def test_free_access_does_not_block_buying(shop, fake, source):
    clinic, headers = await shop.clinic()
    await shop.entitle(clinic.id, POSTURE, days=12, source=source)
    response = await buy(shop, headers, POSTURE)
    assert response.status_code == 201, response.text
    data = response.json()["data"]
    assert data["already_active"] == [POSTURE]
    # Nothing changes before the money.
    assert (await shop.products(clinic.id))[POSTURE].source == source

    sub_id = data["razorpay_subscription_id"]
    session = await shop.session(data["checkout_id"])
    payment_id = fake.pay(sub_id, amount=total(POSTURE))
    answer = await shop.confirm(session, payment_id, headers=headers)
    assert answer.json()["data"]["status"] == "ready"
    row = (await shop.products(clinic.id))[POSTURE]
    assert row.source == "purchase"
    # The paid period and its grace; the free days are not added.
    assert int(row.valid_until.timestamp()) == fake.subs[sub_id]["current_end"] + 7 * DAY
    assert ids(error(await buy(shop, headers, POSTURE), 409, "ALREADY_ACTIVE")) == [POSTURE]


@pytest.mark.parametrize(
    "days,period,status",
    [
        (27.9, "monthly", 201), (28.1, "monthly", 409), (60, "monthly", 409),
        (60, "yearly", 201), (364.9, "yearly", 201), (365.1, "yearly", 409),
    ],
)
async def test_free_access_ends_within_the_paid_period(shop, days, period, status):
    await yearly_prices()
    clinic, headers = await shop.clinic()
    await shop.entitle(clinic.id, POSTURE, days=days)
    response = await buy(shop, headers, POSTURE, billing_period=period)
    if status == 409:
        assert ids(error(response, 409, "ALREADY_ACTIVE")) == [POSTURE]
    else:
        assert response.status_code == 201, response.text


@pytest.mark.parametrize("period", ["monthly", "yearly"])
@pytest.mark.parametrize("days,source", [(None, "direct"), (None, "bundle"), (12, "purchase")])
async def test_endless_and_paid_access_stay_refused(shop, fake, days, source, period):
    await yearly_prices()
    clinic, headers = await shop.clinic()
    await shop.entitle(clinic.id, POSTURE, days=days, source=source)
    response = await buy(shop, headers, POSTURE, billing_period=period)
    assert ids(error(response, 409, "ALREADY_ACTIVE")) == [POSTURE]
    assert not fake.calls


async def test_free_access_on_a_tool_that_still_collects_is_refused(shop, fake):
    clinic, headers, _ = await paid_cart(shop, fake, POSTURE)
    [row] = (await shop.products(clinic.id)).values()
    await shop.change(type(row), row.id, source="direct",
                      valid_until=datetime.now(timezone.utc) + timedelta(days=12))
    assert ids(error(await buy(shop, headers, POSTURE), 409, "ALREADY_ACTIVE")) == [POSTURE]


@pytest.mark.parametrize("rx_days,rx_source,status", [
    (20, "direct", 201), (None, "direct", 409), (60, "direct", 409), (20, "purchase", 409)])
async def test_free_exercise_library_needs_both_halves(shop, rx_days, rx_source, status):
    clinic, headers = await shop.clinic()
    await shop.entitle(clinic.id, EL, days=12)
    await shop.entitle(clinic.id, RX, days=rx_days, source=rx_source)
    response = await buy(shop, headers, EL)
    if status == 409:
        assert ids(error(response, 409, "ALREADY_ACTIVE")) == [EL]
    else:
        assert response.status_code == 201, response.text


async def test_only_the_refused_tool_is_named(shop, fake):
    clinic, headers = await shop.clinic()
    await shop.entitle(clinic.id, POSTURE, days=12)
    await shop.entitle(clinic.id, CRM)
    assert ids(error(await buy(shop, headers, POSTURE, CRM), 409, "ALREADY_ACTIVE")) == [CRM]
    assert not fake.calls


@pytest.mark.parametrize("carts", [[(POSTURE,)] * 5, [(POSTURE,), (POSTURE, PSY)] * 2])
async def test_checkouts_at_the_same_moment_with_free_access(shop, fake, monkeypatch, carts):
    from app.schemas.subscriptions import ClinicCheckoutBody

    clinic, _ = await shop.clinic()
    await shop.entitle(clinic.id, POSTURE, days=12)
    real, everyone = cart.find_or_create_plan, asyncio.Barrier(len(carts))

    async def together(quote):
        plan_id = await real(quote)
        await asyncio.wait_for(everyone.wait(), 10)  # all passed the first check
        return plan_id

    monkeypatch.setattr(cart, "find_or_create_plan", together)
    # The service opens its own database sessions; the test client shares one.
    results = await asyncio.gather(
        *(checkout.start_for_clinic(clinic.id, None, ClinicCheckoutBody(**choice(*tools)))
          for tools in carts))
    [left] = await shop.rows(
        CheckoutSession, CheckoutSession.clinic_id == clinic.id,
        CheckoutSession.status == "created")
    live = [sid for sid, sub in fake.subs.items() if sub["status"] != "cancelled"]
    assert live == [left.razorpay_subscription_id]
    assert str(left.id) in {r["checkout_id"] for r in results}
    if len(set(carts)) == 1:
        assert len({r["checkout_id"] for r in results}) == 1


@pytest.mark.parametrize("days,status", [(None, 409), (12, 409), (6, 201)])
async def test_plan_checkout_keeps_its_own_rule(shop, days, status):
    clinic, headers = await shop.clinic()
    await shop.entitle(clinic.id, POSTURE, days=days)
    response = await shop.buy(await shop.plan(), headers)
    if status == 409:
        assert error(response, 409, "ALREADY_ACTIVE") == {}
    else:
        assert response.status_code == 201, response.text


async def test_way_out_when_the_missing_tool_is_already_active(shop, fake):
    clinic, headers, old_id = await paid_cart(shop, fake, CRM, POSTURE)
    fake.subs[old_id]["status"] = "halted"
    crm = (await shop.products(clinic.id))[CRM]
    await shop.change(type(crm), crm.id, source="direct", valid_until=None)
    assert ids(error(await buy(shop, headers, POSTURE), 409, "TOOLS_MISSING")) == [CRM]
    assert ids(error(await buy(shop, headers, POSTURE, CRM), 409, "ALREADY_ACTIVE")) == [CRM]
    [old] = await shop.rows(Subscription, Subscription.razorpay_subscription_id == old_id)
    response = await shop.client.post(f"{API}/{old.id}/cancel", headers=headers)
    assert response.status_code == 200, response.text
    assert (await buy(shop, headers, POSTURE)).status_code == 201


# --- full runs ------------------------------------------------------------------------


async def test_new_clinic_full_run_and_renewal(shop, fake):
    response = await sign_up(shop, EL, POSTURE)
    assert response.status_code == 201, response.text
    data = response.json()["data"]
    assert data["plan_name"] == "Exercise Library, Posture Analysis (monthly)"
    assert data["amount_paise"] == total(EL, POSTURE) == 295000
    session = await shop.session(data["checkout_id"])
    saved = session.price_breakdown
    assert saved == (await quote(shop, EL, POSTURE)).json()["data"]

    payment_id = fake.pay(session.razorpay_subscription_id, amount=295000)
    assert (await shop.confirm(session, payment_id)).json()["data"]["status"] == "ready"
    done = await shop.session(session.id)
    products = await shop.products(done.clinic_id)
    assert set(products) == {EL, RX, POSTURE}
    assert await shop.count(User, User.clinic_id == done.clinic_id) == 1

    # The renewal keeps the old price although the tool costs more now.
    await set_price(EL, 900000)
    sub_id = session.razorpay_subscription_id
    fake.pay(sub_id, amount=295000, start=fake.subs[sub_id]["current_end"])
    await shop.webhook("subscription.charged", sub_id)
    after = await shop.products(done.clinic_id)
    assert set(after) == set(products)
    assert all((after[p].valid_until - products[p].valid_until).days == 30 for p in products)
    assert await shop.count(
        SubscriptionPayment, SubscriptionPayment.clinic_id == done.clinic_id) == 2
    invoices = await shop.rows(
        SubscriptionInvoice, SubscriptionInvoice.clinic_id == done.clinic_id)
    assert [(i.taxable_paise, i.cgst_paise, i.sgst_paise, i.total_paise, i.description)
            for i in invoices] == [(250000, 22500, 22500, 295000,
                                    f"AV Suite subscription: {data['plan_name']}")] * 2
    assert (await shop.session(session.id)).price_breakdown == saved


async def test_existing_clinic_full_run(shop, fake):
    clinic, headers = await shop.clinic()
    await shop.entitle(clinic.id, PSY)  # owned already, not in the cart, untouched
    data = (await buy(shop, headers, CRM)).json()["data"]
    session = await shop.session(data["checkout_id"])
    assert session.price_breakdown["total_paise"] == session.amount_paise == total(CRM)
    payment_id = fake.pay(session.razorpay_subscription_id, amount=total(CRM))
    response = await shop.confirm(session, payment_id, headers=headers)
    assert response.json()["data"]["status"] == "ready"
    products = await shop.products(clinic.id)
    assert set(products) == {CRM, PSY} and products[PSY].valid_until is None
    [mine] = (await shop.client.get(f"{API}/mine", headers=headers)).json()["data"]["subscriptions"]
    assert mine["plan_name"] == "CRM (monthly)" and ids(mine) == [CRM]


async def test_plan_checkout_keeps_no_breakdown(shop):
    session, _ = await shop.checkout(await shop.plan())
    assert session.price_breakdown is None


async def test_payments_off_and_limits(shop, env, monkeypatch):
    from app.api.v1 import subscriptions as routes

    monkeypatch.setattr(routes, "LIMIT_QUOTE_IP", 1)
    monkeypatch.setattr(routes, "LIMIT_PRICES_IP", 1)
    assert (await quote(shop, POSTURE)).status_code == 200
    error(await quote(shop, POSTURE), 429, "RATE_LIMITED")
    assert (await shop.client.get(f"{API}/public/tool-prices")).status_code == 200
    error(await shop.client.get(f"{API}/public/tool-prices"), 429, "RATE_LIMITED")
    env(SUBSCRIPTIONS_ENABLED="false")
    error(await quote(shop, POSTURE), 503, "PAYMENTS_NOT_AVAILABLE")
    error(await shop.client.get(f"{API}/public/tool-prices"), 503, "PAYMENTS_NOT_AVAILABLE")


# --- price loader ------------------------------------------------------------------------


def entry(**extra) -> dict:
    return {"tool": POSTURE, "billing_period": "monthly", "price_paise": 110000, "gst_rate": 18,
            **extra}


async def rows_of(shop, tool=POSTURE):
    rows = await shop.rows(SubscriptionToolPrice, SubscriptionToolPrice.tool_key == tool)
    return sorted((r.billing_period, r.version, r.price_paise, r.is_active) for r in rows)


async def test_price_loader_dry_run_apply_and_versions(shop, fake):
    before = await rows_of(shop)
    [line] = await load_tool_prices.load({"prices": [entry()]}, apply=False)
    assert "would create" in line and await rows_of(shop) == before
    both = {"prices": [entry(), entry(billing_period="yearly", price_paise=1200000)]}
    await load_tool_prices.load(both, apply=True)
    assert await rows_of(shop) == [
        ("monthly", 1, 100000, False), ("monthly", 2, 110000, True), ("yearly", 1, 1200000, True)]
    assert all("unchanged" in x for x in await load_tool_prices.load(both, apply=True))
    assert not fake.calls


@pytest.mark.parametrize(
    "change",
    [
        {"tool": "nope"}, {"tool": RX}, {"tool": CDS}, {"billing_period": "weekly"},
        {"price_paise": 110050}, {"price_paise": 0}, {"price_paise": "110000"},
        {"price_paise": 1500000}, {"gst_rate": 101}, {"gst_rate": "NaN"},
        {"gst_rate": 12},  # the other active prices have 18
    ],
)
async def test_price_loader_refusals_write_nothing(shop, change):
    before = await rows_of(shop), await rows_of(shop, CRM)
    with pytest.raises(LoadError):
        await load_tool_prices.load(
            {"prices": [entry(tool=CRM, price_paise=210000), entry(**{"billing_period": "yearly",
                                                                      **change})]}, apply=True)
    assert (await rows_of(shop), await rows_of(shop, CRM)) == before


async def test_price_loader_repeated_line_and_new_gst_for_all(shop):
    with pytest.raises(LoadError):
        await load_tool_prices.load({"prices": [entry(), entry()]}, apply=True)
    await load_tool_prices.load(
        {"prices": [entry(tool=t, price_paise=p, gst_rate=12) for t, p in PRICES.items()]},
        apply=True)
    assert (await quote(shop, *PRICES)).json()["data"]["gst_rate"] == 12


def test_price_loader_needs_the_right_target(tmp_path, monkeypatch, capsys):
    path = str(tmp_path / "p.yaml")
    with pytest.raises(SystemExit):
        load_tool_prices.main([path])
    with pytest.raises(SystemExit):
        load_tool_prices.main([path, "--production", "--confirm-db", "someone@else/db"])
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(load_tool_prices, "guard_or_exit", lambda **kwargs: None)
    assert load_tool_prices.main([path, "--staging"]) == 2
    assert "REFUSED" in capsys.readouterr().err


async def test_hand_loaded_is_the_default(shop):
    plan = await shop.plan()
    [row] = await shop.rows(SubscriptionPlan, SubscriptionPlan.id == plan.id)
    assert row.origin == plans.HAND_LOADED


async def test_a_bad_cart_plan_answer_is_calm(shop, monkeypatch):
    async def nothing(**kwargs):
        return {}

    await fresh_posture_price()
    monkeypatch.setattr(razorpay, "create_plan", nothing)
    async with AsyncSessionLocal() as db:
        found = await cart.price_cart(db, [POSTURE], "monthly")
    with pytest.raises(BaseAppException) as err:
        await cart.find_or_create_plan(found)
    assert err.value.code == "PAYMENT_PROVIDER_UNAVAILABLE"
