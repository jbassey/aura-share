"""
AURA PROJECT - Stage 2 Gate 4: Shoulder Anchor Detection
gate4_shoulder_anchor.py

Purpose:
    Detect shoulder anchors and derive E5 shoulder_slope_deg.

Gate 4 unlocks:
    - E5 shoulder_slope_deg

Approach (Sprint 6 MVP):
    1) Build lateral shoulder candidate regions on left/right using MAL bounds.
    2) Constrain to upper torso using SN-based Y threshold.
    3) Select shoulder anchors as top-Y candidates with slight anterior preference.
    4) Compute per-side slope from MAL->shoulder anchor vector.
    5) Emit mean shoulder slope in degrees plus diagnostics.

Notes:
    - This is a geometric heuristic, not a learned detector.
    - Includes status/failure/confidence diagnostics for downstream review.
"""

from typing import Any, Dict, List, Optional

import numpy as np
import trimesh

from utils.geometry_utils import to_arrays


GATE4_STATUS_PASS = "PASS"
GATE4_STATUS_FALLBACK = "FALLBACK"
GATE4_STATUS_FAIL = "FAIL"

GATE4_FAIL_NONE = "NONE"
GATE4_FAIL_MISSING_SN = "MISSING_SN"
GATE4_FAIL_MISSING_MAL = "MISSING_MAL"
GATE4_FAIL_NO_CANDIDATES_LEFT = "NO_CANDIDATES_LEFT"
GATE4_FAIL_NO_CANDIDATES_RIGHT = "NO_CANDIDATES_RIGHT"
GATE4_FAIL_PLAUSIBILITY = "PLAUSIBILITY_RANGE_FAIL"
GATE4_FAIL_UNEXPECTED = "UNEXPECTED_ERROR"


def _select_anchor(vertices: np.ndarray, mask: np.ndarray) -> Optional[np.ndarray]:
    """Select a stable shoulder anchor from a masked vertex region.

    Strategy: select highest-Y candidates, then choose the most anterior point
    within the top band to reduce lateral noise.
    """
    idx = np.where(mask)[0]
    if len(idx) == 0:
        return None

    candidates = vertices[idx]

    # Pick top-Y points, then choose most anterior among top band for stability.
    y_vals = candidates[:, 1]
    y_max = float(np.max(y_vals))
    top_band = candidates[y_vals >= (y_max - 0.01)]  # 10mm top band
    if len(top_band) == 0:
        top_band = candidates

    z_vals = top_band[:, 2]
    return top_band[int(np.argmax(z_vals))].astype(float)


def _slope_deg(mal: np.ndarray, shoulder: np.ndarray) -> Optional[float]:
    """Compute shoulder slope angle from MAL-to-shoulder vector in X/Y plane."""
    dx = abs(float(shoulder[0]) - float(mal[0]))
    dy = abs(float(shoulder[1]) - float(mal[1]))
    if dx <= 1e-8:
        return None
    return float(np.degrees(np.arctan2(dy, dx)))


def _confidence(n_left: int, n_right: int, watertight: bool) -> float:
    """Estimate confidence from candidate density and mesh integrity."""
    dens = min((n_left + n_right) / 5000.0, 1.0)
    c = 0.45 + 0.45 * dens
    if not watertight:
        c -= 0.08
    return round(float(np.clip(c, 0.0, 0.99)), 3)


