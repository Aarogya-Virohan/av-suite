"""A cart of tools: its price, and the plan it is sold through.

Prices belong to tools (subscription_tool_prices). price_cart() is the only
place that turns tool keys into money; the price list, the quote and both
checkouts use it. The Razorpay plan of a combination is made the first time a
valid checkout needs it, and used again for the same tools, period, price and
GST rate.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.core.tool_access import TOOL_LABELS, TOOL_PRODUCTS
from app.exceptions import BaseAppException
from app.models.product import Product
from app.models.subscription import SubscriptionPlan, SubscriptionToolPrice
from app.services.subscriptions import errors, plans, razorpay

CURRENCY = "INR"
PERIODS = ("monthly", "yearly")
# The invoice line is "AV Suite subscription: <plan name>", cut at 255.
PLAN_NAME_MAX = 255 - len("AV Suite subscription: ")


def products_of(tool: str) -> tuple[str, ...]:
    """The products one tool opens (exercise-library brings its prescription)."""
    return TOOL_PRODUCTS.get(tool, (tool,))


@dataclass(frozen=True)
class Line:
    tool: str
    name: str
    price_paise: int
    price_version: int


@dataclass(frozen=True)
class Quote:
    billing_period: str
    lines: tuple[Line, ...]  # sorted by tool key
    gst_rate: Decimal

    @property
    def product_ids(self) -> list[str]:
        return [p for line in self.lines for p in products_of(line.tool)]

    @property
    def price_paise(self) -> int:
        return sum(line.price_paise for line in self.lines)

    @property
    def total_paise(self) -> int:
        return plans.expected_total(self.price_paise, self.gst_rate)

    def view(self) -> dict:
        """The public answer, also kept on the checkout as its price breakdown."""
        return {
            "tools": [
                {
                    "id": line.tool,
                    "name": line.name,
                    "price_paise": line.price_paise,
                    "price_version": line.price_version,
                }
                for line in self.lines
            ],
            "billing_period": self.billing_period,
            "billing_interval": 1,
            "price_paise": self.price_paise,
            "discount_paise": 0,
            "gst_rate": float(self.gst_rate),
            "gst_paise": self.total_paise - self.price_paise,
            "total_paise": self.total_paise,
            "currency": CURRENCY,
        }


def refused(code: str, message: str, tools: list[str] | None = None) -> BaseAppException:
    return BaseAppException(message, code, 422, {"tools": tools} if tools else {})


@dataclass(frozen=True)
class _Catalog:
    products: dict[str, str]  # active products: id -> name
    prices: dict[tuple[str, str], SubscriptionToolPrice]  # active, by (tool, period)


async def _catalog(db: AsyncSession) -> _Catalog:
    products = (
        await db.execute(select(Product.id, Product.name).where(Product.is_active.is_(True)))
    ).all()
    prices = await db.scalars(
        select(SubscriptionToolPrice).where(
            SubscriptionToolPrice.is_active.is_(True),
            SubscriptionToolPrice.currency == CURRENCY,
        )
    )
    return _Catalog(
        products={row.id: row.name for row in products},
        prices={(p.tool_key, p.billing_period): p for p in prices},
    )


def not_a_tool(tool: str, active_products: set[str]) -> bool:
    """Unknown, switched off, never sold, or only the second half of a tool."""
    return (
        tool not in active_products or tool in plans.NOT_SOLD or not plans.tool_ids([tool])
    )


def _price(catalog: _Catalog, tools: list[str], billing_period: str) -> Quote:
    if not tools:
        raise refused("CART_EMPTY", "Choose at least one tool.")
    repeated = sorted({t for t in tools if tools.count(t) > 1})
    if repeated:
        raise refused("CART_DUPLICATE_TOOL", "Each tool can be chosen only once.", repeated)
    active = set(catalog.products)
    unknown = sorted(t for t in tools if not_a_tool(t, active))
    if unknown:
        raise refused("TOOL_NOT_FOR_SALE", "Some of these tools cannot be bought.", unknown)
    chosen = sorted(tools)
    unpriced = [t for t in chosen if (t, billing_period) not in catalog.prices]
    if unpriced:
        raise refused(
            "TOOL_PRICE_MISSING",
            "Some of these tools are not on sale for this billing period.",
            unpriced,
        )
    rows = [catalog.prices[t, billing_period] for t in chosen]
    if len({row.gst_rate for row in rows}) > 1:
        raise refused(
            "GST_RATES_DIFFER", "These tools cannot be bought together. Please buy them separately."
        )
    quote = Quote(
        billing_period=billing_period,
        lines=tuple(
            Line(row.tool_key, TOOL_LABELS.get(row.tool_key) or catalog.products[row.tool_key],
                 row.price_paise, row.version)
            for row in rows
        ),
        gst_rate=rows[0].gst_rate,
    )
    if quote.total_paise > plans.AUTOPAY_LIMIT_PAISE:
        raise refused(
            "CART_ABOVE_LIMIT",
            "One purchase can be at most Rs 15,000 including GST. Please choose fewer tools.",
        )
    if plans.plan_problems(
        product_ids=quote.product_ids,
        price_paise=quote.price_paise,
        gst_rate=quote.gst_rate,
        total_paise=quote.total_paise,
        active_products=active,
    ):
        raise refused(
            "CART_NOT_AVAILABLE", "These tools cannot be bought online. Please contact AV support."
        )
    return quote


async def price_cart(db: AsyncSession, tools: list[str], billing_period: str) -> Quote:
    """What these tools cost now. Raises a 422 when they cannot be bought."""
    return _price(await _catalog(db), tools, billing_period)


async def price_list(db: AsyncSession) -> list[dict]:
    """Every tool that can be bought on its own, one entry per billing period."""
    catalog = await _catalog(db)
    out = []
    for tool, period in sorted(catalog.prices):
        try:
            quote = _price(catalog, [tool], period)
        except BaseAppException:
            continue
        view = quote.view()
        [line] = view.pop("tools")
        view.pop("discount_paise")
        out.append({**line, **view})
    return out


# --- the plan of a cart -------------------------------------------------------


def plan_slug(quote: Quote) -> str:
    """The identity of a cart plan: tools, period, price and GST rate. The
    migration recognises these slugs by their shape, so keep it."""
    identity = "|".join(
        [
            ",".join(line.tool for line in quote.lines),
            quote.billing_period,
            str(quote.price_paise),
            f"{quote.gst_rate:.2f}",
        ]
    )
    return f"cart-{hashlib.sha256(identity.encode()).hexdigest()[:40]}"


def plan_name(quote: Quote) -> str:
    names = [line.name for line in quote.lines]
    for shown in range(len(names), -1, -1):
        rest = len(names) - shown
        parts = names[:shown] + ([f"{rest} more tools" if rest > 1 else "1 more tool"] if rest else [])
        name = f"{', '.join(parts)} ({quote.billing_period})"
        if len(name) <= PLAN_NAME_MAX:
            break
    return name


async def _saved_plan(slug: str) -> UUID | None:
    async with AsyncSessionLocal() as db, db.begin():
        plan = await db.scalar(
            select(SubscriptionPlan).where(
                SubscriptionPlan.slug == slug, SubscriptionPlan.origin == plans.CART
            )
        )
        if plan is None:
            return None
        # Only a migration downgrade switches a cart plan off. Whether the tools
        # are on sale is decided by their prices, checked before we get here.
        plan.is_active = True
        return plan.id


async def find_or_create_plan(quote: Quote) -> UUID:
    """The plan of this cart. Call it with no transaction open and after every
    other check: it may create a plan at Razorpay."""
    slug = plan_slug(quote)
    found = await _saved_plan(slug)
    if found is not None:
        return found

    name = plan_name(quote)
    try:
        remote = await razorpay.create_plan(
            period=quote.billing_period,
            interval=1,
            name=name,
            amount=quote.total_paise,
            currency=CURRENCY,
            notes={"slug": slug},
        )
        if not razorpay.valid_id(remote.get("id")):
            raise razorpay.RazorpayUnavailable("no plan id in the answer")
    except razorpay.RazorpayError as exc:
        raise errors.provider_unavailable() from exc

    async with AsyncSessionLocal() as db, db.begin():
        # Another buyer of the same tools may have been faster. Their row is
        # used, and our plan at Razorpay stays unused.
        await db.execute(
            pg_insert(SubscriptionPlan)
            .values(
                slug=slug,
                version=1,
                name=name,
                product_ids=quote.product_ids,
                billing_period=quote.billing_period,
                billing_interval=1,
                price_paise=quote.price_paise,
                gst_rate=quote.gst_rate,
                total_paise=quote.total_paise,
                currency=CURRENCY,
                razorpay_plan_id=remote["id"],
                is_active=True,
                origin=plans.CART,
            )
            .on_conflict_do_nothing()
        )
    found = await _saved_plan(slug)
    if found is None:  # the slug is taken by something that is not a cart plan
        raise errors.provider_unavailable()
    return found
