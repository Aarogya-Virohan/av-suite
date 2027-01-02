import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from sqlalchemy.pool import NullPool, StaticPool
import asyncio
from typing import AsyncGenerator
import os
import uuid
from uuid import uuid4
from datetime import datetime, timezone
from sqlalchemy import select
from app.models.appointment import Appointment
from app.models.patient import Patient
from app.models.aether import AetherRuntimeControl
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from app.models.product import (
    Product,
    PlatformBundle,
    PlatformBundleProduct,
    WorkspaceProduct,
)

if "DATABASE_URL" not in os.environ:
    if "TEST_DATABASE_URL" in os.environ:
        os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
    elif not os.path.isfile(".env"):
        os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test.db"
os.environ.setdefault("JWT_SECRET_KEY", "c1f230d789abcec1f230d789abcec1f230d789abcec1f230d789abcec1f230d7")
os.environ.setdefault("PLATFORM_MFA_KEY", "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=")
os.environ.setdefault("SUPABASE_URL", "https://test.supabase.co")
os.environ.setdefault("SUPABASE_SECRET_KEY", "test-secret-key")
os.environ.setdefault("CLINIC_DOCUMENTS_BUCKET", "test-bucket")
# Test fixtures still create clinics through POST /auth/register; prod keeps
# it off (AUD-04, see tests/test_l2_security.py for the 404 check).
os.environ.setdefault("SELF_SIGNUP_ENABLED", "true")

from app.main import app
from app.core.database import get_db
from app.models.base import Base
from app.core.config import settings
from app.core.security import get_password_hash
from app.models.clinic import Clinic
from app.models.membership import Membership
from app.models.user import User
from app.models.user_permission import UserPermission
from app.enums.user import UserRole
from app.core.security import create_access_token
from app.services.product_entitlements import ensure_crm_entitlement

TEST_DATABASE_URL = settings.TEST_DATABASE_URL or settings.DATABASE_URL


def assert_safe_test_database_url(database_url: str) -> None:
    """Refuse test database URLs that could target a non-local database."""
    try:
        url = make_url(database_url)
    except (ArgumentError, TypeError, ValueError) as exc:
        raise ValueError(
            "Unsafe test database URL: could not parse database URL."
        ) from exc

    if url.get_backend_name() == "sqlite" and url.host is None:
        return
    if url.host and url.host.lower().rstrip(".") in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        return

    host = url.host or "<unspecified>"
    raise ValueError(
        "Unsafe test database URL: destructive test setup is restricted to "
        "local SQLite or PostgreSQL on localhost/127.0.0.1; "
        f"refusing database host {host!r}."
    )


@pytest.fixture
def test_database_url_safety_check():
    return assert_safe_test_database_url


@pytest.fixture(scope="session")
def engine():
    assert_safe_test_database_url(TEST_DATABASE_URL)
    url = make_url(TEST_DATABASE_URL)
    if url.get_backend_name() == "sqlite" and url.database == ":memory:":
        poolclass = StaticPool
    else:
        poolclass = NullPool
    engine_obj = create_async_engine(TEST_DATABASE_URL, echo=False, poolclass=poolclass)
    return engine_obj


@pytest.fixture(scope="session")
def sessionmaker(engine):
    return async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )


