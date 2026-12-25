"""The clinic's list of AV invoices, and the one stored PDF of each.

The PDF is built once, at the first download, and the stored file is what every
later download returns. A change of the clinic, the seller settings or the
template can never reach an invoice that was already given out.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import Callable
from typing import Any
from uuid import UUID

from sqlalchemy import func, select

from app.core.database import AsyncSessionLocal
from app.core.storage import storage_client
from app.exceptions import BaseAppException
from app.models.subscription import SubscriptionInvoice, SubscriptionPayment, SubscriptionRefund
from app.services.subscriptions import errors
from app.services.subscriptions.invoice_template import build_html, render
from app.services.subscriptions.settings import SellerDetails, seller_details

logger = logging.getLogger(__name__)

FOLDER = "subscription-invoices"


def _file_unavailable() -> BaseAppException:
    return BaseAppException(
        "We could not open this invoice right now. Please try again in a few minutes.",
        "INVOICE_FILE_UNAVAILABLE",
        503,
    )


def _not_ready() -> BaseAppException:
    return BaseAppException(
        "This invoice is not ready to download yet. Please contact AV support.",
        "INVOICE_NOT_READY",
        409,
    )


async def list_invoices(clinic_id: UUID) -> dict[str, Any]:
    refunded = (
        select(func.coalesce(func.sum(SubscriptionRefund.amount_paise), 0))
        .where(
            SubscriptionRefund.payment_id == SubscriptionInvoice.payment_id,
            SubscriptionRefund.status == "processed",
        )
        .scalar_subquery()
    )
    async with AsyncSessionLocal() as db:
        rows = await db.execute(
            select(SubscriptionInvoice, refunded)
            .where(SubscriptionInvoice.clinic_id == clinic_id)
            .order_by(SubscriptionInvoice.issued_at.desc(), SubscriptionInvoice.number.desc())
        )
        return {
            "invoices": [
                {
                    "id": str(invoice.id),
                    "number": invoice.number,
                    "issued_at": invoice.issued_at.isoformat(),
                    "description": invoice.description,
                    "total_paise": invoice.total_paise,
                    "currency": invoice.currency,
                    "refunded_paise": int(refunded_paise),
                }
                for invoice, refunded_paise in rows
            ]
        }


async def _storage(call: Callable[..., Any], *args: Any) -> Any:
    """Run one storage call in a thread; any failure is a calm 503.

    Every exception on purpose: when a gateway answers with a page that is not
    JSON, the storage library raises a ValueError or AttributeError that
    storage_client does not turn into StorageUnavailableError.
    """
    try:
        return await asyncio.to_thread(call, *args)
    except Exception as exc:
        logger.warning("Subscription invoice storage call failed: %s", type(exc).__name__)
        raise _file_unavailable() from exc


def _seller_for(invoice: SubscriptionInvoice) -> SellerDetails:
    """The seller to print. The tax kind on the row was decided with the seller
    state of that day, so a state that no longer fits it is not printed."""
    seller = seller_details()
    if seller is None:
        raise _not_ready()
    same_state = seller.state == invoice.place_of_supply
    if (invoice.igst_paise and same_state) or (
        invoice.cgst_paise + invoice.sgst_paise and not same_state
    ):
        logger.error("A subscription invoice does not fit SUBSCRIPTION_SELLER_STATE.")
        raise _not_ready()
    return seller


async def invoice_pdf(clinic_id: UUID, invoice_id: UUID) -> tuple[str, bytes]:
    """(invoice number, PDF). Builds and stores the file at the first call."""
    own = (SubscriptionInvoice.id == invoice_id, SubscriptionInvoice.clinic_id == clinic_id)
    async with AsyncSessionLocal() as db:
        found = (
            await db.execute(
                select(SubscriptionInvoice.number, SubscriptionInvoice.pdf_path).where(*own)
            )
        ).one_or_none()
    if found is None:
        raise errors.not_found("This invoice")
    number, path = found

    if path is None:
        # The row lock is held until the path is saved: a second first request
        # waits here, then sees the path and reads the same file.
        async with AsyncSessionLocal() as db, db.begin():
            invoice, payment_ref = (
                await db.execute(
                    select(SubscriptionInvoice, SubscriptionPayment.razorpay_payment_id)
                    .join(SubscriptionPayment, SubscriptionPayment.id == SubscriptionInvoice.payment_id)
                    .where(*own)
                    .with_for_update(of=SubscriptionInvoice)
                )
            ).one()
            path = invoice.pdf_path
            pdf = None
            if path is None:
                document = build_html(invoice, _seller_for(invoice), payment_ref)
                pdf = await asyncio.to_thread(render, document)
                # upload_file overwrites. With the content's hash in the name, an
                # upload that timed out here but still lands later cannot change
                # the file that a retry has saved.
                digest = hashlib.sha256(pdf).hexdigest()
                path = f"{FOLDER}/{clinic_id}/{number}-{digest}.pdf"
                await _storage(storage_client.upload_file, path, pdf, "application/pdf")
                invoice.pdf_path = path
        if pdf is not None:
            return number, pdf

    return number, await _storage(storage_client.download_file, path)
