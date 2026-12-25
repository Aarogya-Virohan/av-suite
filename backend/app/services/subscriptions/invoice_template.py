"""AV's own "Tax Invoice" to a clinic: one plain A4 page.

Not the clinic's invoice to a patient (services/invoice_pdf.py); only its number
and word helpers are shared. "Rs." because the embedded Inter has no rupee sign.
"""

from __future__ import annotations

from decimal import Decimal

from app.models.subscription import SubscriptionInvoice
from app.services.brand import font_faces
from app.services.invoice_pdf import amount_in_words, display_date, money, percent_text
from app.services.pdf_fonts import FONT_STACK
from app.services.pdf_text import bdi
from app.services.subscriptions.settings import SellerDetails
from app.services.subscriptions.states import STATE_CODES

try:
    from weasyprint import CSS as Stylesheet
    from weasyprint import HTML
except (ImportError, OSError):  # pragma: no cover - native libs missing
    HTML = Stylesheet = None

GREY = "#555555"
LINE = "#bbbbbb"

# Tried in this order until the invoice fits on one page. Only extreme texts need the
# second or third size; if even that is not enough, a second page beats lost text.
SIZES_PT = (9.5, 8.5, 7.5)

CSS = f"""
@page {{ size: A4; margin: 18mm 16mm; }}
body {{ font-family: {FONT_STACK}; color: #000; margin: 0; line-height: 1.45; }}
p {{ margin: 0; }}
table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
td, th {{ vertical-align: top; text-align: left; padding: 0; overflow-wrap: anywhere; }}
.head {{ border-bottom: 0.4mm solid #000; }}
.head td {{ padding-bottom: 5mm; }}
.head .doc {{ width: 68mm; text-align: right; }}
.title {{ font-size: 1.79em; font-weight: 700; line-height: 1.2; }}
.paid {{ font-weight: 700; margin-top: 1.5mm; }}
.name {{ font-size: 1.21em; font-weight: 700; margin-bottom: 0.8mm; }}
.cap {{ font-size: 0.842em; font-weight: 700; color: {GREY}; margin-bottom: 1mm; }}
.two {{ margin: 6mm 0; }}
.two .buyer {{ padding-right: 10mm; }}
.two .facts {{ width: 84mm; }}
.kv td {{ padding: 0.6mm 0; }}
.kv .k {{ width: 34mm; color: {GREY}; }}
.items th {{ font-size: 0.895em; font-weight: 700; padding: 1.8mm 2mm;
  border-top: 0.4mm solid #000; border-bottom: 0.4mm solid #000; }}
.items td {{ padding: 2.4mm 2mm; border-bottom: 0.2mm solid {LINE}; }}
.items .sac {{ width: 24mm; }}
.items .num, .totals .num {{ width: 42mm; text-align: right; }}
.after {{ margin-top: 4mm; }}
.after .words {{ padding-right: 10mm; }}
.after .tot {{ width: 84mm; }}
.totals td {{ padding: 1.2mm 2mm; }}
.totals .grand td {{ font-size: 1.11em; font-weight: 700;
  border-top: 0.4mm solid #000; border-bottom: 0.4mm solid #000; }}
.note {{ margin-top: 14mm; font-size: 0.895em; color: {GREY}; }}
"""


def _rupees(paise: int) -> Decimal:
    return Decimal(paise) / 100


def _state(name: str) -> str:
    code = STATE_CODES.get(name)
    return f"{name} ({code})" if code else name


def _facts(rows: list[tuple[str, str | None]]) -> str:
    return "".join(
        f'<tr><td class="k">{label}</td><td>{bdi(value)}</td></tr>' for label, value in rows if value
    )


def build_html(invoice: SubscriptionInvoice, seller: SellerDetails, payment_ref: str) -> str:
    if invoice.igst_paise:
        taxes = [("IGST", invoice.gst_rate, invoice.igst_paise)]
    elif invoice.place_of_supply == seller.state:
        half = Decimal(invoice.gst_rate) / 2
        taxes = [("CGST", half, invoice.cgst_paise), ("SGST", half, invoice.sgst_paise)]
    else:
        taxes = [("IGST", invoice.gst_rate, 0)]
    totals = "".join(
        f'<tr class="{css}"><td>{label}</td><td class="num">{money(_rupees(paise))}</td></tr>'
        for label, paise, css in (
            ("Taxable value", invoice.taxable_paise, ""),
            *((f"{kind} {percent_text(rate)}", paise, "") for kind, rate, paise in taxes),
            ("Total", invoice.total_paise, "grand"),
        )
    )
    buyer = "".join(
        f"<p>{line}</p>"
        for line in (
            bdi(invoice.buyer_address),
            f"GSTIN: {bdi(invoice.buyer_gstin)}" if invoice.buyer_gstin else "",
        )
        if line
    )
    facts = _facts(
        [
            ("Invoice number", invoice.number),
            ("Invoice date", display_date(invoice.issued_at)),
            ("Place of supply", _state(invoice.place_of_supply)),
            ("GST rate", percent_text(invoice.gst_rate)),
            ("Payment ID", payment_ref),
        ]
    )
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8" />
<title>Tax Invoice {bdi(invoice.number)}</title>
<style>{font_faces()}{CSS}</style></head>
<body>
<table class="head"><tr>
  <td><p class="name">{bdi(seller.name)}</p><p>{bdi(seller.address)}</p>
    <p>State: {bdi(_state(seller.state))}</p><p>GSTIN: {bdi(seller.gstin)}</p></td>
  <td class="doc"><p class="title">Tax Invoice</p><p class="paid">Paid</p></td>
</tr></table>
<table class="two"><tr>
  <td class="buyer"><p class="cap">Bill to</p><p class="name">{bdi(invoice.buyer_name)}</p>{buyer}</td>
  <td class="facts"><table class="kv">{facts}</table></td>
</tr></table>
<table class="items">
  <tr><th>Description</th><th class="sac">SAC</th><th class="num">Taxable value</th></tr>
  <tr><td>{bdi(invoice.description)}</td><td class="sac">{bdi(invoice.sac_code)}</td>
    <td class="num">{money(_rupees(invoice.taxable_paise))}</td></tr>
</table>
<table class="after"><tr>
  <td class="words"><p class="cap">Total in words</p><p>{amount_in_words(_rupees(invoice.total_paise))}</p></td>
  <td class="tot"><table class="totals">{totals}</table></td>
</tr></table>
<p class="note">This is a computer generated invoice.</p>
</body></html>"""


def render(document: str) -> bytes:
    if HTML is None:
        raise RuntimeError("PDF generation requires WeasyPrint and its native libraries.")
    for size in SIZES_PT:
        pages = HTML(string=document).render(
            stylesheets=[Stylesheet(string=f"body {{ font-size: {size}pt }}")]
        )
        if len(pages.pages) == 1:
            break
    return pages.write_pdf()
