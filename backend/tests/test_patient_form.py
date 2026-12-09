"""L-INTAKE: one public patient form per clinic, and the front desk queue."""

from __future__ import annotations

import json
import uuid
from datetime import time, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.storage import StorageUnavailableError, storage_client
from app.core.timezone import clinic_today
from app.enums.organization import ClinicStatus
from app.core.timezone import CLINIC_TZ
from app.models.appointment import Appointment
from app.models.audit import AuditLog
from app.models.booking import AppointmentRequest, RequestDocument
from app.models.clinic import Clinic
from app.models.document import PatientDocument
from app.models.patient import Patient
from app.models.user import User
from app.schemas.booking import AppointmentRequestCreate
from app.schemas.patient import PatientCreate
from app.schemas.patient_fields import PatientFields
from app.services import booking_guard
from app.services.platform_rate_limit import clear_all_limits
from tests.test_l2_security import register, staff

API = settings.API_V1_PREFIX
PDF = b"%PDF-1.4\n% test report\n"
JPG = b"\xff\xd8\xff\xe0" + b"0" * 32
CHOOSE = "Choose the patient or create a new one."
UNAVAILABLE = "This form is not available right now."


class FakeStorage:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.fail_on: set[str] = set()

    def _check(self, operation: str) -> None:
        if operation in self.fail_on:
            raise StorageUnavailableError

    def upload_file(self, path, data, content_type):
        self._check("upload")
        self.files[path] = data

    def copy_file(self, source, target):
        self._check("copy")
        self.files[target] = self.files[source]

    def download_file(self, path):
        self._check("download")
        return self.files[path]

    def delete_file(self, path):
        self._check("delete")
        self.files.pop(path, None)


@pytest.fixture
def storage(monkeypatch) -> FakeStorage:
    fake = FakeStorage()
    for name in ("upload_file", "copy_file", "download_file", "delete_file"):
        monkeypatch.setattr(storage_client, name, getattr(fake, name))
    return fake


def form(**changes) -> dict:
    body = {
        "first_name": "Asha",
        "last_name": "Verma",
        "age": 34,
        "gender": "female",
        "phone": "+919876501234",
        "chief_complaint": "Knee pain while climbing stairs",
        "referral_source": "Google",
        "consent": True,
        "preferred_language": "en",
    }
    body.update(changes)
    return {k: v for k, v in body.items() if v is not None}


async def send(client: AsyncClient, clinic_id, body: dict, uploads=()):
    url = f"{API}/booking/request?clinic_id={clinic_id}"
    if not uploads:
        return await client.post(url, json=body)
    return await client.post(
        url,
        data={"data": json.dumps(body), "categories": [category for category, _, _ in uploads]},
        files=[("files", (name, content, "application/octet-stream")) for _, name, content in uploads],
    )


async def count(db: AsyncSession, model, clinic_id) -> int:
    return await db.scalar(select(func.count()).select_from(model).where(model.clinic_id == clinic_id))


async def approve(client, headers, request_id, **body):
    return await client.post(f"{API}/appointment-requests/{request_id}/approve", json=body, headers=headers)


