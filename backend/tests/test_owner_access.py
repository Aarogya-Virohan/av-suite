"""Lane OWNER-ACCESS (S-D-044, 19 Dec 2026).

- Among admins only the clinic owner (services/clinic_owner.clinic_owner_id)
  sees screening answers by default; another admin only when the owner gives it.
- Only the owner may switch "See screening answers" on for an admin (4 paths).
- Nobody but the owner changes the owner's account (5 routes, 2 resets).
"""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access_areas import ROLE_DEFAULTS, SCREENING_ITEM, not_standard
from app.core.rbac import resolve_capability_scope
from app.core.security import create_access_token
from app.core.tool_access import overrides_by_user
from app.enums.permission import CapabilityScope
from app.enums.user import UserRole
from app.models.membership import Membership
from app.models.organization import OrganizationMembership
from app.models.user import User
from app.models.user_permission import UserPermission
from tests.screening.conftest import make_patient
from tests.test_l2_security import API, ALL_TOOL_PRODUCTS, entitle, register, staff

pytestmark = pytest.mark.asyncio

TOOLS = ["psycho-social-screening", "exercise-library", "posture-tool"]
OWNER_ONLY = {"code": "OWNER_ONLY", "message": "Only the clinic owner can give this access."}
PROTECTED = {"code": "OWNER_PROTECTED", "message": "Only the clinic owner can change this account."}
ANSWER_KEYS = ("screening.view", "screening.refer")


async def _clinic(client, db: AsyncSession, *, fallback: bool = False):
    """A clinic with every tool in the plan. fallback=True: the owner is not
    org_owner (a clinic added to an existing organisation), so the owner is the
    oldest admin."""
    cid, headers, email = await register(client, "Owner Access Clinic")
    await entitle(db, cid, *ALL_TOOL_PRODUCTS)
    owner = await db.scalar(select(User).where(User.email == email))
    if fallback:
        await db.execute(delete(OrganizationMembership).where(OrganizationMembership.user_id == owner.id))
        await db.commit()
    return cid, owner.id, headers


async def _headers(db: AsyncSession, cid, uid, role="admin") -> dict:
    await db.execute(update(User).where(User.id == uid).values(must_change_password=False))
    await db.commit()
    token = create_access_token(subject=str(uid), clinic_id=str(cid), role=role)
    return {"Authorization": f"Bearer {token}"}


async def _admin(client, db, cid, headers, **body) -> tuple[uuid.UUID, dict]:
    res = await staff(client, headers, role="admin", tools=TOOLS)
    assert res.status_code == 201, res.text
    uid = uuid.UUID(res.json()["data"]["id"])
    return uid, await _headers(db, cid, uid)


async def _therapist(client, db, cid, headers) -> tuple[uuid.UUID, dict]:
    res = await staff(client, headers, role="therapist", tools=TOOLS)
    assert res.status_code == 201, res.text
    uid = uuid.UUID(res.json()["data"]["id"])
    return uid, await _headers(db, cid, uid, "therapist")


async def _answers(client, headers, uid) -> str:
    res = await client.get(f"{API}/users/{uid}/access", headers=headers)
    assert res.status_code == 200, res.text
    return next(i for i in res.json()["data"]["additional"] if i["key"] == SCREENING_ITEM)["state"]


