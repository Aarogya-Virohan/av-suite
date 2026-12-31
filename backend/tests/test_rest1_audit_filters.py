"""REST-1 A (D-051): the four filters of the Audit Log, the people list, and the
rule that screening rows need screening.view."""

from __future__ import annotations

import ast
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import delete, func, select, update

from app.enums.permission import CapabilityScope
from app.models.audit import AuditLog
from app.models.lead import Lead
from app.models.membership import Membership
from app.models.patient import Patient
from app.models.product import WorkspaceProduct
from app.models.user import User
from app.models.user_permission import UserPermission
from app.services.audit_views import AREA_ENTITIES, AUDIT_AREAS, DOWNLOAD_ACTIONS, SCREENING_PREFIX
from tests.test_access_areas import make
from tests.test_l2_security import API, entitle, register

NOON = datetime(2026, 12, 3, 6, 30, tzinfo=timezone.utc)

# (action, entity_type) -> the areas it must be found in.
ROWS: dict[tuple[str, str], set[str]] = {
    ("create", "patient"): {"patients"},
    ("view", "patient"): {"patients", "opened"},
    ("export", "patients"): {"patients", "downloads"},
    ("upload", "document"): {"patients"},
    ("download", "document"): {"patients", "downloads"},
    ("create", "appointment"): {"visits"},
    ("form_received", "appointment_request"): {"visits"},
    ("update", "lead"): {"leads"},
    ("export", "lead"): {"leads", "downloads"},
    ("create", "invoice"): {"billing"},
    ("download", "invoice"): {"billing", "downloads"},
    ("void", "payment"): {"billing"},
    ("update", "package"): {"billing"},
    ("create", "patient_package"): {"billing"},
    ("update", "fee_item"): {"billing"},
    ("create", "soap_assessment"): {"clinical"},
    ("create", "treatment_session"): {"clinical"},
    ("generate_pdf", "prescription"): {"clinical"},
    ("create", "user"): {"staff"},
    ("delete_user", "users"): {"staff"},
    ("set_access", "user_permissions"): {"staff"},
    ("update", "clinic"): {"settings"},
    ("product_enabled", "workspace_product"): {"settings"},
    ("product_enabled", "marketplace_product"): {"settings"},
    ("bundle_installed", "marketplace_bundle"): {"settings"},
    ("subscription_cancel", "subscription"): {"settings"},
    ("psychosocial.assigned", "psychosocial_assignment"): {"screening"},
    ("psychosocial.data_deleted", "patient"): {"screening"},
    ("psychosocial.report_generated", "patient"): {"screening", "downloads"},
    ("psychosocial.aggregates_exported", "clinic"): {"screening", "downloads"},
    ("psychosocial.result_viewed", "psychosocial_session"): {"screening", "opened"},
    ("psychosocial.report_opened", "psychosocial_shared_report"): {"screening", "opened"},
    ("something", "a_new_thing"): set(),
}


async def _get(client, headers, path="audit", status=200, **params):
    res = await client.get(f"{API}/{path}", params=params, headers=headers)
    assert res.status_code == status, res.text
    return res.json()


async def _clinic(client, db, clean=True):
    clinic_id, owner, email = await register(client)
    owner_id = await db.scalar(select(User.id).where(User.email == email))
    if clean:
        await db.execute(delete(AuditLog).where(AuditLog.clinic_id == clinic_id))
        await db.commit()
    return clinic_id, owner, owner_id


async def _add(db, clinic_id, action, entity, *, at=NOON, user_id=None, entity_id=None, details=None):
    row = AuditLog(id=uuid.uuid4(), clinic_id=clinic_id, user_id=user_id, action=action, entity_type=entity,
                   entity_id=entity_id or uuid.uuid4(), details=details or {}, created_at=at)
    db.add(row)
    await db.commit()
    return str(row.id)


async def give(db, clinic_id, user_id, key, scope="all"):
    user_id = uuid.UUID(str(user_id))
    await db.execute(delete(UserPermission).where(
        UserPermission.clinic_id == clinic_id, UserPermission.user_id == user_id, UserPermission.capability_key == key))
    db.add(UserPermission(clinic_id=clinic_id, user_id=user_id, capability_key=key, scope=CapabilityScope(scope)))
    await db.commit()


