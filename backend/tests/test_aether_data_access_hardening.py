from __future__ import annotations

import json
from uuid import uuid4
from types import SimpleNamespace

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums.permission import CapabilityScope
from app.models.patient import Patient
from app.models.user import User
from app.models.user_permission import UserPermission
from app.services.assistant.api_client import FixedRouteApiClient
from app.services.assistant.providers.protocol import ModelToolCall
from app.services.assistant.tools import ToolContext
from app.api.v1.assistant import tool_registry

pytestmark = pytest.mark.asyncio


async def _grant_own(db: AsyncSession, user_id, clinic_id, capability: str) -> None:
    existing = await db.scalar(select(UserPermission).where(
        UserPermission.user_id == user_id,
        UserPermission.clinic_id == clinic_id,
        UserPermission.capability_key == capability,
    ))
    if existing:
        existing.scope = CapabilityScope.OWN
    else:
        db.add(UserPermission(
            user_id=user_id, clinic_id=clinic_id,
            capability_key=capability, scope=CapabilityScope.OWN,
        ))
    await db.commit()


@pytest.mark.parametrize("scope_capability", ["appointments.view", "patients.view"])
async def test_aether_tools_cannot_bypass_underlying_own_scope(
    scope_capability: str,
    client: AsyncClient,
    db_session: AsyncSession,
    therapist_auth_headers: dict,
    appointments: tuple,
    seeded_patient: Patient,
):
    own_appointment, _other_appointment = appointments
    therapist = await db_session.scalar(select(User).where(User.email == "therapist@avtest.com"))
    await _grant_own(db_session, therapist.id, therapist.clinic_id, scope_capability)

    query = f"AetherOwn{uuid4().hex[:10]}"
    denied_patient = Patient(
        clinic_id=therapist.clinic_id,
        display_number=uuid4().int % 9_000_000_000 + 1,
        first_name=query,
        last_name="NoRelationship",
        status="active",
    )
    # Make the linked record searchable with the same unique term.
    linked_patient = Patient(
        clinic_id=therapist.clinic_id,
        display_number=uuid4().int % 9_000_000_000 + 1,
        first_name=query,
        last_name="Authorized",
        status="active",
    )
    db_session.add_all([denied_patient, linked_patient])
    await db_session.flush()
    if scope_capability == "patients.view":
        own_appointment.patient_id = linked_patient.id
    await db_session.commit()

    token = therapist_auth_headers["Authorization"].split(" ", 1)[1]
    permissions = SimpleNamespace(
        user=SimpleNamespace(id=str(therapist.id)),
        clinic=SimpleNamespace(id=str(therapist.clinic_id)),
        effective_scope=lambda _capability: CapabilityScope.OWN,
        is_product_entitled=lambda _product: True,
    )
    context = ToolContext(
        user_id=str(therapist.id),
        clinic_id=str(therapist.clinic_id),
        user_token=token,
        permissions=permissions,
        api_client=FixedRouteApiClient("http://test", client=client),
        conversation_id=f"session-{uuid4()}",
        patient_refs={},
    )

    try:
        if scope_capability == "patients.view":
            result = await tool_registry.execute(
                ModelToolCall("patient-call", "search_patients", json.dumps({"query": query})),
                context,
            )
            patients = json.loads(result)["patients"]
            assert [patient["name"] for patient in patients] == [f"{query} Authorized"]
            assert denied_patient.id not in context.patient_refs.values()
        else:
            result = await tool_registry.execute(
                ModelToolCall("appointment-call", "list_appointments", '{"timeframe":"today"}'),
                context,
            )
            items = json.loads(result)["appointments"]
            therapist_names = {item["therapist_name"] for item in items}
            assert "Main Therapist" in therapist_names
            assert "Other ApptTherapist" not in therapist_names
    finally:
        if scope_capability == "patients.view":
            own_appointment.patient_id = seeded_patient.id
            await db_session.flush()
        await db_session.delete(denied_patient)
        await db_session.delete(linked_patient)
        await db_session.commit()
