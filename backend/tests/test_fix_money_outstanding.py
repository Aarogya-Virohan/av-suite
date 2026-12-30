"""GET /invoices/outstanding-balance counts every open invoice (BT-B3)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from app.enums.billing import InvoiceStatus as S
from app.models.billing import Invoice
from tests.test_be_fixes import make_clinic
from tests.test_fix_money_payments import API


async def test_outstanding_balance(client, db_session):
    clinic, _a, headers, patient, _e = await make_clinic(db_session)
    other, _a2, other_headers, other_patient, _e2 = await make_clinic(db_session)

    async def balance(h=headers, **params):
        res = await client.get(f"{API}/invoices/outstanding-balance", headers=h, params=params)
        assert res.status_code == 200, res.text
        return res.json()

    assert await balance() == {"outstanding_balance": "0.00"}

    def row(c, p, n, status, total="10.00", paid="0.00", **kw):
        return Invoice(clinic_id=c.id, patient_id=p.id, invoice_number=f"T-{n}", status=status,
                       issue_date=datetime.now(timezone.utc), subtotal=Decimal(total),
                       total_amount=Decimal(total), paid_amount=Decimal(paid), **kw)

    db_session.add_all([row(clinic, patient, i, S.ISSUED) for i in range(105)])
    db_session.add_all([
        row(clinic, patient, "part", S.PARTIAL, "100.00", "40.50"),
        row(clinic, patient, "paid", S.PAID, "100.00", "100.00"),
        row(clinic, patient, "gone", S.CANCELLED, "100.00"),
        row(clinic, patient, "draft", S.DRAFT, "100.00"),
        row(clinic, patient, "over", S.PARTIAL, "80.00", "100.00"),  # old row: more paid than billed
        row(clinic, patient, "removed", S.ISSUED, "100.00", deleted_at=datetime.now(timezone.utc)),
        row(other, other_patient, "x", S.ISSUED, "7.00"),
    ])
    await db_session.commit()
    assert await balance() == {"outstanding_balance": "1109.50"}
    assert await balance(patient_id=str(patient.id)) == {"outstanding_balance": "1109.50"}
    assert await balance(patient_id=str(other_patient.id)) == {"outstanding_balance": "0.00"}
    assert await balance(other_headers) == {"outstanding_balance": "7.00"}
