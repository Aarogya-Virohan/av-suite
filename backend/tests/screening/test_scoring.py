"""Golden-value tests for screening scoring.

Expected values are written out by hand from the published norms, never
derived from the definitions under test. Sources:
- PHQ-9: Kroenke, Spitzer & Williams, J Gen Intern Med 2001.
- GAD-7: Spitzer, Kroenke, Williams & Lowe, Arch Intern Med 2006.
"""

from __future__ import annotations

import pytest

from app.screening.registry import get_instrument, list_instruments
from app.screening.scoring import ScoringError, score
from tests.screening.made_up_instrument import MADE_UP
from tests.screening.made_up_instrument import answers as made_up_answers

PHQ9 = get_instrument("phq9")
GAD7 = get_instrument("gad7")


def answers(prefix: str, values: list[int]) -> dict[str, int]:
    return {f"{prefix}_{n}": v for n, v in enumerate(values, start=1)}


def spread(prefix: str, item_numbers: list[int], total: int) -> dict[str, int]:
    """Responses on the given items that sum to ``total`` (each item 0-3)."""
    assert 0 <= total <= 3 * len(item_numbers)
    out: dict[str, int] = {}
    remaining = total
    for n in item_numbers:
        v = min(3, remaining)
        out[f"{prefix}_{n}"] = v
        remaining -= v
    return out


# ---------------------------------------------------------------------------
# Published band tables, written independently of the definitions.
# ---------------------------------------------------------------------------
PHQ9_BANDS = [(0, 4, "None-minimal"), (5, 9, "Mild"), (10, 14, "Moderate"),
              (15, 19, "Moderately severe"), (20, 27, "Severe")]
GAD7_BANDS = [(0, 4, "None-minimal"), (5, 9, "Mild"), (10, 14, "Moderate"),
              (15, 21, "Severe")]

def expected_band(table, value):
    hits = [label for lo, hi, label in table if lo <= value <= hi]
    assert len(hits) == 1
    return hits[0]


# ---------------------------------------------------------------------------
# PHQ-9
# ---------------------------------------------------------------------------
PHQ9_GOLDEN = [
    # responses (items 1-9)            total band               referral risk
    ([0, 0, 0, 0, 0, 0, 0, 0, 0],      0,  "None-minimal",       False,  False),
    ([1, 1, 0, 1, 0, 0, 1, 0, 0],      4,  "None-minimal",       False,  False),
    ([1, 1, 1, 1, 1, 0, 0, 0, 0],      5,  "Mild",               False,  False),
    ([2, 1, 1, 1, 1, 1, 1, 1, 0],      9,  "Mild",               False,  False),
    ([2, 2, 1, 1, 1, 1, 1, 1, 0],      10, "Moderate",           True,   False),
    ([2, 2, 2, 2, 2, 2, 1, 1, 0],      14, "Moderate",           True,   False),
    ([2, 2, 2, 2, 2, 2, 2, 1, 0],      15, "Moderately severe",  True,   False),
    ([3, 3, 3, 2, 2, 2, 2, 2, 0],      19, "Moderately severe",  True,   False),
    ([3, 3, 3, 3, 2, 2, 2, 2, 0],      20, "Severe",             True,   False),
    ([3, 3, 3, 3, 3, 3, 3, 3, 3],      27, "Severe",             True,   True),
    # item 9 > 0 with a low total: risk flag forces referral (S-D-005)
    ([0, 0, 0, 0, 0, 0, 0, 0, 1],      1,  "None-minimal",       True,   True),
    ([1, 1, 1, 0, 0, 0, 0, 0, 2],      5,  "Mild",               True,   True),
]


@pytest.mark.parametrize("values,total,band,referral,risk", PHQ9_GOLDEN)
def test_phq9_golden(values, total, band, referral, risk):
    result = score(PHQ9, answers("phq9", values))
    total_scale = result.scale("total")
    assert total_scale.score == total
    assert total_scale.band_label == band
    assert result.referral_flag is referral
    assert result.risk_item_flag is risk


@pytest.mark.parametrize("total", range(0, 28))
def test_phq9_every_total_maps_to_published_band(total):
    # item 9 kept at 0 so the risk rule does not interfere
    responses = spread("phq9", [1, 2, 3, 4, 5, 6, 7, 8], min(total, 24))
    if total > 24:
        responses["phq9_9"] = total - 24
    else:
        responses["phq9_9"] = 0
    result = score(PHQ9, responses).scale("total")
    assert result.score == total
    assert result.band_label == expected_band(PHQ9_BANDS, total)
    assert result.referral is (total >= 10)


def test_phq9_difficulty_item_is_recorded_but_not_scored():
    base = answers("phq9", [1] * 9)
    with_difficulty = {**base, "phq9_difficulty": 3}
    assert score(PHQ9, base).scale("total").score == 9
    assert score(PHQ9, with_difficulty).scale("total").score == 9


