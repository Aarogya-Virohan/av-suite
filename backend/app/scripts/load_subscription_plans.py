"""Load subscription plans from a YAML file and create them at Razorpay.

    python -m app.scripts.load_subscription_plans plans.yaml --staging
    python -m app.scripts.load_subscription_plans plans.yaml --staging --apply
    python -m app.scripts.load_subscription_plans plans.yaml \
        --production --confirm-db <user@host/db> --apply

Dry run by default. A changed plan becomes a new version and the old one is
switched off; people already subscribed keep theirs. The whole file is checked
before anything is written.

    plans:
      - slug: example-monthly
        name: Example monthly
        products: [posture-tool]
        billing_period: monthly        # or yearly
        billing_interval: 1
        price_paise: 100000            # before GST
        gst_rate: 18
        total_paise: 118000            # what Razorpay debits
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from decimal import Decimal, InvalidOperation

from scripts.safety import guard_or_exit

FIELDS = (
    "name",
    "billing_period",
    "billing_interval",
    "price_paise",
    "gst_rate",
    "total_paise",
)


class LoadError(Exception):
    pass


def read_entries(data: object) -> list[dict]:
    items = data.get("plans") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        raise LoadError("the file needs a list under 'plans'")
    entries, slugs = [], set()
    for number, item in enumerate(items, 1):
        try:
            entry = {
                "slug": str(item["slug"]).strip(),
                "name": str(item["name"]).strip(),
                "product_ids": list(dict.fromkeys(str(p) for p in item["products"])),
                "billing_period": str(item["billing_period"]),
                "billing_interval": int(item.get("billing_interval", 1)),
                "price_paise": item["price_paise"],
                "gst_rate": Decimal(str(item["gst_rate"])),
                "total_paise": item["total_paise"],
            }
        except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
            raise LoadError(f"plan {number}: missing or unreadable field {exc}") from exc
        problems = []
        if not entry["slug"] or len(entry["slug"]) > 120 or entry["slug"] in slugs:
            problems.append("slug is empty, too long or repeated")
        if entry["slug"].lower().startswith("cart-"):
            problems.append("slugs starting with cart- are kept for carts of tools")
        if not entry["name"] or len(entry["name"]) > 255:
            problems.append("name is empty or too long")
        if entry["billing_period"] not in ("monthly", "yearly") or entry["billing_interval"] < 1:
            problems.append("billing_period or billing_interval is wrong")
        for key in ("price_paise", "total_paise"):
            if type(entry[key]) is not int or entry[key] <= 0:
                problems.append(f"{key} must be a whole number of paise")
        if not 0 <= entry["gst_rate"] <= 100:
            problems.append("gst_rate must be between 0 and 100")
        if problems:
            raise LoadError(f"plan {number}: {'; '.join(problems)}")
        slugs.add(entry["slug"])
        entries.append(entry)
    return entries


async def load(data: object, *, apply: bool, allow_above_limit: bool = False) -> list[str]:
    """Check every plan, then (with apply) write. Returns one line per plan."""
    from sqlalchemy import func, select

    from app.core.database import AsyncSessionLocal
    from app.models.product import Product
    from app.models.subscription import SubscriptionPlan
    from app.services.subscriptions import plans, razorpay

    entries = read_entries(data)
    async with AsyncSessionLocal() as db:
        active = set(
            (await db.scalars(select(Product.id).where(Product.is_active.is_(True)))).all()
        )
        current = {
            p.slug: p
            for p in await db.scalars(
                select(SubscriptionPlan).where(SubscriptionPlan.is_active.is_(True))
            )
        }

    problems = []
    for entry in entries:
        found = plans.plan_problems(
            product_ids=entry["product_ids"],
            price_paise=entry["price_paise"],
            gst_rate=entry["gst_rate"],
            total_paise=entry["total_paise"],
            active_products=active,
            allow_above_limit=allow_above_limit,
        )
        problems += [f"{entry['slug']}: {p}" for p in found]
    if problems:
        raise LoadError("\n".join(problems))

    lines = []
    for entry in entries:
        slug = entry["slug"]
        old = current.get(slug)
        if (
            old is not None
            and old.razorpay_plan_id
            and all(getattr(old, f) == entry[f] for f in FIELDS)
            and set(old.product_ids) == set(entry["product_ids"])
        ):
            lines.append(f"{slug}: unchanged (version {old.version})")
            continue
        if not apply:
            lines.append(f"{slug}: would create a new version")
            continue
        remote = await razorpay.create_plan(
            period=entry["billing_period"],
            interval=entry["billing_interval"],
            name=entry["name"],
            amount=entry["total_paise"],
            currency="INR",
            notes={"slug": slug},
        )
        if not razorpay.valid_id(remote.get("id")):
            raise LoadError(f"{slug}: Razorpay returned no plan id")
        async with AsyncSessionLocal() as db, db.begin():
            version = (
                await db.scalar(
                    select(func.max(SubscriptionPlan.version)).where(SubscriptionPlan.slug == slug)
                )
                or 0
            ) + 1
            for row in await db.scalars(
                select(SubscriptionPlan)
                .where(SubscriptionPlan.slug == slug, SubscriptionPlan.is_active.is_(True))
                .with_for_update()
            ):
                row.is_active = False
            await db.flush()
            db.add(
                SubscriptionPlan(
                    **entry,
                    version=version,
                    currency="INR",
                    razorpay_plan_id=remote["id"],
                    is_active=True,
                )
            )
        lines.append(f"{slug}: created version {version}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load subscription plans.")
    parser.add_argument("file")
    parser.add_argument("--apply", action="store_true", help="write (default: dry run)")
    parser.add_argument("--allow-above-limit", action="store_true")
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

    from app.services.subscriptions import razorpay
    from app.services.subscriptions.settings import (
        SubscriptionSettings,
        is_production,
        key_problem,
    )

    try:
        if args.production != is_production():
            raise LoadError("--production goes with ENVIRONMENT=production, --staging without it")
        if args.apply:
            # SUBSCRIPTIONS_ENABLED is not needed: plans are loaded before it is on.
            raw = SubscriptionSettings()
            key_id = raw.RAZORPAY_KEY_ID.strip()
            secret = raw.RAZORPAY_KEY_SECRET.get_secret_value().strip()
            problem = key_problem(key_id, secret)
            if problem:
                raise LoadError(problem)
            razorpay.use_keys(key_id, secret)
        with open(args.file, encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
        lines = asyncio.run(
            load(data, apply=args.apply, allow_above_limit=args.allow_above_limit)
        )
    except (LoadError, OSError, yaml.YAMLError, razorpay.RazorpayError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    print("\n".join(lines))
    print("Written." if args.apply else "Dry run. Nothing was written. Add --apply.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
