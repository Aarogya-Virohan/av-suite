"""AV's invoices to the clinic: list and PDF.

A router of its own: every route in subscriptions.py answers 503 while payments
are off, and an issued invoice must stay available then.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Response

from app.api.v1.subscriptions import LIMIT_CLINIC, _identity, _limit, admin_only
from app.core.dependencies import AuthenticatedContextDep, SessionDep
from app.schemas.envelope import ResponseEnvelope
from app.services.subscriptions import invoice_files

router = APIRouter(dependencies=admin_only)


@router.get("/invoices", response_model=ResponseEnvelope[dict[str, Any]])
async def list_invoices(ctx: AuthenticatedContextDep, db: SessionDep):
    clinic_id, _ = await _identity(ctx, db)
    return {"data": await invoice_files.list_invoices(clinic_id), "meta": {}}


@router.get("/invoices/{invoice_id}/pdf", response_class=Response)
async def download_invoice(invoice_id: UUID, ctx: AuthenticatedContextDep, db: SessionDep):
    clinic_id, _ = await _identity(ctx, db)
    await _limit(("sub-invoice-pdf-clinic", str(clinic_id), LIMIT_CLINIC))
    number, pdf = await invoice_files.invoice_pdf(clinic_id, invoice_id)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{number}.pdf"',
            "Cache-Control": "private, no-store",
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )
