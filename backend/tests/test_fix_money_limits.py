"""Money input that used to end in a server error or was saved wrong gets a clear 422
(BT-D2, BT-D7.money, BT-D10.money)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.models.billing import Invoice, InvoiceItem, Package, PatientPackage
from tests.test_be_fixes import make_clinic
from tests.test_fix_money_payments import API, make_invoice, pay, state

PACKAGE = {"name": "Back care", "total_sessions": 10, "price": "5000", "validity_days": 60}


def messages(res):
    detail = res.json()["detail"]
    return detail if isinstance(detail, str) else " ".join(d["msg"] for d in detail)


@pytest.fixture
async def shop(client, db_session):
    clinic, _a, headers, patient, _e = await make_clinic(db_session)

    async def post(path, body):
        return await client.post(f"{API}{path}", headers=headers, json=body)

    async def invoice(**body):
        return await post("/invoices", {"patient_id": str(patient.id), "issue_date": "2026-11-20T06:00:00Z", **body})

    return clinic, headers, patient, post, invoice


def line(price="100", quantity=1, description="Session"):
    return {"description": description, "quantity": quantity, "unit_price": price}


@pytest.mark.parametrize("items,says", [
    ([line("100000000")], "too large"),
    ([line("99999999.99"), line("0.01")], "too large"),
    ([line("50000000", 2)], "too large"),
    ([line("0", 3_000_000_000)], "too large"),
    ([line("10.005")], "2 decimals"),
    ([line("1e400")], "too large"),
    ([line(description="   ")], "Enter a description"),
    ([line(description="x" * 256)], "at most 255"),
])
async def test_invoice_lines(shop, items, says):
    *_, invoice = shop
    for body in ({"items": items}, {"line_items": items}):
        res = await invoice(**body)
        assert res.status_code == 422, res.text
        assert says in messages(res)


@pytest.mark.parametrize("entry", [
    line("-900"), line("abc"), line(None), line(quantity="abc"), line(quantity=None), line(quantity=0), line(quantity=1.5),
])
async def test_old_line_items_input(shop, entry):
    *_, invoice = shop
    res = await invoice(line_items=[line("1000"), entry])
    assert res.status_code == 422 and "every invoice line" in messages(res), res.text


async def test_what_worked_still_works(shop, client):
    _c, headers, _p, _post, invoice = shop
    res = await invoice(items=[line("99999999.99")])
    assert res.status_code == 201 and res.json()["total_amount"] == "99999999.99"
    res = await invoice(items=[line(1234.5, 3, "  Session \u0939\u093f\u0902\u0926\u0940 " + "y" * 200)])
    assert res.status_code == 201 and res.json()["total_amount"] == "3703.50"
    assert res.json()["items"][0]["description"].startswith("Session")
    res = await invoice(items=[line("100.000")])
    assert res.status_code == 201
    # older input: defaults, text numbers, "amount" instead of "unit_price"
    res = await invoice(line_items=[{"amount": "250"}, {"description": "Tape", "quantity": "2", "unit_price": "50.50"}])
    assert res.status_code == 201, res.text
    assert res.json()["total_amount"] == "351.00" and len(res.json()["items"]) == 2
    # a calculated discount with more decimals is still rounded, not refused (here exactly 20%)
    res = await invoice(items=[line("333.33")], discount_amount=66.666)
    assert res.status_code == 201 and res.json()["total_amount"] == "266.66" and res.json()["discount_amount"] == "66.67"
    res = await invoice(items=[line("1000")], discount_amount=66.666)
    assert res.status_code == 201 and res.json()["discount_amount"] == "66.67" and res.json()["total_amount"] == "933.33"


async def test_totals_with_tax_and_changes(shop, client):
    _c, headers, _p, _post, invoice = shop
    res = await invoice(items=[line("99999999")], tax_percent="18")
    assert res.status_code == 422 and "too large" in messages(res)
    inv = (await invoice(items=[line("99999999")])).json()
    for body, says in (({"tax_percent": "18"}, "too large"), ({"discount_amount": None}, "cannot be empty"),
                       ({"tax_amount": None}, "cannot be empty"), ({"status": None}, "cannot be empty"),
                       ({"tax_amount": "100000000"}, "too large")):
        res = await client.patch(f"{API}/invoices/{inv['id']}", headers=headers, json=body)
        assert res.status_code == 422 and says in messages(res), res.text
    assert await state(client, headers, inv) == ("issued", "99999999.00", "0.00")
    # null still removes a percent
    pct = (await invoice(items=[line("1000")], discount_percent="10")).json()
    res = await client.patch(f"{API}/invoices/{pct['id']}", headers=headers, json={"discount_percent": None, "discount_amount": "50"})
    assert res.status_code == 200 and res.json()["total_amount"] == "950.00" and res.json()["discount_percent"] is None


async def test_payments(shop, client):
    _c, headers, patient, _post, _i = shop
    inv = await make_invoice(client, headers, patient.id)
    for amount, says in (("0.001", "2 decimals"), ("100.005", "2 decimals"), ("1000000000", "too large")):
        res = await pay(client, headers, inv, amount)
        assert res.status_code == 422 and says in messages(res), res.text
    res = await client.post(f"{API}/payments", headers=headers, json={
        "invoice_id": inv["id"], "patient_id": inv["patient_id"], "amount": "10", "payment_method": "upi",
        "payment_date": "2026-11-21T06:00:00Z", "transaction_reference": "9" * 256})
    assert res.status_code == 422 and "at most 255" in messages(res)
    assert await state(client, headers, inv) == ("issued", "1000.00", "0.00")
    assert (await pay(client, headers, inv, "0.01")).status_code == 201
    assert (await pay(client, headers, inv, 999.99)).status_code == 201
    assert await state(client, headers, inv) == ("paid", "1000.00", "1000.00")


@pytest.mark.parametrize("field,value,says", [
    ("price", "100000000", "too large"), ("price", "10.001", "2 decimals"), ("name", "  ", "Enter a name"),
    ("name", "n" * 256, "at most 255"), ("total_sessions", 3_000_000_000, "too large"),
    ("validity_days", 3_000_000_000, "too large"),
])
async def test_packages(shop, client, field, value, says):
    _c, headers, patient, post, _i = shop
    res = await post("/packages", {**PACKAGE, field: value})
    assert res.status_code == 422 and says in messages(res), res.text
    made = await post("/packages", {**PACKAGE, "name": "  Back care "})
    assert made.status_code == 201 and made.json()["name"] == "Back care"
    for bad in (value, None):
        res = await client.patch(f"{API}/packages/{made.json()['id']}", headers=headers, json={field: bad})
        assert res.status_code == 422, res.text


async def test_patient_packages(shop, client):
    _c, headers, patient, post, _i = shop
    sale = {"patient_id": str(patient.id), "package_name": "P", "total_sessions": 5, "price": "10"}
    path = f"/patients/{patient.id}/packages"
    for bad in ({"price": "100000000"}, {"package_name": " "}, {"package_name": "p" * 256}, {"total_sessions": 3_000_000_000}):
        assert (await post(path, {**sale, **bad})).status_code == 422
    sold = (await post(path, sale)).json()
    url = f"{API}/patient-packages/{sold['id']}"
    for bad in ({"completed_sessions": None}, {"status": None}):
        assert (await client.patch(url, headers=headers, json=bad)).status_code == 422
    assert (await client.patch(url, headers=headers, json={"completed_sessions": 2, "expires_at": None})).status_code == 200


async def test_old_rows_stay_readable(shop, client, db_session):
    clinic, headers, patient, _post, _i = shop
    inv = Invoice(clinic_id=clinic.id, patient_id=patient.id, invoice_number="INV-0001", status="unpaid",
                  issue_date=datetime.now(timezone.utc), subtotal=Decimal("10"), total_amount=Decimal("10"))
    inv.items = [InvoiceItem(clinic_id=clinic.id, description="   ", quantity=1, unit_price=Decimal("10"), total_price=Decimal("10"))]
    db_session.add_all([
        inv, Package(clinic_id=clinic.id, name=" ", total_sessions=1, price=Decimal("1"), validity_days=1),
        PatientPackage(clinic_id=clinic.id, patient_id=patient.id, package_name="", total_sessions=1, price=Decimal("1")),
    ])
    await db_session.commit()
    for path in ("/invoices", "/packages", f"/patients/{patient.id}/packages"):
        res = await client.get(f"{API}{path}", headers=headers)
        assert res.status_code == 200 and res.json()["total"] == 1, res.text


async def test_messages_carry_no_ids(shop, client):
    _c, headers, patient, post, invoice = shop
    nobody = "00000000-0000-4000-8000-000000000001"
    inv = (await invoice(items=[line("100")])).json()
    pay_body = {"invoice_id": inv["id"], "patient_id": inv["patient_id"], "amount": "10", "payment_method": "cash",
                "payment_date": "2026-11-21T06:00:00Z"}
    answers = [
        await invoice(patient_id=nobody, items=[line()]), await invoice(appointment_id=nobody, items=[line()]),
        await post("/payments", {**pay_body, "invoice_id": nobody}), await post("/payments", {**pay_body, "patient_id": nobody}),
        await post("/payments", {**pay_body, "amount": "101"}), await post(f"/payments/{nobody}/void", {"reason": "wrong one"}),
        await client.get(f"{API}/invoices/{nobody}", headers=headers), await client.get(f"{API}/packages/{nobody}", headers=headers),
        await client.get(f"{API}/patient-packages/{nobody}", headers=headers),
    ]
    assert [r.status_code for r in answers] == [400, 400, 404, 400, 400, 404, 404, 404, 404]
    for res in answers:
        assert "-" not in messages(res) and "clinic" not in messages(res), res.text


async def test_rows_the_old_server_saved_do_not_break_the_lists(shop, client, db_session):
    """The old server answered 500 to a negative line or a 0.001 payment but had saved it;
    after that the whole list of the clinic failed."""
    from app.models.billing import Payment

    clinic, headers, patient, _post, _i = shop
    inv = Invoice(clinic_id=clinic.id, patient_id=patient.id, invoice_number="INV-0002", status="issued",
                  issue_date=datetime.now(timezone.utc), subtotal=Decimal("-5"), total_amount=Decimal("-5"),
                  discount_amount=Decimal("-1"), tax_amount=Decimal("-1"))
    inv.items = [InvoiceItem(clinic_id=clinic.id, description="y", quantity=0, unit_price=Decimal("-900"), total_price=Decimal("-900"))]
    db_session.add(inv)
    await db_session.flush()
    db_session.add_all([
        Payment(clinic_id=clinic.id, patient_id=patient.id, invoice_id=inv.id, amount=Decimal("0"), payment_method="cash",
                payment_date=datetime.now(timezone.utc)),
        Package(clinic_id=clinic.id, name="p", total_sessions=0, price=Decimal("-1"), validity_days=0),
        PatientPackage(clinic_id=clinic.id, patient_id=patient.id, package_name="p", total_sessions=0, price=Decimal("-1")),
    ])
    await db_session.commit()
    for path in ("/invoices", f"/invoices/{inv.id}", "/payments", "/packages", f"/patients/{patient.id}/packages"):
        res = await client.get(f"{API}{path}", headers=headers)
        assert res.status_code == 200, (path, res.text)
    row = (await client.get(f"{API}/invoices", headers=headers)).json()["items"][0]
    assert Decimal(row["items"][0]["unit_price"]) == -900
