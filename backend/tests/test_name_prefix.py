"""users.name_prefix: set for a new clinic owner in the Control Center, shown
with the owner's name on screens. Report doctor names do not change."""

from __future__ import annotations

import uuid

import pytest

from app.models.clinic import Clinic
from app.models.user import User
from app.services.clinic_brand import display_doctor_name
from app.services.person_name import format_person_name
from tests.test_credentials_api import (  # noqa: F401 - `platform` is a fixture
    API,
    PLATFORM,
    _bearer,
    _login,
    _new_clinic,
    _owner_session,
    _payload,
    platform,
)


@pytest.mark.parametrize(
    ("prefix", "first", "last", "expected"),
    [
        ("Dr.", "Asha", "Rao", "Dr. Asha Rao"),
        (None, "Asha", "Rao", "Asha Rao"),
        ("Dr.", "Dr. Asha", "Rao", "Dr. Asha Rao"),
        ("Dr.", "dr", "Asha Rao", "dr Asha Rao"),
        ("Mrs.", " Asha ", "", "Mrs. Asha"),
        ("Dr.", "", "", ""),
    ],
)
def test_format_person_name(prefix, first, last, expected):
    assert format_person_name(prefix, first, last) == expected


def _owner(prefix) -> dict:
    return {
        "name_prefix": prefix,
        "first_name": "Asha",
        "last_name": "Rao",
        "email": f"owner-{uuid.uuid4().hex[:8]}@physio-cred.in",
    }


@pytest.mark.asyncio
async def test_prefix_is_stored_and_returned(client, platform, db_session):
    session = await _owner_session(client, platform, owner=_owner("Dr."))
    assert session["data"]["owner"]["name"] == "Dr. Asha Rao"

    user = await db_session.get(User, session["owner_id"])
    assert user.name_prefix == "Dr."
    assert user.first_name == "Asha"

    me = await client.get(f"{API}/auth/me", headers=session["headers"])
    assert me.json()["data"]["user"]["name_prefix"] == "Dr."

    detail = await client.get(f"{PLATFORM}/clinics/{session['clinic_id']}", headers=platform)
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["owner_name"] == "Dr. Asha Rao"

    organization_id = detail.json()["data"]["organization_id"]
    org = await client.get(f"{PLATFORM}/organizations/{organization_id}", headers=platform)
    assert [c["owner_name"] for c in org.json()["data"]["clinics"]] == ["Dr. Asha Rao"]


@pytest.mark.asyncio
@pytest.mark.parametrize("prefix", [None, "", "   "])
async def test_no_prefix_is_stored_as_null(client, platform, db_session, prefix):
    clinic = await _new_clinic(client, platform, owner=_owner(prefix))
    user = await db_session.get(User, clinic["owner_id"])
    assert user.name_prefix is None
    assert clinic["data"]["owner"]["name"] == "Asha Rao"


@pytest.mark.asyncio
async def test_request_without_the_field_still_works(client, platform):
    clinic = await _new_clinic(client, platform)
    assert clinic["data"]["owner"]["name"] == "Asha Rao"
    login = await _login(client, clinic["email"], clinic["temp"])
    me = await client.get(f"{API}/auth/me", headers=_bearer(login.json()["data"]["access_token"]))
    # /auth/me is closed until the temporary password is changed, or carries a null title.
    if me.status_code == 200:
        assert me.json()["data"]["user"]["name_prefix"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("prefix", ["Sir", "dr.", "Dr", 5])
async def test_unknown_prefix_is_refused(client, platform, prefix):
    res = await client.post(f"{PLATFORM}/clinics", json=_payload(owner=_owner(prefix)), headers=platform)
    assert res.status_code == 422, res.text


@pytest.mark.asyncio
async def test_report_doctor_name_rule_is_unchanged(client, platform, db_session):
    clinic = await _new_clinic(client, platform, owner=_owner("Dr."))
    row = await db_session.get(Clinic, clinic["clinic_id"])
    assert await display_doctor_name(db_session, row) == "Asha Rao"


@pytest.mark.asyncio
async def test_branch_without_admin_has_no_owner_name(client, platform):
    clinic = await _new_clinic(client, platform, owner=_owner("Dr."))
    detail = await client.get(f"{PLATFORM}/clinics/{clinic['clinic_id']}", headers=platform)
    organization_id = detail.json()["data"]["organization_id"]
    branch = await client.post(
        f"{PLATFORM}/organizations/{organization_id}/clinics",
        json={"name": "Empty Branch", "slug": f"empty-{uuid.uuid4().hex[:8]}", "type": "clinic", "reason": "New branch"},
        headers=platform,
    )
    assert branch.status_code == 200, branch.text
    assert branch.json()["data"]["owner_name"] is None


@pytest.mark.asyncio
async def test_operator_can_set_and_clear_an_existing_owner_title(client, platform, db_session):
    clinic = await _new_clinic(client, platform, owner=_owner(None))
    url = f"{PLATFORM}/clinics/{clinic['clinic_id']}/owner"

    res = await client.patch(url, json={"name_prefix": "Dr.", "reason": "Asked by owner"}, headers=platform)
    assert res.status_code == 200, res.text
    assert res.json()["data"]["name"] == "Dr. Asha Rao"
    user = await db_session.get(User, clinic["owner_id"])
    await db_session.refresh(user)
    assert user.name_prefix == "Dr."

    detail = await client.get(f"{PLATFORM}/clinics/{clinic['clinic_id']}", headers=platform)
    assert detail.json()["data"]["owner_name"] == "Dr. Asha Rao"
    assert detail.json()["data"]["owner_name_prefix"] == "Dr."

    cleared = await client.patch(url, json={"name_prefix": None}, headers=platform)
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["data"]["name"] == "Asha Rao"


@pytest.mark.asyncio
async def test_owner_title_edit_refuses_unknown_title_and_other_clinics(client, platform):
    clinic = await _new_clinic(client, platform)
    url = f"{PLATFORM}/clinics/{clinic['clinic_id']}/owner"
    assert (await client.patch(url, json={"name_prefix": "Sir"}, headers=platform)).status_code == 422
    missing = await client.patch(
        f"{PLATFORM}/clinics/{uuid.uuid4()}/owner", json={"name_prefix": "Dr."}, headers=platform
    )
    assert missing.status_code == 404
