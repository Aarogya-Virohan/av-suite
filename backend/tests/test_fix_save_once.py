"""BT-B5: a save whose answer got lost is stored once, however often it is repeated."""

import asyncio
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi import Request
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text, update

from app.core.config import settings
from app.core.database import get_db
from app.enums.permission import CapabilityScope
from app.main import app
from app.middleware import save_once
from app.middleware.save_once import RULES, _BodyHash, delete_old_keys, rule_for
from app.models import Clinic, Invoice, Lead, Patient, Payment, SaveOnceKey, User
from app.models.booking import AppointmentRequest
from app.models.user_permission import UserPermission

API = settings.API_V1_PREFIX


@pytest.fixture
async def crew(sessionmaker, setup_db):
    """An own clinic: other test files count the rows of the shared one."""
    from app.core.security import get_password_hash
    from app.enums.user import UserRole
    from app.models.membership import Membership
    from app.services.product_entitlements import ensure_crm_entitlement

    async with sessionmaker() as session:
        if await session.scalar(select(User.id).where(User.email == "admin@saveonce.example")):
            return
        clinic = Clinic(id=uuid.uuid4(), name="Save Once Clinic", plan_tier="clinical_pro", is_partner_clinic=True)
        session.add(clinic)
        for name, role in (("admin", UserRole.ADMIN), ("therapist", UserRole.THERAPIST), ("frontdesk", UserRole.FRONT_DESK)):
            user = User(
                id=uuid.uuid4(), clinic_id=clinic.id, email=f"{name}@saveonce.example", role=role, first_name=name,
                last_name="Once", password_hash=get_password_hash("Password123!"), is_active=True,
            )
            session.add_all([user, Membership(user_id=user.id, clinic_id=clinic.id, role=role)])
        await ensure_crm_entitlement(session, clinic.id)
        await session.commit()


@pytest.fixture
async def api(sessionmaker, crew):
    """The app with one database session per request, as it runs live."""

    async def per_request(request: Request):
        async with sessionmaker() as session:
            request.scope.setdefault("state", {})["db_session"] = session
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = per_request
    async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
async def db(sessionmaker, crew):
    async with sessionmaker() as session:
        yield session


async def sign_in(api, email="admin@saveonce.example"):
    from app.services.platform_rate_limit import clear_all_limits

    await clear_all_limits()
    r = await api.post(f"{API}/auth/login", json={"email": email, "password": "Password123!"})
    return {"Authorization": f"Bearer {r.json()['data']['access_token']}"}


@pytest.fixture
async def desk_right(db):
    """The front desk user may add patients. Yields the stored right."""
    user = await db.scalar(select(User).where(User.email == "frontdesk@saveonce.example"))
    row = UserPermission(user_id=user.id, clinic_id=user.clinic_id, capability_key="patients.create", scope=CapabilityScope.ALL)
    db.add(row)
    await db.commit()
    yield row
    await db.refresh(row)
    await db.delete(row)
    await db.commit()


def keyed(headers, key=None):
    return {**headers, "Idempotency-Key": key or str(uuid.uuid4())}


async def count(db, model, *where):
    await db.rollback()
    return await db.scalar(select(func.count()).select_from(model).where(*where))


def body_of(r):
    j = r.json()
    return j.get("data") or j


def person(name):
    return {"first_name": name, "last_name": "Once", "age": 30, "phone": "9812345678"}


async def new_patient(api, h, name="Base"):
    return body_of(await api.post(f"{API}/patients", json=person(name), headers=h))["id"]


async def test_same_key_and_body_gives_the_first_answer_and_saves_nothing(api, db):
    h = keyed(await sign_in(api))
    first = await api.post(f"{API}/patients", json=person("Twice"), headers=h)
    again = await api.post(f"{API}/patients", json=person("Twice"), headers=h)
    assert first.status_code == 201
    assert (again.status_code, again.json()) == (201, first.json())
    assert again.headers["content-type"].startswith("application/json")
    assert await count(db, Patient, Patient.first_name == "Twice") == 1


async def test_without_a_key_or_with_a_new_key_everything_is_as_before(api, db):
    h = await sign_in(api)
    for headers in (h, h, keyed(h), keyed(h), {**h, "Idempotency-Key": "short"}):
        assert (await api.post(f"{API}/patients", json=person("Free"), headers=headers)).status_code == 201
    assert await count(db, Patient, Patient.first_name == "Free") == 5


