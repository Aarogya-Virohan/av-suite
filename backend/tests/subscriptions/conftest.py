from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select, update

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.security import create_access_token, get_password_hash
from app.enums.product import EntitlementSource, EntitlementStatus
from app.enums.user import UserRole
from app.models.clinic import Clinic
from app.models.membership import Membership
from app.models.product import WorkspaceProduct
from app.models.subscription import CheckoutSession, SubscriptionPlan
from app.models.user import User
from app.services.mail import mail_config, service
from app.services.mail.fake import FakeSender
from app.services.mail.settings import MailConfig
from app.services.product_entitlements import ensure_canonical_products
from app.services.subscriptions import razorpay
from app.services.subscriptions.settings import payment_config
from tests.subscriptions.fake import (
    KEY_ID,
    KEY_SECRET,
    WEBHOOK_SECRET,
    FakeRazorpay,
    checkout_signature,
    webhook_signature,
)

API = f"{settings.API_V1_PREFIX}/subscriptions"
PASSWORD = "Sunrise-Physio-42"


@pytest.fixture
def env(monkeypatch):
    """Set payment variables and drop the cached configuration."""

    def apply(**values):
        base = {
            "SUBSCRIPTIONS_ENABLED": "true",
            "RAZORPAY_KEY_ID": KEY_ID,
            "RAZORPAY_KEY_SECRET": KEY_SECRET,
            "RAZORPAY_WEBHOOK_SECRET": WEBHOOK_SECRET,
            "SUBSCRIPTION_SELLER_STATE": "Delhi",
            "SUBSCRIPTION_SAC_CODE": "998314",
            "SUBSCRIPTION_SELLER_NAME": "Example Seller Private Limited",
            "SUBSCRIPTION_SELLER_ADDRESS": "12 Sample Road, New Delhi 110001",
            "SUBSCRIPTION_SELLER_GSTIN": "07ABCDE1234F1Z5",
        }
        base.update(values)
        for name, value in base.items():
            monkeypatch.setenv(name, value)
        payment_config.cache_clear()

    apply()
    yield apply
    payment_config.cache_clear()


@pytest.fixture
def fake(monkeypatch, env):
    server = FakeRazorpay()
    monkeypatch.setattr(razorpay, "transport", server.transport)
    monkeypatch.setattr(razorpay, "RETRY_DELAY", 0)
    return server


class Outbox(FakeSender):
    """Mail that went out, by address, and the switch to turn mail off."""

    def __init__(self, monkeypatch):
        super().__init__()
        self._monkeypatch = monkeypatch

    def switch(self, on: bool, **values) -> None:
        for name, value in {"MAIL_ENABLED": "true" if on else "false", **values}.items():
            self._monkeypatch.setenv(name, value)
        mail_config.cache_clear()

    def break_next(self, *errors: Exception) -> None:
        self._errors.extend(errors)

    def to(self, email: str) -> list:
        return [message for message in self.sent if message.to == email]

    def password(self, email: str) -> str:
        """The password in the newest mail to this address."""
        return re.search(r"^Temporary password: (\S+)$", self.to(email)[-1].text, re.M).group(1)


@pytest.fixture
def outbox(monkeypatch):
    """Mail on, for every address the payment tests use. ENVIRONMENT stays as it is:
    "production" would refuse the test keys of Razorpay."""
    sender = Outbox(monkeypatch)
    monkeypatch.setattr(service, "_sender", lambda config: sender)
    monkeypatch.setattr(service, "RETRY_WAIT_SECONDS", 0)
    monkeypatch.setattr(
        MailConfig, "may_send_to",
        lambda self, address: address.endswith(("@example.com", "@avtest.com")),
    )
    sender.switch(
        True,
        MAIL_PROVIDER="resend",
        MAIL_API_KEY="re_test_value_1234567890",
        MAIL_FROM="no-reply@physio-mail.in",
        MAIL_REPLY_TO="",
        MAIL_APP_URL="https://hub.physio-mail.in/crm",
        MAIL_TEST_RECIPIENTS="",
    )
    yield sender
    mail_config.cache_clear()