async def _clear(db, clinic_id):
    await db.execute(delete(AuditLog).where(AuditLog.clinic_id == clinic_id))
    await db.commit()


def _keys(body):
    return {(r["action"], r["entity_type"]) for r in body["data"]}


def _ids(body):
    assert body["meta"]["total"] == len(body["data"])
    return {r["id"] for r in body["data"]}


async def _patient(client, headers, first="Riya"):
    res = await client.post(f"{API}/patients", headers=headers,
                            json={"first_name": first, "last_name": "Sharma", "age": 31})
    assert res.status_code == 201, res.text
    return res.json()["data"]["id"]


@pytest.mark.asyncio
async def test_every_area_holds_exactly_its_rows(client, db_session):
    clinic_id, owner, _ = await _clinic(client, db_session)
    for action, entity in ROWS:
        await _add(db_session, clinic_id, action, entity)

    for area in AUDIT_AREAS:
        body = await _get(client, owner, area=area, limit=500)
        assert _keys(body) == {key for key, areas in ROWS.items() if area in areas}, area
        assert body["meta"]["total"] == len(body["data"]), area

    everything = await _get(client, owner, limit=500)
    assert _keys(everything) == set(ROWS)
    # Without the opened rows, also in the total and with another filter set.
    quiet = await _get(client, owner, include_opened="false", limit=500)
    opened = {key for key, areas in ROWS.items() if "opened" in areas}
    assert _keys(quiet) == set(ROWS) - opened
    assert quiet["meta"]["total"] == len(ROWS) - len(opened)
    assert ("view", "patient") not in _keys(await _get(client, owner, include_opened="false", area="patients"))
    assert not opened & _keys(await _get(client, owner, include_opened="false", area="screening"))
    assert _keys(await _get(client, owner, include_opened="false", area="opened")) == opened

    await _get(client, owner, status=422, area="secret")


@pytest.mark.asyncio
async def test_who_when_and_what_together_and_paging(client, db_session):
    clinic_id, owner, owner_id = await _clinic(client, db_session)
    mate_id, _ = await make(client, owner, "admin")
    await _clear(db_session, clinic_id)
    mate = uuid.UUID(mate_id)
    wanted = [await _add(db_session, clinic_id, "update", "invoice", user_id=mate, at=NOON + timedelta(minutes=i))
              for i in range(3)]
    await _add(db_session, clinic_id, "update", "invoice", user_id=owner_id)  # who
    await _add(db_session, clinic_id, "update", "invoice", user_id=mate, at=NOON - timedelta(days=2))  # when
    await _add(db_session, clinic_id, "update", "lead", user_id=mate)  # what
    params = dict(user_id=mate_id, area="billing", start_date="2026-12-02T18:30:00Z",
                  end_date="2026-12-03T18:29:59.999999Z", include_opened="false")
    body = await _get(client, owner, **params)
    assert [r["id"] for r in body["data"]] == wanted[::-1]
    page = await _get(client, owner, **params, limit=2, offset=2)
    assert [r["id"] for r in page["data"]] == [wanted[0]] and page["meta"]["total"] == 3


@pytest.mark.asyncio
async def test_an_india_day_has_both_its_edges(client, db_session):
    clinic_id, owner, _ = await _clinic(client, db_session)
    # 3 December in India: 2 Dec 18:30 UTC up to 3 Dec 18:29:59.999999 UTC.
    first = datetime(2026, 12, 2, 18, 30, tzinfo=timezone.utc)
    last = datetime(2026, 12, 3, 18, 29, 59, 999999, tzinfo=timezone.utc)
    inside = {await _add(db_session, clinic_id, "update", "clinic", at=at) for at in (first, last)}
    for at in (first - timedelta(microseconds=1), last + timedelta(microseconds=1)):
        await _add(db_session, clinic_id, "update", "clinic", at=at)
    body = await _get(client, owner, start_date="2026-12-02T18:30:00.000Z", end_date="2026-12-03T18:29:59.999999Z")
    assert _ids(body) == inside