async def test_same_key_with_a_changed_form_is_not_saved_and_says_so(api, db):
    h = keyed(await sign_in(api))
    await api.post(f"{API}/patients", json=person("Changed"), headers=h)
    r = await api.post(f"{API}/patients", json={**person("Changed"), "age": 31}, headers=h)
    assert r.status_code == 409
    assert r.json()["detail"] == {"code": "ALREADY_SAVED", "message": save_once.MSG_ALREADY}
    assert await count(db, Patient, Patient.first_name == "Changed") == 1


async def test_a_refused_save_leaves_the_key_free(api, db):
    h = keyed(await sign_in(api))
    assert (await api.post(f"{API}/patients", json={"first_name": "Refused"}, headers=h)).status_code == 422
    assert (await api.post(f"{API}/patients", json=person("Refused"), headers=h)).status_code == 201
    assert await count(db, Patient, Patient.first_name == "Refused") == 1


async def test_payment_that_paid_the_invoice_can_be_repeated(api, db):
    """The second try would fail the balance check; it must see the first answer instead."""
    h = await sign_in(api)
    pid = await new_patient(api, h)
    k = keyed(h)
    bill = {"patient_id": pid, "issue_date": date.today().isoformat(), "items": [{"description": "S", "quantity": 1, "unit_price": "500"}]}
    inv = body_of(await api.post(f"{API}/invoices", json=bill, headers=k))
    assert body_of(await api.post(f"{API}/invoices", json=bill, headers=k))["id"] == inv["id"]
    pay = {
        "invoice_id": inv["id"], "patient_id": pid, "amount": "500", "payment_method": "cash",
        "payment_date": datetime.now(timezone.utc).isoformat(),
    }
    k = keyed(h)
    first = await api.post(f"{API}/payments", json=pay, headers=k)
    again = await api.post(f"{API}/payments", json=pay, headers=k)
    assert first.status_code == 201, first.text
    assert (again.status_code, again.json()) == (201, first.json())
    assert await count(db, Payment, Payment.invoice_id == uuid.UUID(inv["id"])) == 1
    assert await count(db, Invoice, Invoice.patient_id == uuid.UUID(pid)) == 1


async def test_convert_twice_gives_the_same_patient(api, db):
    h = await sign_in(api)
    lead = body_of(await api.post(f"{API}/leads", json={"name": "Convert Once", "phone": "9812345678"}, headers=h))
    k = keyed(h)
    first = await api.post(f"{API}/leads/{lead['id']}/convert", json={"age": 33}, headers=k)
    again = await api.post(f"{API}/leads/{lead['id']}/convert", json={"age": 33}, headers=k)
    assert first.status_code == again.status_code == 200
    assert first.json() == again.json()


async def test_every_crm_form_is_stored_once(api, db):
    h = await sign_in(api)
    pid = await new_patient(api, h)
    ther = str(await db.scalar(select(User.id).where(User.email == "therapist@saveonce.example")))
    slug = await db.scalar(select(Clinic.slug).join(User, User.clinic_id == Clinic.id).where(User.email == "admin@saveonce.example"))
    if slug is None:
        slug = "save-once-clinic"
        cid = await db.scalar(select(User.clinic_id).where(User.email == "admin@saveonce.example"))
        await db.execute(update(Clinic).where(Clinic.id == cid).values(slug=slug))
        await db.commit()
    now = datetime.now(timezone.utc).isoformat()
    package = {"name": "Ten", "total_sessions": 10, "price": "1000", "validity_days": 30}
    forms = {
        "/leads": {"name": "Lead Once", "phone": "9812345678"},
        "/appointments": {"patient_id": pid, "therapist_id": ther, "scheduled_at": now},
        "/treatments": {"patient_id": pid, "therapist_id": ther, "treatment_date": now, "treatment": "IFT"},
        "/assessments": {"patient_id": pid, "therapist_id": ther, "specialty": "ortho", "diagnosis": "LBP", "form_data": {}},
        "/settings/fee-items": {"name": "Fee Once", "category": "consultation", "default_price": "100"},
        "/packages": package,
        f"/patients/{pid}/packages": {"patient_id": pid, "package_name": "Ten", "total_sessions": 10, "price": "1000"},
        f"/booking/request?clinic_slug={slug}": {
            "first_name": "Public", "last_name": "Once", "phone": "9812345678", "chief_complaint": "pain", "age": 33,
            "consent": True, "preferred_date": str(date.today() + timedelta(days=2)), "preferred_time": "10:00",
        },
    }
    for path, form in forms.items():
        k = keyed({} if path.startswith("/booking") else h)
        first = await api.post(API + path, json=form, headers=k)
        assert first.status_code == 201, (path, first.text)
        again = await api.post(API + path, json=form, headers=k)
        assert (again.status_code, again.json()) == (201, first.json()), path
        other = await api.post(API + path, json={**form, "extra_words": "x"}, headers=k)
        assert other.status_code == 409, path
    assert await count(db, AppointmentRequest, AppointmentRequest.first_name == "Public") == 1
    assert await count(db, Lead, Lead.name == "Lead Once") == 1


