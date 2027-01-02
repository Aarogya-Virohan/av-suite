"""An invoice cannot be dated after today in India."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from uuid import UUID

from sqlalchemy import func, select, update

from app.core.timezone import CLINIC_TZ, clinic_today
from app.models.billing import Invoice
from tests.test_be_fixes import make_clinic
from tests.test_fix_money_payments import API, make_invoice, pay


async def test_issue_date_after_today_in_india_is_refused(client, db_session, monkeypatch):
    clinic, _a, headers, patient, _e = await make_clinic(db_session)
    today = clinic_today()

    async def create(when, **extra):
        return await client.post(f"{API}/invoices", headers=headers, json={
            "patient_id": str(patient.id), "issue_date": when,
            "items": [{"description": "Session", "quantity": 1, "unit_price": "10"}], **extra})

    def at(day, clock):
        return datetime.combine(day, clock, tzinfo=CLINIC_TZ).isoformat()

    tomorrow = today + timedelta(days=1)
    for when in (at(tomorrow, time(0, 0)), tomorrow.isoformat(), f"{tomorrow}T00:00:00", "9999-12-31T23:59:59Z"):
        res = await create(when)
        assert res.status_code == 422, (when, res.text)
        assert res.json()["detail"] == "The issue date cannot be in the future. Choose today or an earlier day."
    assert await db_session.scalar(select(func.count()).select_from(Invoice).where(Invoice.clinic_id == clinic.id)) == 0

    # Today until the last minute in India, past days, and a due date ahead.
    numbers = []
    for when in (at(today, time(23, 59, 59)), at(today, time(0, 0)), today.isoformat(), at(today - timedelta(days=400), time(9, 0))):
        res = await create(when, due_date=at(today + timedelta(days=30), time(0, 0)))
        assert res.status_code == 201, (when, res.text)
        numbers.append(res.json()["invoice_number"])
    assert numbers[0].endswith("000001"), "a refused invoice uses up no number"


async def test_early_morning_in_india_is_already_the_new_day(client, db_session, monkeypatch):
    """20:00 UTC is 01:30 of the next day in India."""
    from app.core import timezone as tz

    _c, _a, headers, patient, _e = await make_clinic(db_session)
    monkeypatch.setattr(tz, "utc_now", lambda: datetime(2026, 12, 10, 20, 0, tzinfo=tz.timezone.utc))
    for when, code in (("2026-12-11", 201), ("2026-12-10T20:00:00Z", 201), ("2026-12-12", 422), ("2026-12-11T18:30:00Z", 422)):
        res = await client.post(f"{API}/invoices", headers=headers, json={
            "patient_id": str(patient.id), "issue_date": when, "items": [{"description": "S", "quantity": 1, "unit_price": "1"}]})
        assert res.status_code == code, (when, res.text)


async def test_a_stored_future_invoice_stays_usable(client, db_session):
    _c, _a, headers, patient, _e = await make_clinic(db_session)
    inv = await make_invoice(client, headers, patient.id)
    later = datetime.combine(clinic_today() + timedelta(days=200), time(12, 0), tzinfo=CLINIC_TZ)
    await db_session.execute(update(Invoice).where(Invoice.id == UUID(inv["id"])).values(issue_date=later))
    await db_session.commit()
    url = f"{API}/invoices/{inv['id']}"
    assert (await client.get(url, headers=headers)).status_code == 200
    assert (await client.patch(url, headers=headers, json={"notes": "n", "due_date": later.isoformat()})).status_code == 200
    assert (await pay(client, headers, inv)).status_code == 201
