"""REST-1 B8b: Patients access off, one tool on. No answer of the app may name a patient.

The GET routes are read from the app itself, so a new route is asked too. A
route with a new kind of id fails the test until RECORDS says which record to
ask for."""

from __future__ import annotations

import io
import re
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

import pytest
from pypdf import PdfReader
from sqlalchemy import select

from app.enums.document import DocumentCategory
from app.enums.shared import Specialty
from app.main import app
from app.models.booking import AppointmentRequest
from app.models.billing import PatientPackage
from app.models.clinic import Clinic
from app.models.document import PatientDocument
from app.models.exercise import Exercise
from app.models.lead import Lead
from app.models.psychosocial import (
    PsychosocialLinkRequest,
    PsychosocialSchedule,
    PsychosocialSession,
)
from app.models.treatment import SoapAssessment
from app.services import prescription_service
from tests.screening.conftest import _reset_limiters  # noqa: F401 (fixture)
from tests.test_access_areas import old_user
from tests.test_fix_screening_removed_patient import fill, send
from tests.test_l2_security import API, entitle, register
from tests.test_posture_patient_link import _post_report

FIRST, LAST, DIGITS = "Zebulina", "Quillfeather", "9812398123"
NOW = datetime(2026, 12, 3, 6, 30, tzinfo=timezone.utc)

TOOLS = {
    "Posture": {"posture.view": "all", "posture.create": "all"},
    "Exercise Library": {"exercises.view": "all", "prescriptions.view": "all", "prescriptions.create": "all"},
    "Screening": {"screening.assign": "all", "screening.view": "all", "screening.refer": "all"},
}

# Decided earlier, shown on purpose. Not to be closed here.
SHOWN_ON_PURPOSE = {
    "Screening": {
        "/psychosocial/priority": "self-harm priority list: a safety alert, name and time only",
        "/psychosocial/assignments": "Links page: the links that were sent",
        "/psychosocial/link-requests": "Links page: patients who asked for a new link",
        "/psychosocial/due": "Links page: who is due for the next screening",
    },
}

# Found by this test and reported (REST-1). Not a decision: open until Onkar says
# what somebody with the Exercise Library but without Patients should get. The
# test fails when it is closed, so that the line is taken out.
REPORTED_AND_OPEN = {
    "Exercise Library": {
        "/prescriptions/{id}/pdf/download": "the PDF and its file name carry the patient's name",
    },
}

# These name the patient for the owner: proof that the test asks for real records.
NAMED_FOR_THE_OWNER = {
    "/patients", "/patients/{id}", "/appointments", "/appointments/{id}", "/leads", "/leads/{id}", "/invoices",
    "/invoices/{id}/pdf/download", "/audit", "/appointment-requests", "/appointment-requests/{id}",
    "/posture/patients", "/posture/patients/{patient_id}", "/posture/reports/{report_id}",
    "/posture/reports/{report_id}/pdf", "/prescriptions/{id}/pdf/download",
    "/patients/{patient_id}/psychosocial/report.pdf", "/psychosocial/sessions", "/psychosocial/priority",
    "/psychosocial/assignments", "/psychosocial/link-requests", "/psychosocial/due",
}


def names_the_patient(res) -> bool:
    if res.content[:4] == b"%PDF":
        text = " ".join(page.extract_text() for page in PdfReader(io.BytesIO(res.content)).pages)
    else:
        text = res.text
    text += " " + unquote(" ".join(res.headers.values()))  # the file name of a download
    return FIRST in text or LAST in text or DIGITS in re.sub(r"[\s\-()+]", "", text)