async def detail(client, headers, request_id) -> dict:
    res = await client.get(f"{API}/appointment-requests/{request_id}", headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["data"]


async def add_patient(client, headers, **fields) -> dict:
    body = {"first_name": "Ravi", "last_name": "Verma", "age": 60, "phone": "+919876501234", **fields}
    res = await client.post(f"{API}/patients", json=body, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()["data"]


# --- one field definition -----------------------------------------------------


def test_the_public_form_has_every_add_patient_field():
    staff_only = {"status", "user_id"}
    missing = set(PatientCreate.model_fields) - staff_only - set(AppointmentRequestCreate.model_fields)
    assert not missing, f"Add Patient fields missing from the public form: {missing}"
    assert issubclass(PatientCreate, PatientFields)
    assert issubclass(AppointmentRequestCreate, PatientFields)
    # and every one of them is stored on the request
    columns = set(AppointmentRequest.__table__.columns.keys())
    assert set(PatientFields.model_fields) <= columns


# --- sending the form ---------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "hi"])
@pytest.mark.parametrize("with_date", [True, False])
async def test_send_the_form(client, db_session, language, with_date):
    clinic_id, headers, _ = await register(client)
    day = (clinic_today() + timedelta(days=3)).isoformat() if with_date else None
    res = await send(
        client,
        clinic_id,
        form(preferred_language=language, preferred_date=day, preferred_time="10:35",
             chief_complaint="घुटने में दर्द" if language == "hi" else "Knee pain"),
    )
    assert res.status_code == 201, res.text
    data = res.json()["data"]
    assert set(data) == {"id", "clinic_id", "has_preferred_date"}  # nothing typed is echoed
    assert data["has_preferred_date"] is with_date
    row = await db_session.get(AppointmentRequest, uuid.UUID(data["id"]))
    assert (row.first_name, row.last_name, row.name) == ("Asha", "Verma", "Asha Verma")
    assert row.preferred_language == language and row.consent_at is not None
    assert row.referral_source == "Google" and row.phone == "+919876501234"
    assert (row.preferred_date is None) is not with_date
    assert row.preferred_time == (time(10, 35) if with_date else None)
    audit = await db_session.scalar(select(AuditLog).where(AuditLog.entity_id == row.id))
    assert (audit.action, audit.user_id) == ("form_received", None)
    assert "Asha" not in json.dumps(audit.details) and "9876501234" not in json.dumps(audit.details)
    shown = (await client.get(f"{API}/audit?entity_type=appointment_request", headers=headers)).json()
    context = shown["data"][0]["context"]
    assert context["actor"] == "The patient" and "Asha Verma" in json.dumps(context)


@pytest.mark.asyncio
async def test_date_of_birth_instead_of_age(client, db_session):
    clinic_id, _, _ = await register(client)
    res = await send(client, clinic_id, form(age=None, date_of_birth="1990-05-01"))
    assert res.status_code == 201, res.text
    row = await db_session.get(AppointmentRequest, uuid.UUID(res.json()["data"]["id"]))
    assert row.age is None and row.date_of_birth.isoformat() == "1990-05-01"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "changes,message",
    [
        ({"age": None}, "Age or date of birth is required"),
        ({"age": 131}, "Age must be between 0 and 130"),
        ({"age": None, "date_of_birth": "2999-01-01"}, "Date of birth cannot be in the future"),
        ({"phone": "12345"}, "valid phone number"),
        ({"phone": None}, "Field required"),
        ({"consent": False}, "Please agree"),
        ({"consent": None}, "Please agree"),
        ({"first_name": "  "}, "First name cannot be empty"),
        ({"last_name": ""}, "Last name is required"),
        ({"first_name": "आशा"}, "Name may only contain"),
        ({"chief_complaint": "   "}, "Chief complaint is required"),
        ({"chief_complaint": "x" * 2001}, "at most 2000"),
        ({"notes": "x" * 2001}, "at most 2000"),
        ({"preferred_date": "2020-01-01"}, "Choose a date from today onwards"),
        ({"preferred_language": "English<script>"}, "pattern"),
    ],
)
async def test_the_form_is_checked(client, db_session, changes, message):
    clinic_id, _, _ = await register(client)
    res = await send(client, clinic_id, form(**changes))
    assert res.status_code == 422, res.text
    assert message in res.text
    assert await count(db_session, AppointmentRequest, clinic_id) == 0


@pytest.mark.asyncio
async def test_honeypot_looks_successful_and_stores_nothing(client, db_session, storage):
    clinic_id, _, _ = await register(client)
    res = await send(client, clinic_id, form(website="http://spam.example"), [("id_proof", "a.jpg", JPG)])
    assert res.status_code == 201, res.text
    assert await count(db_session, AppointmentRequest, clinic_id) == 0
    assert storage.files == {}


@pytest.mark.asyncio
async def test_unknown_and_inactive_clinics_answer_the_same(client, db_session):
    clinic_id, _, _ = await register(client)
    clinic = await db_session.get(Clinic, clinic_id)
    clinic.status = ClinicStatus.SUSPENDED
    await db_session.commit()
    for target in (clinic_id, uuid.uuid4()):
        res = await send(client, target, form())
        assert (res.status_code, res.json()["detail"]) == (404, UNAVAILABLE)
        branding = await client.get(f"{API}/booking/branding/{target}")
        assert (branding.status_code, branding.json()["detail"]) == (404, UNAVAILABLE)


@pytest.mark.asyncio
async def test_rate_limits_per_ip_and_per_clinic(client, db_session, monkeypatch):
    clinic_id, _, _ = await register(client)
    monkeypatch.setattr(booking_guard, "FORM_IP_LIMIT", 3)
    for _ in range(3):
        assert (await send(client, clinic_id, form())).status_code == 201
    res = await send(client, clinic_id, form())
    assert res.status_code == 429, res.text
    assert int(res.headers["Retry-After"]) >= 1
    assert "try again" in res.json()["detail"]["message"]

    await clear_all_limits()
    monkeypatch.setattr(booking_guard, "FORM_IP_LIMIT", 100)
    monkeypatch.setattr(booking_guard, "FORM_CLINIC_LIMIT", 2)
    # junk does not use up the clinic's allowance
    for _ in range(5):
        assert (await send(client, clinic_id, form(consent=False))).status_code == 422
    assert (await send(client, clinic_id, form())).status_code == 201
    assert (await send(client, clinic_id, form())).status_code == 201
    assert (await send(client, clinic_id, form())).status_code == 429
    assert await count(db_session, AppointmentRequest, clinic_id) == 5


# --- documents on the public form ---------------------------------------------


@pytest.mark.asyncio
async def test_uploads_are_stored_under_server_made_keys(client, db_session, storage):
    clinic_id, _, _ = await register(client)
    res = await send(
        client, clinic_id, form(),
        [("medical_report", "../../etc/My report.exe", PDF), ("x_ray_scan", "knee.png", JPG)],
    )
    assert res.status_code == 201, res.text
    request_id = res.json()["data"]["id"]
    rows = (await db_session.scalars(
        select(RequestDocument).where(RequestDocument.clinic_id == clinic_id).order_by(RequestDocument.category)
    )).all()
    assert len(rows) == 2 and len(storage.files) == 2
    for row in rows:
        assert row.storage_key.startswith(f"{clinic_id}/requests/{request_id}/")
        assert row.storage_key in storage.files
        assert ".." not in row.storage_key and "report" not in row.storage_key
    by_name = {r.original_filename: r for r in rows}
    # the type comes from the bytes, never from the name
    assert by_name["My report.exe"].file_type == "application/pdf"
    assert by_name["My report.exe"].storage_key.endswith(".pdf")
    assert by_name["knee.png"].file_type == "image/jpeg"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "uploads,status",
    [
        ([("medical_report", "a.pdf", b"<html><script>1</script></html>")], 415),
        ([("medical_report", "a.svg", b"<svg xmlns='x'/>")], 415),
        ([("medical_report", "a.pdf", b"")], 400),
        ([("consent_form", "a.pdf", PDF)], 400),
        ([("other", "a.pdf", PDF)], 400),
        ([("nonsense", "a.pdf", PDF)], 400),
        ([("medical_report", "a.pdf", PDF)] * 6, 400),
        ([("medical_report", "a.pdf", PDF + b"0" * (10 * 1024 * 1024))], 413),
    ],
)
async def test_upload_limits(client, db_session, storage, uploads, status):
    clinic_id, _, _ = await register(client)
    res = await send(client, clinic_id, form(), uploads)
    assert res.status_code == status, res.text
    assert storage.files == {}
    assert await count(db_session, AppointmentRequest, clinic_id) == 0


