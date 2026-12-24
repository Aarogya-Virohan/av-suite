"""Exercises with a time instead of repetitions on the prescription PDF (EL-D-022).

1 set, 1 rep, no hold and a filled note ("10 to 15 minutes") print a dash for
sets and reps, the same one as an empty hold. Every other row prints its numbers.
"""

from __future__ import annotations

import re

import pytest

from app.services.prescription_pdf import RxItem, _exercise_card

DASH = "&ndash;"


def _dose(lang: str = "en", **over) -> list[str]:
    """Sets, reps and hold as printed."""
    row = {"sets": 1, "reps": 1, "hold": 0, "note": "10 to 15 minutes", **over}
    item = RxItem(
        title="Walking", body_part="Whole body", instructions="Walk.", frequency="Daily", image_url=None, **row
    )
    card = _exercise_card(1, item, lang)
    if row["note"]:
        assert row["note"] in card
    cells = re.findall(r"<td>(.*?)</td>", card.split('class="dose grid"', 1)[1])
    return [re.sub(r"<[^>]+>", "", c).replace("&nbsp;", " ") for c in cells[:3]]


@pytest.mark.parametrize("lang", ["en", "hi", "ur"])
def test_a_time_row_prints_dashes(lang: str) -> None:
    assert _dose(lang) == [DASH, DASH, DASH]


@pytest.mark.parametrize(
    ("over", "printed"),
    [
        ({"sets": 3, "reps": 10}, ["3", "10", DASH]),
        ({"note": None}, ["1", "1", DASH]),
        ({"note": ""}, ["1", "1", DASH]),
        ({"note": "  \n"}, ["1", "1", DASH]),
        ({"hold": 30}, ["1", "1", "30 s"]),
        ({"sets": 2}, ["2", "1", DASH]),
        ({"reps": 5}, ["1", "5", DASH]),
    ],
)
def test_every_other_row_prints_its_numbers(over: dict, printed: list[str]) -> None:
    assert _dose(**over) == printed
