import pytest
from httpx import AsyncClient
from app.core.config import settings
import uuid
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.enums.permission import CapabilityScope
from app.enums.user import UserRole
from app.models.appointment import Appointment
from app.models.clinic import Clinic
from app.models.patient import Patient
from app.models.treatment import TreatmentSession
from app.models.user import User
from app.schemas.common import PaginationParams
from app.services.patient_service import apply_patient_scope, get_patients


def test_patient_own_scope_correlates_related_records_to_patient_clinic():
    statement = apply_patient_scope(
        select(Patient), CapabilityScope.OWN, str(uuid.uuid4())
    )
    sql = str(statement.compile(compile_kwargs={"literal_binds": True}))
    assert "appointments.clinic_id = patients.clinic_id" in sql
    assert "treatment_sessions.clinic_id = patients.clinic_id" in sql
    assert "appointments.deleted_at IS NULL" in sql


@pytest.mark.asyncio
async def test_patient_own_scope_enforces_related_clinic_and_deleted_appointments(
    db_session: AsyncSession,
):
    therapist = await db_session.scalar(
        select(User).where(User.email == "therapist@avtest.com")
    )
    clinic = await db_session.get(Clinic, therapist.clinic_id)
    other_clinic = Clinic(
        name=f"Other scope clinic {uuid.uuid4()}",
        plan_tier="clinical_pro",
        is_partner_clinic=True,
    )
    db_session.add(other_clinic)
    await db_session.flush()
    other_therapist = User(
        clinic_id=other_clinic.id,
        email=f"other-scope-{uuid.uuid4()}@example.test",
        password_hash="test-hash",
        role=UserRole.THERAPIST,
        first_name="Other",
        last_name="Therapist",
        is_active=True,
    )
    db_session.add(other_therapist)
    await db_session.flush()

    created_patients: list[Patient] = []

    async def make_patient(name: str) -> Patient:
        patient = Patient(
            clinic_id=clinic.id,
            display_number=uuid.uuid4().int % 9_000_000_000 + 1,
            first_name=name,
            last_name="ScopeRegression",
            phone=f"{uuid.uuid4().int % 10**10:010d}",
            status="active",
        )
        db_session.add(patient)
        await db_session.flush()
        created_patients.append(patient)
        return patient

    cross_clinic_appointment_patient = await make_patient("CrossAppointment")
    cross_clinic_treatment_patient = await make_patient("CrossTreatment")
    deleted_appointment_patient = await make_patient("DeletedAppointment")
    authorized_appointment_patient = await make_patient("AuthorizedAppointment")
    authorized_treatment_patient = await make_patient("AuthorizedTreatment")

    def appointment(patient: Patient, related_clinic_id, therapist_id, *, deleted=False):
        return Appointment(
            clinic_id=related_clinic_id,
            patient_id=patient.id,
            therapist_id=therapist_id,
            scheduled_at=datetime.now(timezone.utc),
            duration_minutes=30,
            deleted_at=datetime.now(timezone.utc) if deleted else None,
        )

    created_relationships = [
        appointment(cross_clinic_appointment_patient, other_clinic.id, therapist.id),
        appointment(deleted_appointment_patient, clinic.id, therapist.id, deleted=True),
        appointment(authorized_appointment_patient, clinic.id, therapist.id),
        TreatmentSession(
            clinic_id=other_clinic.id,
            patient_id=cross_clinic_treatment_patient.id,
            therapist_id=therapist.id,
            treatment_date=datetime.now(timezone.utc),
            treatment="Synthetic cross-clinic relationship",
        ),
        TreatmentSession(
            clinic_id=clinic.id,
            patient_id=authorized_treatment_patient.id,
            therapist_id=therapist.id,
            treatment_date=datetime.now(timezone.utc),
            treatment="Synthetic authorized relationship",
        ),
    ]
    db_session.add_all(created_relationships)
    await db_session.commit()

    try:
        patients, _ = await get_patients(
            db_session,
            str(clinic.id),
            PaginationParams(page=1, page_size=100),
            scope=CapabilityScope.OWN,
            user_id=str(therapist.id),
        )
        visible_ids = {patient.id for patient in patients}
        assert cross_clinic_appointment_patient.id not in visible_ids
        assert cross_clinic_treatment_patient.id not in visible_ids
        assert deleted_appointment_patient.id not in visible_ids
        assert authorized_appointment_patient.id in visible_ids
        assert authorized_treatment_patient.id in visible_ids
    finally:
        for relationship in created_relationships:
            await db_session.delete(relationship)
        for patient in created_patients:
            await db_session.delete(patient)
        await db_session.delete(other_therapist)
        await db_session.delete(other_clinic)
        await db_session.commit()