# ---------------------------------------------------------------------------
# GAD-7
# ---------------------------------------------------------------------------
GAD7_GOLDEN = [
    ([0, 0, 0, 0, 0, 0, 0],   0,  "None-minimal",  False),
    ([1, 1, 1, 1, 0, 0, 0],   4,  "None-minimal",  False),
    ([1, 1, 1, 1, 1, 0, 0],   5,  "Mild",          False),
    ([2, 2, 1, 1, 1, 1, 1],   9,  "Mild",          False),
    ([2, 2, 2, 1, 1, 1, 1],   10, "Moderate",      True),
    ([2, 2, 2, 2, 2, 2, 2],   14, "Moderate",      True),
    ([3, 2, 2, 2, 2, 2, 2],   15, "Severe",        True),
    ([3, 3, 3, 3, 3, 3, 3],   21, "Severe",        True),
]


@pytest.mark.parametrize("values,total,band,referral", GAD7_GOLDEN)
def test_gad7_golden(values, total, band, referral):
    result = score(GAD7, answers("gad7", values))
    assert result.scale("total").score == total
    assert result.scale("total").band_label == band
    assert result.referral_flag is referral
    assert result.risk_item_flag is False


@pytest.mark.parametrize("total", range(0, 22))
def test_gad7_every_total_maps_to_published_band(total):
    result = score(GAD7, spread("gad7", list(range(1, 8)), total)).scale("total")
    assert result.score == total
    assert result.band_label == expected_band(GAD7_BANDS, total)
    assert result.referral is (total >= 10)


# ---------------------------------------------------------------------------
# Several scales (made-up questionnaire, tests only)
# ---------------------------------------------------------------------------
MULTI_GOLDEN = [
    # raw sums (alpha, beta)  scores (alpha x2, beta)  bands            referral
    ((0, 0), (0, 0), ("Low", "Low"), False),
    ((2, 3), (4, 3), ("Mid", "Mid"), False),
    ((4, 0), (8, 0), ("High", "Low"), True),
    ((0, 5), (0, 5), ("Low", "High"), True),
    ((6, 6), (12, 6), ("High", "High"), True),
]


@pytest.mark.parametrize("raw,scored,bands,referral", MULTI_GOLDEN)
def test_several_scales_score_separately_and_any_scale_refers(raw, scored, bands, referral):
    result = score(MADE_UP, made_up_answers(*raw))
    assert [s.scale_id for s in result.scales] == ["alpha", "beta"]
    for idx, scale_id in enumerate(("alpha", "beta")):
        scale = result.scale(scale_id)
        assert scale.raw_sum == raw[idx]
        assert scale.score == scored[idx]
        assert scale.band_label == bands[idx]
        assert scale.referral is (bands[idx] == "High")
    assert result.referral_flag is referral
    assert result.risk_item_flag is False
    assert len(result.reasons) == sum(b == "High" for b in bands)


# ---------------------------------------------------------------------------
# Validation and definition integrity
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "responses,message",
    [
        (answers("phq9", [0] * 8), "Missing"),
        ({**answers("phq9", [0] * 9), "phq9_99": 0}, "Unknown"),
        (answers("phq9", [0] * 8 + [4]), "not a valid option"),
        (answers("phq9", [0] * 8 + [-1]), "not a valid option"),
        (answers("phq9", [0] * 8 + [True]), "integer"),
        ({**answers("phq9", [0] * 9), "phq9_difficulty": 7}, "not a valid option"),
    ],
)
def test_invalid_responses_are_rejected(responses, message):
    with pytest.raises(ScoringError, match=message):
        score(PHQ9, responses)


@pytest.mark.parametrize("instrument", [*list_instruments(), MADE_UP], ids=lambda i: i.id)
def test_bands_cover_full_range_without_gaps_or_overlap(instrument):
    for scale in instrument.scales:
        bands = sorted(scale.bands, key=lambda b: b.min_score)
        assert bands[0].min_score == 0
        for prev, nxt in zip(bands, bands[1:]):
            assert prev.max_score is not None
            assert nxt.min_score == prev.max_score + 1
        assert [b.level for b in bands] == list(range(len(bands)))
        max_possible = 3 * len(scale.item_ids) * scale.multiplier
        assert scale.max_score == max_possible
        last = bands[-1]
        assert last.max_score is None or last.max_score == max_possible


def test_item_counts_match_published_instruments():
    assert len(PHQ9.scored_items) == 9
    assert len(GAD7.scored_items) == 7
    for instrument in list_instruments():
        assert [i.number for i in instrument.items] == list(
            range(1, len(instrument.items) + 1)
        )


def test_published_response_options():
    labels = [o.label for o in PHQ9.options]
    assert labels == ["Not at all", "Several days", "More than half the days",
                      "Nearly every day"]
    assert GAD7.options == PHQ9.options


def test_unknown_instrument_and_version():
    with pytest.raises(KeyError):
        get_instrument("nope")
    with pytest.raises(KeyError):
        get_instrument("phq9", "9.9.9")
    assert get_instrument("phq9", "1.0.0") is PHQ9