@pytest.mark.asyncio
async def test_storage_trouble_saves_nothing(client, db_session, storage):
    clinic_id, _, _ = await register(client)
    storage.fail_on.add("upload")
    res = await send(client, clinic_id, form(), [("medical_report", "a.pdf", PDF)])
    assert res.status_code == 503, res.text
    assert await count(db_session, AppointmentRequest, clinic_id) == 0


# --- front desk: queue, detail, who may see what ------------------------------


@pytest.mark.asyncio
async def test_matches_lists_every_patient_with_the_number(client, db_session):
    clinic_id, headers, _ = await register(client)
    first = await add_patient(client, headers, first_name="Ravi", age=60)
    second = await add_patient(client, headers, first_name="Asha", age=None, date_of_birth="1990-01-01")
    await add_patient(client, headers, first_name="Other", phone="+919800000000")
    gone = await add_patient(client, headers, first_name="Removed")
    row = await db_session.get(Patient, uuid.UUID(gone["id"]))
    row.deleted_at = func.now()
    await db_session.commit()
    request_id = (await send(client, clinic_id, form(phone="98765 01234"))).json()["data"]["id"]

    data = await detail(client, headers, request_id)
    matches = {m["id"]: m for m in data["matches"]}
    assert set(matches) == {first["id"], second["id"]}
    assert matches[first["id"]]["name"] == "Ravi Verma" and matches[first["id"]]["age"] == 60
    assert matches[second["id"]]["age"] >= 36
    assert matches[first["id"]]["patient_number"]
    # nothing is linked by itself
    assert data["status"] == "pending"


