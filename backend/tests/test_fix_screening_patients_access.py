"""S-answers-direct: results and answers of a named patient need Patients access.

Every standard role that sees answers has it, so only a user whose Patients
area was switched off is refused. The safety list stays open for them.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.access_areas import ITEMS, ROLE_DEFAULTS
from app.core.rbac import ROLE_TEMPLATES
from app.enums.permission import CapabilityScope
from app.enums.user import UserRole
from app.models.psychosocial import PsychosocialSession
from tests.screening.conftest import (  # noqa: F401 (fixtures)
    API,
    _reset_limiters,
    env,
    make_patient,
    set_patients_view,
)
from tests.test_fix_screening_removed_patient import fill, send

RESULT_ROUTES = [
    "/patients/{p}/psychosocial/sessions",
    "/patients/{p}/psychosocial/summary",
    "/patients/{p}/psychosocial/trend",
    "/patients/{p}/psychosocial/report.pdf",
    "/patients/{p}/psychosocial/shares",
    "/patients/{p}/psychosocial/referral-actions",
    "/psychosocial/sessions",
    "/psychosocial/sessions/{s}",
]


def test_every_standard_role_with_answers_has_patients_access():
    assert ROLE_TEMPLATES[UserRole.ADMIN]["patients.view"] == CapabilityScope.ALL
    assert "patients" in ROLE_DEFAULTS["therapist"] and "patients.view" in ITEMS["patients"].bundle


@pytest.mark.asyncio
async def test_results_need_patients_access(client, db_session, env, therapist_auth_headers):  # noqa: F811
    clinic_id, therapist_id = env["clinic"].id, env["therapist"].id
    patient = await make_patient(db_session, clinic_id)
    patient_id = patient.id
    _, token = await send(client, therapist_auth_headers, patient_id)
    await fill(client, token)
    session_id = await db_session.scalar(
        select(PsychosocialSession.id).where(PsychosocialSession.patient_id == patient_id)
    )
    urls = [API + r.format(p=patient_id, s=session_id) for r in RESULT_ROUTES]
    await set_patients_view(db_session, clinic_id, therapist_id, False)
    for url in urls:
        res = await client.get(url, headers=therapist_auth_headers)
        assert res.status_code == 403, url
        assert "patients.view" in res.json()["detail"]
    # The safety alert still reaches them: a name, a time, no answer.
    res = await client.get(f"{API}/psychosocial/priority", headers=therapist_auth_headers)
    assert res.status_code == 200 and str(session_id) in res.text
    # Sending a screener never needed it and still does not.
    await send(client, therapist_auth_headers, patient_id)

    await set_patients_view(db_session, clinic_id, therapist_id, True)
    for url in urls:
        assert (await client.get(url, headers=therapist_auth_headers)).status_code == 200, url
