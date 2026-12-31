from fastapi import APIRouter, Depends, HTTPException
from fastapi import Request
from fastapi import File
from fastapi import Form
from fastapi import UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import asyncio
import base64
import copy
import hashlib
import logging
import re
import uuid

import cv2
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from types import SimpleNamespace

from mediapipe.framework.formats import landmark_pb2

from app.core.database import get_db
from app.core.dependencies import PermissionContextDep, require_capability
from app.core.upload_limits import payload_too_large, reject_oversized_request
from app.models.patient import Patient
from app.services import posture_report_store as store
from app.services.clinic_brand import display_doctor_name
from app.services.download_names import document_disposition
from app.services.usage_events import record_usage
from app.services.posture.decoder import decode_image_bytes
from app.services.posture.schemas import Landmark
from app.services.posture.review import (
    InvalidDetectionToken,
    ReviewRejected,
    apply_review,
    make_detection_token,
    point_name,
    read_detection_token,
    review_indices,
    rows_to_landmarks,
)

from app.services.posture.detector import (
    detect_pose_full,
    check_visibility,
    check_limb_order,
    detect_iris_centres,
    get_image_dimensions,
)
from app.services.posture.exceptions import (
    ImplausibleLandmarkError,
    InsufficientVisibilityError,
)
from app.services.posture.pdf_service import generate_posture_pdf
from app.services.posture.clinic_letterhead import clinic_letterhead, web_branding
from app.services.posture.reference_ranges import LABELS as REF_LABELS
from app.services.posture.level import (
    rotate_display_image,
    rotate_landmarks,
    rotate_pixel_pair,
    validate_correction,
)

from app.services.posture.calculator import (
    calc_cva,
    cva_head_position,
    to_geometric_space,
    calc_forward_trunk_lean,
    get_lateral_side,
    calc_head_tilt_eye_line,
    head_tilt_eye_side,
    pelvic_obliquity_side,
    posterior_shoulder_higher_side,
    ear_asymmetry_side,
    trunk_shift_side,
    calc_pelvic_obliquity,
    calc_knee_frontal_deviation,
    calc_knee_hyperextension,
    estimate_pixels_per_cm,
    calc_ear_level_asymmetry_mm,
    calc_trunk_lateral_deviation_mm,
    calc_scapular_height_asymmetry_mm,
    calc_detection_confidence,
    NOSE,
    LEFT_EAR,
    RIGHT_EAR,
    LEFT_SHOULDER,
    RIGHT_SHOULDER,
    LEFT_ELBOW,
    RIGHT_ELBOW,
    LEFT_WRIST,
    RIGHT_WRIST,
    LEFT_HIP,
    RIGHT_HIP,
    LEFT_KNEE,
    RIGHT_KNEE,
    LEFT_ANKLE,
    RIGHT_ANKLE,
)

from app.services.posture.classifier import grade

from app.services.posture.annotator import annotate_pose

from app.services.posture.synthesizer import generate_synthesis


from app.services.posture.report_builder import (
    build_side_view_result,
    build_report_response,
    measurement,
)


# PT-L06 returns a signed value: negative is hyperextension, positive is a
# flexed knee. The row label was fixed text reading "Knee Hyperextension",
# so a flexed knee printed under a hyperextension heading and the sample
# report's 5.25 degrees was flexion described as its opposite. The label
# now follows the sign. Since 11 October 2026 both sides grade, see the
# PT-L06 entry in classifier.py.
KNEE_SAGITTAL_LABEL = "Knee Sagittal Alignment"

# PT-L05 is signed since 18 Sept: positive is forward, negative is
# backward. The row label previously said "Forward Trunk Lean"
# unconditionally, so a backward lean would have printed under a name
# that says the opposite of what was measured.
def _trunk_lean_label(value: float) -> str:
    if value < 0:
        return "Backward Trunk Lean"
    if value > 0:
        return "Forward Trunk Lean"
    return "Trunk Lean"


def _knee_sagittal_label(value: float) -> str:
    if value < 0:
        return "Knee Hyperextension"
    if value > 0:
        return "Knee Flexion"
    return KNEE_SAGITTAL_LABEL


# PT-P01 measures the horizontal offset between the shoulder midpoint and
# the hip midpoint. No spinal landmark is involved, because MediaPipe
# returns none, so the row cannot carry the word scoliosis on a clinic
# report above a physiotherapist signature line. Renamed 18 Sept. An
# earlier rename was reverted at 6ac72e4; this one is deliberate.
P01_LABEL = "Trunk Lateral Deviation (Posterior)"

# PT-P02 measures the two shoulder landmarks, not the scapulae.
P02_LABEL = "Shoulder Level Asymmetry"


def _rearfoot_label(value: float, side_label: str) -> str:
    """
    PT-P03 is signed, so the row name follows the direction.

    Unused since PT-P03 was withdrawn from the report on 1 October 2026.
    Kept with the calculation it labels.
    """

    if value < 0:
        return f"Rearfoot Varus ({side_label})"
    if value > 0:
        return f"Rearfoot Valgus ({side_label})"
    return f"Rearfoot Alignment ({side_label})"


# Mounted under /api/v1/posture in app/api/v1/router.py. Every endpoint runs
# an analysis or renders its report, so each needs posture.create (which also
# checks the clinic has the posture-tool product enabled).
router = APIRouter()
IST = ZoneInfo("Asia/Kolkata")
_CAN_RUN = [Depends(require_capability("posture.create"))]
# LIVE-A1: a route that lists or names patients also needs Patients access.
_CAN_SEE_PATIENTS = [*_CAN_RUN, Depends(require_capability("patients.view"))]
POSTURE_PRODUCT_KEY = "posture-tool"



@dataclass
class DetectedView:
    """One photograph after detection, before any measurement."""

    landmarks: list[Landmark]
    width_px: int
    height_px: int
    image_bytes: bytes
    # Pupil centres in pixels, image-left first. Front view only; None when
    # Face Mesh found no face, which PT-A01 reports as insufficient data.
    iris: tuple[tuple[float, float], tuple[float, float]] | None = None
    # Set only when the points were reviewed: the model's own points, so the
    # landmark visibility figure stays the model's confidence and is not
    # raised by the review.
    model_landmarks: list[Landmark] | None = None
    # Display image height over the original's. The reviewed path annotates a
    # small display copy, so the reference grid's scale must follow it.
    display_scale: float = 1.0


def _scaled(pixels_per_cm: float | None, view: "DetectedView") -> float | None:
    return None if pixels_per_cm is None else pixels_per_cm * view.display_scale