@pytest.mark.asyncio
async def test_front_desk_sees_only_that_a_clinical_file_exists(client, db_session, storage):
    clinic_id, headers, _ = await register(client)
    request_id = (await send(
        client, clinic_id, form(),
        [("medical_report", "HIV report.pdf", PDF), ("id_proof", "aadhaar.jpg", JPG)],
    )).json()["data"]["id"]
    email = f"desk-{uuid.uuid4()}@avtest.com"
    made = await staff(client, headers, role="front_desk", email=email)
    assert made.status_code == 201, made.text
    user = await db_session.get(User, uuid.UUID(made.json()["data"]["id"]))
    user.must_change_password = False
    await db_session.commit()
    token = (await client.post(f"{API}/auth/login", json={"email": email, "password": "Password123!"})).json()
    desk = {"Authorization": f"Bearer {token['data']['access_token']}"}

    res = await client.get(f"{API}/appointment-requests/{request_id}", headers=desk)
    assert res.status_code == 200, res.text
    assert "HIV" not in res.text
    documents = {d["label"]: d for d in res.json()["data"]["documents"]}
    hidden = documents["Clinical document"]
    assert (hidden["restricted"], hidden["can_open"]) == (True, False)
    assert (hidden["category"], hidden["file_size"], hidden["file_type"]) == (None, None, "")
    assert documents["aadhaar.jpg"]["can_open"] is True

    blocked = await client.get(
        f"{API}/appointment-requests/{request_id}/documents/{hidden['id']}/download", headers=desk
    )
    assert blocked.status_code == 403 and "HIV" not in blocked.text
    shown = await client.get(
        f"{API}/appointment-requests/{request_id}/documents/{documents['aadhaar.jpg']['id']}/download",
        headers=desk,
    )
    assert shown.status_code == 200 and shown.content == JPG
    assert shown.headers["cache-control"] == "no-store"

    # an admin sees the name; another clinic sees nothing
    admin = await detail(client, headers, request_id)
    assert {d["label"] for d in admin["documents"]} == {"HIV report.pdf", "aadhaar.jpg"}
    _, other, _ = await register(client, "Other Clinic")
    assert (await client.get(f"{API}/appointment-requests/{request_id}", headers=other)).status_code == 404
    assert (await client.get(
        f"{API}/appointment-requests/{request_id}/documents/{hidden['id']}/download", headers=other
    )).status_code == 404

    # front desk can still attach it to the patient
    done = await approve(client, desk, request_id, create_new=True, book_appointment=False)
    assert done.status_code == 200, done.text
    assert await count(db_session, PatientDocument, clinic_id) == 2