async def _caps(client, headers) -> dict:
    res = await client.get(f"{API}/auth/me", headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["data"]["capabilities"]


async def _put_access(client, headers, uid, on: bool, **extra):
    return await client.put(
        f"{API}/users/{uid}/access", json={"access": {SCREENING_ITEM: on}, **extra}, headers=headers
    )


def _owner_only(res):
    assert res.status_code == 403, res.text
    assert res.json()["detail"] == OWNER_ONLY


def _protected(res):
    assert res.status_code == 403, res.text
    assert res.json()["detail"] == PROTECTED


# --- defaults -------------------------------------------------------------------


async def test_admin_template_and_standard_no_longer_hold_answers():
    for key in ANSWER_KEYS:
        assert resolve_capability_scope(UserRole.ADMIN, key, {"screening.assign": "all"}) == CapabilityScope.NONE
    assert SCREENING_ITEM not in ROLE_DEFAULTS["admin"]
    for role in ("admin", "therapist", "front_desk"):
        assert not_standard(SCREENING_ITEM, role)


@pytest.mark.parametrize("fallback", [False, True])
async def test_owner_holds_answers_and_other_admin_does_not(client, db_session, fallback):
    cid, owner_id, owner_h = await _clinic(client, db_session, fallback=fallback)
    admin_id, admin_h = await _admin(client, db_session, cid, owner_h)
    owner_caps, admin_caps = await _caps(client, owner_h), await _caps(client, admin_h)
    for key in ANSWER_KEYS:
        assert owner_caps[key] == "all"
        assert admin_caps[key] == "none"
    # configure / aggregates / delete / assign stay for every admin
    for key in ("screening.configure", "screening.aggregates", "screening.delete", "screening.assign"):
        assert admin_caps[key] == "all", key
    # /me agrees with /auth/me
    me = (await client.get(f"{API}/me", headers=admin_h)).json()["data"]["capabilities"]
    assert "screening.view" not in me and "screening.configure" in me
    me_owner = (await client.get(f"{API}/me", headers=owner_h)).json()["data"]["capabilities"]
    assert "screening.view" in me_owner
    assert await _answers(client, owner_h, owner_id) == "on"
    assert await _answers(client, owner_h, admin_id) == "off"


async def test_stored_none_row_switches_the_owner_off(client, db_session):
    cid, owner_id, owner_h = await _clinic(client, db_session)
    assert (await _put_access(client, owner_h, owner_id, False)).status_code == 200
    assert (await _caps(client, owner_h))["screening.view"] == "none"
    assert (await _put_access(client, owner_h, owner_id, True)).status_code == 200
    assert (await _caps(client, owner_h))["screening.view"] == "all"


async def test_new_admin_starts_off_and_access_options_say_who_may_give(client, db_session):
    cid, owner_id, owner_h = await _clinic(client, db_session)
    admin_id, admin_h = await _admin(client, db_session, cid, owner_h)
    for headers, can in ((owner_h, True), (admin_h, False)):
        res = await client.get(f"{API}/users/access-options?role=admin", headers=headers)
        assert res.status_code == 200, res.text
        item = next(i for i in res.json()["data"]["additional"] if i["key"] == SCREENING_ITEM)
        assert item["state"] == "off" and item["can_change"] is can
        others = [i for i in res.json()["data"]["areas"]]
        assert all(i["can_change"] for i in others)
    # a therapist's item does not depend on the owner
    res = await client.get(f"{API}/users/access-options?role=therapist", headers=admin_h)
    item = next(i for i in res.json()["data"]["additional"] if i["key"] == SCREENING_ITEM)
    assert item["can_change"] is True


async def test_owner_of_clinic_a_has_no_owner_rights_in_clinic_b(client, db_session):
    cid_a, owner_a, _ = await _clinic(client, db_session)
    cid_b, owner_b, owner_b_h = await _clinic(client, db_session)
    db_session.add(Membership(user_id=owner_a, clinic_id=cid_b, role=UserRole.ADMIN))
    await db_session.commit()
    rows = (await overrides_by_user(db_session, cid_b, [owner_a])).get(owner_a, {})
    for key in ANSWER_KEYS:
        assert resolve_capability_scope(UserRole.ADMIN, key, rows) == CapabilityScope.NONE
    a_in_b = await _headers(db_session, cid_b, owner_a)
    assert (await _caps(client, a_in_b))["screening.view"] == "none"
    # and A's owner cannot give answers in B, nor change B's owner
    other_id, _ = await _admin(client, db_session, cid_b, owner_b_h)
    _owner_only(await _put_access(client, a_in_b, other_id, True))
    _protected(await client.delete(f"{API}/users/{owner_b}", headers=a_in_b))


# --- giving: 4 paths ------------------------------------------------------------


async def test_put_access_owner_gives_other_admin_refused_self_refused(client, db_session):
    cid, owner_id, owner_h = await _clinic(client, db_session)
    a1, a1_h = await _admin(client, db_session, cid, owner_h)
    a2, _ = await _admin(client, db_session, cid, owner_h)
    _owner_only(await _put_access(client, a1_h, a2, True))
    _owner_only(await _put_access(client, a1_h, a1, True))  # self
    assert await _answers(client, owner_h, a2) == "off"
    res = await _put_access(client, owner_h, a2, True)
    assert res.status_code == 200, res.text
    assert await _answers(client, owner_h, a2) == "on"
    # saving it again as on, or another admin as off, is no error
    assert (await _put_access(client, a1_h, a2, True)).status_code == 200
    assert (await _put_access(client, a1_h, a1, False)).status_code == 200
    # switching it off for another admin stays possible with permissions.edit
    assert (await _put_access(client, a1_h, a2, False)).status_code == 200
    assert await _answers(client, owner_h, a2) == "off"


async def test_put_permissions_owner_gives_other_admin_refused(client, db_session):
    cid, owner_id, owner_h = await _clinic(client, db_session)
    a1, a1_h = await _admin(client, db_session, cid, owner_h)
    a2, a2_h = await _admin(client, db_session, cid, owner_h)
    body = [{"capability_key": "screening.view", "scope": "all"}]
    _owner_only(await client.put(f"{API}/users/{a2}/permissions", json=body, headers=a1_h))
    _owner_only(await client.put(f"{API}/users/{a1}/permissions", json=body, headers=a1_h))
    # sending it as off is no error
    off = [{"capability_key": "screening.view", "scope": "none"}]
    assert (await client.put(f"{API}/users/{a2}/permissions", json=off, headers=a1_h)).status_code == 200
    res = await client.put(f"{API}/users/{a2}/permissions", json=body, headers=owner_h)
    assert res.status_code == 200, res.text
    assert (await _caps(client, a2_h))["screening.view"] == "all"
    # saving the same rows again (no change) by the other admin is no error
    assert (await client.put(f"{API}/users/{a2}/permissions", json=body, headers=a1_h)).status_code == 200


async def test_post_users_only_owner_creates_an_admin_with_answers(client, db_session):
    cid, owner_id, owner_h = await _clinic(client, db_session)
    a1, a1_h = await _admin(client, db_session, cid, owner_h)

    def body(on):
        return {
            "email": f"new-{uuid.uuid4()}@avtest.com", "password": "Password123!",
            "first_name": "New", "last_name": "Admin", "role": "admin",
            "tools": TOOLS, "access": {SCREENING_ITEM: on},
        }

    _owner_only(await client.post(f"{API}/users", json=body(True), headers=a1_h))
    res = await client.post(f"{API}/users", json=body(False), headers=a1_h)
    assert res.status_code == 201, res.text
    assert await _answers(client, owner_h, res.json()["data"]["id"]) == "off"
    res = await client.post(f"{API}/users", json=body(True), headers=owner_h)
    assert res.status_code == 201, res.text
    assert await _answers(client, owner_h, res.json()["data"]["id"]) == "on"


async def test_put_tools_gives_answers_only_to_the_owner(client, db_session):
    cid, owner_id, owner_h = await _clinic(client, db_session)
    a1, a1_h = await _admin(client, db_session, cid, owner_h)
    a2, a2_h = await _admin(client, db_session, cid, owner_h)
    # owner gives a2 the answers, then the tool goes off and on
    assert (await _put_access(client, owner_h, a2, True)).status_code == 200
    assert (await _caps(client, a2_h))["screening.view"] == "all"
    for tools in ([], TOOLS):
        res = await client.put(f"{API}/users/{a2}/tools", json={"tools": tools}, headers=a1_h)
        assert res.status_code == 200, res.text
    assert (await _caps(client, a2_h))["screening.view"] == "none"
    assert (await _caps(client, a2_h))["screening.configure"] == "all"
    assert await _answers(client, owner_h, a2) == "off"
    # the owner switches their own tool off and on: the answers come back
    for tools in ([], TOOLS):
        res = await client.put(f"{API}/users/{owner_id}/tools", json={"tools": tools}, headers=owner_h)
        assert res.status_code == 200, res.text
    assert (await _caps(client, owner_h))["screening.view"] == "all"
    assert (await _caps(client, owner_h))["screening.refer"] == "all"


async def test_therapist_rules_unchanged(client, db_session):
    cid, owner_id, owner_h = await _clinic(client, db_session)
    a1, a1_h = await _admin(client, db_session, cid, owner_h)
    t, t_h = await _therapist(client, db_session, cid, a1_h)
    assert (await _caps(client, t_h))["screening.view"] == "all"
    assert (await _put_access(client, a1_h, t, False)).status_code == 200
    assert (await _caps(client, t_h))["screening.view"] == "none"
    assert (await _put_access(client, a1_h, t, True)).status_code == 200
    assert (await _caps(client, t_h))["screening.view"] == "all"
    res = await client.get(f"{API}/users/{t}/access", headers=a1_h)
    item = next(i for i in res.json()["data"]["additional"] if i["key"] == SCREENING_ITEM)
    assert item["can_change"] is True


# --- owner protection -----------------------------------------------------------


@pytest.mark.parametrize("fallback", [False, True])
async def test_owner_account_protected_on_all_routes(client, db_session, fallback):
    cid, owner_id, owner_h = await _clinic(client, db_session, fallback=fallback)
    a1, a1_h = await _admin(client, db_session, cid, owner_h)
    _protected(await client.delete(f"{API}/users/{owner_id}", headers=a1_h))
    _protected(await client.put(f"{API}/users/{owner_id}/tools", json={"tools": []}, headers=a1_h))
    _protected(await _put_access(client, a1_h, owner_id, False))
    _protected(await client.post(f"{API}/users/{owner_id}/access/standard", headers=a1_h))
    _protected(
        await client.put(
            f"{API}/users/{owner_id}/permissions",
            json=[{"capability_key": "screening.view", "scope": "none"}],
            headers=a1_h,
        )
    )
    # reading stays allowed and tells the page what it may do
    res = await client.get(f"{API}/users/{owner_id}/access", headers=a1_h)
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["is_owner"] is True
    assert not any(i["can_change"] for i in (*data["areas"], *data["additional"]))
    listed = (await client.get(f"{API}/users", headers=a1_h)).json()["data"]
    assert [u["id"] for u in listed if u["is_owner"]] == [str(owner_id)]
    # the owner still changes their own account and others
    assert (await client.put(f"{API}/users/{owner_id}/tools", json={"tools": TOOLS}, headers=owner_h)).status_code == 200
    assert (await client.delete(f"{API}/users/{a1}", headers=owner_h)).status_code == 200


@pytest.mark.parametrize("fallback", [False, True])
async def test_both_resets_refuse_the_owner(client, db_session, fallback):
    cid, owner_id, owner_h = await _clinic(client, db_session, fallback=fallback)
    a1, a1_h = await _admin(client, db_session, cid, owner_h)
    pw = await client.post(f"{API}/users/{owner_id}/reset-password", headers=a1_h)
    assert pw.status_code == 403, pw.text
    assert pw.json()["detail"] == {
        "code": "OWNER_RESET_PLATFORM_ONLY",
        "message": "The owner's password can only be reset by AV support.",
    }
    two = await client.post(f"{API}/two-step/users/{owner_id}/reset", headers=a1_h)
    assert two.status_code == 403, two.text
    assert two.json()["detail"]["code"] == "OWNER_RESET_PLATFORM_ONLY"
    # another admin can still be reset by the owner
    assert (await client.post(f"{API}/users/{a1}/reset-password", headers=owner_h)).status_code == 200


# --- the answers themselves ---------------------------------------------------


async def test_admin_without_access_gets_403_on_results_share_pdf_priority(client, db_session):
    cid, owner_id, owner_h = await _clinic(client, db_session)
    a1, a1_h = await _admin(client, db_session, cid, owner_h)
    patient = await make_patient(db_session, cid)
    routes = (
        f"/patients/{patient.id}/psychosocial/sessions",
        "/psychosocial/share-options",
        f"/patients/{patient.id}/psychosocial/report.pdf",
        "/psychosocial/priority",
    )
    for route in routes:
        assert (await client.get(f"{API}{route}", headers=a1_h)).status_code == 403, route
        assert (await client.get(f"{API}{route}", headers=owner_h)).status_code != 403, route