def _detect_view(name: str, image_bytes: bytes, with_iris: bool = False) -> DetectedView:
    try:
        landmarks, _results = detect_pose_full(image_bytes)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=f"{name} image: pose detection failed: {str(e)}")

    width_px, height_px = get_image_dimensions(image_bytes)

    iris = None
    if with_iris:
        try:
            iris = detect_iris_centres(image_bytes, landmarks)
        except InsufficientVisibilityError:
            iris = None

    return DetectedView(landmarks, width_px, height_px, image_bytes, iris)


def _results_from_landmarks(landmarks: list[Landmark]):
    """
    A stand-in for MediaPipe's results object, built from our own points,
    so the annotator draws whatever points it is given rather than only
    what the model returned.
    """

    proto = landmark_pb2.NormalizedLandmarkList()
    for lm in landmarks:
        proto.landmark.add(x=lm.x, y=lm.y, z=lm.z, visibility=lm.visibility)

    return SimpleNamespace(pose_landmarks=proto)


def _annotate_or_blank(
    image_bytes: bytes,
    pose_results,
    landmarks=None,
    pixels_per_cm: float | None = None,
    view: str = "front",
    lateral_side: str | None = None,
) -> str:
    try:
        annotated_bytes = annotate_pose(
            image_bytes,
            pose_results,
            landmarks=landmarks,
            pixels_per_cm=pixels_per_cm,
            view=view,
            lateral_side=lateral_side,
        )
        return "data:image/jpeg;base64," + base64.b64encode(annotated_bytes).decode("utf-8")
    except ValueError:
        return ""


# The one-shot POST /analyze, which detected, measured and reported in a
# single call with no clinician in between, was removed on 10 October 2026.
# The founders ruled that no report is generated until the landmarks are
# confirmed (Q6); /detect then /report replaces it.

# Typed into an optional field to mean "nothing", these printed on reports as
# "Assessing physiotherapist: Na" (13 and 27 October 2026). Treated as empty.
_PLACEHOLDERS = {"na", "n/a", "n.a.", "nil", "none", "-", "--", "null", "not applicable"}


def blank_if_placeholder(value: str | None) -> str:
    v = (value or "").strip()
    return "" if v.lower() in _PLACEHOLDERS else v


def report_filename(case_ref: str, now: datetime, unique: str) -> str:
    """
    File name for a saved report.

    Until 11 October 2026 the file was "<case_ref>.json". Two reports with
    the same case reference overwrote each other without a trace, and the
    case reference, typed by the user, went into the path unchecked, so a
    value containing "../" could write outside data/reports. Now only
    letters, digits, "-" and "_" survive from the case reference, it is
    capped at 60 characters, and a UTC timestamp and a random suffix make
    every file unique.
    """

    safe = re.sub(r"[^A-Za-z0-9_-]", "_", case_ref or "").strip("_")[:60] or "report"
    return f"{safe}_{now.strftime('%Y%m%dT%H%M%SZ')}_{unique}.json"


