"""Report review RR-2..RR-10 (D-044): wording on the five clinical PDFs.

The HTML comes from the branding sample script, which builds each report
through the same builders the API uses (dummy data only)."""
import sys
from datetime import datetime
from decimal import Decimal as D
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1] / "scripts" / "branding_samples"
sys.path.insert(0, str(HERE))

import render  # noqa: E402
import assets  # noqa: E402

from app.services import invoice_pdf as inv  # noqa: E402
from app.services import prescription_pdf as rx  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _assets(tmp_path_factory):
    out = tmp_path_factory.mktemp("rr")
    render.OUT = str(out)
    assets.logos()
    for pose in ("bridge", "squat", "chin", "clam", "stretch"):
        assets.figure(pose, pose)
    for view in ("side", "front", "back"):
        assets.posture_photo(view)


def test_posture_pdf_wording():
    html = render.posture_html()
    assert "Posture Screening Report" in html and "Posture Assessment Report" not in html
    assert "does not diagnose a condition, predict injury or explain pain" in html
    assert "predict localized" not in html
    assert "Screening scope: photo-based screening of standing posture only. It does not measure pain, joint movement, stiffness or strength." in html
    assert "Screened by: Dr. Arjun Mehta (PT) · " in html
    assert "Assessing physiotherapist" not in html
    for banned in ("Hypertonic", "Inhibited", "hypertonic", "inhibited", "Clinical Synthesis"):
        assert banned not in html


def test_rx_safety_block_names_the_patient():
    html = rx.build_prescription_html(render.rx_doc())
    assert "Prepared for Kavita Sharma only; please do not share." in html
    assert "Stop and contact your physiotherapist if you feel sharp or increasing pain" in html
    assert (
        "For chest pain or breathlessness, stop exercising and go to the nearest emergency department, "
        "or call 112." in html
    )


def test_psychosocial_support_box_and_flag_text():
    html = render.psy_html()
    # The number is wrapped so that it stays on one line; the sentence is the same.
    number = '<span style="white-space: nowrap">+91 98110 42375</span>'
    assert number in html[html.index("Support is always") :]
    html = html.replace(number, "+91 98110 42375")
    assert (
        "Support is always available to you. For any question, or if you do not feel well, please contact "
        "your healthcare provider at Sukoon Physiotherapy &amp; Rehabilitation Centre, +91 98110 42375. "
        "If you would like to talk to someone at any time, Tele-MANAS (14416) is a free mental health "
        "helpline, open 24 hours. In an emergency, call 112." in html
    )
    assert (
        "Try these simple activities to relax and rebuild your focus: slow, deep breathing; a few minutes "
        "of mindfulness; noticing your thoughts and feelings without judging them" in html
    )
    assert "Need support now?" not in html and "1-800" not in html
    assert "Instruments: PHQ-9 and GAD-7, about the last two weeks." in html
    assert "Do not start, change or stop any prescribed medicine based on this summary." in html
    assert "Self-harm answer" not in html


def test_psychosocial_flag_text_when_item_9_answered():
    from app.services import psychosocial_report as ps

    assert "Self-harm item answered: review today" in ps._flags(False, True)


def test_receipt_paid_earlier_and_total_paid():
    d = render.inv_doc("receipt")  # payments 3000 (20 Nov) then 2000 (26 Nov); receipt is for the 2000
    html = inv.build_invoice_html(d)
    assert "Paid earlier" in html and "Rs. 3,000.00" in html
    assert "Total paid" in html and "Rs. 5,000.00" in html
    assert html.index("Invoice total") < html.index("Paid earlier") < html.index("Total paid") < html.index("Balance due")
    assert "Rs. 2,380.00" in html  # 7380 - 5000


def test_receipt_for_first_payment_has_nothing_earlier():
    d = render.inv_doc("receipt")
    d.payment = d.payments[0]
    html = inv.build_invoice_html(d)
    assert inv.paid_before(d, d.payments[0]) == D("0")
    assert "Rs. 4,380.00" in html  # balance at that receipt: 7380 - 3000


def test_voided_and_pending_payments_do_not_count_as_paid_earlier():
    d = render.inv_doc("receipt")
    d.payments.insert(0, inv.ReceiptPayment(datetime(2026, 11, 10, 9, 0, tzinfo=render.IST), "cash", None, D("999.00"), status="voided", receipt_number="RCP-2627-000001"))
    assert inv.paid_before(d, d.payment) == D("3000.00")


@pytest.mark.parametrize("kind", ["invoice", "receipt"])
def test_financial_record_line_above_signatory(kind):
    html = inv.build_invoice_html(render.inv_doc(kind))
    line = "Financial record only; not a clinical report or medical certificate."
    assert line in html
    assert html.index(line) < html.index("Authorised signatory")
