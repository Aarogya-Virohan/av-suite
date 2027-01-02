"""D3 (polish, 3 Dec 2026): one tool = one switch.

The Tool access checkbox of a user is the only source for the daily-work
capabilities of a tool. Ticked means the whole tool works (no 403 inside),
unticked means none of it. Single rows for those keys decide nothing.
Also L1 (clinic name read-only), L3 and D8 (client_type) on the CRM settings.
"""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rbac import CAPABILITY_REGISTRY, resolve_capability_scope
from app.core.security import create_access_token
from app.core.tool_access import TOOL_GATE, TOOL_KEYS, tools_state
from app.core.tool_capabilities import BUNDLES, ENFORCED_KEYS, TOOL_OF_KEY
from app.enums.permission import CapabilityScope
from app.enums.user import UserRole
from app.models.clinic import Clinic
from app.models.user import User
from app.models.user_permission import UserPermission
from tests.test_l2_security import API, ALL_TOOL_PRODUCTS, entitle, register, staff

pytestmark = pytest.mark.asyncio

NONE = CapabilityScope.NONE


# --- pure resolver ------------------------------------------------------------
@pytest.mark.parametrize("role", [UserRole.ADMIN, UserRole.THERAPIST, UserRole.FRONT_DESK])
@pytest.mark.parametrize("tool", TOOL_KEYS)
def test_switch_off_means_no_key_of_the_tool_works(role, tool):
    overrides = {k: "all" for k, t in TOOL_OF_KEY.items() if t == tool and k != TOOL_GATE[tool]}
    overrides[TOOL_GATE[tool]] = "none"
    for key, owner in TOOL_OF_KEY.items():
        if owner == tool:
            assert resolve_capability_scope(role, key, overrides) == NONE, key
    assert tools_state(role, overrides)[tool] is False


@pytest.mark.parametrize("role", [UserRole.THERAPIST, UserRole.FRONT_DESK])
@pytest.mark.parametrize("tool", TOOL_KEYS)
def test_switch_on_gives_the_whole_bundle_even_with_a_stray_none_row(role, tool):
    overrides = {TOOL_GATE[tool]: "all"}
    # a single row that says none for another bundle key decides nothing
    for key in BUNDLES[tool]:
        if key != TOOL_GATE[tool]:
            overrides[key] = "none"
    for key in BUNDLES[tool]:
        assert resolve_capability_scope(role, key, overrides) != NONE, key
    assert tools_state(role, overrides)[tool] is True


def test_single_row_without_the_switch_grants_nothing():
    for key in ENFORCED_KEYS:
        assert resolve_capability_scope(UserRole.THERAPIST, key, {key: "all"}) == NONE or key in {
            TOOL_GATE[t] for t in TOOL_KEYS
        }, key


def test_every_enforced_key_is_in_the_registry():
    assert ENFORCED_KEYS <= set(CAPABILITY_REGISTRY)
    assert set(TOOL_OF_KEY) <= set(CAPABILITY_REGISTRY)


def test_screening_answers_follow_the_role_with_the_switch_on():
    """S-D-044: the admin template does not hold them (the clinic owner gets
    them from services/clinic_owner, another admin from a stored row the owner
    writes); front desk never."""
    gate = {"screening.assign": "all"}
    for key in ("screening.view", "screening.refer"):
        assert resolve_capability_scope(UserRole.ADMIN, key, {}) == NONE
        assert resolve_capability_scope(UserRole.ADMIN, key, gate) == NONE
        assert resolve_capability_scope(UserRole.ADMIN, key, {**gate, key: "all"}) == CapabilityScope.ALL
        assert resolve_capability_scope(UserRole.FRONT_DESK, key, gate) == NONE
    # The switch off means none of it, a stored "none" switches the answers off for that admin.
    off = {"screening.assign": "none", "screening.view": "all"}
    assert resolve_capability_scope(UserRole.ADMIN, "screening.view", off) == NONE
    assert resolve_capability_scope(UserRole.ADMIN, "screening.view", {**gate, "screening.view": "none"}) == NONE
    # Front desk can never hold them, whatever rows exist.
    assert (
        resolve_capability_scope(UserRole.FRONT_DESK, "screening.view", {**gate, "screening.view": "own"}) == NONE
    )


def test_admin_default_matches_the_checkbox():
    """Legacy admin tools match the template; assistant requires explicit opt-in."""
    state = tools_state(UserRole.ADMIN, {})
    assert state == {**{t: True for t in TOOL_KEYS if t != "ai-assistant"}, "ai-assistant": False}


# --- through the API ------------------------------------------------------------
async def make_staff(client, db_session, headers, *, role="therapist", tools=None):
    res = await staff(client, headers, role=role, tools=tools)
    assert res.status_code == 201, res.text
    uid = uuid.UUID(res.json()["data"]["id"])
    await db_session.execute(update(User).where(User.id == uid).values(must_change_password=False))
    await db_session.commit()
    user = await db_session.get(User, uid)
    clinic_id = uuid.UUID(res.json()["data"]["clinic_id"]) if "clinic_id" in res.json()["data"] else user.clinic_id
    return uid, clinic_id


