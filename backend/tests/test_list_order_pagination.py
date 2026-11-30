"""N1 checkpoint 1: invoices, payments and leads list in a total order.

Without ORDER BY the OFFSET pages of these lists could repeat or skip rows.
Newest first, id as tie-break. Each test registers its own clinic, because
the test database is shared by the whole session.
"""

import pytest

from app.core.config import settings

API = settings.API_V1_PREFIX
PAGE = 3


async def _clinic(client, name):
    reg = await client.post(
        f"{API}/auth/register",
        json={"clinic_name": f"List Order {name}", "email": f"list-order-{name}@physiodemo.in",
              "password": "Password123!", "first_name": "List", "last_name": "Admin"},
    )
    assert reg.status_code in (200, 201), reg.text
    headers = {"Authorization": f"Bearer {reg.json()['data']['access_token']}"}
    patient = await client.post(
        f"{API}/patients",
        json={"first_name": "List", "last_name": "Order", "phone": "9898700202", "age": 40},
        headers=headers,
    )
    assert patient.status_code in (200, 201), patient.text
    return headers, patient.json()["data"]["id"]


async def _pages(client, path, headers, **params):
    """Walk the list PAGE rows at a time, the way the UI does."""
    rows, offset, total = [], 0, None
    while True:
        res = await client.get(f"{API}{path}", params={"offset": offset, "limit": PAGE, **params}, headers=headers)
        assert res.status_code == 200, res.text
        body = res.json()
        total = body["total"]
        rows.extend(body["items"])
        if not body["items"] or len(rows) >= total:
            return rows, total
        offset += PAGE


def _assert_clean(rows, total, expected_ids):
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids)), "a row repeated across pages"
    assert set(ids) == set(expected_ids), "a row was skipped across pages"
    assert total == len(expected_ids)


@pytest.mark.asyncio
async def test_invoices_newest_first_and_pages_do_not_repeat_or_skip(client):
    headers, patient_id = await _clinic(client, "inv")
    # Three distinct issue dates, three invoices share the newest one (ties).
    dates = ["2026-10-01", "2026-10-02", "2026-10-03", "2026-10-03", "2026-10-03", "2026-10-02", "2026-10-01"]
    created = []
    for i, d in enumerate(dates):
        res = await client.post(
            f"{API}/invoices",
            json={"patient_id": patient_id, "issue_date": f"{d}T10:00:00Z",
                  "items": [{"description": f"Item {i}", "quantity": 1, "unit_price": "100.00"}]},
            headers=headers,
        )
        assert res.status_code == 201, res.text
        created.append(res.json()["id"])
    rows, total = await _pages(client, "/invoices", headers)
    _assert_clean(rows, total, created)
    keys = [(r["issue_date"], r["id"]) for r in rows]
    assert keys == sorted(keys, reverse=True), "invoices are not newest first with id tie-break"
    assert rows[0]["issue_date"].startswith("2026-10-03")
    assert rows[-1]["issue_date"].startswith("2026-10-01")
    # Same request twice gives the same page.
    first = await client.get(f"{API}/invoices", params={"limit": PAGE}, headers=headers)
    again = await client.get(f"{API}/invoices", params={"limit": PAGE}, headers=headers)
    assert [r["id"] for r in first.json()["items"]] == [r["id"] for r in again.json()["items"]]


@pytest.mark.asyncio
async def test_payments_newest_first_and_pages_do_not_repeat_or_skip(client):
    headers, patient_id = await _clinic(client, "pay")
    inv = await client.post(
        f"{API}/invoices",
        json={"patient_id": patient_id, "issue_date": "2026-10-01T10:00:00Z",
              "items": [{"description": "Treatment", "quantity": 1, "unit_price": "10000.00"}]},
        headers=headers,
    )
    assert inv.status_code == 201, inv.text
    dates = ["2026-10-05", "2026-10-06", "2026-10-07", "2026-10-07", "2026-10-07", "2026-10-06", "2026-10-05"]
    created = []
    for d in dates:
        res = await client.post(
            f"{API}/payments",
            json={"invoice_id": inv.json()["id"], "patient_id": patient_id, "amount": "100.00",
                  "payment_method": "cash", "payment_date": f"{d}T10:00:00Z"},
            headers=headers,
        )
        assert res.status_code == 201, res.text
        created.append(res.json()["id"])
    rows, total = await _pages(client, "/payments", headers)
    _assert_clean(rows, total, created)
    keys = [(r["payment_date"], r["id"]) for r in rows]
    assert keys == sorted(keys, reverse=True), "payments are not newest first with id tie-break"
    assert rows[0]["payment_date"].startswith("2026-10-07")


