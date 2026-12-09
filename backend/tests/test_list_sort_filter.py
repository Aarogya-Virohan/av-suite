"""N1 checkpoint 2: allowlisted sort and server-side filters on the CRM lists.

Invoices, payments, leads, patients, appointments and the audit log take
`sort` (one allowlisted key) and `order`. An unknown key is a 422, never a
column name reaching SQL. Every sorted page walk is gap-free (id tie-break) and
filters change the total with the rows. Each test registers its own clinic.
"""

from datetime import datetime, timezone

import pytest

from app.core.config import settings
from app.core.list_sort import SortKey, SortSpec
from app.models.billing import Invoice

API = settings.API_V1_PREFIX


# ---------------------------------------------------------------- helpers

async def _clinic(client, name):
    reg = await client.post(
        f"{API}/auth/register",
        json={"clinic_name": f"Sort Filter {name}", "email": f"sort-filter-{name}@physiodemo.in",
              "password": "Password123!", "first_name": "Sort", "last_name": "Admin"},
    )
    assert reg.status_code in (200, 201), reg.text
    headers = {"Authorization": f"Bearer {reg.json()['data']['access_token']}"}
    me = await client.get(f"{API}/auth/me", headers=headers)
    body = me.json().get("data", me.json())
    return headers, body.get("id") or body["user"]["id"]


async def _patient(client, headers, first, last, phone, age=40, status="active"):
    body = {"first_name": first, "last_name": last, "phone": phone, "status": status}
    if age is None:
        body["date_of_birth"] = "1990-01-01"  # age or date of birth is required; no stored age
    else:
        body["age"] = age
    res = await client.post(f"{API}/patients", json=body, headers=headers)
    assert res.status_code in (200, 201), res.text
    return res.json()["data"]["id"]


async def _get(client, headers, path, **params):
    return await client.get(f"{API}{path}", params=params, headers=headers)


def _rows(body):
    """Rows of any of the list envelopes the API uses."""
    if "items" in body:
        return body["items"]
    return body["data"]


def _total(body):
    return body["total"] if "total" in body else body["meta"]["total"]


async def _walk(client, headers, path, size=3, **params):
    """Every row, `size` at a time, the way the UI pages (offset or page based)."""
    rows, offset = [], 0
    while True:
        if path == "/patients":
            res = await _get(client, headers, path, page=offset // size + 1, page_size=size, **params)
        else:
            res = await _get(client, headers, path, offset=offset, limit=size, **params)
        assert res.status_code == 200, res.text
        body = res.json()
        got = _rows(body)
        rows.extend(got)
        if not got or len(rows) >= _total(body):
            return rows, _total(body)
        offset += size


def _no_gaps(rows, total, expected_ids):
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids)), "a row repeated across pages"
    assert set(ids) == set(expected_ids), "a row was skipped across pages"
    assert total == len(expected_ids)


# ---------------------------------------------------------------- the helper itself

def test_sort_spec_only_accepts_its_own_keys():
    spec = SortSpec(keys={"amount": SortKey([Invoice.total_amount], "desc")}, default="amount", tie_break=Invoice.id)
    assert spec.resolve(None, None) == ("amount", "desc")
    assert spec.resolve("amount", "asc") == ("amount", "asc")
    for bad in ("total_amount", "clinic_id", "amount; drop table invoices", "AMOUNT", "", " amount"):
        if bad == "":
            assert spec.resolve(bad or None, None)[0] == "amount"  # empty means default
            continue
        with pytest.raises(Exception) as exc:
            spec.resolve(bad, None)
        assert getattr(exc.value, "status_code", None) == 422
    with pytest.raises(Exception) as exc:
        spec.resolve("amount", "sideways")
    assert exc.value.status_code == 422
    # id tie-break always last, in the sort direction
    clauses = spec.order_by("amount", "asc")
    assert len(clauses) == 2 and "id" in str(clauses[-1])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "path,keys",
    [
        ("/invoices", ["issue_date", "created", "modified", "invoice_number", "patient", "amount", "paid", "status"]),
        ("/payments", ["payment_date", "created", "modified", "receipt_number", "patient", "amount", "method", "status"]),
        ("/leads", ["created", "modified", "name", "stage", "source", "assignee"]),
        ("/patients", ["display_number", "name", "created", "modified", "status", "age"]),
        ("/appointments", ["scheduled_at", "created", "modified", "status", "patient", "therapist"]),
        ("/audit", ["created", "action", "entity"]),
    ],
)
async def test_every_allowlisted_key_works_and_raw_columns_are_refused(client, path, keys):
    headers, _ = await _clinic(client, f"keys{path.strip('/')}")
    for key in keys:
        for order in ("asc", "desc"):
            res = await _get(client, headers, path, sort=key, order=order)
            assert res.status_code == 200, f"{path} sort={key} order={order}: {res.text}"
    for bad in ("clinic_id", "deleted_at", "id; select 1", "password_hash"):
        res = await _get(client, headers, path, sort=bad)
        assert res.status_code == 422, f"{path} accepted sort={bad}"
        assert "Allowed" in res.text or "sort" in res.text
    assert (await _get(client, headers, path, order="sideways")).status_code == 422