@pytest.fixture
async def clinic(client, db_session, monkeypatch):
    """A clinic whose only patient has a record of every kind."""
    files: dict[str, bytes] = {}

    class Files:
        def upload_file(self, path, data, content_type):
            files[path] = data
            return path

        def download_file(self, path):
            return files[path]

    monkeypatch.setattr(prescription_service, "_storage_client", Files)
    clinic_id, owner, email = await register(client)
    await entitle(db_session, clinic_id, "exercise-library", "exercise-prescription", "posture-tool",
                  "psycho-social-screening")
    slug = (await db_session.get(Clinic, clinic_id)).slug

    async def post(path, body):
        res = await client.post(f"{API}{path}", headers=owner, json=body)
        assert res.status_code in (200, 201), f"{path}: {res.text}"
        data = res.json()
        return data.get("data") or data

    patient = (await post("/patients", {"first_name": FIRST, "last_name": LAST, "phone": DIGITS, "age": 40,
                                        "gender": "female"}))["id"]
    pid = uuid.UUID(patient)
    me = (await client.get(f"{API}/auth/me", headers=owner)).json()
    me = (me.get("data") or me)
    my_id = (me.get("user") or me)["id"]
    visit = await post("/appointments", {"patient_id": patient, "therapist_id": my_id, "duration_minutes": 30,
                                         "scheduled_at": "2027-01-04T05:00:00Z"})
    session = await post("/treatments", {"patient_id": patient, "therapist_id": my_id, "treatment": "Mobilisation",
                                         "treatment_date": "2026-12-04T05:00:00Z"})
    invoice = await post("/invoices", {"patient_id": patient, "issue_date": "2026-12-03T08:00:00Z",
                                       "items": [{"description": "Care", "quantity": 1, "unit_price": "1000.00"}]})
    payment = await post("/payments", {"invoice_id": invoice["id"], "patient_id": patient, "amount": "100.00",
                                       "payment_method": "cash", "payment_date": "2026-12-03T08:00:00Z"})
    package = await post("/packages", {"name": "Back care", "total_sessions": 5, "price": "5000", "validity_days": 30})

    note = SoapAssessment(clinic_id=clinic_id, patient_id=pid, therapist_id=uuid.UUID(my_id), specialty=list(Specialty)[0],
                          form_data={})
    exercise = Exercise(clinic_id=clinic_id, title="Bridge", body_part="Hip", is_free=True)
    lead = Lead(clinic_id=clinic_id, name=f"{FIRST} {LAST}", phone=f"+91{DIGITS}", converted_patient_id=pid)
    form = AppointmentRequest(clinic_id=clinic_id, name=f"{FIRST} {LAST}", first_name=FIRST, last_name=LAST,
                              phone=f"+91{DIGITS}", age=40)
    document = PatientDocument(clinic_id=clinic_id, patient_id=pid, file_url="clinic/file.pdf",
                               file_type="application/pdf", label="Scan", category=list(DocumentCategory)[0])
    bought = PatientPackage(clinic_id=clinic_id, patient_id=pid, package_id=uuid.UUID(package["id"]),
                            package_name="Back care", total_sessions=5, price=5000, purchased_at=NOW)
    db_session.add_all([note, exercise, lead, form, document, bought])
    await db_session.commit()
    rx = await post("/prescriptions", {"patient_id": patient, "items": [
        {"exercise_id": str(exercise.id), "sets": 3, "reps": 10, "hold": 0, "frequency": "Once daily"}]})
    await post(f"/prescriptions/{rx['id']}/pdf", {})
    report = await _post_report(client, owner, patient)
    assert report.status_code == 200, report.text

    # One screening filled in with a self-harm answer, one link that ran out, a repeat that is due.
    done, token = await send(client, owner, patient)
    await fill(client, token)
    open_one, _ = await send(client, owner, patient)
    db_session.add_all([
        PsychosocialLinkRequest(id=uuid.uuid4(), clinic_id=clinic_id, patient_id=pid, assignment_id=uuid.UUID(open_one),
                                status="pending", requested_at=datetime.now(timezone.utc)),
        PsychosocialSchedule(id=uuid.uuid4(), clinic_id=clinic_id, patient_id=pid, instrument_id="gad7",
                             interval_days=7, created_at=NOW - timedelta(days=60), updated_at=NOW - timedelta(days=60)),
    ])
    await db_session.commit()
    screening = await db_session.scalar(
        select(PsychosocialSession.id).where(
            PsychosocialSession.patient_id == pid, PsychosocialSession.status == "completed"))
    audit = (await client.get(f"{API}/audit", headers=owner)).json()["data"][0]["id"]
    nobody = str(uuid.uuid4())
    records = {
        "/appointment-requests/{id}": form.id, "/documents/{document_id}": nobody,
        "/appointments/{id}": visit["id"], "/assessments/{id}": note.id, "/audit/{id}": audit,
        "/booking/branding/{clinic_slug}": slug, "/condition-lists/{key}": "knee", "/documents/{id}": document.id,
        "/exercise-templates/{template_id}": nobody, "/exercises/{id}": exercise.id, "/photos/{angle}": "front",
        "/public/{version}": "1", "/{lang}": "en", "/{area}": "public", "/invoices/{id}": invoice["id"],
        "/leads/{id}": lead.id, "/store/equipment/{slug}": "x", "/store/posts/{slug}": "x",
        "/packages/{id}": package["id"], "/patient-packages/{id}": bought.id, "/patients/{id}": patient,
        "/patients/{patient_id}": patient, "/payments/{id}": payment["id"],
        "/posture/reports/{report_id}": report.json()["reportId"], "/prescriptions/{id}": rx["id"],
        "/sessions/{session_id}": screening, "/screener/{token}": nobody, "/reconsent/{token}": nobody,
        "/screener/report/{token}": nobody, "/subscriptions/invoices/{invoice_id}": nobody,
        "/public/checkout/{checkout_id}": nobody, "/subscriptions/{subscription_id}": nobody,
        "/treatments/{id}": session["id"], "/users/{user_id}": my_id,
    }
    return {"owner": owner, "patient": patient, "records": records, "screened": done,
            "report": report.json()["reportId"]}


