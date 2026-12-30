"""The PDF of a cancelled invoice says so and asks for nothing (BT-B2)."""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal

import pytest

from app.services.invoice_pdf import IST, InvoiceDoc, InvoiceLine, ReceiptPayment, build_invoice_html


def doc(status="issued", kind="invoice", paid="0", pay_status="completed"):
    payment = ReceiptPayment(datetime(2026, 11, 21, 12, 0, tzinfo=IST), "cash", None, Decimal("400"),
                             status=pay_status, receipt_number="RCP-2627-000001")
    return InvoiceDoc(
        kind=kind, invoice_number="INV-2627-000001", status=status,
        issue_date=datetime(2026, 11, 20, 12, 0, tzinfo=IST), due_date=None,
        clinic_name="Grove Physio", patient_name="Asha Rao",
        subtotal=Decimal("700"), total_amount=Decimal("700"), paid_amount=Decimal(paid),
        items=[InvoiceLine("Session", 1, Decimal("700"), Decimal("700"))],
        payments=[payment] if kind == "receipt" else [], payment=payment if kind == "receipt" else None,
    )


def words(d):
    body = build_invoice_html(d).split("<body>")[1]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body))


@pytest.mark.parametrize("paid", ["0", "400"])
def test_cancelled_invoice(paid):
    text = words(doc("cancelled", paid=paid))
    assert "CANCELLED" in text and "No amount is due" in text
    assert "Balance Rs. 0.00" in text and "Total Rs. 700.00" in text


@pytest.mark.parametrize("status,paid,balance", [
    ("draft", "0", "700.00"), ("issued", "0", "700.00"), ("unpaid", "0", "700.00"),
    ("overdue", "0", "700.00"), ("partial", "400", "300.00"), ("paid", "700", "0.00"),
])
def test_every_other_invoice_is_unchanged(status, paid, balance):
    text = words(doc(status, paid=paid))
    assert "CANCELLED" not in text and f"Balance Rs. {balance}" in text


def test_receipts():
    assert "Balance due Rs. 300.00" in words(doc("partial", "receipt", "400"))
    assert "VOIDED" not in words(doc("partial", "receipt", "400"))
    text = words(doc("cancelled", "receipt", "400"))
    assert "INVOICE CANCELLED" in text and "Balance due Rs. 0.00" in text
    assert "VOIDED" in words(doc("unpaid", "receipt", "0", "voided"))