# --- accepting ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_accept_needs_a_patient_choice(client, db_session):
    clinic_id, headers, _ = await register(client)
    therapist = (await staff(client, headers)).json()["data"]["id"]
    request_id = (await send(client, clinic_id, form())).json()["data"]["id"]
    # no match at all: still asked
    res = await approve(client, headers, request_id, therapist_id=therapist)
    assert (res.status_code, res.json()["detail"]) == (422, CHOOSE)
    match = await add_patient(client, headers)
    res = await approve(client, headers, request_id, therapist_id=therapist)
    assert (res.status_code, res.json()["detail"]) == (422, CHOOSE)
    res = await approve(client, headers, request_id, therapist_id=therapist, patient_id=match["id"], create_new=True)
    assert res.status_code == 422
    # a patient who does not share the number cannot be chosen
    stranger = await add_patient(client, headers, phone="+919800000000")
    res = await approve(client, headers, request_id, therapist_id=therapist, patient_id=stranger["id"])
    assert (res.status_code, res.json()["detail"]) == (422, CHOOSE)
    # booking needs a therapist
    res = await approve(client, headers, request_id, create_new=True)
    assert res.status_code == 400 and "therapist" in res.text
    assert (await detail(client, headers, request_id))["status"] == "pending"
    assert await count(db_session, Appointment, clinic_id) == 0


@pytest.mark.asyncio
async def test_new_patient_and_book_copies_everything(client, db_session, storage):
    clinic_id, headers, _ = await register(client)
    therapist = (await staff(client, headers)).json()["data"]["id"]
    await add_patient(client, headers)  # same phone, a different person
    day = (clinic_today() + timedelta(days=2)).isoformat()
    request_id = (await send(
        client, clinic_id, form(preferred_language="hi", preferred_date=day, date_of_birth="1992-03-04"),
        [("medical_report", "MRI knee.pdf", PDF)],
    )).json()["data"]["id"]
    waiting = set(storage.files)

    res = await approve(client, headers, request_id, create_new=True, therapist_id=therapist, start_time="11:30")
    assert res.status_code == 200, res.text
    data = res.json()["data"]
    assert data["appointment_id"] and data["whatsapp_link"]
    patient = await db_session.get(Patient, uuid.UUID(data["patient_id"]))
    assert (patient.first_name, patient.last_name, patient.phone) == ("Asha", "Verma", "+919876501234")
    assert (patient.age, patient.date_of_birth.isoformat()) == (34, "1992-03-04")
    assert (patient.referral_source, patient.preferred_language) == ("Google", "hi")
    shown = await client.get(f"{API}/patients/{patient.id}", headers=headers)
    assert shown.json()["data"]["preferred_language"] == "hi"

    document = await db_session.scalar(select(PatientDocument).where(PatientDocument.patient_id == patient.id))
    me = (await client.get(f"{API}/auth/me", headers=headers)).json()["data"]
    assert str(document.uploaded_by) == str(me.get("id") or me["user"]["id"])
    assert (document.label, document.category.value) == ("MRI knee", "medical_report")
    assert document.file_url.startswith(f"{clinic_id}/{patient.id}/")
    # moved: the patient has the file, the waiting copy is gone
    assert set(storage.files) == {document.file_url} and not (waiting & set(storage.files))
    assert await count(db_session, RequestDocument, clinic_id) == 0

    actions = set((await db_session.execute(
        select(AuditLog.action, AuditLog.entity_type).where(AuditLog.clinic_id == clinic_id)
    )).all())
    assert {("form_received", "appointment_request"), ("form_patient_added", "appointment_request"),
            ("form_document_added", "document")} <= actions

    again = await approve(client, headers, request_id, create_new=True, therapist_id=therapist)
    assert again.status_code == 400
    assert (await client.post(f"{API}/appointment-requests/{request_id}/reject", headers=headers)).status_code == 400