@pytest.mark.asyncio
async def test_leads_newest_first_and_pages_do_not_repeat_or_skip(client):
    headers, _ = await _clinic(client, "lead")
    created = []
    for i in range(8):
        res = await client.post(
            f"{API}/leads",
            json={"name": f"Order Lead {i}", "phone": f"98111000{i:02d}", "source": "website", "stage": "new"},
            headers=headers,
        )
        assert res.status_code in (200, 201), res.text
        created.append(res.json().get("data", res.json())["id"])
    rows, total = await _pages(client, "/leads", headers)
    _assert_clean(rows, total, created)
    keys = [(r["created_at"], r["id"]) for r in rows]
    assert keys == sorted(keys, reverse=True), "leads are not newest first with id tie-break"
    # Stage filter keeps the same total order and the count matches the filter.
    filtered, ftotal = await _pages(client, "/leads", headers, stage="new")
    _assert_clean(filtered, ftotal, created)


@pytest.mark.asyncio
async def test_invoice_and_payment_search_keeps_total_and_pages_consistent(client):
    """Search moved to the server with the pages: total follows the filter."""
    headers, patient_id = await _clinic(client, "search")
    other = await client.post(
        f"{API}/patients",
        json={"first_name": "Zed", "last_name": "Otherperson", "phone": "9898700303", "age": 30},
        headers=headers,
    )
    assert other.status_code in (200, 201), other.text
    other_id = other.json()["data"]["id"]
    mine, theirs = [], []
    for i in range(5):
        pid, bucket = (patient_id, mine) if i < 4 else (other_id, theirs)
        res = await client.post(
            f"{API}/invoices",
            json={"patient_id": pid, "issue_date": f"2026-10-0{i + 1}T10:00:00Z",
                  "items": [{"description": "T", "quantity": 1, "unit_price": "100.00"}]},
            headers=headers,
        )
        assert res.status_code == 201, res.text
        bucket.append(res.json())
        pay = await client.post(
            f"{API}/payments",
            json={"invoice_id": res.json()["id"], "patient_id": pid, "amount": "10.00",
                  "payment_method": "cash", "payment_date": f"2026-10-0{i + 1}T10:00:00Z"},
            headers=headers,
        )
        assert pay.status_code == 201, pay.text

    by_name, total = await _pages(client, "/invoices", headers, search="otherperson")
    assert total == 1 and [r["id"] for r in by_name] == [theirs[0]["id"]]
    by_number, total = await _pages(client, "/invoices", headers, search=mine[0]["invoice_number"])
    assert total == 1 and by_number[0]["id"] == mine[0]["id"]
    mine_rows, total = await _pages(client, "/invoices", headers, search="List Order")
    _assert_clean(mine_rows, total, [r["id"] for r in mine])
    pays, ptotal = await _pages(client, "/payments", headers, search="otherperson")
    assert ptotal == 1 and len(pays) == 1
    nothing = await client.get(f"{API}/invoices", params={"search": "%"}, headers=headers)
    assert nothing.status_code == 200 and nothing.json()["total"] == 0, "a typed % must not match everything"


@pytest.mark.asyncio
async def test_lead_search_matches_email_in_list_and_total(client):
    headers, _ = await _clinic(client, "leadmail")
    for i, mail in enumerate(["findme@clinicmail.test", "other@elsewhere.test"]):
        res = await client.post(
            f"{API}/leads",
            json={"name": f"Mail Lead {i}", "phone": f"98122000{i:02d}", "email": mail,
                  "source": "website", "stage": "new"},
            headers=headers,
        )
        assert res.status_code in (200, 201), res.text
    res = await client.get(f"{API}/leads", params={"search": "clinicmail"}, headers=headers)
    assert res.status_code == 200
    assert res.json()["total"] == 1 and res.json()["items"][0]["email"] == "findme@clinicmail.test"
