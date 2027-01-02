"""The clinic's invoice list and PDF."""

from __future__ import annotations

import asyncio
import io
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pypdf import PdfReader

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.storage import StorageUnavailableError, SupabaseStorageClient
from app.enums.user import UserRole
from app.models.clinic import Clinic
from app.models.subscription import (
    CheckoutSession,
    SubscriptionInvoice,
    SubscriptionPayment,
    SubscriptionRefund,
)
from app.services.subscriptions.invoice_files import invoice_pdf
from app.services.subscriptions.invoice_template import build_html, render
from app.services.subscriptions.settings import SellerDetails, payment_config, seller_details
from app.services.subscriptions.settle import settle
from tests.subscriptions.conftest import API

SELLER = SellerDetails(
    "Example Seller Private Limited", "12 Sample Road, New Delhi 110001", "07ABCDE1234F1Z5", "Delhi"
)


class Bucket:
    def __init__(self):
        self.files: dict[str, bytes] = {}
        self.uploads = 0
        self.error: Exception | None = None
        self.delay = 0.0

    def upload_file(self, path, data, content_type):
        assert content_type == "application/pdf"
        time.sleep(self.delay)
        if self.error:
            raise self.error
        self.uploads += 1
        self.files[path] = data
        return path

    def download_file(self, path):
        if self.error:
            raise self.error
        return self.files[path]


@pytest.fixture
def bucket(monkeypatch):
    fake = Bucket()
    # On the class: undoing a patch on the shared instance would leave the real
    # methods on it and hide the class patches of other tests.
    for name in ("upload_file", "download_file"):
        monkeypatch.setattr(
            SupabaseStorageClient, name, lambda self, *args, _name=name: getattr(fake, _name)(*args))
    return fake


def invoice_row(**values) -> SubscriptionInvoice:
    base = dict(
        number=f"T-{uuid.uuid4().hex[:12]}", issued_at=datetime.now(timezone.utc),
        buyer_name="Sunrise Physio", buyer_address="1 Main Road, New Delhi, Delhi, 110001",
        buyer_gstin="07AAAAA0000A1Z5", place_of_supply="Delhi", sac_code="998314",
        description="AV Suite subscription: Posture Analysis (monthly)",
        taxable_paise=100000, gst_rate=Decimal("18.00"),
        cgst_paise=9000, sgst_paise=9000, igst_paise=0, total_paise=118000, currency="INR",
    )
    return SubscriptionInvoice(**{**base, **values})


async def add_invoice(shop, clinic, **values) -> SubscriptionInvoice:
    plan = await shop.plan()
    session, _ = await shop.checkout(plan)
    invoice = invoice_row(clinic_id=clinic.id, **values)
    async with AsyncSessionLocal() as db, db.begin():
        payment = SubscriptionPayment(
            clinic_id=clinic.id, checkout_session_id=session.id, status="captured",
            razorpay_payment_id=f"pay_{uuid.uuid4().hex[:14]}",
            amount_paise=invoice.total_paise, currency="INR",
        )
        db.add(payment)
        await db.flush()
        invoice.payment_id = payment.id
        db.add(invoice)
    return invoice


async def saved_path(shop, invoice):
    [row] = await shop.rows(SubscriptionInvoice, SubscriptionInvoice.id == invoice.id)
    return row.pdf_path


