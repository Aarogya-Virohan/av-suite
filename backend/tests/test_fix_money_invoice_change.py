"""PATCH /invoices/{id} respects the payments (BT-B4), cancel only once (BT-B6), a free
invoice is paid at once (BT-D3)."""

from __future__ import annotations

import asyncio
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select, update

from app.enums.billing import InvoiceStatus
from app.models.audit import AuditLog
from app.models.billing import Invoice
from tests.test_be_fixes import make_clinic
from tests.test_fix_money_payments import API, make_invoice, own_sessions, pay, state  # noqa: F401

CANCEL = {"status": "cancelled", "cancel_reason": "Billed twice"}


async def setup(client, db, paid=None, **extra):
    _c, _a, headers, patient, _e = await make_clinic(db)
    inv = await make_invoice(client, headers, patient.id, **extra)
    if paid:
        assert (await pay(client, headers, inv, paid)).status_code == 201

    async def patch(**body):
        return await client.patch(f"{API}/invoices/{inv['id']}", headers=headers, json=body)

    async def force(**values):
        await db.execute(update(Invoice).where(Invoice.id == UUID(inv["id"])).values(**values))
        await db.commit()

    async def now():
        return await state(client, headers, inv)

    return headers, inv, patch, force, now


async def test_total_never_falls_below_what_is_paid(client, db_session):
    *_, patch, _f, now = await setup(client, db_session, paid="1000")
    for body in ({"discount_percent": "20"}, {"discount_amount": "0.01"}):
        res = await patch(**body)
        assert res.status_code == 409 and "already paid" in res.json()["detail"], res.text
    assert await now() == ("paid", "1000.00", "1000.00")


async def test_balance_and_status_follow_a_changed_total(client, db_session):
    *_, patch, _f, now = await setup(client, db_session, paid="1000")
    assert (await patch(tax_percent="18")).status_code == 200
    assert await now() == ("partial", "1180.00", "1000.00")
    assert (await patch(tax_percent="0")).status_code == 200
    assert await now() == ("paid", "1000.00", "1000.00")

    *_, patch, _f, now = await setup(client, db_session, paid="800")
    assert (await patch(discount_percent="20")).status_code == 200  # exactly what is paid
    assert await now() == ("paid", "800.00", "800.00")

    # Nothing paid: an issued invoice stays issued.
    *_, patch, _f, now = await setup(client, db_session)
    assert (await patch(discount_percent="10")).status_code == 200
    assert await now() == ("issued", "900.00", "0.00")


async def test_a_discount_above_the_subtotal_is_refused(client, db_session):
    *_, patch, _f, now = await setup(client, db_session)
    res = await patch(discount_amount="1500", discount_reason="typing mistake")
    assert res.status_code == 400, res.text
    assert await now() == ("issued", "1000.00", "0.00")


async def test_status_cannot_contradict_the_payments(client, db_session):
    *_, patch, _f, now = await setup(client, db_session)
    for status in ("paid", "partial"):
        assert (await patch(status=status)).status_code == 409
    assert await now() == ("issued", "1000.00", "0.00")
    assert (await patch(status="overdue")).status_code == 200
    assert (await now())[0] == "overdue"
    assert (await patch(status="unpaid", notes="called")).status_code == 200
    assert (await now())[0] == "unpaid"

    *_, patch, _f, now = await setup(client, db_session, paid="1000")
    for status in ("issued", "unpaid", "overdue", "partial"):
        assert (await patch(status=status)).status_code == 409, status
    # The same value sent back with another field is no change.
    assert (await patch(status="paid", notes="ok")).status_code == 200
    assert await now() == ("paid", "1000.00", "1000.00")


async def test_status_is_set_in_the_same_call_that_changes_the_total(client, db_session):
    *_, patch, _f, now = await setup(client, db_session, paid="800")
    assert (await patch(status="paid", discount_percent="20")).status_code == 200
    assert await now() == ("paid", "800.00", "800.00")


async def test_cancel_rules(client, db_session):
    headers, inv, patch, _f, now = await setup(client, db_session, paid="400")
    res = await patch(**CANCEL)
    assert res.status_code == 409 and "Void the payments" in res.json()["detail"], res.text
    assert await now() == ("partial", "1000.00", "400.00")
    payment = (await client.get(f"{API}/payments", headers=headers, params={"invoice_id": inv["id"]})).json()["items"][0]
    assert (await client.post(f"{API}/payments/{payment['id']}/void", headers=headers, json={"reason": "wrong amount"})).status_code == 200
    assert (await patch(**CANCEL)).status_code == 200
    for status in ("issued", "unpaid", "paid", "partial", "overdue", "draft"):
        assert (await patch(status=status)).status_code == 409, status
    assert await now() == ("cancelled", "1000.00", "0.00")
    # Notes on a cancelled invoice can still be written.
    assert (await patch(notes="Patient informed")).status_code == 200
    assert await now() == ("cancelled", "1000.00", "0.00")