async def test_stop_between_the_commit_and_the_answer_does_not_save_twice(api, db, monkeypatch):
    """create_lead commits by itself. The server fails right after that."""
    h = keyed(await sign_in(api))
    form = {"name": "Killed After", "phone": "9812345678"}

    async def dies(*a, **k):
        raise RuntimeError("process killed")

    with monkeypatch.context() as m:
        m.setattr("app.api.v1.leads.log_event_safely", dies)
        assert (await api.post(f"{API}/leads", json=form, headers=h)).status_code == 500
    assert await count(db, Lead, Lead.name == "Killed After") == 1
    r = await api.post(f"{API}/leads", json=form, headers=h)
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "ALREADY_SAVED")
    assert await count(db, Lead, Lead.name == "Killed After") == 1


async def test_stop_before_the_commit_leaves_the_key_free(api, db, monkeypatch):
    h = keyed(await sign_in(api))
    form = {"name": "Killed Before", "phone": "9812345678"}
    from app.repositories.lead import LeadRepository

    real = LeadRepository.create

    async def dies(self, data):
        await real(self, data)
        raise RuntimeError("process killed")

    with monkeypatch.context() as m:
        m.setattr(LeadRepository, "create", dies)
        assert (await api.post(f"{API}/leads", json=form, headers=h)).status_code == 500
    assert await count(db, Lead, Lead.name == "Killed Before") == 0
    assert (await api.post(f"{API}/leads", json=form, headers=h)).status_code == 201


async def test_the_key_is_written_again_after_a_rollback_inside_the_service(sessionmaker, setup_db, db):
    """Services roll back and write again (invoice numbers), or use a savepoint. The
    key must be there exactly when the record is."""
    claim = save_once.Claim(rule_for(f"{API}/leads"), "k", "POST", "/x", "", _BodyHash(""), id="a" * 64)
    clinic = await db.scalar(select(User.clinic_id).where(User.email == "admin@saveonce.example"))

    def lead(name):
        return Lead(id=uuid.uuid4(), clinic_id=clinic, name=name, phone="9812345678")

    async with sessionmaker() as session:
        save_once._write_with_first_row(session.sync_session, claim)
        session.add(lead("Rolled Back"))
        await session.flush()
        await session.rollback()
        assert not claim.pending and not claim.committed
        async with session.begin_nested():
            session.add(lead("In Savepoint"))
        assert claim.pending and not claim.committed  # a savepoint is no commit
        assert await count(db, SaveOnceKey, SaveOnceKey.id == claim.id) == 0
        session.add(lead("After Savepoint"))
        await session.commit()
        assert claim.committed
        claim.release()
    assert await count(db, SaveOnceKey, SaveOnceKey.id == claim.id) == 1
    assert await count(db, Lead, Lead.name.in_(["Rolled Back", "In Savepoint", "After Savepoint"])) == 2


async def test_two_at_the_same_moment_save_once(api, db):
    h = keyed(await sign_in(api))
    form = {"name": "Same Moment", "phone": "9812345678"}
    answers = await asyncio.gather(*(api.post(f"{API}/leads", json=form, headers=h) for _ in range(6)))
    assert await count(db, Lead, Lead.name == "Same Moment") == 1
    good = [a for a in answers if a.status_code == 201]
    assert good and len({a.text for a in good}) == 1
    assert {a.status_code for a in answers} <= {201, 409}