@pytest.mark.asyncio
async def test_existing_patient_is_not_overwritten_and_patient_only(client, db_session, storage):
    clinic_id, headers, _ = await register(client)
    known = await add_patient(client, headers, first_name="Ravi", age=60, gender="male",
                              chief_complaint="Old complaint")
    request_id = (await send(
        client, clinic_id,
        form(preferred_language="hi", age=34, date_of_birth="1992-03-04"),
        [("prescription", "rx.jpg", JPG)],
    )).json()["data"]["id"]

    # no therapist needed
    res = await approve(client, headers, request_id, patient_id=known["id"], book_appointment=False)
    assert res.status_code == 200, res.text
    data = res.json()["data"]
    assert (data["patient_id"], data["appointment_id"], data["whatsapp_link"]) == (known["id"], None, None)
    patient = await db_session.get(Patient, uuid.UUID(known["id"]))
    await db_session.refresh(patient)
    assert (patient.first_name, patient.age, patient.gender.value) == ("Ravi", 60, "male")
    assert patient.chief_complaint == "Old complaint"
    # only what was empty is filled
    assert patient.referral_source == "Google"
    # A date of birth that gives 34 does not go next to the saved age of 60.
    assert patient.date_of_birth is None
    assert patient.preferred_language == "hi"
    assert await count(db_session, Patient, clinic_id) == 1
    assert await count(db_session, Appointment, clinic_id) == 0
    assert await count(db_session, PatientDocument, clinic_id) == 1
    assert (await detail(client, headers, request_id))["status"] == "approved"
    linked = await db_session.scalar(select(AuditLog).where(AuditLog.action == "form_linked",
                                                            AuditLog.clinic_id == clinic_id))
    assert linked.details["patient_id"] == known["id"]


@pytest.mark.asyncio
async def test_copy_failure_changes_nothing(client, db_session, storage):
    clinic_id, headers, _ = await register(client)
    request_id = (await send(client, clinic_id, form(), [("lab_result", "a.pdf", PDF)])).json()["data"]["id"]
    before = dict(storage.files)
    storage.fail_on.add("copy")
    res = await approve(client, headers, request_id, create_new=True, book_appointment=False)
    assert res.status_code == 503, res.text
    assert storage.files == before
    assert await count(db_session, Patient, clinic_id) == 0
    assert await count(db_session, RequestDocument, clinic_id) == 1
    assert (await detail(client, headers, request_id))["status"] == "pending"


# --- declining ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_decline_deletes_the_files(client, db_session, storage):
    clinic_id, headers, _ = await register(client)
    request_id = (await send(client, clinic_id, form(), [("id_proof", "id.jpg", JPG)])).json()["data"]["id"]

    storage.fail_on.add("delete")
    res = await client.post(f"{API}/appointment-requests/{request_id}/reject", headers=headers)
    assert res.status_code == 503, res.text
    assert (await detail(client, headers, request_id))["status"] == "pending"
    storage.fail_on.clear()

    res = await client.post(f"{API}/appointment-requests/{request_id}/reject", headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["data"]["status"] == "rejected"
    assert storage.files == {}
    assert await count(db_session, RequestDocument, clinic_id) == 0
    assert await count(db_session, Patient, clinic_id) == 0
    audit = await db_session.scalar(select(AuditLog).where(AuditLog.action == "form_declined",
                                                           AuditLog.clinic_id == clinic_id))
    assert audit.user_id is not None


@pytest.mark.asyncio
async def test_status_cannot_be_changed_around_the_patient_check(client, storage):
    clinic_id, headers, _ = await register(client)
    request_id = (await send(client, clinic_id, form(), [("id_proof", "id.jpg", JPG)])).json()["data"]["id"]
    res = await client.put(f"{API}/booking/{request_id}", json={"status": "approved"}, headers=headers)
    assert res.status_code == 400, res.text
    res = await client.put(f"{API}/booking/{request_id}", json={"notes": "Called once"}, headers=headers)
    assert res.status_code == 200, res.text
    assert (await client.delete(f"{API}/booking/{request_id}", headers=headers)).status_code in (200, 204)
    assert storage.files == {}


@pytest.mark.asyncio
async def test_queue_is_one_list_waiting_first(client):
    clinic_id, headers, _ = await register(client)
    old = (await send(client, clinic_id, form())).json()["data"]["id"]
    done = (await send(client, clinic_id, form())).json()["data"]["id"]
    new = (await send(client, clinic_id, form(preferred_language="hi"))).json()["data"]["id"]
    await client.post(f"{API}/appointment-requests/{done}/reject", headers=headers)
    res = await client.get(f"{API}/appointment-requests", headers=headers)
    items = res.json()["data"]
    items = items["items"] if isinstance(items, dict) else items
    assert [i["id"] for i in items] == [new, old, done]
    assert items[0]["preferred_language"] == "hi" and items[0]["document_count"] == 0


# --- the time the patient picks (L-FORM issue 7) ------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "sent, stored",
    [("10:35", time(10, 35)), ("00:05", time(0, 5)), ("23:55:00", time(23, 55)), ("", None)],
)
async def test_the_picked_time_is_saved_exactly(client, db_session, sent, stored):
    clinic_id, _, _ = await register(client)
    day = (clinic_today() + timedelta(days=3)).isoformat()
    res = await send(client, clinic_id, form(preferred_date=day, preferred_time=sent))
    assert res.status_code == 201, res.text
    row = await db_session.get(AppointmentRequest, uuid.UUID(res.json()["data"]["id"]))
    assert row.preferred_time == stored