@pytest.fixture(scope="session")
async def setup_db(engine, sessionmaker):
    assert_safe_test_database_url(TEST_DATABASE_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    # Seed initial test clinic and users for test suite
    async with sessionmaker() as session:
        clinic_id = uuid.uuid4()
        clinic = Clinic(
            id=clinic_id,
            name="Aarogya Seeded Test Clinic",
            branding_color="#008080",
            plan_tier="clinical_pro",
            is_partner_clinic=True,
        )
        session.add(clinic)

        password_hash = get_password_hash("Password123!")

        admin_user = User(
            id=uuid.uuid4(),
            clinic_id=clinic_id,
            email="admin@avtest.com",
            password_hash=password_hash,
            role=UserRole.ADMIN,
            first_name="Admin",
            last_name="User",
            phone="9876543211",
            is_active=True,
        )

        frontdesk_user = User(
            id=uuid.uuid4(),
            clinic_id=clinic_id,
            email="frontdesk@avtest.com",
            password_hash=password_hash,
            role=UserRole.FRONT_DESK,
            first_name="Front",
            last_name="Desk",
            phone="9876543212",
            is_active=True,
        )

        therapist_user = User(
            id=uuid.uuid4(),
            clinic_id=clinic_id,
            email="therapist@avtest.com",
            password_hash=password_hash,
            role=UserRole.THERAPIST,
            first_name="Main",
            last_name="Therapist",
            phone="9876543213",
            is_active=True,
        )

        memberships = [
            Membership(user_id=admin_user.id, clinic_id=clinic_id, role=UserRole.ADMIN),
            Membership(
                user_id=frontdesk_user.id, clinic_id=clinic_id, role=UserRole.FRONT_DESK
            ),
            Membership(
                user_id=therapist_user.id, clinic_id=clinic_id, role=UserRole.THERAPIST
            ),
        ]

        session.add_all([admin_user, frontdesk_user, therapist_user, *memberships, AetherRuntimeControl(id=1, enabled=False)])
        await ensure_crm_entitlement(session, clinic_id)
        await session.commit()

    yield

    assert_safe_test_database_url(TEST_DATABASE_URL)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture
async def seeded_patient(db_session: AsyncSession) -> Patient:
    """Return (or create) a test patient in the seeded clinic."""
    stmt = select(Clinic).where(Clinic.name == "Aarogya Seeded Test Clinic")
    clinic = (await db_session.execute(stmt)).scalars().first()

    stmt = select(Patient).where(Patient.first_name == "ApptTest", Patient.last_name == "Patient")
    pat = (await db_session.execute(stmt)).scalars().first()
    if not pat:
        pat = Patient(
            id=uuid4(),
            clinic_id=clinic.id,
            display_number=uuid4().int % 9_000_000_000 + 1,
            first_name="ApptTest",
            last_name="Patient",
            phone="9000000001",
            gender="male",
            date_of_birth=datetime(1990, 6, 15).date(),
        )
        db_session.add(pat)
        await db_session.commit()
    return pat


@pytest.fixture
async def other_therapist(db_session: AsyncSession) -> User:
    """Return (or create) a second therapist in the seeded clinic."""
    stmt = select(Clinic).where(Clinic.name == "Aarogya Seeded Test Clinic")
    clinic = (await db_session.execute(stmt)).scalars().first()

    stmt = select(User).where(User.email == "appt_other_therapist@avtest.com")
    t = (await db_session.execute(stmt)).scalars().first()
    if not t:
        t = User(
            id=uuid4(),
            clinic_id=clinic.id,
            email="appt_other_therapist@avtest.com",
            password_hash="hash",
            role="therapist",
            first_name="Other",
            last_name="ApptTherapist",
            phone="9000000002",
            is_active=True,
        )
        db_session.add(t)
        await db_session.flush()
        db_session.add(Membership(user_id=t.id, clinic_id=clinic.id, role=UserRole.THERAPIST))
        await db_session.commit()
    return t


@pytest.fixture
async def appointments(
    db_session: AsyncSession,
    seeded_patient: Patient,
    other_therapist: User,
) -> tuple[Appointment, Appointment]:
    """
    Create two appointments in the seeded clinic:
      - appt_own  → owned by therapist@avtest.com (the default test therapist)
      - appt_other → owned by other_therapist
    Cleans up stale records first, and resets the therapist's explicit overrides.
    """
    stmt = select(Clinic).where(Clinic.name == "Aarogya Seeded Test Clinic")
    clinic = (await db_session.execute(stmt)).scalars().first()

    stmt = select(User).where(User.email == "therapist@avtest.com")
    therapist = (await db_session.execute(stmt)).scalar_one()

    # Purge leftover appointments for this patient
    stmt = select(Appointment).where(Appointment.patient_id == seeded_patient.id)
    for a in (await db_session.execute(stmt)).scalars().all():
        await db_session.delete(a)
    await db_session.commit()

    appt_own = Appointment(
        id=uuid4(),
        clinic_id=clinic.id,
        patient_id=seeded_patient.id,
        therapist_id=therapist.id,
        scheduled_at=datetime.now(timezone.utc),
        duration_minutes=30,
    )
    appt_other = Appointment(
        id=uuid4(),
        clinic_id=clinic.id,
        patient_id=seeded_patient.id,
        therapist_id=other_therapist.id,
        scheduled_at=datetime.now(timezone.utc),
        duration_minutes=30,
    )
    db_session.add_all([appt_own, appt_other])
    await db_session.commit()

    # Reset explicit overrides so role-template defaults apply
    perms = (await db_session.scalars(select(UserPermission).where(UserPermission.user_id == therapist.id))).all()
    for permission in perms:
        await db_session.delete(permission)
    await db_session.commit()

    return appt_own, appt_other



@pytest.fixture
async def db_session(sessionmaker, setup_db) -> AsyncGenerator[AsyncSession, None]:
    async with sessionmaker() as session:
        yield session


@pytest.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    # Login / screener limiters count in the database and the whole suite logs
    # in as the same users, so every test starts with empty counters.
    from app.services.platform_rate_limit import clear_all_limits

    await clear_all_limits()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c

    app.dependency_overrides.clear()


@pytest.fixture
async def auth_headers(client: AsyncClient):
    login_res = await client.post(
        f"{settings.API_V1_PREFIX}/auth/login",
        json={"email": "admin@avtest.com", "password": "Password123!"},
    )
    token = login_res.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


@pytest.fixture
async def therapist_auth_headers(client: AsyncClient):
    login_res = await client.post(
        f"{settings.API_V1_PREFIX}/auth/login",
        json={"email": "therapist@avtest.com", "password": "Password123!"},
    )
    token = login_res.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


@pytest.fixture
async def frontdesk_auth_headers(client: AsyncClient):
    login_res = await client.post(
        f"{settings.API_V1_PREFIX}/auth/login",
        json={"email": "frontdesk@avtest.com", "password": "Password123!"},
    )
    token = login_res.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