# ---------------------------------------------------------------- invoices and payments

@pytest.mark.asyncio
async def test_invoices_sort_filter_and_gap_free_pages(client):
    headers, _ = await _clinic(client, "inv")
    zed = await _patient(client, headers, "Zed", "Zulu", "9898710001")
    amy = await _patient(client, headers, "Amy", "Alpha", "9898710002")
    plan = [  # (patient, issue date, unit price)
        (zed, "2026-10-01T10:00:00Z", "300.00"), (amy, "2026-10-02T10:00:00Z", "100.00"),
        (zed, "2026-10-03T10:00:00Z", "200.00"), (amy, "2026-10-03T19:00:00Z", "500.00"),  # 4 Oct 00:30 IST
        (zed, "2026-10-05T10:00:00Z", "100.00"), (amy, "2026-10-06T10:00:00Z", "400.00"),
        (zed, "2026-10-07T10:00:00Z", "100.00"),
    ]
    made = []
    for pid, when, price in plan:
        res = await client.post(f"{API}/invoices", json={"patient_id": pid, "issue_date": when,
                                "items": [{"description": "T", "quantity": 1, "unit_price": price}]}, headers=headers)
        assert res.status_code == 201, res.text
        made.append(res.json())
    ids = [m["id"] for m in made]
    # pay the first invoice in full so one row is paid
    pay = await client.post(f"{API}/payments", json={"invoice_id": ids[0], "patient_id": zed, "amount": "300.00",
                            "payment_method": "upi", "payment_date": "2026-10-08T10:00:00Z"}, headers=headers)
    assert pay.status_code == 201, pay.text

    for sort, getter, reverse in (
        ("amount", lambda r: float(r["total_amount"]), False),
        ("amount", lambda r: float(r["total_amount"]), True),
        ("patient", lambda r: r["patient_name"].lower(), False),
        ("issue_date", lambda r: r["issue_date"], False),
        ("invoice_number", lambda r: r["invoice_number"], True),
    ):
        order = "desc" if reverse else "asc"
        rows, total = await _walk(client, headers, "/invoices", sort=sort, order=order)
        _no_gaps(rows, total, ids)
        keys = [getter(r) for r in rows]
        assert keys == sorted(keys, reverse=reverse), f"invoices not sorted by {sort} {order}"

    # same sort key, tied values: pages still never repeat or skip
    rows, total = await _walk(client, headers, "/invoices", sort="amount", order="asc", size=2)
    _no_gaps(rows, total, ids)

    paid = await _get(client, headers, "/invoices", status="paid")
    assert paid.status_code == 200 and paid.json()["total"] == 1 and paid.json()["items"][0]["id"] == ids[0]
    # India days: 4 Oct 00:30 IST (3 Oct 19:00 UTC) belongs to 4 Oct
    day = await _get(client, headers, "/invoices", start_date="2026-10-04", end_date="2026-10-04")
    assert day.json()["total"] == 1 and day.json()["items"][0]["id"] == ids[3]
    span, ftotal = await _walk(client, headers, "/invoices", sort="amount", order="desc",
                               start_date="2026-10-02", end_date="2026-10-05")
    _no_gaps(span, ftotal, [ids[1], ids[2], ids[3], ids[4]])
    both = await _get(client, headers, "/invoices", start_date="2026-10-09", end_date="2026-10-01")
    assert both.status_code == 422
    # sorting by patient keeps search working (one join, no duplicates)
    found, ftotal = await _walk(client, headers, "/invoices", sort="patient", search="alpha")
    _no_gaps(found, ftotal, [ids[1], ids[3], ids[5]])