class Shop:
    """Steps the tests repeat."""

    def __init__(self, client, fake):
        self.client, self.fake = client, fake

    async def plan(self, products=("posture-tool",), price=100000, **extra) -> SubscriptionPlan:
        async with AsyncSessionLocal() as db, db.begin():
            await ensure_canonical_products(db)
            plan = SubscriptionPlan(
                slug=f"test-{uuid.uuid4().hex[:10]}", version=1, name="Test plan",
                product_ids=list(products), billing_period="monthly", billing_interval=1,
                price_paise=price, gst_rate=Decimal("18"), total_paise=price * 118 // 100,
                razorpay_plan_id=f"plan_{uuid.uuid4().hex[:14]}", is_active=True, **extra,
            )
            db.add(plan)
        return plan

    def form(self, plan, **extra) -> dict:
        return {
            "plan_id": str(plan.id), "clinic_name": f"Pay Clinic {uuid.uuid4().hex[:6]}",
            "first_name": "Asha", "last_name": "Rao",
            "email": f"pay-{uuid.uuid4().hex[:10]}@example.com", "phone": "9876543210",
            "address": "1 Main Road", "city": "New Delhi",
            "state": "Delhi", "pincode": "110001", **extra,
        }

    async def checkout(self, plan, **extra):
        """A new-clinic checkout; returns (session row, form)."""
        form = self.form(plan, **extra)
        response = await self.client.post(f"{API}/public/checkout", json=form)
        assert response.status_code == 201, response.text
        return await self.session(response.json()["data"]["checkout_id"]), form

    async def session(self, session_id) -> CheckoutSession:
        async with AsyncSessionLocal() as db:
            return await db.get(CheckoutSession, uuid.UUID(str(session_id)))

    async def confirm(self, session, payment_id, *, headers=None, signature=None):
        public = "" if headers else "/public"
        return await self.client.post(
            f"{API}{public}/checkout/{session.id}/confirm",
            headers=headers,
            json={
                "razorpay_payment_id": payment_id,
                "razorpay_signature": signature
                or checkout_signature(payment_id, session.razorpay_subscription_id),
            },
        )

    async def webhook(self, kind, entity_id, *, event_id=None, entity=None):
        name = {"refund": "refund", "subscription": "subscription"}.get(kind.split(".")[0], "payment")
        body = json.dumps(
            {"event": kind, "payload": {name: {"entity": entity or {"id": entity_id}}}}
        ).encode()
        return await self.client.post(
            f"{API}/webhooks/razorpay",
            content=body,
            headers={
                "x-razorpay-signature": webhook_signature(body),
                "x-razorpay-event-id": event_id or f"evt_{uuid.uuid4().hex}",
            },
        )

    async def clinic(self, *, state="Delhi", role=UserRole.ADMIN, clinic=None):
        """An existing clinic (or another user in one) and its auth headers."""
        async with AsyncSessionLocal() as db, db.begin():
            await ensure_canonical_products(db)
            if clinic is None:
                clinic = Clinic(name=f"Old Clinic {uuid.uuid4().hex[:6]}", state=state)
                db.add(clinic)
                await db.flush()
            user = User(
                clinic_id=clinic.id, email=f"u-{uuid.uuid4().hex[:10]}@example.com",
                password_hash=get_password_hash(PASSWORD), role=role,
                first_name="Old", last_name="Admin",
            )
            db.add(user)
            await db.flush()
            db.add(Membership(user_id=user.id, clinic_id=clinic.id, role=role))
        token = create_access_token(str(user.id), str(clinic.id), role.value)
        return clinic, {"Authorization": f"Bearer {token}"}

    async def buy(self, plan, headers, **extra):
        return await self.client.post(
            f"{API}/checkout", headers=headers, json={"plan_id": str(plan.id), **extra}
        )

    async def entitle(self, clinic_id, product, *, days=None, status="enabled",
                      source=EntitlementSource.DIRECT):
        async with AsyncSessionLocal() as db, db.begin():
            db.add(
                WorkspaceProduct(
                    clinic_id=clinic_id, product_id=product, status=EntitlementStatus(status),
                    source=source,
                    valid_until=None if days is None
                    else datetime.now(timezone.utc) + timedelta(days=days),
                )
            )

    async def products(self, clinic_id) -> dict[str, WorkspaceProduct]:
        async with AsyncSessionLocal() as db:
            rows = await db.scalars(
                select(WorkspaceProduct).where(WorkspaceProduct.clinic_id == clinic_id)
            )
            return {r.product_id: r for r in rows}

    async def rows(self, model, *where) -> list:
        async with AsyncSessionLocal() as db:
            return list(await db.scalars(select(model).where(*where)))

    async def count(self, model, *where) -> int:
        async with AsyncSessionLocal() as db:
            return await db.scalar(select(func.count()).select_from(model).where(*where))

    async def change(self, model, row_id, **values) -> None:
        async with AsyncSessionLocal() as db, db.begin():
            await db.execute(update(model).where(model.id == row_id).values(**values))


@pytest.fixture
def shop(client, fake, outbox):
    return Shop(client, fake)
