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
    """
    Select a stable shoulder anchor vertex from a masked candidate region.

    Strategy:
      1. Collect all candidate vertices in the masked zone.
      2. Pick the top 10mm Y-band (highest candidates).
      3. Within that band, select the most anterior (highest Z) vertex.

    Why "most anterior in the top band" rather than simply "highest Y"?
      The highest-Y vertex can be on the neck or the back of the shoulder blade.
      Restricting to a 10mm Y-band first narrows candidates to the shoulder top,
      then choosing the most-anterior one avoids the posterior acromion and picks
      a point closer to where a bra strap would sit.

    Args:
        vertices: (N, 3) array of all mesh vertices.
        mask:     Boolean array of shape (N,) — True for candidate vertices.

    Returns:
        3D position (np.ndarray) of the selected anchor, or None if no candidates.
    """
    idx = np.where(mask)[0]  # Indices of True entries in the boolean mask
    if len(idx) == 0:
        return None  # No candidates in this region — caller will trigger fallback

    candidates = vertices[idx]  # Subset of mesh vertices that passed the mask

    y_vals = candidates[:, 1]   # Y-coordinates (height) of all candidates
    y_max  = float(np.max(y_vals))

    # Top band: all candidates within 10mm (0.01m) of the highest Y vertex.
    # This prevents picking a single noise spike at the very top.
    top_band = candidates[y_vals >= (y_max - 0.01)]
    if len(top_band) == 0:
        top_band = candidates  # Safety fallback: use all candidates

    # Among the top-Y candidates, pick the one most anterior (highest Z).
    # Anterior = facing forward = closer to where the strap wraps over the shoulder.
    z_vals = top_band[:, 2]
    return top_band[int(np.argmax(z_vals))].astype(float)


def _slope_deg(mal: np.ndarray, shoulder: np.ndarray) -> Optional[float]:
    """
    Compute shoulder slope angle from the MAL-to-shoulder-anchor vector.

    The slope is defined as the angle between the horizontal plane and the
    line from the mid-axillary line point (MAL) to the shoulder anchor.
    Computed in the X/Y plane only (ignoring Z depth).

    Formula:  slope = arctan2(|dY|, |dX|)
      where dY = shoulder_Y - mal_Y  (height gain)
            dX = shoulder_X - mal_X  (lateral distance)

    Args:
        mal:      MAL landmark position [x, y, z] in metres.
        shoulder: Shoulder anchor position [x, y, z] in metres.

    Returns:
        Slope angle in degrees (always positive), or None if dX ≈ 0
        (degenerate case: MAL and shoulder have the same X position).
    """
    dx = abs(float(shoulder[0]) - float(mal[0]))  # horizontal (X) distance
    dy = abs(float(shoulder[1]) - float(mal[1]))  # vertical (Y) gain from MAL to shoulder
    if dx <= 1e-8:
        # Guard against division by zero when MAL and shoulder share the same X.
        # This should be rare but can happen on symmetric test meshes.
        return None
    return float(np.degrees(np.arctan2(dy, dx)))  # arctan(rise/run) in degrees