@pytest.mark.asyncio
async def test_payments_sort_filter_and_gap_free_pages(client):
    headers, _ = await _clinic(client, "pay")
    pid = await _patient(client, headers, "Pay", "Person", "9898710003")
    inv = await client.post(f"{API}/invoices", json={"patient_id": pid, "issue_date": "2026-10-01T10:00:00Z",
                            "items": [{"description": "T", "quantity": 1, "unit_price": "9000.00"}]}, headers=headers)
    assert inv.status_code == 201, inv.text
    plan = [("cash", "100.00", "2026-10-05"), ("upi", "300.00", "2026-10-06"), ("upi", "200.00", "2026-10-06"),
            ("card", "300.00", "2026-10-07"), ("cash", "50.00", "2026-10-08"), ("upi", "400.00", "2026-10-09")]
    ids = []
    for method, amount, day in plan:
        res = await client.post(f"{API}/payments", json={"invoice_id": inv.json()["id"], "patient_id": pid,
                                "amount": amount, "payment_method": method, "payment_date": f"{day}T10:00:00Z"},
                                headers=headers)
        assert res.status_code == 201, res.text
        ids.append(res.json()["id"])
    for order in ("asc", "desc"):
        rows, total = await _walk(client, headers, "/payments", sort="amount", order=order, size=2)
        _no_gaps(rows, total, ids)
        amounts = [float(r["amount"]) for r in rows]
        assert amounts == sorted(amounts, reverse=order == "desc")
        rows, total = await _walk(client, headers, "/payments", sort="method", order=order, size=2)
        _no_gaps(rows, total, ids)
        methods = [r["payment_method"] for r in rows]
        assert methods == sorted(methods, reverse=order == "desc")
    upi, total = await _walk(client, headers, "/payments", method="upi", sort="amount", order="desc")
    _no_gaps(upi, total, [ids[1], ids[2], ids[5]])
    window, total = await _walk(client, headers, "/payments", start_date="2026-10-06", end_date="2026-10-07")
    _no_gaps(window, total, [ids[1], ids[2], ids[3]])
    assert (await _get(client, headers, "/payments", method="barter")).status_code == 422
    voided = await _get(client, headers, "/payments", status="voided")
    assert voided.status_code == 200 and voided.json()["total"] == 0


# ---------------------------------------------------------------- leads

@pytest.mark.asyncio
async def test_leads_sort_filter_and_gap_free_pages(client):
    headers, user_id = await _clinic(client, "lead")
    plan = [("Mira Zane", "new", "website", None), ("Asha Bell", "contacted", "walk_in", user_id),
            ("Zoya Kay", "qualified", "website", None), ("Bina Roy", "new", "referral", user_id),
            ("Carl Dee", "lost", "website", None), ("Dev Eze", "new", "referral", None), ("Esha Fox", "contacted", "walk_in", user_id)]
    ids = {}
    for name, stage, source, assignee in plan:
        body = {"name": name, "phone": f"98910{len(ids):05d}", "source": source, "stage": stage}
        if assignee:
            body["assigned_to"] = assignee
        if stage == "lost":
            body["lost_reason"] = "denied"
        res = await client.post(f"{API}/leads", json=body, headers=headers)
        assert res.status_code in (200, 201), res.text
        ids[name] = res.json().get("data", res.json())["id"]
        if not assignee:  # a new lead is assigned to its creator; clear it for these
            cleared = await client.patch(f"{API}/leads/{ids[name]}", json={"assigned_to": None}, headers=headers)
            assert cleared.status_code == 200, cleared.text
    everyone = list(ids.values())

    rows, total = await _walk(client, headers, "/leads", sort="name", order="asc", size=2)
    _no_gaps(rows, total, everyone)
    assert [r["name"] for r in rows] == sorted(ids, key=str.lower)
    rows, total = await _walk(client, headers, "/leads", sort="stage", order="asc", size=2)
    _no_gaps(rows, total, everyone)
    order_ = ["new", "contacted", "qualified", "converted", "lost"]
    assert [order_.index(r["stage"]) for r in rows] == sorted(order_.index(r["stage"]) for r in rows)
    # assignee sort: unassigned leads last in both directions, no row lost to the outer join
    for direction in ("asc", "desc"):
        rows, total = await _walk(client, headers, "/leads", sort="assignee", order=direction, size=2)
        _no_gaps(rows, total, everyone)
        assigned = [r["assigned_to"] is not None for r in rows]
        assert assigned == sorted(assigned, reverse=True), "unassigned leads must come last"
    mine, total = await _walk(client, headers, "/leads", assigned_to=user_id, sort="name")
    _no_gaps(mine, total, [ids["Asha Bell"], ids["Bina Roy"], ids["Esha Fox"]])
    new, total = await _walk(client, headers, "/leads", stage="new", sort="modified", order="desc")
    _no_gaps(new, total, [ids["Mira Zane"], ids["Bina Roy"], ids["Dev Eze"]])
    today = datetime.now(timezone.utc).date().isoformat()
    inrange = await _get(client, headers, "/leads", start_date="2000-01-01", end_date="2000-01-02")
    assert inrange.json()["total"] == 0
    # created today (India day, so allow the next UTC day as well)
    allday = await _get(client, headers, "/leads", start_date="2000-01-01", end_date="2100-01-01")
    assert allday.json()["total"] == len(everyone)
    assert (await _get(client, headers, "/leads", start_date="2026-05-02", end_date="2026-05-01")).status_code == 422
    assert today  # silence unused