async def test_every_open_state_without_money_can_be_cancelled(client, db_session):
    for status in ("draft", "issued", "unpaid", "overdue"):
        *_, patch, force, now = await setup(client, db_session)
        await force(status=InvoiceStatus(status))
        assert (await patch(**CANCEL)).status_code == 200, status
        assert (await now())[0] == "cancelled"


async def test_cancel_twice_one_audit_row(own_sessions, client, db_session):  # noqa: F811
    _c, _a, headers, patient, _e = await make_clinic(db_session)
    inv = await make_invoice(own_sessions, headers, patient.id)
    answers = await asyncio.gather(*(
        own_sessions.patch(f"{API}/invoices/{inv['id']}", headers=headers, json={**CANCEL, "cancel_reason": why})
        for why in ("Billed twice", "Wrong patient", "Third click")))
    assert sorted(r.status_code for r in answers) == [200, 409, 409], [r.text for r in answers]
    kept = (await own_sessions.get(f"{API}/invoices/{inv['id']}", headers=headers)).json()
    winner = next(r.json() for r in answers if r.status_code == 200)
    assert kept["cancel_reason"] == winner["cancel_reason"]
    assert await db_session.scalar(select(func.count()).select_from(AuditLog).where(
        AuditLog.entity_id == UUID(inv["id"]), AuditLog.action == "update")) == 1


async def test_old_invoices_keep_their_stored_amounts(client, db_session):
    """Rows from before the rules (no percent, odd rounding, total below paid, hand-set status)
    can be read, noted and listed without any amount or status changing."""
    old = [
        dict(discount_percent=None, tax_percent=None, discount_amount=Decimal("100"), total_amount=Decimal("900")),
        dict(discount_percent=Decimal("33.33"), discount_amount=Decimal("333.00"), total_amount=Decimal("667.00")),
        dict(total_amount=Decimal("800"), paid_amount=Decimal("1000"), status=InvoiceStatus.PAID),
        dict(status=InvoiceStatus.PAID),
        dict(paid_amount=Decimal("400"), status=InvoiceStatus.CANCELLED),
    ]
    for values in old:
        headers, inv, patch, force, now = await setup(client, db_session)
        await force(**values)
        before = await now()
        assert (await client.get(f"{API}/invoices", headers=headers)).status_code == 200
        assert (await client.get(f"{API}/invoices/{inv['id']}/pdf/download", headers=headers)).status_code == 200
        res = await patch(notes="Called patient", due_date="2026-12-01T06:00:00Z")
        assert res.status_code == 200, res.text
        assert await now() == before
        if "discount_amount" in values:
            assert Decimal(res.json()["discount_amount"]) == values["discount_amount"]


async def test_free_invoice_is_paid_at_once(client, db_session):
    for extra in ({"discount_percent": "100", "discount_reason": "staff family"}, {"price": "0"}):
        headers, inv, patch, _f, now = await setup(client, db_session, **extra)
        assert inv["status"] == "paid" and inv["total_amount"] == "0.00"
        for kind in ("invoice", "receipt"):
            pdf = await client.get(f"{API}/invoices/{inv['id']}/pdf/download", headers=headers, params={"kind": kind})
            assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
        assert (await pay(client, headers, inv, "0.01")).status_code == 400
        assert (await patch(**CANCEL)).status_code == 200

    # The discount is taken back: there is something to pay again.
    *_, patch, _f, now = await setup(client, db_session, discount_percent="100", discount_reason="staff family")
    assert (await patch(discount_percent="0")).status_code == 200
    assert await now() == ("unpaid", "1000.00", "0.00")
    assert (await patch(discount_percent="100", discount_reason="staff family")).status_code == 200
    assert await now() == ("paid", "0.00", "0.00")


async def test_free_invoice_in_the_analytics(client, db_session):
    headers, _inv, _p, _f, _n = await setup(client, db_session, discount_percent="100", discount_reason="staff family")
    res = await client.get(f"{API}/analytics/overview", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json().get("data") or res.json()
    body = body["revenue"]
    assert body["paid_invoices_count"] == 1 and Decimal(str(body["outstanding_amount"])) == 0
