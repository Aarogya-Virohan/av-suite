from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import create_access_token
from app.enums.clinic import ClinicType
from app.enums.user import UserRole
from app.models.clinic import Clinic
from app.models.membership import Membership
from app.models.product import Product
from app.models.user import User
from app.services import marketplace as marketplace_service
from app.services.platform_rate_limit import clear_all_limits
from app.services.product_entitlements import ensure_canonical_products

pytestmark = pytest.mark.asyncio

HIDDEN = {"exercise-prescription", "clinical-decision-support"}
PUBLIC_URL = f"{settings.API_V1_PREFIX}/marketplace/public/products"
AUTHED_URL = f"{settings.API_V1_PREFIX}/marketplace/products"


@pytest.fixture(autouse=True)
async def _clean_limits(setup_db):
    await clear_all_limits()
    yield
    await clear_all_limits()


async def create_workspace_headers(db_session: AsyncSession) -> dict[str, str]:
    clinic = Clinic(name=f"Catalog Workspace {uuid.uuid4()}", type=ClinicType.CLINIC)
    user = User(
        id=uuid.uuid4(),
        clinic_id=None,
        email=f"catalog-{uuid.uuid4()}@avtest.com",
        password_hash="hash",
        role=UserRole.ADMIN,
        first_name="Catalog",
        last_name="User",
        is_active=True,
    )
    db_session.add_all([clinic, user])
    await db_session.flush()
    db_session.add(Membership(user_id=user.id, clinic_id=clinic.id, role=UserRole.ADMIN))
    await db_session.commit()
    token = create_access_token(
        subject=user.id, clinic_id=clinic.id, role=UserRole.ADMIN.value
    )
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


async def create_product(db_session: AsyncSession, *, is_active: bool = True) -> Product:
    key = f"catalog-{uuid.uuid4().hex}"
    product = Product(
        id=key,
        slug=key,
        name="Catalog Test Product",
        description="Test product",
        allowed_clinic_types=[item.value for item in ClinicType],
        is_active=is_active,
    )
    db_session.add(product)
    await db_session.commit()
    return product


async def seed_canonical(db_session: AsyncSession) -> None:
    await ensure_canonical_products(db_session)
    await db_session.commit()


async def test_public_catalog_needs_no_login(
    client: AsyncClient, db_session: AsyncSession
):
    product = await create_product(db_session)
    res = await client.get(PUBLIC_URL)
    assert res.status_code == 200, res.text
    keys = [item["product_key"] for item in res.json()["data"]]
    assert product.slug in keys


async def test_public_catalog_hides_prescription_and_cdss(
    client: AsyncClient, db_session: AsyncSession
):
    await seed_canonical(db_session)
    res = await client.get(PUBLIC_URL)
    assert res.status_code == 200
    keys = {item["product_key"] for item in res.json()["data"]}
    assert keys
    assert not (keys & HIDDEN)


async def test_public_catalog_skips_inactive_product(
    client: AsyncClient, db_session: AsyncSession
):
    inactive = await create_product(db_session, is_active=False)
    res = await client.get(PUBLIC_URL)
    assert res.status_code == 200
    assert inactive.slug not in {i["product_key"] for i in res.json()["data"]}


async def test_public_catalog_items_have_only_the_four_fields(
    client: AsyncClient, db_session: AsyncSession
):
    await create_product(db_session)
    res = await client.get(PUBLIC_URL)
    items = res.json()["data"]
    assert items
    for item in items:
        assert set(item) == {
            "product_key",
            "name",
            "description",
            "allowed_workspace_types",
        }


async def test_public_catalog_cache_header(client: AsyncClient):
    res = await client.get(PUBLIC_URL)
    assert res.status_code == 200
    assert res.headers["Cache-Control"] == "public, max-age=300"


async def test_public_catalog_rate_limited_per_ip(
    client: AsyncClient, monkeypatch
):
    monkeypatch.setattr(marketplace_service, "CATALOG_IP_LIMIT", 3)
    for _ in range(3):
        assert (await client.get(PUBLIC_URL)).status_code == 200
    blocked = await client.get(PUBLIC_URL)
    assert blocked.status_code == 429
    assert blocked.json()["detail"]["code"] == "RATE_LIMITED"
    assert "retry-after" in blocked.headers


async def test_authed_catalog_still_lists_exercise_prescription(
    client: AsyncClient, db_session: AsyncSession
):
    await seed_canonical(db_session)
    headers = await create_workspace_headers(db_session)
    res = await client.get(AUTHED_URL, headers=headers)
    assert res.status_code == 200, res.text
    keys = {item["product_key"] for item in res.json()["data"]}
    assert "exercise-prescription" in keys


async def test_install_stays_closed(
    client: AsyncClient, db_session: AsyncSession, monkeypatch
):
    monkeypatch.setattr(settings, "MARKETPLACE_WRITES_ENABLED", False)
    headers = await create_workspace_headers(db_session)
    res = await client.post(
        f"{settings.API_V1_PREFIX}/marketplace/products/posture-tool/install",
        headers=headers,
    )
    assert res.status_code == 403
    assert res.json()["detail"]["code"] == "MARKETPLACE_CLOSED"


async def test_authed_catalog_still_needs_a_token(client: AsyncClient):
    res = await client.get(AUTHED_URL)
    assert res.status_code == 401