async def test_a_second_try_waits_for_the_first_and_then_gives_up_politely(api, db, monkeypatch):
    h = keyed(await sign_in(api))
    form = {"name": "Slow First", "phone": "9812345678"}
    from app.repositories.lead import LeadRepository

    real = LeadRepository.create
    started = asyncio.Event()

    async def slow(self, data):
        started.set()
        await asyncio.sleep(1.2)
        return await real(self, data)

    monkeypatch.setattr(LeadRepository, "create", slow)
    first = asyncio.create_task(api.post(f"{API}/leads", json=form, headers=h))
    await started.wait()
    monkeypatch.setattr(save_once, "WAIT_SECONDS", 0.3)
    early = await api.post(f"{API}/leads", json=form, headers=h)
    assert (early.status_code, early.json()["detail"]["code"]) == (409, "STILL_SAVING")
    monkeypatch.setattr(save_once, "WAIT_SECONDS", 8.0)
    late = await api.post(f"{API}/leads", json=form, headers=h)
    assert late.status_code == 201 and late.json() == (await first).json()
    assert await count(db, Lead, Lead.name == "Slow First") == 1


async def test_a_key_belongs_to_one_person(api, db, desk_right):
    key = str(uuid.uuid4())
    form = person("Own Key")
    a = await api.post(f"{API}/patients", json=form, headers=keyed(await sign_in(api), key))
    b = await api.post(f"{API}/patients", json=form, headers=keyed(await sign_in(api, "frontdesk@saveonce.example"), key))
    assert a.status_code == b.status_code == 201
    assert a.json() != b.json()
    assert await count(db, Patient, Patient.first_name == "Own Key") == 2


async def test_a_closed_account_does_not_get_the_stored_answer(api, db, desk_right):
    h = keyed(await sign_in(api, "frontdesk@saveonce.example"))
    form = person("Closed Later")
    assert (await api.post(f"{API}/patients", json=form, headers=h)).status_code == 201
    who = update(User).where(User.email == "frontdesk@saveonce.example")
    await db.execute(who.values(is_active=False))
    await db.commit()
    try:
        r = await api.post(f"{API}/patients", json=form, headers=h)
        assert r.status_code == 401
        assert "Closed Later" not in r.text
    finally:
        await db.execute(who.values(is_active=True))
        await db.commit()


async def test_a_right_that_was_taken_away_stops_the_stored_answer(api, db, desk_right):
    h = keyed(await sign_in(api, "frontdesk@saveonce.example"))
    assert (await api.post(f"{API}/patients", json=person("No Right"), headers=h)).status_code == 201
    desk_right.scope = CapabilityScope.NONE
    await db.commit()
    assert (await api.post(f"{API}/patients", json=person("No Right"), headers=h)).status_code == 403


async def test_table_missing_works_as_without_a_key(api, db):
    """New server, old database."""
    h = keyed(await sign_in(api))
    await db.execute(text("ALTER TABLE save_once_keys RENAME TO save_once_keys_away"))
    await db.commit()
    try:
        r = await api.post(f"{API}/leads", json={"name": "Old DB", "phone": "9812345678"}, headers=h)
        assert r.status_code == 201
    finally:
        await db.execute(text("ALTER TABLE save_once_keys_away RENAME TO save_once_keys"))
        await db.commit()


async def test_old_keys_are_deleted_and_no_longer_count(api, db, sessionmaker):
    h = keyed(await sign_in(api))
    form = {"name": "Yesterday", "phone": "9812345678"}
    await api.post(f"{API}/leads", json=form, headers=h)
    await db.execute(update(SaveOnceKey).values(created_at=datetime.now(timezone.utc) - timedelta(hours=25)))
    await db.commit()
    assert (await api.post(f"{API}/leads", json=form, headers=h)).status_code == 201
    assert await count(db, Lead, Lead.name == "Yesterday") == 2
    await db.execute(update(SaveOnceKey).values(created_at=datetime.now(timezone.utc) - timedelta(hours=25)))
    await db.commit()
    await api.post(f"{API}/leads", json=form, headers=keyed(h))
    total = await count(db, SaveOnceKey)
    assert await delete_old_keys(sessionmaker, apply=False) == total - 1
    assert await delete_old_keys(sessionmaker, apply=True) == total - 1
    assert await count(db, SaveOnceKey) == 1


