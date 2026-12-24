"""Plans: what can be bought, and the rules a plan must follow."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tool_access import TOOL_LABELS, TOOL_PRODUCTS
from app.models.product import Product
from app.models.subscription import SubscriptionPlan

# SubscriptionPlan.origin
HAND_LOADED = "hand_loaded"
CART = "cart"

NOT_SOLD = frozenset({"clinical-decision-support"})
AUTOPAY_LIMIT_PAISE = 1_500_000
# Longest mandate we ask for. Razorpay allows up to 100 years, but a UPI AutoPay
# mandate that long is refused by banks.
CYCLES_FOR_YEARS = {"monthly": 120, "yearly": 10}


def total_count(billing_period: str, billing_interval: int) -> int:
    return max(1, CYCLES_FOR_YEARS[billing_period] // max(1, billing_interval))


def tool_ids(product_ids: list[str]) -> list[str]:
    """Products as tools: a product that is only the second half of a tool
    (exercise-prescription) is not shown on its own."""
    secondary = {p for products in TOOL_PRODUCTS.values() for p in products[1:]}
    return [p for p in product_ids if p not in secondary]


async def tools_of(db: AsyncSession, product_ids: list[str]) -> list[dict[str, str]]:
    shown = tool_ids(product_ids)
    names = dict(
        (await db.execute(select(Product.id, Product.name).where(Product.id.in_(shown)))).all()
    )
    return [{"id": p, "name": TOOL_LABELS.get(p) or names.get(p, p)} for p in shown]


def expected_total(price_paise: int, gst_rate: Decimal) -> int:
    gst = (Decimal(price_paise) * gst_rate / Decimal(100)).quantize(Decimal(1), ROUND_HALF_UP)
    return price_paise + int(gst)


def plan_problems(
    *,
    product_ids: list[str],
    price_paise: int,
    gst_rate: Decimal,
    total_paise: int,
    active_products: set[str],
    allow_above_limit: bool = False,
) -> list[str]:
    problems: list[str] = []
    chosen = set(product_ids)
    if not chosen:
        problems.append("a plan needs at least one product")
    unknown = sorted(chosen - active_products)
    if unknown:
        problems.append(f"unknown or inactive products: {', '.join(unknown)}")
    if chosen & NOT_SOLD:
        problems.append(f"not for sale: {', '.join(sorted(chosen & NOT_SOLD))}")
    for tool, products in TOOL_PRODUCTS.items():
        have = chosen & set(products)
        if have and have != set(products):
            problems.append(f"{tool} needs all of: {', '.join(products)}")
    if total_paise > AUTOPAY_LIMIT_PAISE and not allow_above_limit:
        problems.append("total is above Rs 15,000 (use --allow-above-limit)")
    if total_paise != expected_total(price_paise, gst_rate):
        problems.append("total_paise is not price plus GST")
    elif (total_paise - price_paise) % 2:
        problems.append("the GST amount is an odd number of paise")
    return problems


async def sellable_plans(db: AsyncSession) -> list[SubscriptionPlan]:
    """The hand-loaded plans on sale. Cart plans are never listed."""
    return list(
        (
            await db.scalars(
                select(SubscriptionPlan)
                .where(
                    SubscriptionPlan.origin == HAND_LOADED,
                    SubscriptionPlan.is_active.is_(True),
                    SubscriptionPlan.razorpay_plan_id.is_not(None),
                )
                .order_by(SubscriptionPlan.total_paise, SubscriptionPlan.slug)
            )
        ).all()
    )


async def sellable_plan(
    db: AsyncSession, plan_id: UUID, *, origin: str = HAND_LOADED
) -> SubscriptionPlan | None:
    """A plan id sent by a browser buys hand-loaded plans only: an old cart plan
    still carries its old price."""
    plan = await db.get(SubscriptionPlan, plan_id)
    if plan is None or plan.origin != origin or not plan.is_active or not plan.razorpay_plan_id:
        return None
    return plan