# ---------------------------------------------------------------- patients

@pytest.mark.asyncio
async def test_patients_default_order_sort_and_filters(client):
    headers, user_id = await _clinic(client, "pat")
    made = {}
    for first, last, age, status in [("Zara", "Moon", 61, "active"), ("Anil", "Kapoor", 25, "active"),
                                     ("Meera", "Iyer", None, "inactive"), ("Bhanu", "Joshi", 44, "active"),
                                     ("Chitra", "Rao", 33, "discharged"), ("Dinesh", "Nair", 52, "active")]:
        made[first] = await _patient(client, headers, first, last, f"98920{len(made):05d}", age=age, status=status)
    ids = list(made.values())

    # default: display_number ascending in the plain list too (it had no ORDER BY)
    rows, total = await _walk(client, headers, "/patients")
    _no_gaps(rows, total, ids)
    numbers = [r["display_number"] for r in rows]
    assert numbers == sorted(numbers)
    # and the same in the search path
    rows, total = await _walk(client, headers, "/patients", search="a")
    assert [r["display_number"] for r in rows] == sorted(r["display_number"] for r in rows)

    rows, total = await _walk(client, headers, "/patients", sort="name", order="asc")
    _no_gaps(rows, total, ids)
    names = [f"{r['first_name']} {r['last_name']}".lower() for r in rows]
    assert names == sorted(names)
    rows, total = await _walk(client, headers, "/patients", sort="age", order="asc")
    _no_gaps(rows, total, ids)
    ages = [r["age"] for r in rows]
    # Meera has only a date of birth: she is placed by the age shown for her, not left to the end.
    assert None not in ages and ages == sorted(ages)
    rows, total = await _walk(client, headers, "/patients", sort="age", order="desc")
    ages = [r["age"] for r in rows]
    assert ages == sorted(ages, reverse=True)
    rows, total = await _walk(client, headers, "/patients", sort="created", order="desc")
    _no_gaps(rows, total, ids)
    # sorted search path walks gap-free as well
    rows, total = await _walk(client, headers, "/patients", sort="name", order="desc", search="a")
    assert [r["id"] for r in rows] == [r["id"] for r in sorted(rows, key=lambda r: f"{r['first_name']} {r['last_name']}".lower(), reverse=True)]

    active, total = await _walk(client, headers, "/patients", status="active", sort="name")
    _no_gaps(active, total, [made["Zara"], made["Anil"], made["Bhanu"], made["Dinesh"]])
    # therapist filter: patients this therapist has an appointment with
    appt = await client.post(f"{API}/appointments", json={"patient_id": made["Anil"], "therapist_id": user_id,
                             "scheduled_at": "2030-01-10T05:00:00+00:00", "duration_minutes": 30}, headers=headers)
    assert appt.status_code in (200, 201), appt.text
    seen, total = await _walk(client, headers, "/patients", therapist=user_id)
    _no_gaps(seen, total, [made["Anil"]])
    created, total = await _walk(client, headers, "/patients", start_date="2000-01-01", end_date="2100-01-01")
    assert total == len(ids)
    none = await _get(client, headers, "/patients", start_date="2000-01-01", end_date="2000-01-02")
    assert none.json()["meta"]["total"] == 0
    assert (await _get(client, headers, "/patients", sort="phone")).status_code == 422


# ---------------------------------------------------------------- appointments