def _report_from_points(
    *,
    side: "DetectedView",
    front: "DetectedView",
    back: "DetectedView",
    patient_name: str,
    age: int,
    gender: str,
    case_ref: str,
    patient_height_cm: float,
    clinician_name: str,
    front_source: str,
    side_source: str,
    back_source: str,
    landmark_review: dict | None = None,
    patient_id: str = "",
) -> dict:
    """
    Everything after detection: measurements, grades, synthesis, report.

    Takes landmarks that have already been detected, so the same code can
    run on the model's points or on points a clinician has reviewed. Split
    out of the former one-shot route on 10 October 2026 with no change in behaviour,
    verified by byte-identical reports on all seven test subjects.
    """

    findings: dict[str, str] = {}

    # =========================================================================
    # SIDE (LATERAL) PLANE
    # =========================================================================

    side_landmarks = side.landmarks
    side_results = _results_from_landmarks(side_landmarks)

    lateral_side = get_lateral_side(side_landmarks)

    side_width_px, side_height_px = side.width_px, side.height_px
    side_geo = to_geometric_space(side_landmarks, side_width_px, side_height_px)

    ear_idx = LEFT_EAR if lateral_side == "left" else RIGHT_EAR
    shoulder_idx_lat = LEFT_SHOULDER if lateral_side == "left" else RIGHT_SHOULDER
    hip_idx_lat = LEFT_HIP if lateral_side == "left" else RIGHT_HIP

    side_measurements = []

    # PT-L01 — Forward Head (CVA)
    try:
        check_visibility(side_landmarks, [NOSE, ear_idx, shoulder_idx_lat])

        cva = calc_cva(side_geo, side=lateral_side)
        severity = grade("PT-L01", cva)
        findings["PT-L01"] = severity

        head_position = cva_head_position(side_geo, side=lateral_side)

        side_measurements.append(
            measurement(
                "PT-L01",
                REF_LABELS["PT-L01"],
                cva,
                "\u00b0",
                severity,
                side=head_position if head_position != "neutral" else None,
            )
        )

    except InsufficientVisibilityError:
        side_measurements.append(
            measurement("PT-L01", REF_LABELS["PT-L01"], None, "\u00b0", "insufficient_data")
        )

    # PT-L05 — Forward Trunk Lean
    try:
        check_visibility(side_landmarks, [NOSE, shoulder_idx_lat, hip_idx_lat])

        trunk_lean = calc_forward_trunk_lean(side_geo, side=lateral_side)
        severity = grade("PT-L05", trunk_lean)
        # The synthesis entry for PT-L05 was written for a forward lean
        # (hip flexors likely hypertonic). A backward lean grades on the
        # same bands but must not pull in that mapping, so it is not passed
        # to the synthesis. No backward-lean muscle mapping exists
        # (decisions.md, 11 October 2026, reply 1b).
        if trunk_lean > 0:
            findings["PT-L05"] = severity

        side_measurements.append(
            measurement(
                "PT-L05",
                _trunk_lean_label(trunk_lean),
                trunk_lean,
                "\u00b0",
                severity,
            )
        )

    except InsufficientVisibilityError:
        side_measurements.append(
            measurement("PT-L05", "Forward Trunk Lean", None, "\u00b0", "insufficient_data")
        )

    # PT-L06 — Knee Hyperextension (Genu Recurvatum)

    knee_idx_lat = LEFT_KNEE if lateral_side == "left" else RIGHT_KNEE
    ankle_idx_lat = LEFT_ANKLE if lateral_side == "left" else RIGHT_ANKLE

    try:
        check_visibility(
            side_landmarks,
            [hip_idx_lat, knee_idx_lat, ankle_idx_lat, ear_idx, shoulder_idx_lat],
        )
        check_limb_order(side_landmarks, hip_idx_lat, knee_idx_lat, ankle_idx_lat)

        knee_sagittal = calc_knee_hyperextension(side_geo, side=lateral_side)
        severity = grade("PT-L06", knee_sagittal)
        # Since 11 October 2026 a bent knee grades too (founders, 5a). The
        # synthesis entry for PT-L06 is a hyperextension mapping, so only a
        # hyperextended knee is passed to it; a flexed knee shows its grade
        # in the row but adds no muscles. No flexion muscle mapping exists
        # (decisions.md, 11 October 2026, reply 1b).
        if knee_sagittal < 0:
            findings["PT-L06"] = severity

        side_measurements.append(
            measurement(
                "PT-L06",
                _knee_sagittal_label(knee_sagittal),
                knee_sagittal,
                "\u00b0",
                severity,
            )
        )

    except (InsufficientVisibilityError, ImplausibleLandmarkError):
        # Implausible geometry reports the same way as a missing
        # landmark, because to the clinician both mean the same thing:
        # this was not measured. A 156 degree knee flexion printed as
        # NONE is worse than a blank row.
        side_measurements.append(
            measurement(
                "PT-L06", KNEE_SAGITTAL_LABEL, None, "\u00b0", "insufficient_data"
            )
        )

    # Calibration is not otherwise needed on the sagittal view, since it
    # produces no millimetre parameter. It is computed here only to scale
    # the reference grid, and a failure degrades to no grid, not an error.
    try:
        side_pixels_per_cm = estimate_pixels_per_cm(
            side_landmarks, side_height_px, patient_height_cm
        )
    except InsufficientVisibilityError:
        side_pixels_per_cm = None

    side_photo_url = _annotate_or_blank(
        side.image_bytes,
        side_results,
        landmarks=side_landmarks,
        pixels_per_cm=_scaled(side_pixels_per_cm, side),
        view="side",
        lateral_side=lateral_side,
    )

    side_view = build_side_view_result(
        measurements=side_measurements,
        photo_url=side_photo_url,
        accuracy=calc_detection_confidence(side.model_landmarks or side_landmarks),
        capture_source=side_source,
    )

    # =========================================================================
    # FRONT (ANTERIOR) PLANE
    # =========================================================================

    front_landmarks = front.landmarks
    front_results = _results_from_landmarks(front_landmarks)

    front_measurements = []

    front_width_px, front_height_px = front.width_px, front.height_px
    front_geo = to_geometric_space(front_landmarks, front_width_px, front_height_px)

    # PT-A01 — Head Lateral Tilt. Since 10 October 2026 the pupillary line
    # against the horizontal, per the founders' view mapping, from Face Mesh
    # iris centres. Until then it was the nose to mid-shoulder line against
    # the vertical, which is a head shift, not a tilt; calc_head_lateral_tilt
    # is left in calculator.py with nothing calling it.
    try:
        if front.iris is None:
            raise InsufficientVisibilityError("Face not found for iris landmarks")
        image_left_eye, image_right_eye = front.iris

        head_tilt = calc_head_tilt_eye_line(image_left_eye, image_right_eye)
        severity = grade("PT-A01", head_tilt)
        findings["PT-A01"] = severity

        front_measurements.append(
            measurement(
                "PT-A01",
                "Head Lateral Tilt",
                head_tilt,
                "\u00b0",
                severity,
                side=head_tilt_eye_side(image_left_eye, image_right_eye),
            )
        )

    except InsufficientVisibilityError:
        front_measurements.append(
            measurement("PT-A01", "Head Lateral Tilt", None, "\u00b0", "insufficient_data")
        )

    # PT-A04 — Pelvic Obliquity
    try:
        check_visibility(front_landmarks, [LEFT_HIP, RIGHT_HIP])

        obliquity = calc_pelvic_obliquity(front_geo)
        severity = grade("PT-A04", obliquity)
        findings["PT-A04"] = severity

        front_measurements.append(
            measurement(
                "PT-A04",
                "Pelvic Obliquity",
                obliquity,
                "\u00b0",
                severity,
                side=pelvic_obliquity_side(front_landmarks),
            )
        )

    except InsufficientVisibilityError:
        front_measurements.append(
            measurement("PT-A04", "Pelvic Obliquity", None, "\u00b0", "insufficient_data")
        )

    # PT-A05 / PT-A06 — Knee Alignment (Hip-Knee-Ankle), bilateral.
    #
    # Founders, 11 October 2026 (answer 2a): the row is named for what is
    # measured, the hip-knee-ankle line, and never "Knee Valgus" or "Knee
    # Varus", which a physiotherapist reads as the Q-angle. The direction is
    # printed underneath as knock-knee or bow-leg, through the same sideLabel
    # mechanism the other rows use, so it is hidden at NORMAL like theirs.
    # The two parameter ids stay because the synthesis maps them to
    # different muscles; their bands are identical since the same date.

    direction_param = {
        "valgus": "PT-A05",
        "varus": "PT-A06",
        "neutral": "PT-A06",
    }

    for side_label, hip_i, knee_i, ankle_i in [
        ("Left", LEFT_HIP, LEFT_KNEE, LEFT_ANKLE),
        ("Right", RIGHT_HIP, RIGHT_KNEE, RIGHT_ANKLE),
    ]:
        try:
            check_visibility(front_landmarks, [hip_i, knee_i, ankle_i])
            check_limb_order(front_landmarks, hip_i, knee_i, ankle_i)

            side_key = "left" if side_label == "Left" else "right"
            deviation, direction = calc_knee_frontal_deviation(front_geo, side_key)

            param_id = direction_param[direction]
            severity = grade(param_id, deviation, gender=gender)
            findings[f"{param_id}_{side_key}"] = severity

            front_measurements.append(
                measurement(
                    param_id,
                    f"{side_label} Knee Alignment (Hip-Knee-Ankle)",
                    deviation,
                    "\u00b0",
                    severity,
                    side=None if direction == "neutral" else direction,
                )
            )

        except (InsufficientVisibilityError, ImplausibleLandmarkError):
            front_measurements.append(
                measurement(
                    "PT-A05",
                    f"{side_label} Knee Alignment (Hip-Knee-Ankle)",
                    None,
                    "\u00b0",
                    "insufficient_data",
                )
            )

    # PT-A08 — Elbow Carrying Angle. Withdrawn from the report on
    # 2 October 2026. The carrying angle is defined with the elbow fully
    # extended and the forearm fully supinated, which a standing posture
    # photograph does not reproduce, and no published study measures how
    # far the surface angle shifts between that position and a hanging
    # arm. The calculation and its bands are left in place; nothing calls
    # them. Removing this also retires the hardcoded varus-is-severe rule
    # and its discontinuity at -1.5 degrees, which used to live here.
    # See docs/known_limitations.md for the evidence.

    # PT-A02 (shoulder level) and PT-A03 (trunk lateral shift) left the front
    # view on 10 October 2026: the founders ruled one metric, one view, and
    # assigned both quantities to the posterior view, where PT-P02 and PT-P01
    # measure them with the same calculation. Calculations and bands are left
    # in place; nothing calls them. See docs/decisions.md, 10 October.

    # Calibration rests on NOSE and both ANKLEs. If those are not visible we
    # get no scale factor, and the millimetre parameters below cannot be
    # computed -- but the angle parameters do not depend on it and must keep
    # working, so this is caught here rather than failing the whole request.
    # The reason is carried forward so the report can say which it was.
    try:
        pixels_per_cm = estimate_pixels_per_cm(front_landmarks, front_height_px, patient_height_cm)
        calibration_status = "not_available"
    except InsufficientVisibilityError:
        pixels_per_cm = None
        calibration_status = "insufficient_data"

    # PT-A10 — Ear Level Asymmetry. Withdrawn from the report on
    # 11 October 2026, founders' answer 3a. Pose ear landmarks land on the
    # cheeks or under hair on front photographs (seen live on 10 and
    # 11 October), and the quantity is the head roll PT-A01 already measures
    # from the pupils. calc_ear_level_asymmetry_mm and the bands are left in
    # place; nothing calls them. The calibration above stays: the annotated
    # front image still draws its reference grid from it.

    # PT-A03 — Trunk Lateral Shift. Moved to the posterior view on
    # 10 October 2026, see the PT-A02 comment above; PT-P01 reports it.

    front_photo_url = _annotate_or_blank(
        front.image_bytes,
        front_results,
        landmarks=front_landmarks,
        pixels_per_cm=_scaled(pixels_per_cm, front),
        view="front",
    )

    front_view = build_side_view_result(
        measurements=front_measurements,
        photo_url=front_photo_url,
        accuracy=calc_detection_confidence(front.model_landmarks or front_landmarks),
        capture_source=front_source,
    )

    # =========================================================================
    # BACK (POSTERIOR) PLANE
    # =========================================================================

    back_landmarks = back.landmarks
    back_results = _results_from_landmarks(back_landmarks)

    back_measurements = []

    back_width_px, back_height_px = back.width_px, back.height_px
    back_geo = to_geometric_space(back_landmarks, back_width_px, back_height_px)

    try:
        back_pixels_per_cm = estimate_pixels_per_cm(back_landmarks, back_height_px, patient_height_cm)
        back_calibration_status = "not_available"
    except InsufficientVisibilityError:
        back_pixels_per_cm = None
        back_calibration_status = "insufficient_data"

    # PT-P01 — Trunk Lateral Deviation (Posterior)
    try:
        check_visibility(back_landmarks, [LEFT_SHOULDER, RIGHT_SHOULDER, LEFT_HIP, RIGHT_HIP])

        if back_pixels_per_cm is None:
            back_measurements.append(
                measurement("PT-P01", P01_LABEL, None, "mm", back_calibration_status)
            )
        else:
            trunk_dev = calc_trunk_lateral_deviation_mm(back_landmarks, back_width_px, back_pixels_per_cm)
            severity = grade("PT-P01", trunk_dev)
            findings["PT-P01"] = severity

            back_measurements.append(
                measurement(
                    "PT-P01",
                    P01_LABEL,
                    trunk_dev,
                    "mm",
                    severity,
                    side=trunk_shift_side(back_landmarks, "posterior"),
                )
            )

    except InsufficientVisibilityError:
        back_measurements.append(
            measurement("PT-P01", P01_LABEL, None, "mm", "insufficient_data")
        )

    # PT-P02 — Shoulder Level Asymmetry. Renamed from "Scapular Height
    # Asymmetry" on 10 October 2026: it measures the shoulder landmarks, the
    # same calculation PT-A02 used, and no scapular landmark exists. Since
    # 10 October it is the only shoulder level row on the report. The higher
    # side is read from image position, not from MediaPipe's left/right
    # labels, which were found reversed on one of seven back photographs.
    try:
        check_visibility(back_landmarks, [LEFT_SHOULDER, RIGHT_SHOULDER])

        if back_pixels_per_cm is None:
            back_measurements.append(
                measurement("PT-P02", P02_LABEL, None, "mm", back_calibration_status)
            )
        else:
            scapular = calc_scapular_height_asymmetry_mm(back_landmarks, back_height_px, back_pixels_per_cm)
            severity = grade("PT-P02", scapular)
            findings["PT-P02"] = severity

            back_measurements.append(
                measurement(
                    "PT-P02",
                    P02_LABEL,
                    scapular,
                    "mm",
                    severity,
                    side=posterior_shoulder_higher_side(back_landmarks),
                )
            )

    except InsufficientVisibilityError:
        back_measurements.append(
            measurement("PT-P02", P02_LABEL, None, "mm", "insufficient_data")
        )

    # PT-P03 — Rearfoot / calcaneal alignment. Withdrawn from the report
    # on 1 October 2026 after testing against real photographs. The
    # calculation and its bands are left in place; nothing calls them.
    # See docs/known_limitations.md for the evidence.

    # PT-P04 — Pelvic Rotation. Withdrawn from the report on 2 October
    # 2026. With the shoulder line level it returns exactly PT-A04,
    # verified on all seven test subjects; when the shoulders are not
    # level it adds shoulder tilt into a pelvic row. The calculation and
    # its bands are left in place; nothing calls them.
    # See docs/known_limitations.md for the evidence.

    # PT-P05 — Bilateral Toe Angle Asymmetry. Withdrawn from the report
    # on 1 October 2026. The foot-index landmark it rests on is not
    # observed from behind; on seven subjects the ankle-to-toe distance
    # measured 18 to 133 pixels on the back view against 304 to 395 on
    # the front. See docs/known_limitations.md.

    back_photo_url = _annotate_or_blank(
        back.image_bytes,
        back_results,
        landmarks=back_landmarks,
        pixels_per_cm=_scaled(back_pixels_per_cm, back),
        view="back",
    )

    back_view = build_side_view_result(
        measurements=back_measurements,
        photo_url=back_photo_url,
        accuracy=calc_detection_confidence(back.model_landmarks or back_landmarks),
        capture_source=back_source,
    )

    # ---------------------------------
    # Clinical Synthesis
    # ---------------------------------

    synthesis = generate_synthesis(findings)

    # Global Stability Index removed from the report on 10 October 2026 by the founders (Q5): a single
    # score masks a localised finding behind an average, and its weights were
    # never sourced. calculate_global_index stays in scoring.py with nothing
    # calling it. The founders' replacement, a regional profile, is not built
    # yet. See docs/decisions.md, 10 October.

    # ---------------------------------
    # Patient
    # ---------------------------------

    patient = {
        "name": patient_name,
        "age": age,
        "gender": gender,
        "caseRef": case_ref,
        # The CRM patient behind the report (POS-2); empty only for callers
        # that build a report without one.
        **({"patientId": patient_id} if patient_id else {}),
        # IST, not the server's date (17 November 2026): Railway runs in UTC,
        # so a report made between 00:00 and 05:30 IST printed the previous
        # day, and the report ID below carried the same wrong date. Same rule
        # as D-017.
        "assessmentDate": datetime.now(IST).date().isoformat(),
        "clinician": clinician_name,
        # Printed in the patient box since 13 October 2026. It was already
        # required at intake (it sets the millimetre scale) but not kept.
        "heightCm": patient_height_cm,
    }

    # ---------------------------------
    # Final Report
    # ---------------------------------

    report = build_report_response(
        patient=patient,
        side_view=side_view,
        front_view=front_view,
        back_view=back_view,
        synthesis=synthesis,
    )

    # Attached before the report is saved, so the saved copy carries it.
    if landmark_review is not None:
        report["landmarkReview"] = landmark_review

    # A printed identifier (11 October 2026), so a paper report can be traced
    # back to its saved copy (posture_sessions.report_id since 23 Nov 2026).
    suffix = uuid.uuid4().hex[:8]
    # The date part is the assessment date printed on the report (local
    # date), not the UTC date of the file: after 18:30 IST the two differ,
    # and a report reading "Assessed 12 Oct" with ID "PT-20261011-..." looks
    # like an error.
    report["reportId"] = f"PT-{patient['assessmentDate'].replace('-', '')}-{suffix.upper()}"

    # Not written to disk any more (23 Nov 2026, POS-2): Railway wipes the
    # container disk on every deploy. POST /report saves the report in
    # posture_sessions; files already under data/reports are left alone.

    return report


