"""RR-1: the branding sample script must never invent a grade or a row name."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1] / "scripts" / "branding_samples"
sys.path.insert(0, str(HERE))

import posture_rows as pr  # noqa: E402

from app.api.v1.posture import P01_LABEL, P02_LABEL  # noqa: E402
from app.services.posture import report_builder as rb  # noqa: E402
from app.services.posture.classifier import grade  # noqa: E402


def _report():
    v = lambda rows: rb.build_side_view_result(pr.build(rows), "data:image/png;base64,AA==", 0.9, "camera")
    return rb.build_report_response(
        {"name": "X", "age": 40, "gender": "Male", "heightCm": 170, "caseRef": "X-1", "assessmentDate": "2026-11-26", "clinician": "T"},
        v(pr.SIDE_ROWS), v(pr.FRONT_ROWS), v(pr.BACK_ROWS), {},
    )


def _all_rows(report):
    out = []
    for view in ("side", "front", "back"):
        out += report["views"][view]["measurements"]
    return out


def test_sample_severities_equal_grade():
    rows = pr.SIDE_ROWS + pr.FRONT_ROWS + pr.BACK_ROWS
    built = _all_rows(_report())
    assert len(built) == len(rows)
    for (pid, _label, value, _unit, _d), m in zip(rows, built):
        assert m["paramId"] == pid
        assert m["severity"] == grade(pid, value), pid


def test_sample_row_names_match_the_tool():
    by_id = {r[0]: r for r in pr.SIDE_ROWS + pr.FRONT_ROWS + pr.BACK_ROWS}
    assert by_id["PT-L05"][1] == "Forward Trunk Lean"
    assert by_id["PT-L06"][1] == "Knee Hyperextension" and by_id["PT-L06"][2] < 0
    assert by_id["PT-P01"][1] == P01_LABEL and by_id["PT-P01"][3] == "mm"
    assert by_id["PT-P02"][1] == P02_LABEL and by_id["PT-P02"][3] == "mm"


def test_sample_findings_follow_the_api_rules():
    f = pr.findings()
    assert f["PT-L05"] == grade("PT-L05", 6.8)
    assert f["PT-L06"] == grade("PT-L06", -7.0)
    assert f["PT-A05_left"] == grade("PT-A05", 9.6)
    assert f["PT-A06_right"] == grade("PT-A06", 5.4)