@pytest.mark.asyncio
async def test_everything_about_a_patient_also_after_removal(client, db_session):
    clinic_id, owner, owner_id = await _clinic(client, db_session)
    await entitle(db_session, clinic_id, "exercise-library", "exercise-prescription", "psycho-social-screening")
    riya = await _patient(client, owner)
    other = await _patient(client, owner, "Meera")
    invoice = await client.post(f"{API}/invoices", headers=owner, json={
        "patient_id": riya, "issue_date": "2026-12-03T08:00:00Z",
        "items": [{"description": "Care", "quantity": 1, "unit_price": "1000.00"}]})
    assert invoice.status_code == 201, invoice.text
    invoice_id = invoice.json()["id"]
    payment = await client.post(f"{API}/payments", headers=owner, json={
        "invoice_id": invoice_id, "patient_id": riya, "amount": "100.00", "payment_method": "cash",
        "payment_date": "2026-12-03T08:00:00Z"})
    assert payment.status_code == 201, payment.text
    visit = await client.post(f"{API}/appointments", headers=owner, json={
        "patient_id": riya, "therapist_id": str(owner_id), "scheduled_at": "2027-01-04T05:00:00Z",
        "duration_minutes": 30})
    assert visit.status_code == 201, visit.text
    lead = Lead(clinic_id=clinic_id, name="Riya", phone="+919810000001", converted_patient_id=uuid.UUID(riya))
    db_session.add(lead)
    await db_session.commit()
    await _clear(db_session, clinic_id)

    gone, form = uuid.uuid4(), uuid.uuid4()
    about = {"patient_id": riya}
    mine = {
        await _add(db_session, clinic_id, *row, entity_id=entity_id, details=details)
        for row, entity_id, details in (
            (("update", "patient"), uuid.UUID(riya), {}),
            (("view", "patient"), uuid.UUID(riya), {}),
            (("download", "invoice"), uuid.UUID(invoice_id), {}),
            (("void", "payment"), uuid.UUID(payment.json()["id"]), {}),
            (("cancel", "appointment"), uuid.UUID(visit.json()["id"]), {}),
            (("update", "lead"), lead.id, {}),
            # A prescription that no longer exists: its deletion leads to its other rows.
            (("download", "prescription"), gone, {}),
            (("delete", "prescription"), gone, about),
            (("delete", "document"), None, about),
            (("delete", "treatment_session"), None, about),
            (("create", "soap_assessment"), None, about),
            # The form he sent, before anybody knew whose it was.
            (("form_received", "appointment_request"), form, {}),
            (("form_patient_added", "appointment_request"), form, about),
            (("psychosocial.completed", "psychosocial_session"), None, about),
            (("update", "appointment"), None, {"changes": {"patient_id": [riya, other]}}),
        )
    }
    await _add(db_session, clinic_id, "update", "patient", entity_id=uuid.UUID(other))
    await _add(db_session, clinic_id, "create", "soap_assessment", details={"patient_id": other})
    await _add(db_session, clinic_id, "update", "clinic")

    code = (await _get(client, owner, "settings/clinic"))["code"]
    number = await db_session.scalar(select(Patient.display_number).where(Patient.id == uuid.UUID(riya)))
    label = f"Riya Sharma ({code}-{number:06d})"
    body = await _get(client, owner, patient_id=riya)
    assert _ids(body) == mine and body["meta"]["patient"] == label

    # Asking for the name and the rows writes nothing: no "opened the record".
    rows = select(func.count()).select_from(AuditLog).where(AuditLog.clinic_id == clinic_id)
    before = await db_session.scalar(rows)
    for _ in range(3):
        await _get(client, owner, patient_id=riya, include_opened="false")
        await _get(client, owner, "audit/people")
    assert await db_session.scalar(rows) == before

    # Removed, and with a filter that finds nothing: still named.
    await db_session.execute(update(Patient).where(Patient.id == uuid.UUID(riya)).values(deleted_at=func.now()))
    await db_session.commit()
    body = await _get(client, owner, patient_id=riya)
    assert _ids(body) == mine and body["meta"]["patient"] == label
    empty = await _get(client, owner, patient_id=riya, area="staff")
    assert empty["data"] == [] and empty["meta"]["total"] == 0 and empty["meta"]["patient"] == label