def _confidence(n_left: int, n_right: int, watertight: bool) -> float:
    """
    Estimate gate confidence from shoulder candidate density and mesh quality.

    Density score (0–0.45): a shoulder region with 5000+ candidate vertices
    gets maximum density credit.  Fewer candidates = less confidence because
    the anchor selection has fewer points to choose from.

    Watertight penalty (-0.08): non-watertight meshes may have holes near the
    shoulder, reducing the accuracy of the candidate set.

    Base score of 0.45 ensures confidence is never zero on a successful run
    (the gate would not reach this function unless at least one anchor was found).

    Args:
        n_left:     Number of candidate vertices found in the left shoulder zone.
        n_right:    Number of candidate vertices in the right shoulder zone.
        watertight: Whether the mesh is topologically watertight.

    Returns:
        Confidence float in [0.0, 0.99].  Capped at 0.99 (never fully certain).
    """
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

    # Convert landmark lists to numpy arrays for vectorised geometry operations.
    lm = to_arrays(landmarks)

    # SN (suprasternal notch) defines the upper Y bound of the shoulder search zone.
    if "suprasternal_notch" not in lm:
        result["gate4_failure_code"] = GATE4_FAIL_MISSING_SN
        return result

    # MAL (mid-axillary line) landmarks define the lateral threshold:
    # the shoulder must be more lateral than 70% of the MAL X extent.
    if "mal_left" not in lm or "mal_right" not in lm:
        result["gate4_failure_code"] = GATE4_FAIL_MISSING_MAL
        return result

    sn    = lm["suprasternal_notch"]
    mal_l = lm["mal_left"]
    mal_r = lm["mal_right"]

    verts = mesh.vertices  # (N, 3) float array of all mesh vertices in metres

    # Y threshold: 95% of SN height keeps us in the upper shoulder zone while
    # tolerating a small amount of Y positional error in the SN landmark.
    y_thresh = float(sn[1] * 0.95)

    # Lateral threshold: 70% of MAL X extent ensures we stay outside the
    # torso body and in the actual shoulder/arm transition region.
    lateral_thresh = max(abs(float(mal_l[0])), abs(float(mal_r[0]))) * 0.7

    # Z > -0.05 (i.e. not more than 50mm posterior) avoids picking vertices
    # on the back of the shoulder blade, which has a different Y profile.
    # Left shoulder is at negative X; right shoulder is at positive X.
    left_mask  = (verts[:, 1] > y_thresh) & (verts[:, 0] < -lateral_thresh) & (verts[:, 2] > -0.05)
    right_mask = (verts[:, 1] > y_thresh) & (verts[:, 0] > lateral_thresh)  & (verts[:, 2] > -0.05)

    # Count candidates for confidence estimation.
    n_left  = int(np.sum(left_mask))
    n_right = int(np.sum(right_mask))

    # _select_anchor picks the highest-Y, most-anterior vertex in the candidate zone.
    left_anchor  = _select_anchor(verts, left_mask)
    right_anchor = _select_anchor(verts, right_mask)

    # Unilateral fallback: if one side has no candidates, mirror the other side
    # across the YZ plane (X=0) to keep the pipeline running.  This is flagged
    # as FALLBACK so downstream consumers can decide whether to trust the result.
    fallback_used = False

    if left_anchor is None and right_anchor is None:
        # Both sides failed — cannot compute slope; hard fail.
        result["gate4_failure_code"] = GATE4_FAIL_NO_CANDIDATES_LEFT
        return result

    if left_anchor is None and right_anchor is not None:
        # Mirror right anchor to left side (negate X, keep Y and Z).
        left_anchor = np.array([-right_anchor[0], right_anchor[1], right_anchor[2]], dtype=float)
        fallback_used = True
        result["gate4_failure_code"] = GATE4_FAIL_NO_CANDIDATES_LEFT

    if right_anchor is None and left_anchor is not None:
        # Mirror left anchor to right side.
        right_anchor = np.array([-left_anchor[0], left_anchor[1], left_anchor[2]], dtype=float)
        fallback_used = True
        result["gate4_failure_code"] = GATE4_FAIL_NO_CANDIDATES_RIGHT

    # Compute slope on each side as arctan(dY / dX) from MAL to shoulder anchor.
    slope_l = _slope_deg(mal_l, left_anchor)
    slope_r = _slope_deg(mal_r, right_anchor)

    # Average the two slopes; if one side failed (returned None), use only the other.
    slopes = [s for s in (slope_l, slope_r) if isinstance(s, float)]
    if len(slopes) == 0:
        # Both slopes are None — degenerate geometry; hard fail.
        result["gate4_failure_code"] = GATE4_FAIL_UNEXPECTED
        return result

    result["shoulder_slope_deg"] = round(float(np.mean(slopes)), 1)
    result["gate4_status"]       = GATE4_STATUS_FALLBACK if fallback_used else GATE4_STATUS_PASS
    if not fallback_used:
        result["gate4_failure_code"] = GATE4_FAIL_NONE

    # Confidence is based on candidate vertex density and mesh watertightness.
    result["gate4_confidence"] = _confidence(n_left, n_right, bool(mesh.is_watertight))
    if fallback_used:
        # Penalise confidence by 0.25 when one side was mirrored (less reliable).
        result["gate4_confidence"] = round(max(0.25, result["gate4_confidence"] - 0.25), 3)

    # Plausibility guardrail: shoulder slope must be between 0° and 45°.
    # A slope outside this range indicates a landmarking or mesh error, not a
    # real anatomical outlier (even extreme scoliosis doesn't exceed ~30°).
    slope = result.get("shoulder_slope_deg")
    if isinstance(slope, (int, float)) and not (0.0 <= float(slope) <= 45.0):
        result["shoulder_slope_deg"] = None
        result["gate4_status"]       = GATE4_STATUS_FAIL
        result["gate4_failure_code"] = GATE4_FAIL_PLAUSIBILITY
        result["gate4_confidence"]   = round(min(result["gate4_confidence"], 0.2), 3)

    # Store 3D anchor positions for debugging (6 decimal places ≈ 1 micrometre precision).
    result["left_anchor"]  = [round(float(v), 6) for v in left_anchor.tolist()]
    result["right_anchor"] = [round(float(v), 6) for v in right_anchor.tolist()]
    return result
