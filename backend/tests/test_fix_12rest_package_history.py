"""Price history of the package catalogue: who changed which package, old and new values."""

from __future__ import annotations

import asyncio

from tests.test_be_fixes import audit_rows, make_clinic
from tests.test_fix_money_payments import API, own_sessions  # noqa: F401

PACK = {"name": "Back care", "total_sessions": 10, "price": "5000", "validity_days": 60}


async def _logs(client, headers, view="all"):
    res = await client.get(f"{API}/audit", headers=headers, params={"limit": 500, **({"view": view} if view == "key" else {})})
    assert res.status_code == 200, res.text
    return [row for row in res.json()["data"] if row["entity_type"] == "package"]


async def test_create_change_and_delete_are_in_the_audit_log(client, db_session):
    clinic, admin, headers, patient, _e = await make_clinic(db_session)
    made = (await client.post(f"{API}/packages", headers=headers, json=PACK)).json()
    url = f"{API}/packages/{made['id']}"
    sold = await client.post(f"{API}/patients/{patient.id}/packages", headers=headers, json={
        "patient_id": str(patient.id), "package_id": made["id"], "package_name": "Back care", "total_sessions": 10, "price": "5000"})
    assert sold.status_code == 201, sold.text
    assert (await client.patch(url, headers=headers, json={"price": "4500", "name": "Back care"})).status_code == 200
    assert (await client.patch(url, headers=headers, json={"name": "Spine care", "status": "inactive"})).status_code == 200
    assert (await client.delete(url, headers=headers)).status_code == 204

    rows = await audit_rows(db_session, clinic.id, "package")
    assert [r.action for r in rows] == ["create", "update", "update", "delete"]
    assert {(r.user_id, str(r.entity_id)) for r in rows} == {(admin.id, made["id"])}
    assert rows[0].details == {"name": "Back care", "total_sessions": 10, "price": "5000.00", "validity_days": 60, "status": "active"}
    assert rows[1].details == {"name": "Back care", "changes": {"price": ["5000.00", "4500.00"]}}
    assert rows[2].details == {"name": "Spine care", "changes": {"name": ["Back care", "Spine care"], "status": ["active", "inactive"]}}
    assert rows[3].details == {"name": "Spine care", "total_sessions": 10, "price": "4500.00", "validity_days": 60, "status": "inactive"}

    # The screen gets the name also when the package is gone; a delete is a key action.
    shown = await _logs(client, headers)
    assert {(r["action"], r["context"]["record"], r["context"]["actor"]) for r in shown} == {
        ("create", "Back care", "Be Fix"), ("update", "Back care", "Be Fix"),
        ("update", "Spine care", "Be Fix"), ("delete", "Spine care", "Be Fix")}
    assert [r["action"] for r in await _logs(client, headers, "key")] == ["delete"]


async def test_nothing_changed_or_refused_leaves_no_row(client, db_session):
    clinic, _a, headers, _p, _e = await make_clinic(db_session)
    other, _a2, other_headers, *_ = await make_clinic(db_session)
    made = (await client.post(f"{API}/packages", headers=headers, json=PACK)).json()
    url = f"{API}/packages/{made['id']}"
    assert (await client.patch(url, headers=headers, json={"price": "5000.00"})).status_code == 200
    late = await client.patch(url, headers=headers, json={"price": "1", "expected_updated_at": "2020-01-01T00:00:00Z"})
    assert late.status_code == 409 and late.json()["detail"]["code"] == "CHANGED_ELSEWHERE"
    assert (await client.patch(url, headers=headers, json={"price": "-1"})).status_code == 422
    assert (await client.patch(url, headers=other_headers, json={"price": "1"})).status_code == 404
    assert (await client.delete(url, headers=other_headers)).status_code == 404
    assert [r.action for r in await audit_rows(db_session, clinic.id, "package")] == ["create"]
    assert await audit_rows(db_session, other.id, "package") == []


async def test_changes_at_the_same_moment_give_an_unbroken_history(own_sessions, db_session):  # noqa: F811
    clinic, _a, headers, _p, _e = await make_clinic(db_session)
    made = (await own_sessions.post(f"{API}/packages", headers=headers, json=PACK)).json()
    url = f"{API}/packages/{made['id']}"
    answers = await asyncio.gather(*(own_sessions.patch(url, headers=headers, json={"price": str(100 + i)}) for i in range(5)))
    assert {a.status_code for a in answers} == {200}
    steps = [r.details["changes"]["price"] for r in await audit_rows(db_session, clinic.id, "package", "update")]
    assert len(steps) == 5
    follow = dict(steps)
    price, seen = "5000.00", 0
    while price in follow:
        price, seen = follow[price], seen + 1
    assert seen == 5, steps
    gone = await asyncio.gather(*(own_sessions.delete(url, headers=headers) for _ in range(2)))
    assert sorted(a.status_code for a in gone) == [204, 404]
    assert len(await audit_rows(db_session, clinic.id, "package", "delete")) == 1