def pdf_text(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    assert len(reader.pages) == 1
    return " ".join(reader.pages[0].extract_text().split())


def get_pdf(shop, invoice, headers):
    return shop.client.get(f"{API}/invoices/{invoice.id}/pdf", headers=headers)


# --- list ----------------------------------------------------------------------


async def test_list_with_payments_off(shop, env):
    clinic, headers = await shop.clinic()
    other, _ = await shop.clinic()
    now = datetime.now(timezone.utc)
    old = await add_invoice(shop, clinic, issued_at=now - timedelta(days=30))
    new = await add_invoice(shop, clinic, issued_at=now)
    await add_invoice(shop, other)
    async with AsyncSessionLocal() as db, db.begin():
        for status, amount in (("processed", 1000), ("processed", 234), ("pending", 50), ("failed", 7)):
            db.add(SubscriptionRefund(
                clinic_id=clinic.id, payment_id=old.payment_id, amount_paise=amount,
                currency="INR", status=status, reason="test"))
    env(SUBSCRIPTIONS_ENABLED="false")
    assert (await shop.client.get(f"{API}/mine", headers=headers)).status_code == 503
    response = await shop.client.get(f"{API}/invoices", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["meta"] == {}
    rows = body["data"]["invoices"]
    assert [(r["id"], r["refunded_paise"]) for r in rows] == [(str(new.id), 0), (str(old.id), 1234)]
    assert set(rows[0]) == {
        "id", "number", "issued_at", "description", "total_paise", "currency", "refunded_paise"}
    assert rows[0]["number"] == new.number and rows[0]["total_paise"] == 118000


async def test_empty_list_and_roles(shop, bucket):
    clinic, headers = await shop.clinic()
    response = await shop.client.get(f"{API}/invoices", headers=headers)
    assert response.json()["data"] == {"invoices": []}
    invoice = await add_invoice(shop, clinic)
    for role in (UserRole.THERAPIST, UserRole.FRONT_DESK):
        _, staff = await shop.clinic(clinic=clinic, role=role)
        assert (await shop.client.get(f"{API}/invoices", headers=staff)).status_code == 403
        assert (await get_pdf(shop, invoice, staff)).status_code == 403
    assert (await shop.client.get(f"{API}/invoices")).status_code == 401
    assert bucket.uploads == 0


# --- PDF -----------------------------------------------------------------------


async def test_settled_payment_gives_a_pdf_with_payments_off(shop, fake, env, bucket):
    plan = await shop.plan()
    session, form = await shop.checkout(plan)
    payment_id = fake.pay(session.razorpay_subscription_id, amount=plan.total_paise)
    await settle(session.razorpay_subscription_id)
    [session] = await shop.rows(CheckoutSession, CheckoutSession.id == session.id)
    [invoice] = await shop.rows(
        SubscriptionInvoice, SubscriptionInvoice.clinic_id == session.clinic_id)
    async with AsyncSessionLocal() as db:
        clinic = await db.get(Clinic, session.clinic_id)
    _, headers = await shop.clinic(clinic=clinic)
    env(SUBSCRIPTIONS_ENABLED="false")

    response = await get_pdf(shop, invoice, headers)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["content-disposition"] == f'attachment; filename="{invoice.number}.pdf"'
    text = pdf_text(response.content)
    for part in ("Tax Invoice", "Paid", SELLER.name, SELLER.gstin, form["clinic_name"],
                 invoice.number, payment_id, "998314", "This is a computer generated invoice."):
        assert part in text
    path = await saved_path(shop, invoice)
    assert path.startswith(f"subscription-invoices/{clinic.id}/")
    assert bucket.files == {path: response.content}


async def test_other_clinic_gets_404(shop, bucket):
    clinic, headers = await shop.clinic()
    _, stranger = await shop.clinic()
    invoice = await add_invoice(shop, clinic)
    assert (await get_pdf(shop, invoice, stranger)).status_code == 404
    assert (await get_pdf(shop, invoice, headers)).status_code == 200
    assert (await get_pdf(shop, invoice, stranger)).status_code == 404


async def test_the_stored_file_never_changes(shop, env, bucket):
    clinic, headers = await shop.clinic()
    invoice = await add_invoice(shop, clinic)
    first = await get_pdf(shop, invoice, headers)
    await shop.change(Clinic, clinic.id, name="Another Name", state="Goa")
    await shop.change(SubscriptionInvoice, invoice.id, buyer_name="Another Name")
    for values in ({"SUBSCRIPTION_SELLER_NAME": "Another Seller"}, {"SUBSCRIPTION_SELLER_NAME": ""}):
        env(**values)
        again = await get_pdf(shop, invoice, headers)
        assert again.status_code == 200 and again.content == first.content
    assert bucket.uploads == 1


async def test_two_first_requests_give_one_file(shop, bucket):
    # The service, not the route: the test client shares one session between requests.
    clinic, _ = await shop.clinic()
    invoice = await add_invoice(shop, clinic)
    bucket.delay = 0.5
    one, two = await asyncio.gather(
        invoice_pdf(clinic.id, invoice.id), invoice_pdf(clinic.id, invoice.id))
    assert one == two and one[1].startswith(b"%PDF")
    assert bucket.uploads == 1 and bucket.files == {await saved_path(shop, invoice): one[1]}


@pytest.mark.parametrize("error", [StorageUnavailableError(), ValueError("not JSON")])
async def test_storage_down(shop, bucket, error):
    clinic, headers = await shop.clinic()
    invoice = await add_invoice(shop, clinic)
    bucket.error = error
    response = await get_pdf(shop, invoice, headers)
    assert response.status_code == 503
    assert response.json()["meta"]["error"]["code"] == "INVOICE_FILE_UNAVAILABLE"
    assert await saved_path(shop, invoice) is None

    bucket.error = None
    first = await get_pdf(shop, invoice, headers)
    assert first.status_code == 200
    path = await saved_path(shop, invoice)

    bucket.error = error
    assert (await get_pdf(shop, invoice, headers)).status_code == 503
    assert await saved_path(shop, invoice) == path and bucket.uploads == 1
    bucket.error = None
    assert (await get_pdf(shop, invoice, headers)).content == first.content


@pytest.mark.parametrize(
    "values",
    [
        {"SUBSCRIPTION_SELLER_NAME": " "},
        {"SUBSCRIPTION_SELLER_ADDRESS": ""},
        {"SUBSCRIPTION_SELLER_GSTIN": ""},
        {"SUBSCRIPTION_SELLER_GSTIN": "27ABCDE1234F1Z5"},  # Maharashtra
        {"SUBSCRIPTION_SELLER_STATE": ""},
        # A good seller, but not the state this CGST + SGST invoice was made with.
        {"SUBSCRIPTION_SELLER_STATE": "Maharashtra", "SUBSCRIPTION_SELLER_GSTIN": "27ABCDE1234F1Z5"},
    ],
)
async def test_seller_missing_or_wrong(shop, env, bucket, values):
    clinic, headers = await shop.clinic()
    invoice = await add_invoice(shop, clinic)
    env(SUBSCRIPTIONS_ENABLED="false", **values)
    response = await get_pdf(shop, invoice, headers)
    assert response.status_code == 409
    assert response.json()["meta"]["error"]["code"] == "INVOICE_NOT_READY"
    assert bucket.uploads == 0 and await saved_path(shop, invoice) is None


async def test_pdf_limit_per_clinic(shop, bucket):
    clinic, headers = await shop.clinic()
    url = f"{API}/invoices/{uuid.uuid4()}/pdf"
    codes = [(await shop.client.get(url, headers=headers)).status_code for _ in range(21)]
    assert codes == [404] * 20 + [429]


# --- template --------------------------------------------------------------------


def test_same_state_odd_paise_and_ist_date():
    invoice = invoice_row(
        taxable_paise=12345675, cgst_paise=1111110, sgst_paise=1111111, total_paise=14567896,
        issued_at=datetime(2026, 12, 31, 20, 0, tzinfo=timezone.utc))
    text = pdf_text(render(build_html(invoice, SELLER, "pay_example")))
    for part in ("CGST 9% Rs. 11,111.10", "SGST 9% Rs. 11,111.11", "Total Rs. 1,45,678.96",
                 "1 Jan 2027", "Delhi (07)",
                 "Rupees One Lakh Forty Five Thousand Six Hundred Seventy Eight and Ninety Six Paise Only"):
        assert part in text
    assert "IGST" not in text


def test_other_state_has_igst_only():
    invoice = invoice_row(
        place_of_supply="Maharashtra", buyer_gstin=None, cgst_paise=0, sgst_paise=0, igst_paise=18000)
    text = pdf_text(render(build_html(invoice, SELLER, "pay_example")))
    assert "IGST 18% Rs. 180.00" in text and "Maharashtra (27)" in text
    assert "CGST" not in text and "SGST" not in text


def test_long_texts_stay_on_one_page_and_are_complete():
    name = " ".join(["Physiotherapy"] * 17) + " NAMEEND"
    address = "W" * 500 + " " + "Long Street " * 25 + "ADDRESSEND"
    invoice = invoice_row(
        buyer_name=name, buyer_address=address, description="D" * 244 + " DESCEND",
        taxable_paise=99999999999, cgst_paise=0, sgst_paise=0, igst_paise=0, total_paise=99999999999)
    text = pdf_text(render(build_html(invoice, SELLER, "pay_" + "x" * 60)))
    squeezed = text.replace(" ", "")
    assert squeezed.count("W") >= 500 and "D" * 244 in squeezed and "x" * 60 in squeezed
    assert all(end in text for end in ("NAMEEND", "ADDRESSEND", "DESCEND"))
    assert squeezed.count("Physiotherapy") == 17


def test_hindi_name_is_printed_and_values_are_escaped():
    invoice = invoice_row(buyer_name="सूर्योदय फिजियोथेरेपी क्लिनिक", buyer_address="<b>A & B</b> Road")
    pdf = render(build_html(invoice, SELLER, "pay_example"))
    fonts = {
        str(font.get_object()["/BaseFont"])
        for font in PdfReader(io.BytesIO(pdf)).pages[0]["/Resources"]["/Font"].values()
    }
    assert any("Devanagari" in font for font in fonts), fonts
    assert "<b>A & B</b> Road" in pdf_text(pdf)


# --- settings --------------------------------------------------------------------


@pytest.mark.parametrize(
    "values",
    [
        {"SUBSCRIPTION_SELLER_NAME": ""},
        {"SUBSCRIPTION_SELLER_ADDRESS": ""},
        {"SUBSCRIPTION_SELLER_GSTIN": ""},
        {"SUBSCRIPTION_SELLER_GSTIN": "27ABCDE1234F1Z5"},
    ],
)
def test_live_payments_need_the_seller(env, monkeypatch, caplog, values):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    env(RAZORPAY_KEY_ID="rzp_live_x")
    assert payment_config() is not None
    env(RAZORPAY_KEY_ID="rzp_live_x", **values)
    with caplog.at_level(logging.ERROR):
        assert payment_config() is None
        assert payment_config() is None
    lines = [r.getMessage() for r in caplog.records if "switched off" in r.getMessage()]
    assert len(lines) == 1
    for value in ("Example Seller", "Sample Road", "ABCDE1234F"):
        assert value not in caplog.text


def test_seller_is_optional_outside_production(env):
    env(SUBSCRIPTION_SELLER_NAME="", SUBSCRIPTION_SELLER_ADDRESS="", SUBSCRIPTION_SELLER_GSTIN="")
    assert payment_config() is not None and seller_details() is None