def test_secrets_and_photos_are_never_kept_and_other_routes_are_left_alone():
    some = str(uuid.uuid4())
    assert not rule_for(f"{API}/psychosocial/assignments/{some}/share").keep_answer
    assert not rule_for(f"{API}/posture/report").keep_answer
    for path in (
        "/auth/login", "/users", f"/users/{some}/reset-password", "/subscriptions/checkout", "/posture/detect",
        f"/patients/{some}/documents", f"/patients/{some}/psychosocial/sessions", "/platform/auth/login", "/leads/export-log",
    ):
        assert rule_for(API + path) is None, path


def test_every_rule_names_a_real_route_and_its_right():
    """A renamed route or right must not silently lose the protection."""
    import inspect
    import re as _re

    paths = app.openapi()["paths"]
    for rule in RULES:
        real = [p for p, ops in paths.items() if "post" in ops and rule.path.match(_re.sub(r"\{[^}]+\}", str(uuid.uuid4()), p))]
        assert len(real) == 1, rule.path.pattern
    import app.api.v1 as v1
    import pkgutil

    source = "".join(inspect.getsource(__import__(f"app.api.v1.{m.name}", fromlist=["x"])) for m in pkgutil.iter_modules(v1.__path__))
    for rule in RULES:
        if rule.needs not in (None, save_once.ADMIN):
            assert f'require_capability("{rule.needs}")' in source, rule.needs


def test_public_form_ignores_the_security_token():
    rule = rule_for(f"{API}/booking/request")

    def run(token, name, step=10**6):
        body = f'{{"first_name":"{name}","turnstile_token":{token},"age":3}}'.encode()
        h = _BodyHash("application/json", rule.ignore)
        for i in range(0, len(body), step):
            h.feed(body[i : i + step], True)
        h.feed(b"", False)
        return h.value()

    assert run('"abc"', "Asha") == run('"xyz-123"', "Asha", 5) == run("null", "Asha")
    assert run('"abc"', "Asha") != run('"abc"', "Usha")


def test_body_hash_ignores_only_the_random_boundary():
    def run(boundary, value, step):
        body = f"--{boundary}\r\nname=x\r\n\r\n{value}\r\n--{boundary}--\r\n".encode()
        h = _BodyHash(f"multipart/form-data; boundary={boundary}")
        for i in range(0, len(body), step):
            h.feed(body[i : i + step], True)
        h.feed(b"", False)
        return h.value()

    first = run("----WebKitFormBoundaryAAAA1111", "pain", 7)
    assert first == run("----WebKitFormBoundaryBBBB2222", "pain", 1000)
    assert first != run("----WebKitFormBoundaryBBBB2222", "pair", 3)


async def test_posture_report_is_saved_once_and_its_photos_are_not_kept(api, db, db_session):
    from app.enums.user import UserRole
    from app.models.posture_session import PostureSession
    from tests import test_posture_patient_link as posture
    from tests.test_posture_auth import make_user

    h = await make_user(db_session, role=UserRole.ADMIN)
    clinic = await posture._clinic_for(db_session, h)
    patient = await posture._patient(db_session, clinic, number=7)
    req = posture._report_request()
    data = {**req["data"], "patient_id": str(patient.id)}
    k = keyed({"Authorization": h["Authorization"]})
    first = await api.post(f"{API}/posture/report", headers=k, data=data, files=req["files"])
    assert first.status_code == 200, first.text
    again = await api.post(f"{API}/posture/report", headers=k, data=data, files=req["files"])
    assert (again.status_code, again.json()["detail"]["code"]) == (409, "ALREADY_SAVED")
    assert "already saved" in again.json()["detail"]["message"]
    assert await count(db, PostureSession, PostureSession.patient_id == patient.id) == 1
    row = await db.scalar(select(SaveOnceKey).where(SaveOnceKey.clinic_id == clinic.id))
    assert row.answer is None and row.body_hash