# =============================================================================
# LANDMARK REVIEW, STEP ONE: DETECT
# =============================================================================
# Founders' Q6, 10 October 2026: the clinician checks and corrects the points
# before any report exists. This endpoint runs detection only and returns the
# points to review, with a signed token carrying the model's own points.
# Nothing is measured or graded here, and no photograph is kept: the browser
# already holds the photographs and draws the points on them.


# The review screen shows this copy, not the browser's own decode of the
# upload: it is exactly the orientation that was measured (EXIF applied
# server-side), and it works for HEIC, which Chrome cannot display. The
# same bytes come back to /report for the annotated image.
DISPLAY_HEIGHT_PX = 1600


def _display_jpeg(image_bytes: bytes) -> bytes:
    image = decode_image_bytes(image_bytes)
    h, w = image.shape[:2]
    if h > DISPLAY_HEIGHT_PX:
        image = cv2.resize(
            image, (round(w * DISPLAY_HEIGHT_PX / h), DISPLAY_HEIGHT_PX), interpolation=cv2.INTER_AREA
        )
    ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise HTTPException(status_code=500, detail="Display image could not be encoded.")
    return buf.tobytes()


def _review_view_payload(view: str, detected: "DetectedView", lateral_side: str | None) -> dict:
    points = [
        {
            "index": i,
            "name": point_name(view, i),
            "x": detected.landmarks[i].x,
            "y": detected.landmarks[i].y,
            "visibility": detected.landmarks[i].visibility,
        }
        for i in review_indices(view, lateral_side)
    ]

    payload = {
        "widthPx": detected.width_px,
        "heightPx": detected.height_px,
        "displayImage": "data:image/jpeg;base64,"
        + base64.b64encode(_display_jpeg(detected.image_bytes)).decode("ascii"),
        "points": points,
    }

    if view == "side":
        payload["lateralSide"] = lateral_side

    if view == "front":
        # Normalised like the pose points, image-left pupil first.
        payload["iris"] = (
            [
                {"name": name, "x": x / detected.width_px, "y": y / detected.height_px}
                for name, (x, y) in zip(
                    ("Pupil, image left", "Pupil, image right"), detected.iris
                )
            ]
            if detected.iris
            else None
        )

    return payload


