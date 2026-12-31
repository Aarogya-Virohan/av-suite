"""AUD-UI: the key view of GET /audit and the names it sends with each row."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import delete, func, select, update

from app.core.config import settings
from app.models.audit import AuditLog
from app.models.clinic import Clinic
from app.models.patient import Patient
from app.models.user import User
from tests.test_access_areas import make

API = settings.API_V1_PREFIX


@pytest.fixture(autouse=True)
async def cleanup_patients(db_session):
    existing = set((await db_session.scalars(select(Patient.id))).all())
    yield
    await db_session.execute(
        update(Patient).where(Patient.id.not_in(existing)).values(deleted_at=func.now())
    )
    await db_session.commit()


async def _patient(client, headers, first="Riya"):
    response = await client.post(
        f"{API}/patients",
        json={"first_name": first, "last_name": "Sharma", "age": 31},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]["id"]


async def _invoice(client, headers, patient_id, **fields):
    response = await client.post(
        f"{API}/invoices",
        json={
            "patient_id": patient_id,
            "issue_date": "2026-12-03T08:00:00Z",
            "items": [{"description": "Care", "quantity": 1, "unit_price": "1000.00"}],
            **fields,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _logs(client, headers, view=None, limit=500, offset=0):
    params = {"limit": limit, "offset": offset}
    if view:
        params["view"] = view
    response = await client.get(f"{API}/audit", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _of(body, entity_id):
    return {row["action"]: row for row in body["data"] if row["entity_id"] == entity_id}


@pytest.mark.asyncio
async def test_key_view_keeps_discounts_voids_deletes_and_downloads_only(client, auth_headers):
    patient = await _patient(client, auth_headers)
    plain = await _invoice(client, auth_headers, patient)
    discounted = await _invoice(client, auth_headers, patient, discount_percent="25",
                                discount_reason="Senior citizen")
    flat = await _invoice(client, auth_headers, patient, discount_amount="50.00")

    # An ordinary edit is not a key action.
    edit = await client.patch(f"{API}/invoices/{plain['id']}", json={"notes": "n"}, headers=auth_headers)
    assert edit.status_code == 200, edit.text

    pay = await client.post(
        f"{API}/payments",
        json={"invoice_id": plain["id"], "patient_id": patient, "amount": "100.00",
              "payment_method": "cash", "payment_date": "2026-12-03T08:00:00Z"},
        headers=auth_headers,
    )
    assert pay.status_code == 201, pay.text
    payment = pay.json()
    voided = await client.post(f"{API}/payments/{payment['id']}/void",
                               json={"reason": "Entered twice"}, headers=auth_headers)
    assert voided.status_code == 200, voided.text
    cancelled = await client.patch(
        f"{API}/invoices/{plain['id']}",
        json={"status": "cancelled", "cancel_reason": "Wrong patient"}, headers=auth_headers,
    )
    assert cancelled.status_code == 200, cancelled.text
    download = await client.get(f"{API}/invoices/{discounted['id']}/pdf/download", headers=auth_headers)
    assert download.status_code == 200, download.text
    removed = await client.delete(f"{API}/patients/{patient}", headers=auth_headers)
    assert removed.status_code == 200, removed.text

    key = await _logs(client, auth_headers, view="key")
    assert set(_of(key, discounted["id"])) == {"create", "download"}
    assert set(_of(key, flat["id"])) == {"create"}
    # The plain invoice: only its cancellation, not its creation or note edit.
    cancel_rows = [r for r in key["data"] if r["entity_id"] == plain["id"]]
    assert [r["details"]["changes"]["status"][1] for r in cancel_rows] == ["cancelled"]
    assert set(_of(key, payment["id"])) == {"void"}
    assert set(_of(key, patient)) == {"delete"}
    assert key["meta"]["total"] == len(key["data"])

    everything = await _logs(client, auth_headers)
    assert {"create", "delete"} <= set(_of(everything, patient))
    assert set(_of(everything, payment["id"])) == {"create", "void"}
    assert everything["meta"]["total"] > key["meta"]["total"]

    # Names and numbers, also for the deleted patient.
    row = _of(key, discounted["id"])["create"]
    context = row["context"]
    assert context["actor"] == "Admin User"
    assert context["record"] == discounted["invoice_number"]
    assert context["patient"].startswith("Riya Sharma")
    assert context["discount"] == {"amount": "250.00", "percent": "25.00", "reason": "Senior citizen"}
    void_context = _of(key, payment["id"])["void"]["context"]
    assert void_context["record"] == payment["receipt_number"]
    assert void_context["target"] == plain["invoice_number"]
    assert _of(key, patient)["delete"]["context"]["patient"].startswith("Riya Sharma")


@pytest.mark.asyncio
async def test_a_later_discount_edit_does_not_rewrite_how_the_invoice_was_created(client, auth_headers):
    patient = await _patient(client, auth_headers)
    added_later = await _invoice(client, auth_headers, patient)
    removed_later = await _invoice(client, auth_headers, patient, discount_percent="10")
    for invoice_id, percent in ((added_later["id"], "15"), (removed_later["id"], "0")):
        response = await client.patch(f"{API}/invoices/{invoice_id}",
                                      json={"discount_percent": percent}, headers=auth_headers)
        assert response.status_code == 200, response.text

    key = await _logs(client, auth_headers, view="key")
    assert set(_of(key, added_later["id"])) == {"update"}
    assert set(_of(key, removed_later["id"])) == {"create", "update"}
    context = _of(key, removed_later["id"])["create"]["context"]
    assert context["discount"]["amount"] == "100.00"
    assert context["discount"]["percent"] == "10.00"

    everything = await _logs(client, auth_headers)
    assert _of(everything, added_later["id"])["create"]["context"]["discount"] is None


@pytest.mark.asyncio
async def test_key_view_pages_on_the_server(client, auth_headers):
    patient = await _patient(client, auth_headers)
    for _ in range(3):
        await _invoice(client, auth_headers, patient, discount_amount="10.00")
    first = await _logs(client, auth_headers, view="key", limit=2)
    second = await _logs(client, auth_headers, view="key", limit=2, offset=2)
    assert len(first["data"]) == 2 and second["data"]
    assert first["meta"]["total"] == second["meta"]["total"] >= 3
    assert not {r["id"] for r in first["data"]} & {r["id"] for r in second["data"]}


@pytest.mark.asyncio
async def test_context_never_names_another_clinics_people_or_records(client, auth_headers, db_session):
    clinic_id = (await db_session.scalar(select(User.clinic_id).where(User.email == "admin@avtest.com")))
    other = Clinic(id=uuid.uuid4(), name="Other Clinic", code=f"Z{uuid.uuid4().hex[:4].upper()}")
    stranger = User(id=uuid.uuid4(), email=f"{uuid.uuid4().hex}@other.test", password_hash="x",
                    role="therapist", first_name="Secret", last_name="Person", clinic_id=None)
    db_session.add_all([other, stranger])
    await db_session.flush()
    foreign = Patient(id=uuid.uuid4(), clinic_id=other.id, first_name="Hidden", last_name="Patient",
                      display_number=1, age=40)
    row_id = uuid.uuid4()
    db_session.add_all([
        foreign,
        AuditLog(id=row_id, clinic_id=clinic_id, user_id=None, action="update", entity_type="lead",
                 entity_id=uuid.uuid4(),
                 details={"patient_id": str(foreign.id),
                          "changes": {"assigned_to": [None, str(stranger.id)]}}),
    ])
    await db_session.commit()

    body = await _logs(client, auth_headers)
    context = next(r for r in body["data"] if r["id"] == str(row_id))["context"]
    assert context["patient"] is None
    assert context["names"] == {}
    assert context["actor"] == "System"


@pytest.mark.asyncio
async def test_view_needs_audit_permission_and_a_known_value(client, auth_headers, therapist_auth_headers):
    assert (await client.get(f"{API}/audit?view=key", headers=therapist_auth_headers)).status_code == 403
    assert (await client.get(f"{API}/audit?view=secret", headers=auth_headers)).status_code == 422


@pytest.mark.asyncio
async def test_a_lead_export_is_recorded_and_is_a_key_action(client, auth_headers, db_session):
    response = await client.post(f"{API}/leads/export-log",
                                 json={"row_count": 7, "search": "  knee  "}, headers=auth_headers)
    assert response.status_code == 200, response.text

    key = await _logs(client, auth_headers, view="key")
    row = next(r for r in key["data"] if r["action"] == "export" and r["entity_type"] == "lead")
    assert row["details"] == {"row_count": 7, "filters": {"search": "knee"}}
    assert row["context"]["actor"] == "Admin User"
    admin = await db_session.scalar(select(User).where(User.email == "admin@avtest.com"))
    stored = await db_session.get(AuditLog, uuid.UUID(row["id"]))
    assert (stored.clinic_id, stored.user_id) == (admin.clinic_id, admin.id)
    # The test database is shared and another test counts this user's exports.
    await db_session.execute(delete(AuditLog).where(AuditLog.id == stored.id))
    await db_session.commit()


@pytest.mark.asyncio
async def test_lead_export_log_needs_a_login_and_sane_values(client, auth_headers):
    url = f"{API}/leads/export-log"
    assert (await client.post(url, json={"row_count": 1})).status_code in (401, 403)
    for body in ({"row_count": -1}, {"row_count": 1, "search": "x" * 201},
                 {"row_count": 1, "clinic_id": str(uuid.uuid4())}, {}):
        assert (await client.post(url, json=body, headers=auth_headers)).status_code == 422, body


@pytest.mark.asyncio
async def test_shared_reports_are_key_and_routine_events_are_not(client, auth_headers, db_session):
    clinic_id = await db_session.scalar(select(User.clinic_id).where(User.email == "admin@avtest.com"))
    key_rows = {"psychosocial.report_shared": "psychosocial_shared_report"}
    routine = {"login_failed": "user", "password_change_failed": "user",
               "cancel": "appointment", "generate_pdf": "prescription"}
    ids = {}
    for action, entity in {**key_rows, **routine}.items():
        ids[action] = uuid.uuid4()
        db_session.add(AuditLog(id=ids[action], clinic_id=clinic_id, user_id=None, action=action,
                                entity_type=entity, entity_id=uuid.uuid4(), details={}))
    await db_session.commit()

    key = {r["id"] for r in (await _logs(client, auth_headers, view="key"))["data"]}
    everything = {r["id"] for r in (await _logs(client, auth_headers))["data"]}
    assert {str(ids[a]) for a in key_rows} <= key
    assert not {str(ids[a]) for a in routine} & key
    assert {str(i) for i in ids.values()} <= everything

    # D-051: the same for an admin without screening.view, minus the screening rows.
    _, second = await make(client, auth_headers, "admin")
    key = {r["id"] for r in (await _logs(client, second, view="key"))["data"]}
    everything = {r["id"] for r in (await _logs(client, second))["data"]}
    assert not {str(ids[a]) for a in ids} & key
    assert {str(ids[a]) for a in routine} <= everything
    assert not {str(ids[a]) for a in key_rows} & everything