@pytest.mark.asyncio
async def test_another_clinics_patient_is_the_same_as_an_unknown_one(client, db_session):
    clinic_id, owner, _ = await _clinic(client, db_session)
    other_id, other_owner, _ = await _clinic(client, db_session)
    foreign = await _patient(client, other_owner)
    # Even when a row of this clinic carries that id.
    await _add(db_session, clinic_id, "update", "lead", details={"patient_id": foreign})
    answers = [await _get(client, owner, patient_id=p) for p in (foreign, str(uuid.uuid4()))]
    assert answers[0] == answers[1]
    assert answers[0]["data"] == [] and answers[0]["meta"] == {"total": 0, "offset": 0, "limit": 100, "patient": None}
    assert "patient" not in (await _get(client, owner))["meta"]

    row = await _add(db_session, other_id, "update", "clinic")
    assert row not in _ids(await _get(client, owner))
    await _get(client, owner, f"audit/{row}", status=404)


@pytest.mark.asyncio
async def test_screening_rows_need_the_screening_right_everywhere(client, db_session):
    clinic_id, owner, owner_id = await _clinic(client, db_session)
    await entitle(db_session, clinic_id, "psycho-social-screening")
    second_id, second = await make(client, owner, "admin")
    await _clear(db_session, clinic_id)
    patient = uuid.uuid4()
    hidden = {
        await _add(db_session, clinic_id, *row, entity_id=patient)
        for row in (("psychosocial.report_shared", "psychosocial_shared_report"),
                    ("psychosocial.data_deleted", "patient"), ("psychosocial.aggregates_exported", "clinic"))
    }
    plain = await _add(db_session, clinic_id, "delete", "patient")

    async def seen(headers):
        return [
            _ids(await _get(client, headers)),
            _ids(await _get(client, headers, view="key")),
            _ids(await _get(client, headers, "audit-logs")),
            _ids(await _get(client, headers, search="psychosocial")),
            _ids(await _get(client, headers, area="screening")),
            _ids(await _get(client, headers, area="downloads")),
            _ids(await _get(client, headers, entity_type="clinic")),
        ]

    everything = hidden | {plain}
    aggregates = {i for i in hidden if (await db_session.get(AuditLog, uuid.UUID(i))).entity_type == "clinic"}
    with_right = [everything, everything, everything, hidden, hidden, aggregates, aggregates]
    assert await seen(owner) == with_right
    assert await seen(second) == [{plain}, {plain}, {plain}, set(), set(), set(), set()]
    # A page is filled with rows this person may see; nothing is taken out after paging.
    assert len((await _get(client, second, limit=1))["data"]) == 1
    for row in hidden:
        await _get(client, owner, f"audit/{row}")
        await _get(client, second, f"audit/{row}", status=404)
    await _get(client, second, f"audit/{plain}")

    # The owner switches Screening and "See screening answers" on for the second admin.
    await give(db_session, clinic_id, second_id, "screening.assign")
    await give(db_session, clinic_id, second_id, "screening.view")
    assert await seen(second) == with_right

    # The clinic gives up the Screening tool: its owner can still open the log.
    await db_session.execute(delete(WorkspaceProduct).where(
        WorkspaceProduct.clinic_id == clinic_id, WorkspaceProduct.product_id == "psycho-social-screening"))
    await db_session.commit()
    assert await seen(owner) == with_right