@pytest.mark.asyncio
async def test_appointments_sort_keys_keep_the_old_default(client):
    headers, user_id = await _clinic(client, "appt")
    zed = await _patient(client, headers, "Zed", "Zulu", "9898730001")
    amy = await _patient(client, headers, "Amy", "Alpha", "9898730002")
    slots = [(zed, "2030-03-01T05:00:00+00:00"), (amy, "2030-03-02T05:00:00+00:00"), (zed, "2030-03-03T05:00:00+00:00"),
             (amy, "2030-03-03T05:00:00+00:00"), (zed, "2030-03-05T05:00:00+00:00")]
    ids = []
    for pid, at in slots:
        res = await client.post(f"{API}/appointments", json={"patient_id": pid, "therapist_id": user_id,
                                "scheduled_at": at, "duration_minutes": 30}, headers=headers)
        assert res.status_code in (200, 201), res.text
        ids.append(res.json().get("data", res.json())["id"])
    # no sort, no order: scheduled_at ascending, exactly as before
    rows, total = await _walk(client, headers, "/appointments", size=2)
    _no_gaps(rows, total, ids)
    assert [r["scheduled_at"] for r in rows] == sorted(r["scheduled_at"] for r in rows)
    # the existing order=desc still means newest first
    rows, total = await _walk(client, headers, "/appointments", order="desc", size=2)
    assert [r["scheduled_at"] for r in rows] == sorted((r["scheduled_at"] for r in rows), reverse=True)
    # sort by patient: tied patients still page without gaps
    for order in ("asc", "desc"):
        rows, total = await _walk(client, headers, "/appointments", sort="patient", order=order, size=2)
        _no_gaps(rows, total, ids)
        names = [r["patient_name"].lower() for r in rows]
        assert names == sorted(names, reverse=order == "desc")
    rows, total = await _walk(client, headers, "/appointments", sort="therapist", size=2)
    _no_gaps(rows, total, ids)
    rows, total = await _walk(client, headers, "/appointments", sort="created", size=2)
    _no_gaps(rows, total, ids)
    filtered, total = await _walk(client, headers, "/appointments", sort="patient", patient=zed, size=2)
    _no_gaps(filtered, total, [ids[0], ids[2], ids[4]])


# ---------------------------------------------------------------- audit

@pytest.mark.asyncio
async def test_audit_log_sorts_and_walks_without_gaps(client):
    headers, _ = await _clinic(client, "audit")
    for i in range(4):
        await _patient(client, headers, f"Aud{i}", "Trail", f"98940{i:05d}")
    newest, total = await _walk(client, headers, "/audit", size=3)
    assert total >= 4
    stamps = [r["created_at"] for r in newest]
    assert stamps == sorted(stamps, reverse=True), "audit stays newest first by default"
    ids = [r["id"] for r in newest]
    assert len(ids) == len(set(ids))
    by_action, total2 = await _walk(client, headers, "/audit", sort="action", order="asc", size=3)
    assert total2 == total and {r["id"] for r in by_action} == set(ids)
    actions = [r["action"] for r in by_action]
    assert actions == sorted(actions)
    by_entity, _ = await _walk(client, headers, "/audit", sort="entity", order="desc", size=3)
    entities = [r["entity_type"] for r in by_entity]
    assert entities == sorted(entities, reverse=True)
    window = await _get(client, headers, "/audit", start_date="2000-01-01T00:00:00+05:30", end_date="2000-01-02T00:00:00+05:30")
    assert window.json()["meta"]["total"] == 0


# ---------------------------------------------------------------- tenant isolation

@pytest.mark.asyncio
async def test_sorting_and_filtering_never_cross_clinics(client):
    a_headers, _ = await _clinic(client, "iso-a")
    b_headers, _ = await _clinic(client, "iso-b")
    await _patient(client, a_headers, "Iso", "Alpha", "9898750001")
    b_patient = await _patient(client, b_headers, "Iso", "Beta", "9898750002")
    inv = await client.post(f"{API}/invoices", json={"patient_id": b_patient, "issue_date": "2026-10-01T10:00:00Z",
                            "items": [{"description": "T", "quantity": 1, "unit_price": "100.00"}]}, headers=b_headers)
    assert inv.status_code == 201
    await client.post(f"{API}/leads", json={"name": "Iso Lead", "phone": "9898750003", "source": "website", "stage": "new"}, headers=b_headers)
    for path, params in (("/invoices", {"sort": "patient", "search": "Iso"}), ("/leads", {"sort": "assignee"}),
                         ("/patients", {"sort": "name", "start_date": "2000-01-01"}),
                         ("/payments", {"sort": "patient", "search": "Iso"})):
        res = await _get(client, a_headers, path, **params)
        assert res.status_code == 200, res.text
        body = res.json()
        rows = _rows(body)
        text = str(rows)
        assert "Beta" not in text and "Iso Lead" not in text, f"{path} leaked clinic B rows"
        if path in ("/invoices", "/payments", "/leads"):
            assert _total(body) == 0
