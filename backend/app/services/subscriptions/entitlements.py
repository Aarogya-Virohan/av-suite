"""Turn a paid period into workspace_products rows. Access is never shortened."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums.product import EntitlementSource, EntitlementStatus
from app.models.product import WorkspaceProduct
from app.services.product_entitlements import ensure_canonical_products

GRACE = timedelta(days=7)


async def grant(
    db: AsyncSession,
    *,
    clinic_id: UUID,
    product_ids: list[str],
    paid_until: datetime,
    first_purchase: bool,
) -> list[str]:
    """Extend the clinic's products to `paid_until` (grace already included).

    Returns the products that were paid for but are switched off, which only
    happens on a renewal: AV support switched them off and they stay off.
    """
    await ensure_canonical_products(db)
    await db.flush()
    now = datetime.now(timezone.utc)
    switched_off: list[str] = []
    for product_id in sorted(set(product_ids)):
        inserted = await db.scalar(
            pg_insert(WorkspaceProduct)
            .values(
                clinic_id=clinic_id,
                product_id=product_id,
                status=EntitlementStatus.ENABLED,
                source=EntitlementSource.PURCHASE,
                valid_until=paid_until,
            )
            .on_conflict_do_nothing(constraint="uq_workspace_products_clinic_product")
            .returning(WorkspaceProduct.id)
        )
        if inserted is not None:
            continue
        row = await db.scalar(
            select(WorkspaceProduct)
            .where(
                WorkspaceProduct.clinic_id == clinic_id,
                WorkspaceProduct.product_id == product_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        was_off = row.status == EntitlementStatus.DISABLED
        if was_off and first_purchase:
            row.status = EntitlementStatus.ENABLED
        elif was_off:
            switched_off.append(product_id)
        # A paid product must be usable from now, never from a later date.
        if first_purchase and row.valid_from is not None and row.valid_from > now:
            row.valid_from = now

        # No end date on a row that was in use means forever: keep it. A row
        # that was switched off and is now bought again ends with the purchase.
        if row.valid_until is None:
            wins = was_off and first_purchase
        else:
            wins = paid_until > row.valid_until
        if wins:
            row.valid_until = paid_until
            row.source = EntitlementSource.PURCHASE
            row.bundle_id = None
    await db.flush()
    return switched_off


async def active_products(
    db: AsyncSession, clinic_id: UUID, product_ids: list[str], *, beyond: timedelta = timedelta()
) -> list[str]:
    """Products of the list that are usable now and still will be after `beyond`."""
    now = datetime.now(timezone.utc)
    rows = (
        await db.scalars(
            select(WorkspaceProduct).where(
                WorkspaceProduct.clinic_id == clinic_id,
                WorkspaceProduct.product_id.in_(product_ids),
                WorkspaceProduct.status == EntitlementStatus.ENABLED,
            )
        )
    ).all()
    active = {
        row.product_id
        for row in rows
        if (row.valid_from is None or row.valid_from <= now)
        and (row.valid_until is None or row.valid_until > now + beyond)
    }
    return [p for p in product_ids if p in active]


async def free_products_ending(
    db: AsyncSession, clinic_id: UUID, product_ids: list[str], *, within: timedelta
) -> list[str]:
    """Products of the list whose access was not paid for and ends `within` this
    time. Access without an end date is never one of them."""
    ending = set(
        await db.scalars(
            select(WorkspaceProduct.product_id).where(
                WorkspaceProduct.clinic_id == clinic_id,
                WorkspaceProduct.product_id.in_(product_ids),
                WorkspaceProduct.source != EntitlementSource.PURCHASE,
                WorkspaceProduct.valid_until <= datetime.now(timezone.utc) + within,
            )
        )
    )
    return [p for p in product_ids if p in ending]
