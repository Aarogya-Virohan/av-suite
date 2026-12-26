"""AV's GST invoice row for one captured payment (the PDF is a later step).

The number comes from subscription_document_counters in the caller's
transaction, so a rollback leaves no gap.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.clinic import Clinic
from app.models.subscription import (
    CheckoutSession,
    SubscriptionDocumentCounter,
    SubscriptionInvoice,
    SubscriptionPayment,
    SubscriptionPlan,
)
from app.services.document_numbers import financial_year
from app.services.subscriptions.settings import payment_config
from app.services.subscriptions.states import gstin_matches, normalize_state

DOC_TYPE = "AVS"


async def next_invoice_number(db: AsyncSession, issued_at: datetime) -> str:
    period = financial_year(issued_at)
    statement = pg_insert(SubscriptionDocumentCounter).values(
        doc_type=DOC_TYPE, period=period, last_number=1
    )
    statement = statement.on_conflict_do_update(
        index_elements=[
            SubscriptionDocumentCounter.doc_type,
            SubscriptionDocumentCounter.period,
        ],
        set_={"last_number": SubscriptionDocumentCounter.last_number + 1},
    ).returning(SubscriptionDocumentCounter.last_number)
    number = int((await db.execute(statement)).scalar_one())
    return f"{DOC_TYPE}-{period}-{number:06d}"


async def issue_invoice(
    db: AsyncSession,
    *,
    payment: SubscriptionPayment,
    plan: SubscriptionPlan,
    clinic: Clinic,
    checkout: CheckoutSession | None,
) -> None:
    """Add the invoice of `payment` unless it exists or the seller details are
    not configured. The buyer is read from the checkout first, then the clinic."""
    config = payment_config()
    if config is None or not config.seller_state or not config.sac_code:
        return
    if await db.scalar(
        select(SubscriptionInvoice.id).where(SubscriptionInvoice.payment_id == payment.id)
    ):
        return

    def first(name: str):
        return (getattr(checkout, name, None) if checkout else None) or getattr(clinic, name, None)

    state = normalize_state(first("state"))
    if state is None:
        return
    gstin = (first("gstin") or "").strip().upper() or None
    if gstin and not gstin_matches(gstin, state):
        gstin = None
    address = ", ".join(
        part for part in (first("address_line"), first("city"), state, first("pincode")) if part
    )

    taxable = plan.price_paise
    tax = payment.amount_paise - taxable
    cgst = sgst = igst = 0
    if state == config.seller_state:
        cgst = tax // 2
        sgst = tax - cgst
    else:
        igst = tax

    issued_at = datetime.now(timezone.utc)
    db.add(
        SubscriptionInvoice(
            clinic_id=clinic.id,
            payment_id=payment.id,
            number=await next_invoice_number(db, issued_at),
            issued_at=issued_at,
            buyer_name=(checkout.clinic_name if checkout else None) or clinic.name,
            buyer_address=address or None,
            buyer_gstin=gstin,
            place_of_supply=state,
            sac_code=config.sac_code,
            description=f"AV Suite subscription: {plan.name}"[:255],
            taxable_paise=taxable,
            gst_rate=plan.gst_rate,
            cgst_paise=cgst,
            sgst_paise=sgst,
            igst_paise=igst,
            total_paise=payment.amount_paise,
            currency=payment.currency,
        )
    )