def _detect_all(side_bytes: bytes, front_bytes: bytes, back_bytes: bytes) -> dict:
    """
    Everything /detect does after the files are read: three pose detections,
    the iris search, the signed token and the display copies. CPU-bound
    (MediaPipe, OpenCV), so the route runs it with asyncio.to_thread and the
    event loop stays free for other requests (POS-10, 24 Nov 2026; the
    pipeline report of the same day measured the loop blocked for the whole
    detection). A 422 raised here crosses the thread boundary unchanged.
    """

    side = _detect_view("Side", side_bytes)
    front = _detect_view("Front", front_bytes, with_iris=True)
    back = _detect_view("Back", back_bytes)

    lateral_side = get_lateral_side(side.landmarks)

    token = make_detection_token(
        {
            "side": {
                "landmarks": side.landmarks,
                "width_px": side.width_px,
                "height_px": side.height_px,
                "lateral_side": lateral_side,
            },
            "front": {
                "landmarks": front.landmarks,
                "width_px": front.width_px,
                "height_px": front.height_px,
                "iris": front.iris,
            },
            "back": {
                "landmarks": back.landmarks,
                "width_px": back.width_px,
                "height_px": back.height_px,
            },
        }
    )

    return {
        "detectionToken": token,
        "views": {
            "side": _review_view_payload("side", side, lateral_side),
            "front": _review_view_payload("front", front, None),
            "back": _review_view_payload("back", back, None),
        },
    }


@router.post("/detect", dependencies=_CAN_RUN)
async def detect_for_review(
    front_image: UploadFile = File(...),
    side_image: UploadFile = File(...),
    back_image: UploadFile = File(...),
):
    side_bytes = await side_image.read()
    front_bytes = await front_image.read()
    back_bytes = await back_image.read()
    return await asyncio.to_thread(_detect_all, side_bytes, front_bytes, back_bytes)


