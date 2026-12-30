"""A patient with one name: the server takes it, and every name it sends is clean."""

from __future__ import annotations

from tests.test_be_fixes import make_clinic
from tests.test_fix_money_payments import API, make_invoice


async def test_patient_with_one_name(client, db_session):
    _c, _a, headers, *_ = await make_clinic(db_session)
    body = {"first_name": "Meenakshi", "last_name": "", "age": 40, "phone": "9876501234"}
    made = await client.post(f"{API}/patients", headers=headers, json=body)
    assert made.status_code == 201, made.text
    patient = made.json()["data"]
    assert (patient["first_name"], patient["last_name"]) == ("Meenakshi", "")
    url = f"{API}/patients/{patient['id']}"
    for last in ("Rao", "  "):
        res = await client.patch(url, headers=headers, json={"last_name": last})
        assert res.status_code == 200 and res.json()["data"]["last_name"] == last.strip(), res.text

    found = (await client.get(f"{API}/patients", headers=headers, params={"search": "meenakshi"})).json()["data"]
    assert [p["id"] for p in found] == [patient["id"]]
    inv = await make_invoice(client, headers, patient["id"])
    listed = (await client.get(f"{API}/invoices", headers=headers)).json()["items"]
    assert [i["patient_name"] for i in listed] == ["Meenakshi"]
    pdf = await client.get(f"{API}/invoices/{inv['id']}/pdf/download", headers=headers)
    assert pdf.status_code == 200 and f'"Meenakshi ({inv["invoice_number"]}).pdf"' in pdf.headers["content-disposition"], pdf.headers
    rows = (await client.get(f"{API}/audit", headers=headers)).json()["data"]
    named = {r["context"]["patient"] for r in rows if r["context"]["patient"]}
    assert len(named) == 1 and named.pop().startswith("Meenakshi (")
