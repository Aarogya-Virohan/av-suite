"""Rx PDF (Shivank sir's issue 2, 9 Dec 2026).

- A clinic's own photo is an extra picture: the library picture stays in the
  card and the clinic photos print in their own block under that exercise.
- One exercise never breaks across a page: card and photo block stay together.
"""

from __future__ import annotations

import io
import re
from datetime import date, datetime, timezone

from pypdf import PdfReader

from app.services import prescription_pdf
from app.services.prescription_pdf import RxDoc, RxItem, build_prescription_html, render_prescription_pdf

import pytest

PIC = "data:image/jpeg;base64,/9j/AAAA"
PHOTO_A = "data:image/jpeg;base64,/9j/PHOTOA"
PHOTO_B = "data:image/jpeg;base64,/9j/PHOTOB"


def _item(title: str, **kw) -> RxItem:
    base = dict(title=title, body_part="Neck", instructions="Sit tall.", sets=3, reps=10, hold=0,
                frequency="Daily", note=None, image_url="https://example.com/a.png", image_src=PIC)
    base.update(kw)
    return RxItem(**base)


def _doc(items) -> RxDoc:
    return RxDoc(
        rx_id="11111111-1111-1111-1111-111111111111", clinic_name="Grove Physio", physio_name="Asha Rao",
        patient_name="Priya Sharma", patient_phone=None, patient_dob=date(1990, 1, 1),
        prescribed_on=datetime(2026, 12, 9, 5, 0, tzinfo=timezone.utc), physio_notes=None, items=items,
    )


def test_library_picture_stays_and_clinic_photos_are_extra() -> None:
    item = _item("With photos", photo_srcs=[PHOTO_A, PHOTO_B], photo_angles=["front", "side"])
    out = build_prescription_html(_doc([item]))
    card = out[out.index('<table class="ex-card">'):out.index("</table>\n", out.index('<table class="ex-card">'))]
    assert PIC in card  # the default picture is still in the card
    assert PHOTO_A not in card and PHOTO_B not in card
    block = out[out.index('class="clinic-photos"'):]
    block = block[: block.index("</table>")]
    assert block.index(PHOTO_A) < block.index(PHOTO_B)
    assert "Front" in block and "Side" in block
    assert out.index('<table class="ex-card">') < out.index('class="clinic-photos"')


def test_exercise_without_photos_has_no_photo_block() -> None:
    out = build_prescription_html(_doc([_item("Plain")]))
    assert 'class="clinic-photos"' not in out and PIC in out


def test_one_photo_is_labelled_by_its_angle() -> None:
    out = build_prescription_html(_doc([_item("Side only", photo_srcs=[PHOTO_A], photo_angles=["side"])]))
    block = out[out.index('class="clinic-photos"'):]
    assert "Side" in block and "Front" not in block


@pytest.mark.asyncio
async def test_rendered_pdf_keeps_each_exercise_together(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_embed(urls, transport=None):
        return {u: "" for u in urls}

    monkeypatch.setattr(prescription_pdf, "embed_images", fake_embed)
    import base64
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (900, 700), (30, 120, 90)).save(buf, format="JPEG")
    big = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    items = [
        _item(f"Exercise number {n}", image_url=None, image_src="", photo_srcs=[big, big],
              photo_angles=["front", "side"])
        for n in range(1, 8)
    ]
    pdf = await render_prescription_pdf(_doc(items))
    pages = [p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages]
    assert len(pages) > 1
    for n in range(1, 8):
        title = f"Exercise number {n}"
        on_page = [i for i, text in enumerate(pages) if title in text]
        photo_page = [i for i, text in enumerate(pages) if f"Clinic photos for {title}" in text]
        assert on_page and photo_page and on_page == photo_page, (n, on_page, photo_page)