# =============================================================================
# LANDMARK REVIEW, STEP TWO: REPORT FROM CONFIRMED POINTS
# =============================================================================
# The report is built only from points the clinician has confirmed. The
# server, not just the screen, refuses a report without a complete review.
# The full photographs are not sent again: measurement needs only the points
# and the original image size, which the signed token carries. A small
# display copy of each photograph is sent for the annotated image, and is
# not kept.

# A display copy may be resized but not cropped or rotated, or the points
# would land in the wrong place on it.
_ASPECT_TOLERANCE = 0.01


@router.post("/report", dependencies=_CAN_RUN)
async def report_from_review(
    perm_ctx: PermissionContextDep,
    db: AsyncSession = Depends(get_db),
    detection_token: str = Form(...),
    review: str = Form(...),
    front_display: UploadFile = File(...),
    side_display: UploadFile = File(...),
    back_display: UploadFile = File(...),
    # POS-2 (23 Nov 2026): the CRM patient of the signed-in clinic. Name, age,
    # sex and the case ID printed on the report come from that record, not
    # from the form.
    patient_id: uuid.UUID = Form(...),
    patient_height_cm: float = Form(...),
    # Still accepted so an old client that sends it gets no error, but never
    # read: the clinician on the report is the clinic's doctor from CRM
    # Settings (L-POS, 10 December 2026).
    clinician_name: str = Form(""),
    front_source: str = Form("unknown"),
    side_source: str = Form("unknown"),
    back_source: str = Form("unknown"),
    # Phone tilt at capture, 27 October 2026 (see services/posture/level.py).
    # Sent only for guided camera captures that had a tilt reading; ignored
    # for uploads, whose tilt is not known.
    front_level_deg: float | None = Form(None),
    side_level_deg: float | None = Form(None),
    back_level_deg: float | None = Form(None),
    front_level_calibrated: bool = Form(False),
    side_level_calibrated: bool = Form(False),
    back_level_calibrated: bool = Form(False),
):
    # The report names the patient, so it needs Patients access too (LIVE-A1).
    require_capability("patients.view")(perm_ctx)

    if not 50 <= patient_height_cm <= 250:
        raise HTTPException(
            status_code=422,
            detail=(
                "Patient height must be between 50 and 250 cm. "
                f"Received: {patient_height_cm} cm."
            ),
        )

    # The report's clinician is the clinic's doctor from CRM Settings (the
    # clinic's owner admin when none is set), whatever the form sent. Who
    # confirmed the landmarks is a different fact, taken from the sign-in
    # below.
    clinic = perm_ctx.clinic
    clinician_name = await display_doctor_name(db, clinic)
    confirmed_by = f"{perm_ctx.user.first_name} {perm_ctx.user.last_name}".strip()

    # AUD-05 style: a patient of another clinic, a deleted one or an unknown
    # id is the same 404. Checked before any analysis work.
    patient_row = await store.get_clinic_patient(db, clinic.id, patient_id)
    today = datetime.now(IST).date()
    age = store.patient_age(patient_row, today)
    if age is None or not 1 <= age <= 120:
        raise HTTPException(
            status_code=422,
            detail="This patient has no valid age in the CRM. Add the date of birth or age to the patient record, then try again.",
        )
    patient_name = patient_row.full_name
    gender = store.gender_label(patient_row)
    case_ref = store.format_case_id(patient_row.display_number, clinic.code, clinic.name)

    try:
        token_views = read_detection_token(detection_token)
    except InvalidDetectionToken:
        raise HTTPException(
            status_code=422,
            detail="Detection has expired or is not valid. Please run detection again.",
        )

    try:
        submitted = json.loads(review)
    except ValueError:
        raise HTTPException(status_code=422, detail="Review is not valid JSON.")

    if not isinstance(submitted, dict) or submitted.get("confirmed") is not True:
        raise HTTPException(
            status_code=422,
            detail="Landmarks must be confirmed before a report can be generated.",
        )

    displays = {
        "front": await front_display.read(),
        "side": await side_display.read(),
        "back": await back_display.read(),
    }

    sources = {"front": front_source, "side": side_source, "back": back_source}
    raw_levels = {"front": front_level_deg, "side": side_level_deg, "back": back_level_deg}
    calibrated = {
        "front": front_level_calibrated,
        "side": side_level_calibrated,
        "back": back_level_calibrated,
    }
    levels: dict[str, float | None] = {}
    for name in ("side", "front", "back"):
        if sources[name] != "camera":
            levels[name] = None
            continue
        try:
            levels[name] = validate_correction(raw_levels[name])
        except ValueError as e:
            raise HTTPException(status_code=422, detail=f"{name} photograph: {e}")

    views: dict[str, DetectedView] = {}
    audit_views: dict[str, dict] = {}

    for name in ("side", "front", "back"):
        tv = token_views[name]
        try:
            landmarks, iris, audit = apply_review(name, tv, submitted.get(name) or {})
        except ReviewRejected as e:
            raise HTTPException(status_code=422, detail=str(e))

        try:
            disp_w, disp_h = get_image_dimensions(displays[name])
        except Exception:
            raise HTTPException(status_code=422, detail=f"{name} display image could not be read.")

        if abs(disp_w / disp_h - tv["width_px"] / tv["height_px"]) > _ASPECT_TOLERANCE * tv["width_px"] / tv["height_px"]:
            raise HTTPException(
                status_code=422,
                detail=f"{name} display image does not match the analysed photograph.",
            )

        # Phone tilt: the clinician reviewed the points on the photograph
        # as taken; measurement uses them turned back to true vertical.
        level = levels[name]
        display_bytes = displays[name]
        if level:
            landmarks = rotate_landmarks(landmarks, tv["width_px"], tv["height_px"], level)
            iris = rotate_pixel_pair(iris, tv["width_px"], tv["height_px"], level)
            try:
                display_bytes = rotate_display_image(display_bytes, level)
            except Exception:
                raise HTTPException(status_code=422, detail=f"{name} display image could not be read.")

        views[name] = DetectedView(
            landmarks=landmarks,
            width_px=tv["width_px"],
            height_px=tv["height_px"],
            image_bytes=display_bytes,
            iris=iris,
            model_landmarks=rows_to_landmarks(tv["landmarks"]),
            display_scale=disp_h / tv["height_px"],
        )
        audit_views[name] = audit

    report = _report_from_points(
        side=views["side"],
        front=views["front"],
        back=views["back"],
        patient_name=patient_name,
        age=age,
        gender=gender,
        case_ref=case_ref,
        patient_height_cm=patient_height_cm,
        clinician_name=clinician_name,
        front_source=front_source,
        side_source=side_source,
        back_source=back_source,
        patient_id=str(patient_row.id),
        landmark_review={
            "confirmedAt": datetime.now(timezone.utc).isoformat(),
            "confirmedBy": confirmed_by,
            "views": audit_views,
        },
    )

    # What was corrected, per view, so a later visit can be compared and
    # the correction can be audited. None when no tilt was known (upload,
    # or a device without a motion sensor).
    for name in ("side", "front", "back"):
        report["views"][name]["levelCorrection"] = (
            None
            if levels[name] is None
            else {"degrees": round(levels[name], 2), "calibrated": bool(calibrated[name])}
        )

    # The sha256 of each annotated photograph, saved with the report in place
    # of the photograph. It lets POST /report/pdf accept the browser's copy of
    # a photo only if it is exactly the one made here. A hash is not a photo,
    # so the saved copy still holds no photographs.
    for name in ("side", "front", "back"):
        photo = report["views"][name].get("photoUrl")
        if isinstance(photo, str) and photo:
            report["views"][name]["photoSha256"] = hashlib.sha256(photo.encode()).hexdigest()

    # Saved in the database, linked to the patient (POS-2 / BE-2). The saved
    # copy has no photographs and no branding; see report_for_storage.
    await store.save_report(
        db,
        clinic_id=clinic.id,
        patient_id=patient_row.id,
        user_id=perm_ctx.user.id,
        report=report,
        clinic_code=clinic.code,
    )
    # Product and event only: no patient data in usage events.
    await record_usage(db, clinic, perm_ctx.user.id, POSTURE_PRODUCT_KEY, "posture_report")
    await db.commit()

    # The signed-in clinic for the web report's letterhead (17 November
    # 2026). Not part of the saved copy; the PDF route reads the clinic again.
    letterhead = await clinic_letterhead(clinic)
    branding = web_branding(clinic, letterhead.get("logoSrc", ""))
    if branding:
        report["branding"] = branding

    return report