def extract_gate4_measurements(mesh: trimesh.Trimesh, landmarks: Dict[str, List[float]]) -> Dict[str, Any]:
    """Extract shoulder anchors and average shoulder slope with diagnostics.

    This gate supports unilateral fallback via mirrored anchor when one side is
    unavailable, and marks such outputs as FALLBACK.
    """
    result: Dict[str, Any] = {
        "shoulder_slope_deg": None,
        "gate4_status": GATE4_STATUS_FAIL,
        "gate4_failure_code": GATE4_FAIL_UNEXPECTED,
        "gate4_method": "top_y_lateral_region",
        "gate4_confidence": 0.0,
        "left_anchor": None,
        "right_anchor": None,
    }

    # Landmark arrays are normalized up front for geometry operations.
    lm = to_arrays(landmarks)
    if "suprasternal_notch" not in lm:
        result["gate4_failure_code"] = GATE4_FAIL_MISSING_SN
        return result
    if "mal_left" not in lm or "mal_right" not in lm:
        result["gate4_failure_code"] = GATE4_FAIL_MISSING_MAL
        return result

    sn = lm["suprasternal_notch"]
    mal_l = lm["mal_left"]
    mal_r = lm["mal_right"]

    verts = mesh.vertices

    # Shoulder region thresholds per spec direction: Y > SN_Y * 0.95 and lateral zones.
    y_thresh = float(sn[1] * 0.95)
    lateral_thresh = max(abs(float(mal_l[0])), abs(float(mal_r[0]))) * 0.7

    # Region masks with mild anterior preference to avoid posterior shoulder picks.
    left_mask = (verts[:, 1] > y_thresh) & (verts[:, 0] < -lateral_thresh) & (verts[:, 2] > -0.05)
    right_mask = (verts[:, 1] > y_thresh) & (verts[:, 0] > lateral_thresh) & (verts[:, 2] > -0.05)

    n_left = int(np.sum(left_mask))
    n_right = int(np.sum(right_mask))

    left_anchor = _select_anchor(verts, left_mask)
    right_anchor = _select_anchor(verts, right_mask)

    # Unilateral fallback: mirror available anchor to keep pipeline continuity.
    fallback_used = False
    if left_anchor is None and right_anchor is None:
        result["gate4_failure_code"] = GATE4_FAIL_NO_CANDIDATES_LEFT
        return result
    if left_anchor is None and right_anchor is not None:
        left_anchor = np.array([-right_anchor[0], right_anchor[1], right_anchor[2]], dtype=float)
        fallback_used = True
        result["gate4_failure_code"] = GATE4_FAIL_NO_CANDIDATES_LEFT
    if right_anchor is None and left_anchor is not None:
        right_anchor = np.array([-left_anchor[0], left_anchor[1], left_anchor[2]], dtype=float)
        fallback_used = True
        result["gate4_failure_code"] = GATE4_FAIL_NO_CANDIDATES_RIGHT

    slope_l = _slope_deg(mal_l, left_anchor)
    slope_r = _slope_deg(mal_r, right_anchor)

    # If one side failed but fallback succeeded, average still remains meaningful.
    slopes = [s for s in (slope_l, slope_r) if isinstance(s, float)]
    if len(slopes) == 0:
        result["gate4_failure_code"] = GATE4_FAIL_UNEXPECTED
        return result

    result["shoulder_slope_deg"] = round(float(np.mean(slopes)), 1)
    result["gate4_status"] = GATE4_STATUS_FALLBACK if fallback_used else GATE4_STATUS_PASS
    if not fallback_used:
        result["gate4_failure_code"] = GATE4_FAIL_NONE
    result["gate4_confidence"] = _confidence(n_left, n_right, bool(mesh.is_watertight))
    if fallback_used:
        result["gate4_confidence"] = round(max(0.25, result["gate4_confidence"] - 0.25), 3)

    # Plausibility guardrail keeps extreme outliers from propagating downstream.
    slope = result.get("shoulder_slope_deg")
    if isinstance(slope, (int, float)) and not (0.0 <= float(slope) <= 45.0):
        result["shoulder_slope_deg"] = None
        result["gate4_status"] = GATE4_STATUS_FAIL
        result["gate4_failure_code"] = GATE4_FAIL_PLAUSIBILITY
        result["gate4_confidence"] = round(min(result["gate4_confidence"], 0.2), 3)

    result["left_anchor"] = [round(float(v), 6) for v in left_anchor.tolist()]
    result["right_anchor"] = [round(float(v), 6) for v in right_anchor.tolist()]
    return result