@pytest.mark.asyncio
@pytest.mark.parametrize("sent", ["25:00", "10:61", "ten", "10:00 AM", "morning"])
async def test_a_time_that_is_not_a_time_is_refused(client, db_session, sent):
    clinic_id, _, _ = await register(client)
    day = (clinic_today() + timedelta(days=3)).isoformat()
    res = await send(client, clinic_id, form(preferred_date=day, preferred_time=sent))
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_slots_are_gone_from_the_form(client, db_session):
    clinic_id, _, _ = await register(client)
    day = (clinic_today() + timedelta(days=3)).isoformat()
    res = await send(client, clinic_id, form(preferred_date=day, preferred_slot="10:00 AM"))
    assert res.status_code == 201  # an old page that still sends it is not an error
    row = await db_session.get(AppointmentRequest, uuid.UUID(res.json()["data"]["id"]))
    assert row.preferred_time is None
    assert "preferred_slot" not in AppointmentRequest.__table__.columns.keys()


@pytest.mark.asyncio
async def test_staff_see_the_time_and_booking_starts_from_it(client, db_session):
    clinic_id, headers, _ = await register(client)
    therapist = (await staff(client, headers)).json()["data"]["id"]
    day = (clinic_today() + timedelta(days=2)).isoformat()
    request_id = (await send(client, clinic_id, form(preferred_date=day, preferred_time="16:25"))).json()["data"]["id"]
    assert (await detail(client, headers, request_id))["preferred_time"] == "16:25:00"
    listed = (await client.get(f"{API}/appointment-requests", headers=headers)).json()["data"]
    assert "16:25:00" in json.dumps(listed)

    # no start_time typed by staff: the patient's time is the default
    res = await approve(client, headers, request_id, create_new=True, therapist_id=therapist)
    assert res.status_code == 200, res.text
    booked = await db_session.get(Appointment, uuid.UUID(res.json()["data"]["appointment_id"]))
    assert booked.scheduled_at.astimezone(CLINIC_TZ).strftime("%H:%M") == "16:25"


@pytest.mark.asyncio
async def test_staff_can_still_choose_another_time(client, db_session):
    clinic_id, headers, _ = await register(client)
    therapist = (await staff(client, headers)).json()["data"]["id"]
    day = (clinic_today() + timedelta(days=2)).isoformat()
    request_id = (await send(client, clinic_id, form(preferred_date=day, preferred_time="16:25"))).json()["data"]["id"]
    res = await approve(client, headers, request_id, create_new=True, therapist_id=therapist, start_time="11:30")
    booked = await db_session.get(Appointment, uuid.UUID(res.json()["data"]["appointment_id"]))
    assert booked.scheduled_at.astimezone(CLINIC_TZ).strftime("%H:%M") == "11:30"