# =============================================================================
# PDF EXPORT
# =============================================================================
# The frontend previously "exported" the report with window.print(), which
# printed the on-screen dashboard: browser URL and timestamp on every page,
# interactive buttons in the patient's copy, and measurements landing on a
# different page from the image they came from. This endpoint renders the same
# report data as a document designed for paper instead.


_logger = logging.getLogger(__name__)

PDF_BAD_PAYLOAD = "Report data is not in the expected format."
PDF_FAILED = "The PDF could not be generated. Please try again."

_VIEW_KEYS = ("side", "front", "back")


def _pdf_payload_ok(report: dict) -> bool:
    """
    Shape check for POST /report/pdf (AUD-10, 23 Nov 2026): the report the
    frontend holds after /report. Only the parts the PDF reads are checked;
    extra keys pass. `views` is required (may be empty), everything else is
    optional but must have the right type when present.
    """

    def opt(value, kind) -> bool:
        return value is None or isinstance(value, kind)

    views = report.get("views")
    if not isinstance(views, dict):
        return False
    for key in _VIEW_KEYS:
        view = views.get(key)
        if not opt(view, dict):
            return False
        if view and not opt(view.get("measurements"), list):
            return False
        if view and not all(isinstance(m, dict) for m in view.get("measurements") or []):
            return False
    if not opt(report.get("patient"), dict):
        return False
    if not opt(report.get("signature"), dict) or not opt(report.get("synthesis"), dict):
        return False
    regions = (report.get("signature") or {}).get("regions")
    if not opt(regions, list) or not all(isinstance(r, dict) for r in regions or []):
        return False
    for key in ("reportId", "analysisVersion"):
        if not opt(report.get(key), str):
            return False
    return True


async def _pdf_response(
    perm_ctx, db: AsyncSession, report: dict, patient_id: uuid.UUID | None = None
) -> Response:
    """Render a report dict to the PDF download and count it (posture_pdf)."""

    # The clinic on the letterhead is the signed-in clinic, read from the
    # clinics row here; report["branding"] from the client is ignored.
    clinic = await clinic_letterhead(
        perm_ctx.clinic, await display_doctor_name(db, perm_ctx.clinic)
    )

    # The PDF is written in the patient's preferred language when it is offered here, else
    # English (Onkar, 21 Dec 2026). Looked up under the signed-in clinic only.
    lang = None
    if patient_id is not None:
        lang = await db.scalar(
            select(Patient.preferred_language).where(
                Patient.id == patient_id, Patient.clinic_id == perm_ctx.clinic.id
            )
        )

    try:
        pdf_bytes = await asyncio.to_thread(generate_posture_pdf, report, clinic, lang)
    except Exception:
        _logger.exception("Posture PDF generation failed")
        raise HTTPException(status_code=500, detail=PDF_FAILED)

    # Counted only once the PDF exists. Product and event only, no patient data.
    await record_usage(db, perm_ctx.clinic, perm_ctx.user.id, POSTURE_PRODUCT_KEY, "posture_pdf")
    await db.commit()

    patient_name = ""
    if isinstance(report.get("patient"), dict):
        patient_name = str(report["patient"].get("name") or "")

    # N2: "<Patient Name> (<CODE>-POS-000004).pdf". A report saved before the
    # D-043 numbers has none and keeps its report id in the brackets.
    number = str(report.get("reportNumber") or report.get("reportId") or "")

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": document_disposition(patient_name, number),
            "Cache-Control": "no-store",
        },
    )


# The annotated photograph of a view, as /report returns it: a JPEG data URL.
_PHOTO_PREFIX = "data:image/jpeg;base64,"
_MAX_PHOTO_CHARS = 3_000_000
_MAX_PDF_BODY_BYTES = 10 * 1024 * 1024


