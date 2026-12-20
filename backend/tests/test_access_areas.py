"""L-PERM: access areas, additional permissions, front desk clinical block,
document open / remove rules, standard access, and the setup script."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access_areas import ADDITIONAL, AREAS, FRONT_DESK_BLOCKED, ITEMS, ROLE_DEFAULTS, default_rows
from app.core.rbac import CAPABILITY_REGISTRY, resolve_capability_scope, validate_capability_scope
from app.core.tool_capabilities import ENFORCED_KEYS
from app.enums.permission import CapabilityScope
from app.enums.user import UserRole
from app.models.audit import AuditLog
from app.models.document import PatientDocument
from app.models.user_permission import UserPermission
from tests.test_l2_security import API, entitle, register

PASSWORD = "Password123!"


async def staff(client, headers, *, role="therapist", email=None, **extra):
    return await client.post(f"{API}/users", headers=headers, json={
        "email": email or f"staff-{uuid.uuid4().hex}@avtest.com", "password": PASSWORD,
        "first_name": "Staff", "last_name": "Member", "role": role, **extra,
    })

NONE = CapabilityScope.NONE


# --------------------------------------------------------------------------
# the table itself
# --------------------------------------------------------------------------
def test_every_bundle_key_is_valid():
    for item in (*AREAS, *ADDITIONAL):
        for key, scope in item.bundle.items():
            validate_capability_scope(key, scope)


def test_areas_never_imply_an_additional_permission():
    extra = {key for item in ADDITIONAL for key in item.bundle}
    for area in AREAS:
        assert not extra & set(area.bundle), area.key


def test_every_capability_has_a_place_in_the_screen():
    covered = {key for item in (*AREAS, *ADDITIONAL) for key in item.bundle}
    # Tools have their own switches; clinic-wide screening setup stays with the admin role.
    assert set(CAPABILITY_REGISTRY) - covered - ENFORCED_KEYS == {
        "screening.configure", "screening.aggregates", "screening.delete",
    }


def test_role_defaults():
    assert ROLE_DEFAULTS["front_desk"] == {"patients", "appointments", "leads", "billing", "cancel_payment"}
    assert ROLE_DEFAULTS["therapist"] == {"patients", "appointments", "clinical"}
    # S-D-044 (19 Dec): only the clinic owner sees screening answers by default.
    assert ROLE_DEFAULTS["admin"] == set(ITEMS) - {"screening_answers"}
    desk = default_rows("front_desk")
    assert not set(desk) & FRONT_DESK_BLOCKED
    assert desk["payments.delete"] == "all"
    assert desk["leads.export"] == desk["invoices.discount_override"] == "none"
    assert "analytics.clinic_financials" not in desk
    therapist = default_rows("therapist")
    assert therapist["treatments.edit"] == therapist["assessments.edit"] == "all"
    assert not [k for k in therapist if k.startswith(("leads.", "invoices.", "payments.")) and therapist[k] != "none"]


@pytest.mark.parametrize("key", sorted(FRONT_DESK_BLOCKED))
def test_front_desk_never_holds_clinical_keys_even_with_a_row(key):
    assert resolve_capability_scope(UserRole.FRONT_DESK, key, {key: CapabilityScope.ALL if key != "analytics.my_performance" else CapabilityScope.OWN}) == NONE


def test_newer_keys_follow_the_parent_only_without_a_row():
    old = {"invoices.create": CapabilityScope.ALL, "leads.view": CapabilityScope.ALL}
    for key in ("invoices.discount_override", "leads.export"):
        assert resolve_capability_scope(UserRole.FRONT_DESK, key, {}) == NONE
        assert resolve_capability_scope(UserRole.FRONT_DESK, key, old) == CapabilityScope.ALL
        assert resolve_capability_scope(UserRole.FRONT_DESK, key, {**old, key: NONE}) == NONE


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
async def login(client: AsyncClient, email: str, password: str = PASSWORD) -> dict:
    res = await client.post(f"{API}/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['data']['access_token']}"}


async def make(client: AsyncClient, admin: dict, role: str, **body) -> tuple[str, dict]:
    email = f"{role.replace('_', '')}-{uuid.uuid4().hex[:10]}@avtest.com"
    res = await staff(client, admin, role=role, email=email, **body)
    assert res.status_code == 201, res.text
    uid = res.json()["data"]["id"]
    headers = await login(client, email)
    # D-045: a temporary password must be replaced before anything else.
    changed = await client.post(
        f"{API}/auth/change-password", headers=headers,
        json={"current_password": PASSWORD, "new_password": PASSWORD + "x1"},
    )
    assert changed.status_code == 200, changed.text
    data = changed.json().get("data") or changed.json()
    if data.get("access_token"):
        return uid, {"Authorization": f"Bearer {data['access_token']}"}
    return uid, await login(client, email, PASSWORD + "x1")


async def old_user(client, admin, db: AsyncSession, role: str, rows: dict[str, str]) -> tuple[str, dict]:
    """A user as they exist today: only the given rows."""
    uid, headers = await make(client, admin, role)
    from sqlalchemy import delete

    user_id = uuid.UUID(uid)
    clinic_id = (await db.scalar(select(UserPermission.clinic_id).where(UserPermission.user_id == user_id).limit(1)))
    await db.execute(delete(UserPermission).where(UserPermission.user_id == user_id))
    for key, scope in rows.items():
        db.add(UserPermission(user_id=user_id, clinic_id=clinic_id, capability_key=key, scope=CapabilityScope(scope)))
    await db.commit()
    return uid, headers


async def patient(client, headers) -> str:
    res = await client.post(f"{API}/patients", headers=headers, json={
        "first_name": "Asha", "last_name": "Rao", "phone": f"98{uuid.uuid4().int % 10**8:08d}", "gender": "female", "age": 30,
    })
    assert res.status_code == 201, res.text
    return (res.json().get("data") or res.json())["id"]


class FakeStorage:
    def __init__(self):
        self.files: dict[str, bytes] = {}

    def upload_file(self, path, data, content_type):
        self.files[path] = data
        return path

    def download_file(self, path):
        return self.files[path]

    def delete_file(self, path):
        self.files.pop(path, None)


@pytest.fixture
def storage(monkeypatch):
    fake = FakeStorage()
    import app.core.storage as core_storage

    for name in ("upload_file", "download_file"):
        monkeypatch.setattr(core_storage.SupabaseStorageClient, name, lambda self, *a, _n=name: getattr(fake, _n)(*a))
    return fake


async def upload(client, headers, pid, category="id_proof", label="Aadhaar"):
    return await client.post(
        f"{API}/patients/{pid}/documents",
        headers=headers,
        data={"label": label, "category": category, "notes": "private note"},
        files={"file": ("a.pdf", b"%PDF-1.4 test", "application/pdf")},
    )


async def access(client, headers, uid) -> dict:
    res = await client.get(f"{API}/users/{uid}/access", headers=headers)
    assert res.status_code == 200, res.text
    data = res.json()["data"]
    return {i["key"]: i["state"] for i in (*data["areas"], *data["additional"])}


def on(states: dict) -> set:
    return {k for k, v in states.items() if v == "on"}


# --------------------------------------------------------------------------
# new users and the access API
# --------------------------------------------------------------------------
@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["front_desk", "therapist", "admin"])
async def test_new_user_gets_the_standard_of_the_role(client: AsyncClient, role):
    _, admin, _ = await register(client)
    # An admin gets "See screening answers" with the Psychosocial tool ticked (9 Dec).
    uid, headers = await make(client, admin, role, **({"tools": ["psycho-social-screening"]} if role == "admin" else {}))
    states = await access(client, admin, uid)
    assert on(states) == ROLE_DEFAULTS[role]
    assert "partial" not in states.values()
    me = (await client.get(f"{API}/auth/me", headers=headers)).json()
    caps = (me.get("data") or me)["capabilities"]
    if role == "front_desk":
        assert all(caps[k] == "none" for k in FRONT_DESK_BLOCKED)
        assert caps["payments.delete"] == "all"
        assert caps["analytics.clinic_financials"] == "none"
    options = (await client.get(f"{API}/users/access-options?role={role}", headers=admin)).json()["data"]
    assert {i["key"] for i in (*options["areas"], *options["additional"]) if i["state"] == "on"} == ROLE_DEFAULTS[role]


@pytest.mark.asyncio
async def test_create_with_access_changes_and_bad_requests(client: AsyncClient):
    _, admin, _ = await register(client)
    uid, _ = await make(client, admin, "front_desk", access={"revenue": True, "leads": False})
    assert on(await access(client, admin, uid)) == {"patients", "appointments", "billing", "cancel_payment", "revenue"}
    for body, code in (({"clinical": True}, "NOT_AVAILABLE_FOR_ROLE"), ({"everything": True}, "UNKNOWN_ACCESS_ITEM")):
        res = await staff(client, admin, role="front_desk", access=body)
        assert res.status_code == 422 and res.json()["detail"]["code"] == code, res.text
    res = await client.put(f"{API}/users/{uid}/access", headers=admin, json={"access": {"clinical": True}})
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_save_changes_only_what_was_switched_and_is_audited(client: AsyncClient, db_session: AsyncSession):
    clinic_id, admin, _ = await register(client)
    # An older user with a partial bundle and no row for the newer keys.
    uid, _ = await old_user(client, admin, db_session, "front_desk", {"invoices.view": "all", "leads.view": "all"})
    before = await access(client, admin, uid)
    assert before["billing"] == "partial" and before["leads"] == "partial"
    assert before["export_data"] == "on"  # could export before: still can

    res = await client.put(f"{API}/users/{uid}/access", headers=admin, json={"access": {"appointments": True}})
    assert res.status_code == 200, res.text
    after = await access(client, admin, uid)
    assert after == {**before, "appointments": "on"}

    # Switching an area on never switches on an additional permission.
    uid2, _ = await old_user(client, admin, db_session, "front_desk", {})
    await client.put(f"{API}/users/{uid2}/access", headers=admin, json={"access": {"billing": True, "leads": True}})
    states = await access(client, admin, uid2)
    assert on(states) == {"billing", "leads"}

    logs = (await db_session.scalars(select(AuditLog).where(AuditLog.action == "set_access", AuditLog.entity_id == uuid.UUID(uid)))).all()
    assert len(logs) == 1
    assert logs[0].details["access"] == [{"label": "Appointments and booking requests", "before": "off", "after": "on"}]
    listed = await client.get(f"{API}/audit?view=key&limit=500", headers=admin)
    assert listed.status_code == 200 and "set_access" in listed.text, listed.text[:300]


@pytest.mark.asyncio
async def test_old_permissions_save_does_not_switch_on_new_keys(client: AsyncClient, db_session: AsyncSession):
    _, admin, _ = await register(client)
    uid, _ = await old_user(client, admin, db_session, "front_desk", {})
    res = await client.put(f"{API}/users/{uid}/permissions", headers=admin,
                           json=[{"capability_key": "invoices.create", "scope": "all"}])
    assert res.status_code == 200, res.text
    assert (await access(client, admin, uid))["discount_over_limit"] == "off"


@pytest.mark.asyncio
async def test_apply_standard_access_diff(client: AsyncClient, db_session: AsyncSession):
    _, admin, _ = await register(client)
    uid, _ = await old_user(client, admin, db_session, "front_desk", {
        "patients.view": "all", "analytics.clinic_financials": "all", "treatments.view": "all",
    })
    preview = (await client.get(f"{API}/users/{uid}/access/standard", headers=admin)).json()["data"]["changes"]
    got = {c["label"]: (c["before"], c["after"]) for c in preview}
    assert got == {
        "Patients": ("partial", "on"),
        "Appointments and booking requests": ("off", "on"),
        "Leads": ("off", "on"),
        "Billing": ("off", "on"),
        "Cancel a payment": ("off", "on"),
        "Clinic revenue and analytics": ("on", "off"),
    }
    assert (await access(client, admin, uid))["revenue"] == "on"  # preview writes nothing
    res = await client.post(f"{API}/users/{uid}/access/standard", headers=admin)
    assert res.status_code == 200, res.text
    assert on(await access(client, admin, uid)) == ROLE_DEFAULTS["front_desk"]
    assert (await client.get(f"{API}/users/{uid}/access/standard", headers=admin)).json()["data"]["changes"] == []
    log = await db_session.scalar(select(AuditLog).where(AuditLog.action == "set_access", AuditLog.entity_id == uuid.UUID(uid)))
    assert log.details["standard"] is True


@pytest.mark.asyncio
async def test_access_api_is_clinic_scoped_and_needs_permission(client: AsyncClient):
    _, admin, _ = await register(client)
    _, other_admin, _ = await register(client)
    uid, desk = await make(client, admin, "front_desk")
    for method, path in (("get", "access"), ("put", "access"), ("get", "access/standard"), ("post", "access/standard")):
        kwargs = {"json": {"access": {}}} if method == "put" else {}
        assert (await getattr(client, method)(f"{API}/users/{uid}/{path}", headers=other_admin, **kwargs)).status_code == 404
        assert (await getattr(client, method)(f"{API}/users/{uid}/{path}", headers=desk, **kwargs)).status_code == 403


@pytest.mark.asyncio
async def test_last_access_manager_stays(client: AsyncClient):
    _, admin, owner = await register(client)
    mine = await my_id(client, admin)
    res = await client.put(f"{API}/users/{mine}/access", headers=admin, json={"access": {"manage_staff": False}})
    assert res.status_code == 400 and res.json()["detail"]["code"] == "LAST_ACCESS_MANAGER", res.text
    assert (await access(client, admin, mine))["manage_staff"] == "on"


# --------------------------------------------------------------------------
# See screening answers (S-D-036)
# --------------------------------------------------------------------------
async def my_id(client, headers) -> str:
    body = (await client.get(f"{API}/auth/me", headers=headers)).json()
    return str((body.get("data") or body)["user"]["id"])


async def caps(client, headers) -> dict:
    body = (await client.get(f"{API}/auth/me", headers=headers)).json()
    return (body.get("data") or body)["capabilities"]


@pytest.mark.asyncio
async def test_screening_answers_switch(client: AsyncClient, db_session: AsyncSession):
    clinic_id, owner, _ = await register(client)
    await entitle(db_session, clinic_id, "psycho-social-screening")
    owner_id = await my_id(client, owner)
    psy = {"access": {"screening_answers": True}}

    # S-D-044: the clinic owner has it by default, with every patient of the clinic.
    assert (await access(client, owner, owner_id))["screening_answers"] == "on"
    assert (await caps(client, owner))["screening.view"] == "all"
    await client.put(f"{API}/users/{owner_id}/access", headers=owner, json={"access": {"screening_answers": False}})
    assert (await caps(client, owner))["screening.view"] == "none"
    res = await client.put(f"{API}/users/{owner_id}/access", headers=owner, json=psy)
    assert res.status_code == 200, res.text
    assert (await caps(client, owner))["screening.view"] == "all"

    # A new admin starts with it off; only the owner gives it, also not the admin to themselves.
    second_id, second = await make(client, owner, "admin", tools=["psycho-social-screening"])
    assert (await caps(client, second))["screening.view"] == "none"
    assert (await caps(client, second))["screening.refer"] == "none"
    res = await client.put(f"{API}/users/{second_id}/access", headers=second, json=psy)
    assert res.status_code == 403 and res.json()["detail"]["code"] == "OWNER_ONLY", res.text
    res = await client.put(f"{API}/users/{second_id}/access", headers=owner, json=psy)
    assert res.status_code == 200, res.text
    assert (await caps(client, second))["screening.view"] == "all"
    assert (await caps(client, second))["screening.refer"] == "all"
    await client.put(f"{API}/users/{second_id}/access", headers=owner, json={"access": {"screening_answers": False}})
    assert (await caps(client, second))["screening.view"] == "none"
    log = (await db_session.scalars(select(AuditLog).where(
        AuditLog.action == "set_access", AuditLog.entity_id == uuid.UUID(second_id)))).all()
    assert log[-1].details["access"] == [{"label": "See screening answers", "before": "on", "after": "off"}]
    # It is not part of the standard access of an admin: "Apply standard access"
    # neither gives nor removes it.
    preview = (await client.get(f"{API}/users/{second_id}/access/standard", headers=owner)).json()["data"]
    assert "See screening answers" not in [c["label"] for c in preview["changes"]]
    await client.post(f"{API}/users/{second_id}/access/standard", headers=owner)
    assert (await caps(client, second))["screening.view"] == "none"
    await client.put(f"{API}/users/{second_id}/access", headers=owner, json=psy)
    await client.post(f"{API}/users/{second_id}/access/standard", headers=owner)
    assert (await caps(client, second))["screening.view"] == "all"


@pytest.mark.asyncio
async def test_screening_answers_for_therapist_and_front_desk(client: AsyncClient, db_session: AsyncSession):
    clinic_id, owner, _ = await register(client)
    await entitle(db_session, clinic_id, "psycho-social-screening")
    psy = {"access": {"screening_answers": True}}

    plain_id, _ = await make(client, owner, "therapist")
    res = await client.put(f"{API}/users/{plain_id}/access", headers=owner, json=psy)
    assert res.status_code == 400 and res.json()["detail"]["code"] == "SCREENING_TOOL_OFF", res.text
    # Tool and switch in one save.
    res = await client.put(f"{API}/users/{plain_id}/access", headers=owner,
                           json={**psy, "tools": ["psycho-social-screening"]})
    assert res.status_code == 200, res.text

    doc_id, doc = await make(client, owner, "therapist", tools=["psycho-social-screening"])
    assert (await access(client, owner, doc_id))["screening_answers"] == "on"
    got = await caps(client, doc)  # as the tool gives it: every patient of the clinic (10 Dec 2026)
    assert got["screening.view"] == got["screening.refer"] == "all"

    desk_id, desk = await make(client, owner, "front_desk", tools=["psycho-social-screening"])
    assert "screening_answers" not in await access(client, owner, desk_id)
    res = await client.put(f"{API}/users/{desk_id}/access", headers=owner, json=psy)
    assert res.status_code == 422, res.text
    db_session.add(UserPermission(user_id=uuid.UUID(desk_id), clinic_id=clinic_id,
                                  capability_key="screening.view", scope=CapabilityScope.ALL))
    await db_session.commit()
    got = await caps(client, desk)
    assert got["screening.view"] == got["screening.refer"] == "none"


@pytest.mark.asyncio
async def test_password_reset_follows_staff_rows(client: AsyncClient, db_session: AsyncSession):
    _, owner, _ = await register(client)
    desk_id, desk = await make(client, owner, "front_desk")
    other_id, _ = await make(client, owner, "therapist")
    admin_id, _ = await make(client, owner, "admin")
    assert (await client.post(f"{API}/users/{other_id}/reset-password", headers=desk)).status_code == 403
    # an existing user who already holds the rows keeps them (no silent change)
    holder_id, holder = await old_user(client, owner, db_session, "front_desk", {
        "users.view": "all", "users.edit": "all", "permissions.edit": "all",
    })
    res = await client.post(f"{API}/users/{other_id}/reset-password", headers=holder)
    assert res.status_code == 200, res.text
    res = await client.post(f"{API}/users/{admin_id}/reset-password", headers=holder)
    assert res.status_code == 403 and res.json()["detail"]["code"] == "ADMIN_PASSWORD", res.text


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["therapist", "front_desk"])
async def test_manage_staff_is_admin_only(client: AsyncClient, role: str):
    _, owner, _ = await register(client)
    uid, _ = await make(client, owner, role)
    # not offered in the screen for this role
    data = (await client.get(f"{API}/users/{uid}/access", headers=owner)).json()["data"]
    assert "manage_staff" not in {i["key"] for i in data["additional"]}
    # rejected by the access API, the old permissions API and at creation
    res = await client.put(f"{API}/users/{uid}/access", headers=owner, json={"access": {"manage_staff": True}})
    assert res.status_code == 422 and res.json()["detail"]["code"] == "ADMIN_ONLY", res.text
    res = await client.put(f"{API}/users/{uid}/permissions", headers=owner, json=[{"capability_key": "users.edit", "scope": "all"}])
    assert res.status_code == 422 and res.json()["detail"]["code"] == "ADMIN_ONLY", res.text
    res = await staff(client, owner, role=role, access={"manage_staff": True})
    assert res.status_code == 422 and res.json()["detail"]["code"] == "ADMIN_ONLY", res.text
    assert "manage_staff" not in on(await access(client, owner, uid))
    # the admin role can have it
    aid, _ = await make(client, owner, "admin")
    assert await access(client, owner, aid)

# --------------------------------------------------------------------------
# front desk clinical block and documents, via the API
# --------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_front_desk_clinical_block_via_api(client: AsyncClient, db_session: AsyncSession):
    _, admin, _ = await register(client)
    uid, desk = await old_user(client, admin, db_session, "front_desk", {
        "treatments.view": "all", "assessments.view": "all", "treatments.create": "all",
    })
    for path in ("/treatments", "/assessments"):
        assert (await client.get(f"{API}{path}", headers=desk)).status_code == 403, path


@pytest.mark.asyncio
async def test_document_open_and_redaction(client: AsyncClient, storage):
    _, admin, _ = await register(client)
    _, desk = await make(client, admin, "front_desk")
    _, therapist = await make(client, admin, "therapist")
    pid = await patient(client, desk)

    ids = {}
    for category in ("id_proof", "consent_form", "medical_report", "prescription", "lab_result", "x_ray_scan", "other"):
        res = await upload(client, desk, pid, category, f"My {category}")
        assert res.status_code == 201, res.text
        ids[category] = res.json()["id"]
        assert res.json()["uploaded_by"]  # set by the server

    rows = {r["id"]: r for r in (await client.get(f"{API}/patients/{pid}/documents", headers=desk)).json()["items"]}
    for category, doc_id in ids.items():
        row = rows[doc_id]
        opens = category in ("id_proof", "consent_form")
        assert row["can_open"] is opens, category
        assert row["uploaded_by_name"]
        download = await client.get(f"{API}/documents/{doc_id}/download", headers=desk)
        single = (await client.get(f"{API}/documents/{doc_id}", headers=desk)).json()
        if opens:
            assert download.status_code == 200 and download.content.startswith(b"%PDF")
        else:
            assert download.status_code == 403 and download.json()["detail"]["code"] == "CLINICAL_DOCUMENT"
            for body in (row, single):
                assert body["restricted"] is True and body["label"] == "Clinical document"
                assert body["file_url"] == "" and body["notes"] is None and body["category"] is None
            assert (await client.patch(f"{API}/documents/{doc_id}", headers=desk, json={"category": "id_proof"})).status_code == 403
        assert (await client.get(f"{API}/documents/{doc_id}/download", headers=therapist)).status_code == 200
        assert (await client.get(f"{API}/documents/{doc_id}/download", headers=admin)).status_code == 200
    # A clinical filter must not say what the restricted rows are.
    filtered = (await client.get(f"{API}/patients/{pid}/documents?category=lab_result", headers=desk)).json()
    assert filtered["items"] == [] and filtered["total"] == 0
    assert (await client.get(f"{API}/documents?category=lab_result", headers=desk)).json()["total"] == 0


@pytest.mark.asyncio
async def test_registering_a_path_cannot_reach_another_file(client: AsyncClient, storage):
    _, admin, _ = await register(client)
    _, desk = await make(client, admin, "front_desk")
    _, therapist = await make(client, admin, "therapist")
    pid = await patient(client, desk)
    body = {"patient_id": pid, "label": "x", "category": "id_proof", "file_type": "application/pdf",
            "file_url": f"{uuid.uuid4()}/{uuid.uuid4()}/secret.pdf"}
    assert (await client.post(f"{API}/documents", headers=desk, json=body)).status_code == 403
    assert (await client.post(f"{API}/documents", headers=therapist, json=body)).status_code == 400


@pytest.mark.asyncio
async def test_document_removal_rule(client: AsyncClient, db_session: AsyncSession, storage):
    _, admin, _ = await register(client)
    desk_id, desk = await make(client, admin, "front_desk")
    _, other_desk = await make(client, admin, "front_desk")
    _, therapist = await make(client, admin, "therapist")
    pid = await patient(client, desk)

    mine = (await upload(client, desk, pid, "medical_report")).json()
    assert mine["can_remove"] is True and mine["can_open"] is False
    old = (await upload(client, desk, pid)).json()["id"]
    theirs = (await upload(client, other_desk, pid)).json()["id"]
    await db_session.execute(update(PatientDocument).where(PatientDocument.id == uuid.UUID(old))
                             .values(created_at=datetime.now(timezone.utc) - timedelta(hours=24, minutes=1)))
    await db_session.commit()

    listed = {r["id"]: r["can_remove"] for r in (await client.get(f"{API}/patients/{pid}/documents", headers=desk)).json()["items"]}
    assert listed == {mine["id"]: True, old: False, theirs: False}
    for doc_id in (old, theirs):
        res = await client.delete(f"{API}/documents/{doc_id}", headers=desk)
        assert res.status_code == 403 and res.json()["detail"]["code"] == "DOCUMENT_REMOVE_NOT_ALLOWED"
    assert (await client.delete(f"{API}/documents/{mine['id']}", headers=desk)).status_code == 204
    assert (await client.delete(f"{API}/documents/{old}", headers=therapist)).status_code == 204
    # "Remove records" lets front desk remove any document.
    await client.put(f"{API}/users/{desk_id}/access", headers=admin, json={"access": {"remove_records": True}})
    assert (await client.delete(f"{API}/documents/{theirs}", headers=desk)).status_code == 204
    removed = (await db_session.scalars(select(AuditLog.entity_id).where(AuditLog.action == "delete", AuditLog.entity_type == "document"))).all()
    assert {uuid.UUID(i) for i in (mine["id"], old, theirs)} <= set(removed)


@pytest.mark.asyncio
async def test_documents_of_another_clinic_are_404(client: AsyncClient, storage):
    _, admin, _ = await register(client)
    _, other, _ = await register(client)
    pid = await patient(client, admin)
    doc = (await upload(client, admin, pid)).json()["id"]
    for method, path in (("get", f"/documents/{doc}"), ("get", f"/documents/{doc}/download"), ("delete", f"/documents/{doc}")):
        assert (await getattr(client, method)(f"{API}{path}", headers=other)).status_code == 404


# --------------------------------------------------------------------------
# discount and export
# --------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_discount_above_the_limit_and_export_need_the_permission(client: AsyncClient):
    _, admin, _ = await register(client)
    desk_id, desk = await make(client, admin, "front_desk")
    pid = await patient(client, desk)

    def invoice(percent):
        return {"patient_id": pid, "discount_percent": percent, "discount_reason": "senior citizen",
                "issue_date": datetime.now(timezone.utc).isoformat(),
                "line_items": [{"description": "Session", "quantity": 1, "unit_price": "333.33"}]}

    first_invoice = await client.post(f"{API}/invoices", headers=desk, json=invoice(20))
    assert first_invoice.status_code == 201, first_invoice.text
    res = await client.post(f"{API}/invoices", headers=desk, json=invoice(25))
    assert res.status_code == 403 and res.json()["detail"]["code"] == "DISCOUNT_NEEDS_PERMISSION", res.text
    big = await client.post(f"{API}/invoices", headers=admin, json=invoice(25))
    assert big.status_code == 201, big.text
    big_id = (big.json().get("data") or big.json())["id"]
    # Editing something else on a large-discount invoice still works.
    res = await client.patch(f"{API}/invoices/{big_id}", headers=desk, json={"notes": "paid at desk"})
    assert res.status_code == 200, res.text
    res = await client.patch(f"{API}/invoices/{big_id}", headers=desk, json={"discount_percent": 30, "discount_reason": "x"})
    assert res.status_code == 403, res.text

    export = {"row_count": 1}
    first = await client.post(f"{API}/leads/export-log", headers=desk, json=export)
    assert first.status_code == 403, first.text
    await client.put(f"{API}/users/{desk_id}/access", headers=admin,
                     json={"access": {"export_data": True, "discount_over_limit": True}})
    assert (await client.post(f"{API}/leads/export-log", headers=desk, json=export)).status_code == 200
    assert (await client.post(f"{API}/invoices", headers=desk, json=invoice(25))).status_code == 201


# --------------------------------------------------------------------------
# clinic_setup: a second run never touches existing users (decision 8)
# --------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_rerunning_the_setup_file_never_changes_existing_access(client: AsyncClient, db_session: AsyncSession, tmp_path):
    from scripts import clinic_setup

    slug = f"perm-{uuid.uuid4().hex[:8]}"

    def config(permissions=None, tools=(), extra=()):
        desk = {"email": f"desk-{slug}@avtest.com", "first_name": "R", "last_name": "K", "role": "front_desk"}
        if permissions:
            desk["permissions"] = permissions
        doc = {"email": f"doc-{slug}@avtest.com", "first_name": "A", "last_name": "V", "role": "therapist", "tools": list(tools)}
        return clinic_setup.parse_config({
            "clinic": {"slug": slug, "name": "Perm Clinic"},
            "tools": ["exercise-library", "exercise-prescription"],
            "users": [{"email": f"own-{slug}@avtest.com", "first_name": "O", "last_name": "W", "role": "admin"}, desk, doc, *extra],
        }, tmp_path)

    first = await clinic_setup.apply_config(config(tools=["exercise-library"]), dry_run=False, password_for=lambda _e: PASSWORD)

    async def snapshot():
        db_session.expire_all()
        rows = (await db_session.scalars(select(UserPermission).where(UserPermission.clinic_id == first.clinic_id))).all()
        return {(str(r.user_id), r.capability_key, r.scope.value) for r in rows}

    desk_id = str(first.user_ids[f"desk-{slug}@avtest.com"])
    doc_id = str(first.user_ids[f"doc-{slug}@avtest.com"])
    start = await snapshot()
    assert {(desk_id, k, v) for k, v in default_rows("front_desk").items()} <= start
    assert (doc_id, "exercises.view", "all") in start

    # The admin narrows the front desk in the app, then someone re-runs a YAML that asks for more.
    await db_session.execute(update(UserPermission).where(
        UserPermission.user_id == uuid.UUID(desk_id), UserPermission.capability_key == "leads.view"
    ).values(scope=NONE))
    await db_session.commit()
    narrowed = await snapshot()
    again = config(permissions={"analytics.clinic_financials": "all"}, tools=[])
    for dry_run in (True, False):
        await clinic_setup.apply_config(again, dry_run=dry_run)
        assert await snapshot() == narrowed

    # A user added by the later run does get what the YAML says.
    new = {"email": f"new-{slug}@avtest.com", "first_name": "N", "last_name": "U", "role": "front_desk",
           "permissions": {"analytics.clinic_financials": "all"}}
    later = await clinic_setup.apply_config(config(extra=[new]), dry_run=False, password_for=lambda _e: PASSWORD)
    new_id = str(later.user_ids[new["email"]])
    assert (new_id, "analytics.clinic_financials", "all") in await snapshot()


def test_front_desk_clinical_keys_in_a_setup_file_are_rejected(tmp_path):
    from scripts import clinic_setup

    raw = {"clinic": {"slug": "x", "name": "X"}, "users": [
        {"email": "a@t.in", "first_name": "A", "last_name": "B", "role": "admin"},
        {"email": "f@t.in", "first_name": "A", "last_name": "B", "role": "front_desk", "permissions": {"assessments.view": "all"}},
    ]}
    with pytest.raises(clinic_setup.ConfigError, match="not available for front desk"):
        clinic_setup.parse_config(raw, tmp_path)
