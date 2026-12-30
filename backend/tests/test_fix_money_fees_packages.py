"""Fixed fees (BT-D11), editing a package (LIVE-C2) and the joined Unpaid filter (LIVE-D24)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import update

from app.enums.billing import InvoiceStatus
from app.models.billing import Invoice
from app.models.clinic_fee_item import ClinicFeeItem
from tests.test_be_fixes import make_clinic
from tests.test_fix_money_payments import API, make_invoice, pay, state

GHOST = "00000000-0000-4000-8000-000000000001"


async def test_fixed_fee(client, db_session):
    clinic, _a, headers, patient, _e = await make_clinic(db_session)
    other, _a2, other_headers, other_patient, _e2 = await make_clinic(db_session)

    async def fee(name, price, editable):
        res = await client.post(f"{API}/settings/fee-items", headers=headers, json={
            "name": name, "category": "consultation", "default_price": price, "price_editable": editable})
        assert res.status_code == 201, res.text
        return res.json()

    async def bill(description, price, *, h=headers, p=patient, key="items", **extra):
        return await client.post(f"{API}/invoices", headers=h, json={
            "patient_id": str(p.id), "issue_date": "2026-11-20T06:00:00Z",
            key: [{"description": description, "quantity": 2, "unit_price": price, **extra}]})

    old = (await bill("Consultation", "1")).json()  # from before the fee was fixed
    fixed = await fee("Consultation", "800", False)
    free = await fee("Taping", "200", True)
    await fee("Review", "300", False)
    await fee("Review", "400", True)

    for res in (await bill("Consultation", "1"), await bill("  consultation ", "799.99"), await bill("Consultation", "1", key="line_items"),
                await bill("First visit", "1", fee_item_id=fixed["id"])):
        assert res.status_code == 422 and "fixed at Rs. 800.00" in res.json()["detail"], res.text
    for res in (await bill("Consultation", "800"), await bill("Consultation", 800.0, fee_item_id=fixed["id"]),
                await bill("First visit", "800", fee_item_id=fixed["id"]), await bill("Taping", "50", fee_item_id=free["id"]),
                await bill("Review", "10"), await bill("Anything else", "1"), await bill("Anything else", "1", fee_item_id=GHOST),
                await bill("Consultation", "1", h=other_headers, p=other_patient, fee_item_id=fixed["id"])):
        assert res.status_code == 201, res.text

    # An old invoice is not checked again.
    res = await client.patch(f"{API}/invoices/{old['id']}", headers=headers, json={"notes": "x", "discount_amount": "0"})
    assert res.status_code == 200, res.text
    assert (await pay(client, headers, old, "2")).status_code == 201
    # A fee taken off the list is a free text again.
    await db_session.execute(update(ClinicFeeItem).where(ClinicFeeItem.id == UUID(fixed["id"])).values(active=False))
    await db_session.commit()
    assert (await bill("Consultation", "1", fee_item_id=fixed["id"])).status_code == 201


async def test_package_edit(client, db_session):
    _c, _a, headers, patient, _e = await make_clinic(db_session)
    _o, _a2, other_headers, *_ = await make_clinic(db_session)
    made = [(await client.post(f"{API}/packages", headers=headers, json={
        "name": f"P{i}", "total_sessions": 5, "price": "1000", "validity_days": 30})).json() for i in range(4)]
    first = made[0]
    inv = await make_invoice(client, headers, patient.id, items=[{"description": "P0 (5 sessions)", "quantity": 1, "unit_price": "1000"}])
    sold = (await client.post(f"{API}/patients/{patient.id}/packages", headers=headers, json={
        "patient_id": str(patient.id), "package_id": first["id"], "package_name": "P0", "total_sessions": 5, "price": "1000"})).json()

    async def edit(h=headers, **body):
        return await client.patch(f"{API}/packages/{first['id']}", headers=h, json=body)

    saved = await edit(price="1500", expected_updated_at=first["updated_at"])
    assert saved.status_code == 200 and saved.json()["price"] == "1500.00", saved.text
    late = await edit(name="Other", expected_updated_at=first["updated_at"])
    assert late.status_code == 409 and late.json()["detail"]["code"] == "CHANGED_ELSEWHERE"
    # With the new value from the answer the same person can go on; without it as before.
    again = await edit(name="New name", expected_updated_at=saved.json()["updated_at"])
    assert again.status_code == 200, again.text
    assert (await edit(status="inactive")).status_code == 200
    assert (await edit(h=other_headers, price="1")).status_code == 404

    listed = (await client.get(f"{API}/packages", headers=headers)).json()["items"]
    assert [p["id"] for p in listed] == [p["id"] for p in made], "an edited package keeps its place"
    assert (await state(client, headers, inv)) == ("issued", "1000.00", "0.00")
    kept = (await client.get(f"{API}/patient-packages/{sold['id']}", headers=headers)).json()
    assert (kept["package_name"], kept["price"]) == ("P0", "1000.00")


async def test_unpaid_filter_can_include_issued(client, db_session):
    _c, _a, headers, patient, _e = await make_clinic(db_session)
    for status in InvoiceStatus:
        inv = await make_invoice(client, headers, patient.id)
        await db_session.execute(update(Invoice).where(Invoice.id == UUID(inv["id"])).values(status=status))
    await db_session.commit()

    async def listed(**params):
        res = await client.get(f"{API}/invoices", headers=headers, params=params)
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["total"] == len(body["items"])
        return [i["status"] for i in body["items"]]

    assert sorted(await listed(status="unpaid", also_status="issued")) == ["issued", "unpaid"]
    assert await listed(status="unpaid") == ["unpaid"] and await listed(status="issued") == ["issued"]
    assert len(await listed(also_status="issued")) == 7
    ordered = await listed(sort="status", order="asc")
    assert set(ordered[-2:]) == {"issued", "unpaid"} and ordered[:5] == ["cancelled", "draft", "overdue", "paid", "partial"]
