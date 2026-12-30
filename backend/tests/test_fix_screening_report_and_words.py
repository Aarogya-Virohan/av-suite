"""BT-E1: the highest score stays inside the trend chart. LIVE-D12: no document numbers in texts for staff."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import pytest

from app.screening.registry import list_sendable_instruments
from app.screening.thresholds import thresholds_for
from app.screening.trend import build_series
from app.services.psychosocial_report import trend_svg

FONT_ASCENT = 0.97  # Inter: height of a digit row above the baseline, as a share of the font size


class FakeSession:
    def __init__(self, score, day):
        self.id = None
        self.instrument_id, self.instrument_version = "gad7", "1.0"
        self.completed_at = datetime(2026, 12, 1, tzinfo=timezone.utc) + timedelta(days=day)
        self.referral_flag = True
        self.score = score


def svg_for(scores):
    from app.screening.registry import get_instrument
    from app.screening.scoring import score as run
    from app.services.psychosocial import serialise_result

    instrument = get_instrument("gad7")
    sessions = []
    for day, total in enumerate(scores):
        answers, left = {}, total
        for item in instrument.scored_items:
            answers[item.id] = min(3, left)
            left -= answers[item.id]
        s = FakeSession(total, day)
        s.instrument_version = instrument.version
        s.status = "completed"
        s.result = serialise_result(run(instrument, answers))
        sessions.append(s)
    return trend_svg(build_series(sessions)[0])


@pytest.mark.parametrize("scores", [[21], [21, 5], [5, 21], [0, 21, 20]])
def test_every_score_label_is_inside_the_chart(scores):
    svg = svg_for(scores)
    labels = re.findall(r'<text x="[\d.]+" y="([\d.]+)" font-size="6.6"[^>]*>(\d+)<', svg)
    assert [int(n) for _, n in labels] == scores
    assert all(float(y) - 6.6 * FONT_ASCENT >= 0 for y, _ in labels), labels


def test_referral_rules_carry_no_document_numbers():
    for instrument in list_sendable_instruments():
        source = thresholds_for(instrument).source
        assert "SRS" not in source and source.endswith("Referral at Moderate or above.")
