"""Rx PDF safety guidance is a bulleted list, one point per line (Shivank sir's issue 3, 9 Dec 2026)."""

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


def test_safety_guidance_is_a_bulleted_list() -> None:
    out = build_prescription_html(_doc([_item("Plain")]))
    block = out[out.index('class="safety"'):]
    block = block[: block.index("</ul>")]
    points = re.findall(r"<li>(.*?)</li>", block, re.S)
    assert len(points) == 4
    assert points[0].startswith("Prepared for Priya Sharma only")
    assert points[-1] == (
        "For chest pain or breathlessness, stop exercising and go to the nearest emergency department, "
        "or call 112."
    )