def _checked_photos(photos, saved_views: dict) -> dict[str, str]:
    """
    The photographs the browser sent for this PDF, each one checked against
    the hash saved with the report. Anything that is not exactly a photograph
    the server made for this report raises HTTPException 422 (fixed message).
    """

    if photos is None:
        return {}
    if not isinstance(photos, dict):
        raise HTTPException(status_code=422, detail=PDF_BAD_PAYLOAD)
    accepted: dict[str, str] = {}
    for name, photo in photos.items():
        if name not in _VIEW_KEYS:
            raise HTTPException(status_code=422, detail=PDF_BAD_PAYLOAD)
        if (
            not isinstance(photo, str)
            or not photo.startswith(_PHOTO_PREFIX)
            or len(photo) > _MAX_PHOTO_CHARS
        ):
            raise HTTPException(status_code=422, detail=PDF_BAD_PAYLOAD)
        saved_view = saved_views.get(name)
        saved_hash = saved_view.get("photoSha256") if isinstance(saved_view, dict) else None
        if not isinstance(saved_hash, str) or hashlib.sha256(photo.encode()).hexdigest() != saved_hash:
            raise HTTPException(status_code=422, detail=PDF_BAD_PAYLOAD)
        accepted[name] = photo
    return accepted


@router.post("/report/pdf", dependencies=_CAN_RUN)
async def export_posture_pdf(
    request: Request,
    perm_ctx: PermissionContextDep,
    db: AsyncSession = Depends(get_db),
):
    """
    The clinical PDF of a saved report, by id, with the annotated photographs
    the browser holds for it.

    Since POS-10 (24 Nov 2026) the PDF is made from the report saved in the
    database for this clinic and nothing the client sends is rendered. The
    saved copy has no photographs (founders, 6a), so since then every PDF
    came out without them. The body is {"reportId", "photos"?: {"front"?,
    "side"?, "back"?}}. Scores, angles, patient, number and letterhead all
    come from the saved copy; the body is read for the report id and the
    photos and nothing else. A photo is used only if it is a JPEG data URL of
    at most 3,000,000 characters whose sha256 equals the photoSha256 saved
    with the report, so only the exact photo the server made can be printed.
    The photos are placed on a copy in memory for this render; they are not
    stored or logged. Same result as GET /reports/{id}/pdf when no photos are
    sent.
    """

    reject_oversized_request(request, _MAX_PDF_BODY_BYTES, "The report")
    raw = await request.body()
    if len(raw) > _MAX_PDF_BODY_BYTES:
        raise payload_too_large("The report", _MAX_PDF_BODY_BYTES)

    # AUD-10: a malformed body gets a fixed 422 message, and an unexpected
    # failure a fixed 500 message; the exception text stays in the server log.
    try:
        body = json.loads(raw)
    except ValueError:
        raise HTTPException(status_code=422, detail=PDF_BAD_PAYLOAD)
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail=PDF_BAD_PAYLOAD)
    report_id = body.get("reportId")
    if not isinstance(report_id, str) or not report_id.strip():
        raise HTTPException(status_code=422, detail=PDF_BAD_PAYLOAD)

    return await _saved_report_pdf_response(perm_ctx, db, report_id.strip(), photos=body.get("photos"))


async def _saved_report_pdf_response(
    perm_ctx, db: AsyncSession, report_id: str, photos=None
) -> Response:
    # The PDF names the patient, so it needs Patients access too (LIVE-A1).
    require_capability("patients.view")(perm_ctx)
    # Looked up by the signed-in clinic's id: another clinic's report is a 404.
    row = await store.get_saved_report(db, perm_ctx.clinic.id, report_id)
    report = dict(row.report_json or {})
    if row.number:
        report["reportNumber"] = row.number
    # The stored copy was checked when it was made; if it is unreadable now
    # that is a server-side fault, not a bad request.
    if not _pdf_payload_ok(report):
        raise HTTPException(status_code=500, detail=PDF_FAILED)
    if photos is not None:
        # Checked against the saved hashes, then put on a COPY for this render
        # only: the row, the storage and the log never see a photograph.
        accepted = _checked_photos(photos, report["views"])
        if accepted:
            report = copy.deepcopy(report)
            for name, photo in accepted.items():
                report["views"][name]["photoUrl"] = photo
    return await _pdf_response(perm_ctx, db, report, row.patient_id)


# =============================================================================
# CRM PATIENTS AND SAVED REPORTS (POS-2 / BE-2, 23 Nov 2026)
# =============================================================================
# The posture tool no longer takes a free-text patient: it picks one of the
# clinic's CRM patients, and every report is saved against that patient.


@router.get("/patients", dependencies=_CAN_SEE_PATIENTS)
async def pick_patients(
    perm_ctx: PermissionContextDep,
    search: str = "",
    db: AsyncSession = Depends(get_db),
):
    """Patients of the signed-in clinic for the picker: name, age, sex and CRM ID only."""
    clinic = perm_ctx.clinic
    rows = await store.search_clinic_patients(db, clinic.id, search, code=clinic.code)
    today = datetime.now(IST).date()
    return {"patients": [store.patient_summary(p, clinic, today) for p in rows]}


@router.get("/patients/{patient_id}", dependencies=_CAN_SEE_PATIENTS)
async def pick_one_patient(
    perm_ctx: PermissionContextDep,
    patient_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """One patient of the clinic, for the screen opened from the CRM patient page (404 otherwise)."""
    clinic = perm_ctx.clinic
    patient = await store.get_clinic_patient(db, clinic.id, patient_id)
    return store.patient_summary(patient, clinic, datetime.now(IST).date())


@router.get("/patients/{patient_id}/reports", dependencies=_CAN_SEE_PATIENTS)
async def patient_reports(
    perm_ctx: PermissionContextDep,
    patient_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Saved posture reports of one patient of the clinic, newest first."""
    clinic = perm_ctx.clinic
    await store.get_clinic_patient(db, clinic.id, patient_id)
    rows = await store.list_saved_reports(db, clinic.id, patient_id)
    return {"reports": [store.report_listing(r) for r in rows]}


@router.get("/reports/{report_id}", dependencies=_CAN_SEE_PATIENTS)
async def open_saved_report(
    perm_ctx: PermissionContextDep,
    report_id: str,
    db: AsyncSession = Depends(get_db),
):
    """A saved report to open again: as it was made, without photographs."""
    clinic = perm_ctx.clinic
    row = await store.get_saved_report(db, clinic.id, report_id)
    report = dict(row.report_json or {})
    letterhead = await clinic_letterhead(clinic)
    branding = web_branding(clinic, letterhead.get("logoSrc", ""))
    if branding:
        report["branding"] = branding
    return report


@router.get("/reports/{report_id}/pdf", dependencies=_CAN_SEE_PATIENTS)
async def saved_report_pdf(
    perm_ctx: PermissionContextDep,
    report_id: str,
    db: AsyncSession = Depends(get_db),
):
    """The PDF of a saved report, made again from the saved data."""
    return await _saved_report_pdf_response(perm_ctx, db, report_id)
