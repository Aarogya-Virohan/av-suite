"""
Sample posture rows for the branding samples.

Each row is (param id, label, signed value, unit, direction). The paramId,
label and unit follow what app/api/v1/posture.py writes; the severity is
never typed here: it always comes from classifier.grade(), so a sample can
not show a grade the real tool would not give (RR-1, 29 Nov 2026).
"""
from app.services.posture.classifier import grade
from app.services.posture.reference_ranges import LABELS as REF_LABELS
from app.services.posture.report_builder import measurement

DEG = "°"

# (param_id, label, value, unit, direction). PT-L06 is signed: negative is
# hyperextension (the API picks the label from the sign, so does this).
SIDE_ROWS = [
    ("PT-L01", REF_LABELS["PT-L01"], 48.2, DEG, "anterior"),
    ("PT-L05", "Forward Trunk Lean", 6.8, DEG, None),
    ("PT-L06", "Knee Hyperextension", -7.0, DEG, None),
]
FRONT_ROWS = [
    ("PT-A01", "Head Lateral Tilt", 6.4, DEG, "right"),
    ("PT-A04", "Pelvic Obliquity", 2.2, DEG, None),
    ("PT-A05", "Left Knee Alignment (Hip-Knee-Ankle)", 9.6, DEG, "valgus"),
    ("PT-A06", "Right Knee Alignment (Hip-Knee-Ankle)", 5.4, DEG, "varus"),
]
BACK_ROWS = [
    ("PT-P01", "Trunk Lateral Deviation (Posterior)", 11.0, "mm", "left"),
    ("PT-P02", "Shoulder Level Asymmetry", 7.5, "mm", "left"),
]


def build(rows):
    return [measurement(p, label, v, unit, grade(p, v), side=d) for p, label, v, unit, d in rows]


def findings():
    """Same keys the API passes to generate_synthesis (graded severity only)."""
    out = {}
    for p, label, v, unit, d in SIDE_ROWS + FRONT_ROWS + BACK_ROWS:
        if p == "PT-L05" and v <= 0:
            continue
        if p == "PT-L06" and v >= 0:
            continue
        key = p
        if p in ("PT-A05", "PT-A06"):
            key = f"{p}_{'left' if label.startswith('Left') else 'right'}"
        out[key] = grade(p, v)
    return out