@pytest.mark.asyncio
async def test_patients_crud_admin(client: AsyncClient, auth_headers: dict):
    # Admin has ALL capabilities
    patient_payload = {
        "first_name": "Ramesh",
        "last_name": "Sharma",
        "phone": "9876543210",
        "date_of_birth": "1990-05-15",
    }
    # 1. Create Patient
    create_res = await client.post(f"{settings.API_V1_PREFIX}/patients", json=patient_payload, headers=auth_headers)
    assert create_res.status_code in (200, 201)
    patient_id = create_res.json()["data"]["id"]

    # 2. List Patients
    list_res = await client.get(f"{settings.API_V1_PREFIX}/patients", headers=auth_headers)
    assert list_res.status_code == 200
    assert any(p["id"] == patient_id for p in list_res.json()["data"])

    # 3. Get Patient Detail
    get_res = await client.get(f"{settings.API_V1_PREFIX}/patients/{patient_id}", headers=auth_headers)
    assert get_res.status_code == 200

    # 4. Patch/Update Patient
    update_res = await client.patch(
        f"{settings.API_V1_PREFIX}/patients/{patient_id}",
        json={"first_name": "Ramesh Updated"},
        headers=auth_headers
    )
    assert update_res.status_code == 200

    # 5. Delete Patient (Admin can delete)
    delete_res = await client.delete(f"{settings.API_V1_PREFIX}/patients/{patient_id}", headers=auth_headers)
    assert delete_res.status_code == 200


@pytest.mark.asyncio
async def test_invalid_patient_status_filter_returns_422(client: AsyncClient, auth_headers: dict):
    response = await client.get(
        f"{settings.API_V1_PREFIX}/patients", params={"status": "zzz"},
        headers=auth_headers,
    )
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_patients_crud_therapist_scope(client: AsyncClient, therapist_auth_headers: dict, auth_headers: dict):
    # Therapist has create=ALL, view=OWN, edit=OWN, delete=NONE
    
    # 1. Therapist creates patient
    patient_payload = {
        "first_name": "Therapist",
        "last_name": "Patient",
        "phone": "9876543211",
    }
    create_res = await client.post(f"{settings.API_V1_PREFIX}/patients", json=patient_payload, headers=therapist_auth_headers)
    assert create_res.status_code in (200, 201)
    patient_id = create_res.json()["data"]["id"]
    
    # Wait! Therapist just created the patient, but they don't have a treatment session yet.
    # Therefore, scope=OWN means they should NOT see the patient in the list right now!
    list_res = await client.get(f"{settings.API_V1_PREFIX}/patients", headers=therapist_auth_headers)
    assert list_res.status_code == 200
    # Patient should not be in the list for the therapist yet
    assert not any(p["id"] == patient_id for p in list_res.json()["data"])
    
    # 2. Therapist cannot delete
    delete_res = await client.delete(f"{settings.API_V1_PREFIX}/patients/{patient_id}", headers=therapist_auth_headers)
    assert delete_res.status_code == 403


@pytest.mark.asyncio
async def test_patients_crud_frontdesk(client: AsyncClient, frontdesk_auth_headers: dict):
    # Front Desk has view=ALL, create=ALL, edit=ALL, delete=NONE
    patient_payload = {
        "first_name": "FD",
        "last_name": "Patient",
        "phone": "9876543212",
    }
    create_res = await client.post(f"{settings.API_V1_PREFIX}/patients", json=patient_payload, headers=frontdesk_auth_headers)
    assert create_res.status_code in (200, 201)
    patient_id = create_res.json()["data"]["id"]
    
    # Front desk sees the patient because view=ALL
    list_res = await client.get(f"{settings.API_V1_PREFIX}/patients", headers=frontdesk_auth_headers)
    assert list_res.status_code == 200
    assert any(p["id"] == patient_id for p in list_res.json()["data"])
    
    # Front desk cannot delete
    delete_res = await client.delete(f"{settings.API_V1_PREFIX}/patients/{patient_id}", headers=frontdesk_auth_headers)
    assert delete_res.status_code == 403