@pytest.mark.asyncio
async def test_people_names_who_left_and_who_is_here(client, db_session):
    clinic_id, owner, owner_id = await _clinic(client, db_session)
    second_id, second = await make(client, owner, "admin")
    left_id, _ = await make(client, owner, "therapist")
    screener_id, _ = await make(client, owner, "therapist")
    nameless_id, _ = await make(client, owner, "therapist")
    _, stranger_owner, stranger_id = await _clinic(client, db_session)
    await _clear(db_session, clinic_id)
    for user_id, first in ((left_id, "Gone"), (screener_id, "Screener")):
        await db_session.execute(update(User).where(User.id == uuid.UUID(user_id)).values(first_name=first))
        await db_session.execute(delete(Membership).where(Membership.user_id == uuid.UUID(user_id)))
    await db_session.execute(
        update(User).where(User.id == uuid.UUID(nameless_id)).values(first_name="", last_name=""))
    await _add(db_session, clinic_id, "update", "patient", user_id=uuid.UUID(left_id))
    await _add(db_session, clinic_id, "psychosocial.assigned", "psychosocial_assignment",
               user_id=uuid.UUID(screener_id))
    # His home clinic is still this one; only the membership counts.
    body = await _get(client, owner, "audit/people")
    people = {p["id"]: p for p in body["data"]}
    assert set(people) == {str(owner_id), second_id, left_id, screener_id, nameless_id}
    assert str(stranger_id) not in people
    assert people[left_id] == {"id": left_id, "name": "Gone Member", "is_member": False}
    assert people[screener_id]["is_member"] is False and people[second_id]["is_member"] is True
    assert "@" in people[nameless_id]["name"]
    assert not any("@" in p["name"] for i, p in people.items() if i != nameless_id)

    # Known only from screening rows: not for somebody who may not see them.
    assert {p["id"] for p in (await _get(client, second, "audit/people"))["data"]} == set(people) - {screener_id}
    assert len((await _get(client, owner, user_id=left_id))["data"]) == 1


@pytest.mark.asyncio
async def test_the_log_is_closed_to_therapist_and_front_desk(client, db_session):
    clinic_id, owner, _ = await _clinic(client, db_session)
    row = await _add(db_session, clinic_id, "update", "clinic")
    for role in ("therapist", "front_desk"):
        _, headers = await make(client, owner, role)
        for path in ("audit", "audit?area=billing", "audit-logs", "audit/people", f"audit/{row}"):
            await _get(client, headers, path, status=403)


# ---------------------------------------------------------------------------
# Every kind of row the code writes has a place in the "What" filter
# ---------------------------------------------------------------------------
APP = Path(__file__).resolve().parents[1] / "app"
# Position of action and entity_type when they are not given by name.
WRITERS = {"log_event_safely": (3, 4), "log_event": (2, 3), "add_audit": (None, None), "AuditLog": (None, None),
           "audit": (None, None)}
# Calls that pass on what their caller gave them (the callers are read too), and
# the CSV export, whose action is always "export" (Downloads).
PASS_ON = {"services/audit.py", "services/credentials.py", "services/psychosocial.py", "api/v1/audit.py"}


def _strings(node):
    return {n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)}


def written_rows():
    """(action, entity type, place) for every audit call in the code."""
    found, unread = [], []
    for path in sorted(APP.rglob("*.py")):
        place = path.relative_to(APP).as_posix()
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(call, ast.Call):
                continue
            name = getattr(call.func, "attr", getattr(call.func, "id", None))
            if name not in WRITERS:
                continue
            given = {k.arg: k.value for k in call.keywords}
            action_at, entity_at = WRITERS[name]
            action = given.get("action") or (call.args[action_at] if action_at and len(call.args) > action_at else None)
            entity = given.get("entity_type") or (
                call.args[entity_at] if entity_at and len(call.args) > entity_at else None)
            entities = _strings(entity) if entity is not None else ({"user"} if name == "add_audit" else set())
            if not entities:
                unread.append(place)
            for kind in entities:
                for act in _strings(action) if action is not None else {""}:
                    found.append((act, kind, f"{place}:{call.lineno}"))
    return found, unread


def test_every_written_entity_type_fits_an_area():
    found, unread = written_rows()
    assert len({entity for _, entity, _ in found}) >= 20  # the reader still finds them
    assert set(unread) <= PASS_ON, "an audit call whose entity type cannot be read"
    known = {entity for entities in AREA_ENTITIES.values() for entity in entities}
    homeless = [
        row for row in found
        if row[1] not in known and row[0] not in DOWNLOAD_ACTIONS and not row[0].startswith(SCREENING_PREFIX)
    ]
    assert homeless == []