async def me_caps(client, user_id, clinic_id, role="therapist"):
    token = create_access_token(subject=user_id, clinic_id=clinic_id, role=role)
    res = await client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200, res.text
    return res.json()["data"]["capabilities"], {"Authorization": f"Bearer {token}"}


async def test_ticked_tool_has_every_key_unticked_has_none(client: AsyncClient, db_session: AsyncSession):
    clinic_id, headers, _ = await register(client)
    await entitle(db_session, clinic_id, *ALL_TOOL_PRODUCTS)
    uid, cid = await make_staff(client, db_session, headers, tools=["exercise-library", "posture-tool"])
    caps, user_headers = await me_caps(client, uid, clinic_id)
    for key in (*BUNDLES["exercise-library"], *BUNDLES["posture-tool"]):
        assert caps[key] != "none", key
    # Not ticked: nothing of Psychosocial Screening.
    assert all(caps[k] == "none" for k, t in TOOL_OF_KEY.items() if t == "psycho-social-screening")

    # The API agrees with /auth/me: creating an exercise (exercises.create) works, no 403 inside.
    res = await client.post(f"{API}/exercises", json={"title": "Wall slide", "body_part": "Shoulder"}, headers=user_headers)
    assert res.status_code != 403, res.text

    # Untick Exercise Library: every key of it goes, the other tool is untouched.
    res = await client.put(f"{API}/users/{uid}/tools", json={"tools": ["posture-tool"]}, headers=headers)
    assert res.status_code == 200, res.text
    caps, user_headers = await me_caps(client, uid, clinic_id)
    assert all(caps[k] == "none" for k in BUNDLES["exercise-library"])
    assert all(caps[k] != "none" for k in BUNDLES["posture-tool"])
    res = await client.post(f"{API}/exercises", json={"title": "Wall slide 2", "body_part": "Shoulder"}, headers=user_headers)
    assert res.status_code == 403


async def test_single_rows_do_not_decide_for_a_tool(client: AsyncClient, db_session: AsyncSession):
    clinic_id, headers, _ = await register(client)
    await entitle(db_session, clinic_id, *ALL_TOOL_PRODUCTS)
    uid, _ = await make_staff(client, db_session, headers)
    # A lone prescriptions.create row without the Exercise Library switch: no access.
    db_session.add(UserPermission(user_id=uid, clinic_id=clinic_id, capability_key="prescriptions.create", scope=CapabilityScope.ALL))
    await db_session.commit()
    caps, user_headers = await me_caps(client, uid, clinic_id)
    assert caps["prescriptions.create"] == "none"
    # Switch on, then a stray none row on a bundle key: still works (no "ticked but 403 inside").
    res = await client.put(f"{API}/users/{uid}/tools", json={"tools": ["exercise-library"]}, headers=headers)
    assert res.status_code == 200, res.text
    await db_session.execute(
        update(UserPermission)
        .where(UserPermission.user_id == uid, UserPermission.capability_key == "prescriptions.create")
        .values(scope=NONE)
    )
    await db_session.commit()
    caps, _ = await me_caps(client, uid, clinic_id)
    assert caps["prescriptions.create"] == "all"


async def test_permissions_screen_cannot_break_a_ticked_tool(client: AsyncClient, db_session: AsyncSession):
    clinic_id, headers, _ = await register(client)
    await entitle(db_session, clinic_id, *ALL_TOOL_PRODUCTS)
    uid, _ = await make_staff(client, db_session, headers, tools=["posture-tool"])
    # The screen sends a full list without the tool rows, and one with a none for a tool key.
    put = await client.put(
        f"{API}/users/{uid}/permissions",
        json=[{"capability_key": "patients.view", "scope": "all"}, {"capability_key": "posture.view", "scope": "none"}],
        headers=headers,
    )
    assert put.status_code == 200, put.text
    state = (await client.get(f"{API}/users/{uid}/tools", headers=headers)).json()["data"]["tools"]
    assert state["posture-tool"] is True
    caps, _ = await me_caps(client, uid, clinic_id)
    assert caps["posture.view"] == "all" and caps["posture.create"] == "all" and caps["patients.view"] == "all"


