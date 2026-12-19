"""A small made-up questionnaire that exists only in the tests.

The product sends PHQ-9 and GAD-7, which have one scale each, and retires
none. The engine still supports a questionnaire with several scales (with a
multiplier) and the retired mechanism, so the tests use this one to keep
that general behaviour covered: scoring, trend, aggregates, PDF, retired
schedules and shares.

Two scales:
- "alpha": items 1 and 2, raw sum x 2, 0-12. Low 0-3, Mid 4-7, High 8-12.
- "beta": items 3 and 4, raw sum, 0-6. Low 0-2, Mid 3-4, High 5-6.
High refers on either scale.
"""

from __future__ import annotations

from types import MappingProxyType

import pytest

from app.screening import registry
from app.screening.types import Band, Instrument, Item, ResponseOption, Scale

MADE_UP_ID = "tstmulti"

MADE_UP = Instrument(
    id=MADE_UP_ID,
    version="1.0.0",
    name="Test questionnaire with two scales",
    short_name="TST-2",
    instructions="Test only.",
    options=tuple(ResponseOption(v, f"Option {v}") for v in range(4)),
    items=tuple(Item(f"{MADE_UP_ID}_{n}", n, f"Test item {n}") for n in range(1, 5)),
    scales=(
        Scale(
            id="alpha",
            label="Alpha",
            item_ids=(f"{MADE_UP_ID}_1", f"{MADE_UP_ID}_2"),
            bands=(Band(0, 3, "Low", 0), Band(4, 7, "Mid", 1), Band(8, 12, "High", 2)),
            referral_min_level=2,
            multiplier=2,
            max_score=12,
        ),
        Scale(
            id="beta",
            label="Beta",
            item_ids=(f"{MADE_UP_ID}_3", f"{MADE_UP_ID}_4"),
            bands=(Band(0, 2, "Low", 0), Band(3, 4, "Mid", 1), Band(5, 6, "High", 2)),
            referral_min_level=2,
            max_score=6,
        ),
    ),
)


def answers(alpha: int, beta: int) -> dict[str, int]:
    """Responses whose raw sums on alpha and beta are the given values (0-6 each)."""
    out = {}
    for scale_items, raw in ((MADE_UP.scales[0].item_ids, alpha), (MADE_UP.scales[1].item_ids, beta)):
        for item_id in scale_items:
            out[item_id] = min(3, raw)
            raw -= out[item_id]
        assert raw == 0
    return out


@pytest.fixture
def made_up(monkeypatch):
    """Register the made-up questionnaire for one test. Not retired."""
    monkeypatch.setattr(registry, "LATEST", MappingProxyType({**registry.LATEST, MADE_UP_ID: MADE_UP}))
    monkeypatch.setattr(
        registry,
        "INSTRUMENTS",
        MappingProxyType({**registry.INSTRUMENTS, (MADE_UP_ID, MADE_UP.version): MADE_UP}),
    )
    return MADE_UP


@pytest.fixture
def made_up_retired(made_up, monkeypatch):
    """The made-up questionnaire, registered and retired."""
    monkeypatch.setattr(registry, "RETIRED", frozenset({MADE_UP_ID}))
    return made_up