def get_routes() -> list[tuple[str, list[str]]]:
    """(path without the API prefix, query values it must have) of every GET route."""
    routes = []
    for path, methods in app.openapi()["paths"].items():
        if "get" in methods:
            needed = [p["name"] for p in methods["get"].get("parameters", []) if p["in"] == "query" and p.get("required")]
            routes.append((path.removeprefix(API), needed))
    return routes


def address(path: str, records: dict) -> str:
    """The path with a real record for every id in it."""
    def record(match):
        until = path[: match.end()]
        fits = [key for key in records if until.endswith(key)]
        if not fits:
            if path.startswith("/platform"):  # AV staff only: refused before the id is read
                return str(uuid.uuid4())
            pytest.fail(f"New route {path}: add a record for {match.group()} to `records`")
        return str(records[max(fits, key=len)])

    return re.sub(r"\{\w+\}", record, path)


async def ask_everything(client, headers, records) -> tuple[set[str], int]:
    """The routes whose answer names the patient, and how many answered 200."""
    named, answered = set(), 0
    for path, needed in get_routes():
        prefix = "" if path == "/health" else API
        params = {name: {"role": "therapist"}.get(name, "knee") for name in needed}
        res = await client.get(prefix + address(path, records), headers=headers, params=params, follow_redirects=False)
        assert res.status_code != 422, f"{path} was not really asked: {res.text}"
        answered += res.status_code == 200
        if names_the_patient(res):
            named.add(path)
    return named, answered


@pytest.mark.asyncio
async def test_the_owner_sees_the_name_so_the_records_are_real(client, clinic):
    named, answered = await ask_everything(client, clinic["owner"], clinic["records"])
    assert NAMED_FOR_THE_OWNER <= named, NAMED_FOR_THE_OWNER - named
    assert answered > 60


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", TOOLS)
async def test_no_patient_without_patients_access(client, db_session, clinic, tool):
    _, headers = await old_user(client, clinic["owner"], db_session, "therapist", TOOLS[tool])
    assert (await client.get(f"{API}/patients", headers=headers)).status_code == 403
    named, answered = await ask_everything(client, headers, clinic["records"])
    assert answered >= 5
    # Exactly the listed ones: nothing new, and a route that no longer names anybody leaves its list.
    assert named == set(SHOWN_ON_PURPOSE.get(tool, {})) | set(REPORTED_AND_OPEN.get(tool, {}))

    # The routes that make a posture report or a screening share.
    answers = {
        "report for a patient": await _post_report(client, headers, clinic["patient"]),
        "report without a patient": await _post_report(client, headers, None),
        "report pdf": await client.post(f"{API}/posture/report/pdf", headers=headers,
                                        json={"reportId": clinic["report"]}),
        "share": await client.post(f"{API}/psychosocial/assignments/{clinic['screened']}/share", headers=headers,
                                   json={"advice": "Sleep well", "explained": True}),
    }
    assert {name for name, res in answers.items() if names_the_patient(res)} == set()
