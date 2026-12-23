"""Load the prices of the tools from a YAML file.

    python -m app.scripts.load_tool_prices prices.yaml --staging
    python -m app.scripts.load_tool_prices prices.yaml --staging --apply
    python -m app.scripts.load_tool_prices prices.yaml \
        --production --confirm-db <user@host/db> --apply

Dry run by default. A changed price becomes a new version and the old one is
switched off; running subscriptions keep what they pay. The whole file is
checked first and written in one transaction. A price that is not in the file
stays as it is. Razorpay is never called.

All active prices must carry one GST rate, because a plan and its invoice do. To
change the rate, list every priced tool in the file.

    prices:                            # example values, not real prices
      - tool: posture-tool
        billing_period: monthly        # or yearly
        price_paise: 100000            # before GST, whole rupees
        gst_rate: 18
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from decimal import Decimal, InvalidOperation

from scripts.safety import guard_or_exit


class LoadError(Exception):
    pass


def read_entries(data: object) -> list[dict]:
    items = data.get("prices") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        raise LoadError("the file needs a list under 'prices'")
    entries, seen = [], set()
    for number, item in enumerate(items, 1):
        try:
            entry = {
                "tool_key": str(item["tool"]).strip(),
                "billing_period": str(item["billing_period"]),
                "price_paise": item["price_paise"],
                "gst_rate": Decimal(str(item["gst_rate"])),
            }
        except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
            raise LoadError(f"price {number}: missing or unreadable field {exc}") from exc
        problems = []
        key = (entry["tool_key"], entry["billing_period"])
        if key in seen:
            problems.append("the same tool and billing period is listed twice")
        if entry["billing_period"] not in ("monthly", "yearly"):
            problems.append("billing_period must be monthly or yearly")
        price, rate = entry["price_paise"], entry["gst_rate"]
        if type(price) is not int or price <= 0 or price % 100:
            problems.append("price_paise must be whole rupees, written in paise")
        if not rate.is_finite() or not 0 <= rate <= 100 or rate != round(rate, 2):
            problems.append("gst_rate must be between 0 and 100 with at most 2 decimals")
        if problems:
            raise LoadError(f"price {number}: {'; '.join(problems)}")
        seen.add(key)
        entries.append(entry)
    return entries


def _entry_problems(entry: dict, active_products: set[str]) -> list[str]:
    from app.services.subscriptions import cart, plans

    tool = entry["tool_key"]
    if cart.not_a_tool(tool, active_products):
        return ["not a tool that can be sold"]
    price, rate = entry["price_paise"], entry["gst_rate"]
    problems = plans.plan_problems(
        product_ids=list(cart.products_of(tool)),
        price_paise=price,
        gst_rate=rate,
        total_paise=plans.expected_total(price, rate),
        active_products=active_products,
    )
    # Exact GST per tool, so that the prices of a cart add up to its total.
    if price * rate % 100:
        problems.append("the GST amount is not a whole number of paise")
    return [p.replace(" (use --allow-above-limit)", "") for p in problems]


async def load(data: object, *, apply: bool) -> list[str]:
    """Check everything, then (with apply) write. Returns one line per price."""
    from sqlalchemy import func, select, text

    from app.core.database import AsyncSessionLocal
    from app.models.product import Product
    from app.models.subscription import SubscriptionToolPrice

    entries = read_entries(data)
    lines = []
    async with AsyncSessionLocal() as db, db.begin():
        if apply:  # two loaders at once wait for each other; buyers can still read
            await db.execute(
                text("LOCK TABLE subscription_tool_prices IN SHARE ROW EXCLUSIVE MODE")
            )
        active = set(
            (await db.scalars(select(Product.id).where(Product.is_active.is_(True)))).all()
        )
        current = {
            (p.tool_key, p.billing_period): p
            for p in await db.scalars(
                select(SubscriptionToolPrice).where(SubscriptionToolPrice.is_active.is_(True))
            )
        }
        problems = [
            f"{entry['tool_key']} {entry['billing_period']}: {problem}"
            for entry in entries
            for problem in _entry_problems(entry, active)
        ]
        rates = {key: price.gst_rate for key, price in current.items()}
        rates.update({(e["tool_key"], e["billing_period"]): e["gst_rate"] for e in entries})
        if len(set(rates.values())) > 1:
            found = ", ".join(
                f"{tool} {period} {rate}%" for (tool, period), rate in sorted(rates.items())
            )
            problems.append(f"all active prices need the same GST rate; found {found}")
        if problems:
            raise LoadError("\n".join(problems))

        for entry in entries:
            label = f"{entry['tool_key']} {entry['billing_period']}"
            old = current.get((entry["tool_key"], entry["billing_period"]))
            if (
                old is not None
                and old.price_paise == entry["price_paise"]
                and old.gst_rate == entry["gst_rate"]
            ):
                lines.append(f"{label}: unchanged (version {old.version})")
                continue
            if not apply:
                lines.append(f"{label}: would create a new version")
                continue
            version = (
                await db.scalar(
                    select(func.max(SubscriptionToolPrice.version)).where(
                        SubscriptionToolPrice.tool_key == entry["tool_key"],
                        SubscriptionToolPrice.billing_period == entry["billing_period"],
                    )
                )
                or 0
            ) + 1
            if old is not None:
                old.is_active = False
                await db.flush()
            db.add(SubscriptionToolPrice(**entry, version=version, currency="INR", is_active=True))
            await db.flush()
            lines.append(f"{label}: created version {version}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load the prices of the tools.")
    parser.add_argument("file")
    parser.add_argument("--apply", action="store_true", help="write (default: dry run)")
    parser.add_argument("--staging", action="store_true")
    parser.add_argument("--production", action="store_true")
    parser.add_argument("--confirm-db")
    args = parser.parse_args(argv)

    # Before any app module, so that no database engine exists yet.
    from dotenv import load_dotenv

    load_dotenv()
    guard_or_exit(
        staging_flag=args.staging,
        production_confirm=(args.confirm_db or "") if args.production else None,
    )

    import yaml

    from app.services.subscriptions.settings import is_production

    try:
        if args.production != is_production():
            raise LoadError("--production goes with ENVIRONMENT=production, --staging without it")
        with open(args.file, encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
        lines = asyncio.run(load(data, apply=args.apply))
    except (LoadError, OSError, yaml.YAMLError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    print("\n".join(lines))
    print("Written." if args.apply else "Dry run. Nothing was written. Add --apply.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