async def test_admin_can_switch_psychosocial_off_and_on_again(client: AsyncClient, db_session: AsyncSession):
    clinic_id, headers, _ = await register(client)
    await entitle(db_session, clinic_id, *ALL_TOOL_PRODUCTS)
    admin_id = (await client.get(f"{API}/auth/me", headers=headers)).json()["data"]["user"]["id"]
    await make_staff(client, db_session, headers)
    me = (await client.get(f"{API}/users/{admin_id}/tools", headers=headers)).json()["data"]
    assert me["tools"]["psycho-social-screening"] is True  # the template, now shown as it works

    off = await client.put(f"{API}/users/{admin_id}/tools", json={"tools": ["exercise-library", "posture-tool"]}, headers=headers)
    assert off.status_code == 200, off.text
    caps = (await client.get(f"{API}/auth/me", headers=headers)).json()["data"]["capabilities"]
    assert all(caps[k] == "none" for k, t in TOOL_OF_KEY.items() if t == "psycho-social-screening")

    # The assistant is intentionally unavailable while the platform switch is
    # off in the shared test fixture; keep this round-trip focused on screening.
    enabled_tools = [tool for tool in TOOL_KEYS if tool != "ai-assistant"]
    on = await client.put(f"{API}/users/{admin_id}/tools", json={"tools": enabled_tools}, headers=headers)
    assert on.status_code == 200, on.text
    caps = (await client.get(f"{API}/auth/me", headers=headers)).json()["data"]["capabilities"]
    assert caps["screening.assign"] == "all"
    assert caps["screening.configure"] == "all" and caps["screening.aggregates"] == "all"
    assert caps["screening.view"] == "all" and caps["screening.refer"] == "all"  # back as the admin default


async def test_posting_a_prescription_needs_the_exercise_library_switch(client: AsyncClient, db_session: AsyncSession):
    clinic_id, headers, _ = await register(client)
    await entitle(db_session, clinic_id, *ALL_TOOL_PRODUCTS)
    uid, _ = await make_staff(client, db_session, headers)
    _, user_headers = await me_caps(client, uid, clinic_id)
    body = {"patient_id": str(uuid.uuid4()), "items": []}
    res = await client.post(f"{API}/prescriptions", json=body, headers=user_headers)
    assert res.status_code == 403
    assert "prescriptions.create" in res.text


# --- L1, L3, D8 ----------------------------------------------------------------------------
async def test_clinic_name_is_read_only_for_the_clinic(client: AsyncClient, auth_headers, db_session: AsyncSession):
    url = f"{API}/settings/clinic"
    current = (await client.get(url, headers=auth_headers)).json()["name"]
    same = await client.patch(url, json={"name": current, "branding_color": "#123456"}, headers=auth_headers)
    assert same.status_code == 200, same.text
    assert same.json()["name"] == current and same.json()["branding_color"] == "#123456"
    padded = await client.patch(url, json={"name": f"  {current}  "}, headers=auth_headers)
    assert padded.status_code == 200 and padded.json()["name"] == current

    other = await client.patch(url, json={"name": "A Different Name"}, headers=auth_headers)
    assert other.status_code == 422
    assert other.json()["detail"]["code"] == "CLINIC_NAME_READ_ONLY"
    assert (await client.get(url, headers=auth_headers)).json()["name"] == current
    # the code rule next to it is unchanged
    code = (await client.get(url, headers=auth_headers)).json()["code"]
    bad = await client.patch(url, json={"name": current, "code": "ZZZ9"}, headers=auth_headers)
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "CLINIC_CODE_READ_ONLY"
    assert (await client.get(url, headers=auth_headers)).json()["code"] == code


async def test_documents_switch_is_not_writable_from_settings(client: AsyncClient, auth_headers, db_session: AsyncSession):
    url = f"{API}/settings/clinic"
    got = (await client.get(url, headers=auth_headers)).json()
    assert "is_documents_enabled" in got  # still readable
    res = await client.patch(url, json={"is_documents_enabled": not got["is_documents_enabled"]}, headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["is_documents_enabled"] == got["is_documents_enabled"]


async def test_client_type_never_reaches_the_crm(client: AsyncClient, auth_headers, db_session: AsyncSession):
    clinic = await db_session.scalar(select(Clinic).where(Clinic.name == "Aarogya Seeded Test Clinic"))
    before, clinic_id = clinic.client_type, clinic.id
    res = await client.patch(f"{API}/settings/clinic", json={"client_type": "hospital"}, headers=auth_headers)
    assert res.status_code == 200 and "client_type" not in res.json()
    me = (await client.get(f"{API}/auth/me", headers=auth_headers)).json()["data"]
    assert "client_type" not in me["clinic"]
    db_session.expire_all()
    assert (await db_session.get(Clinic, clinic_id)).client_type == before


def test_clinic_setup_script_gives_the_same_bundles_as_the_tool_switch():
    """scripts/clinic_setup.py must not drift from the one source of truth."""
    from scripts import clinic_setup
    from app.core.tool_capabilities import rows_when_on

    for tool in TOOL_KEYS:
        expected = {k: v for k, v in rows_when_on(tool, "therapist").items()}
        got = clinic_setup.TOOL_CAPABILITIES[tool]
        assert {k: str(getattr(v, "value", v)) for k, v in got.items()} == {
            k: str(getattr(v, "value", v)) for k, v in expected.items()
        }, tool
