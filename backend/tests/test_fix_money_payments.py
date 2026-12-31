"""Payments: no future date (LIVE-B4), none on a cancelled or draft invoice (BT-B1),
one void per payment (BT-D4)."""

from __future__ import annotations

import asyncio
from datetime import datetime, time, timedelta
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, update

from app.core.config import settings
from app.core.database import get_db
from app.core.timezone import CLINIC_TZ, clinic_today
from app.enums.billing import InvoiceStatus
from app.main import app
from app.models.audit import AuditLog
from app.models.billing import Invoice, Payment
from tests.test_be_fixes import make_clinic

API = settings.API_V1_PREFIX


async def make_invoice(client, headers, patient_id, price="1000.00", **extra):
    res = await client.post(f"{API}/invoices", headers=headers, json={
        "patient_id": str(patient_id), "issue_date": "2026-11-20T06:00:00Z",
        "items": [{"description": "Session", "quantity": 1, "unit_price": price}], **extra,
    })
    assert res.status_code == 201, res.text
    return res.json()


async def pay(client, headers, inv, amount="100.00", when="2026-11-21T06:00:00Z"):
    return await client.post(f"{API}/payments", headers=headers, json={
        "invoice_id": inv["id"], "patient_id": inv["patient_id"], "amount": amount,
        "payment_method": "cash", "payment_date": when,
    })


async def state(client, headers, inv):
    body = (await client.get(f"{API}/invoices/{inv['id']}", headers=headers)).json()
    return body["status"], body["total_amount"], body["paid_amount"]


@pytest.fixture
async def own_sessions(sessionmaker, client):
    """Every request gets its own database session, as on the server (needed for races)."""
    async def fresh():
        async with sessionmaker() as session:
            yield session

    previous = app.dependency_overrides[get_db]
    app.dependency_overrides[get_db] = fresh
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides[get_db] = previous


async def test_payment_date_after_today_in_india_is_refused(client, db_session):
    _c, _a, headers, patient, _e = await make_clinic(db_session)
    inv = await make_invoice(client, headers, patient.id)
    today = clinic_today()
    midnight = datetime.combine(today + timedelta(days=1), time(0, 0), tzinfo=CLINIC_TZ)
    for when in (midnight.isoformat(), "2027-12-30T06:30:00Z", "9999-12-31T23:59:59Z"):
        res = await pay(client, headers, inv, when=when)
        assert res.status_code == 422, (when, res.text)
        assert "future" in res.text
    # No receipt number of the next financial year was used up.
    assert await db_session.scalar(select(func.count()).select_from(Payment).where(Payment.invoice_id == UUID(inv["id"]))) == 0
    # The last minute of today in India, and any earlier day, stay allowed.
    for when in ((midnight - timedelta(minutes=1)).isoformat(), "2024-02-29T06:30:00Z", "2026-11-21"):
        res = await pay(client, headers, inv, when=when)
        assert res.status_code == 201, (when, res.text)


async def test_no_payment_on_a_cancelled_invoice(client, db_session):
    _c, _a, headers, patient, _e = await make_clinic(db_session)
    inv = await make_invoice(client, headers, patient.id)
    assert (await client.patch(f"{API}/invoices/{inv['id']}", headers=headers,
                               json={"status": "cancelled", "cancel_reason": "mistake"})).status_code == 200
    for path in ("/payments", f"/invoices/{inv['id']}/payments"):
        res = await client.post(f"{API}{path}", headers=headers, json={
            "invoice_id": inv["id"], "patient_id": inv["patient_id"], "amount": "100",
            "payment_method": "cash", "payment_date": "2026-11-21T06:00:00Z"})
        assert res.status_code == 409 and "cancelled" in res.json()["detail"], res.text
    assert await state(client, headers, inv) == ("cancelled", "1000.00", "0.00")


async def test_no_payment_on_a_draft_but_on_every_open_state(client, db_session):
    _c, _a, headers, patient, _e = await make_clinic(db_session)
    for status, code in ((InvoiceStatus.DRAFT, 409), (InvoiceStatus.ISSUED, 201), (InvoiceStatus.UNPAID, 201),
                         (InvoiceStatus.PARTIAL, 201), (InvoiceStatus.OVERDUE, 201)):
        inv = await make_invoice(client, headers, patient.id)
        await db_session.execute(update(Invoice).where(Invoice.id == UUID(inv["id"])).values(status=status))
        await db_session.commit()
        res = await pay(client, headers, inv, "400")
        assert res.status_code == code, (status, res.text)
    assert (await state(client, headers, inv))[0] == "partial"


async def test_two_voids_at_once_one_succeeds_one_audit_row(own_sessions, client, db_session):
    _c, _a, headers, patient, _e = await make_clinic(db_session)
    for _ in range(3):
        inv = await make_invoice(own_sessions, headers, patient.id)
        payment = (await pay(own_sessions, headers, inv, "400")).json()
        answers = await asyncio.gather(*(
            own_sessions.post(f"{API}/payments/{payment['id']}/void", headers=headers, json={"reason": why})
            for why in ("wrong amount", "other reason", "third reason")))
        assert sorted(r.status_code for r in answers) == [200, 409, 409], [r.text for r in answers]
        rows = await db_session.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.entity_id == UUID(payment["id"]), AuditLog.action == "void"))
        assert rows == 1
        winner = next(r.json() for r in answers if r.status_code == 200)
        kept = (await own_sessions.get(f"{API}/payments/{payment['id']}", headers=headers)).json()
        assert kept["void_reason"] == winner["void_reason"]
        assert await state(own_sessions, headers, inv) == ("unpaid", "1000.00", "0.00")


async def test_payment_and_cancel_at_once_never_both(own_sessions, client, db_session):
    _c, _a, headers, patient, _e = await make_clinic(db_session)
    for _ in range(4):
        inv = await make_invoice(own_sessions, headers, patient.id)
        paid, cancelled = await asyncio.gather(
            pay(own_sessions, headers, inv, "400"),
            own_sessions.patch(f"{API}/invoices/{inv['id']}", headers=headers,
                               json={"status": "cancelled", "cancel_reason": "mistake"}))
        assert sorted((paid.status_code, cancelled.status_code)) in ([200, 409], [201, 409]), (paid.text, cancelled.text)
        assert await state(own_sessions, headers, inv) in (("cancelled", "1000.00", "0.00"), ("partial", "1000.00", "400.00"))
