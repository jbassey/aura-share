"""
AURA PROJECT - Stage 2 Gate 2: Continuous IMF Arc Detection
gate2_imf_arc.py

Purpose:
    Extracts IMF-arc-derived measurements from a horizontal slice at IMF Y-level.

    Gate 2 unlocks:
      - D2 base_width_mm
      - D3 imf_arc_left_mm
      - D4 imf_arc_right_mm

Approach (Sprint 6 MVP):
    1) Slice mesh at IMF Y plane.
    2) Select the dominant closed contour loop.
    3) Trim logically by MAL lateral bounds when available.
    4) Snap IMF landmarks to the loop and derive a center IMF point.
    5) Compute left and right arc lengths along the loop.

Notes:
    - Uses contour-path arc lengths as a practical IMF arc approximation.
    - Includes diagnostics (status/failure_code/confidence).
"""

from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import trimesh

from utils.geometry_utils import MM_PER_METRE, mean_y, to_arrays


GATE2_STATUS_PASS = "PASS"
GATE2_STATUS_FAIL = "FAIL"

GATE2_FAIL_NONE = "NONE"
GATE2_FAIL_MISSING_IMF = "MISSING_IMF_LANDMARKS"
GATE2_FAIL_NO_SECTION = "NO_IMF_SECTION"
GATE2_FAIL_NO_LOOP = "NO_VALID_LOOP"
GATE2_FAIL_SNAP_FAILED = "LANDMARK_SNAP_FAILED"
GATE2_FAIL_UNEXPECTED = "UNEXPECTED_ERROR"


def _polyline_length(points: np.ndarray) -> float:
    """Return open polyline length in metres for a 3D point sequence."""
    if points is None or len(points) < 2:
        return 0.0
    seg = np.diff(points, axis=0)
    return float(np.linalg.norm(seg, axis=1).sum())


def _nearest_index(points: np.ndarray, target: np.ndarray) -> int:
    """Return index of point with minimum Euclidean distance to target."""
    d = np.linalg.norm(points - target.reshape(1, 3), axis=1)
    return int(np.argmin(d))


def _closed_loop_length(points: np.ndarray) -> float:
    """Return perimeter of a closed loop by connecting final point to first."""
    if len(points) < 3:
        return 0.0
    return _polyline_length(np.vstack([points, points[0]]))


def _slice_imf_loop(mesh: trimesh.Trimesh, imf_y: float) -> Optional[np.ndarray]:
    """Slice mesh at IMF plane and return the dominant contour loop in 3D."""
    section = mesh.section(
        plane_origin=np.array([0.0, float(imf_y), 0.0]),
        plane_normal=np.array([0.0, 1.0, 0.0]),
    )
    if section is None:
        return None

    loops = [np.asarray(loop, dtype=float) for loop in section.discrete if len(loop) >= 3]
    if not loops:
        return None

    lengths = [_closed_loop_length(loop) for loop in loops]
    if not lengths:
        return None

    return loops[int(np.argmax(lengths))]


def _arc_distance(
    loop: np.ndarray,
    i_start: int,
    i_end: int,
    choose_left: bool,
    center_x: float,
    loop_length_m: float,
) -> float:
    """
    Compute arc distance on a closed loop from i_start to i_end and choose the
    direction that best matches side preference (left/right) by mean X.
    """
    n = len(loop)
    if n < 2:
        return 0.0

    # Forward path
    idx_f = []
    i = i_start
    while True:
        idx_f.append(i)
        if i == i_end:
            break
        i = (i + 1) % n

    # Backward path
    idx_b = []
    i = i_start
    while True:
        idx_b.append(i)
        if i == i_end:
            break
        i = (i - 1 + n) % n

    path_f = loop[np.array(idx_f)]
    path_b = loop[np.array(idx_b)]

    len_f = _polyline_length(path_f)
    len_b = _polyline_length(path_b)

    mean_x_f = float(np.mean(path_f[:, 0])) if len(path_f) > 0 else center_x
    mean_x_b = float(np.mean(path_b[:, 0])) if len(path_b) > 0 else center_x

    # Prefer side-aligned path, but avoid selecting a long wrap-around arc.
    if choose_left:
        candidate = len_f if mean_x_f <= mean_x_b else len_b
    else:
        candidate = len_f if mean_x_f >= mean_x_b else len_b

    shorter = min(len_f, len_b)

    # Guardrail: if side-aligned path is disproportionately large, choose shorter path.
    if loop_length_m > 0 and candidate > 0.60 * loop_length_m:
        return shorter

    # If path choice is nearly ambiguous, prefer shorter path.
    if abs(len_f - len_b) / max(loop_length_m, 1e-8) < 0.05:
        return shorter

    return candidate


def _arc_points(
    loop: np.ndarray,
    i_start: int,
    i_end: int,
    choose_left: bool,
    center_x: float,
    loop_length_m: float,
) -> np.ndarray:
    """Return the ordered 3D point array for the chosen arc (mirrors _arc_distance logic)."""
    n = len(loop)
    idx_f, idx_b = [], []
    i = i_start
    while True:
        idx_f.append(i)
        if i == i_end:
            break
        i = (i + 1) % n
    i = i_start
    while True:
        idx_b.append(i)
        if i == i_end:
            break
        i = (i - 1 + n) % n
    path_f = loop[np.array(idx_f)]
    path_b = loop[np.array(idx_b)]
    len_f  = _polyline_length(path_f)
    len_b  = _polyline_length(path_b)
    mean_x_f = float(np.mean(path_f[:, 0])) if len(path_f) > 0 else center_x
    mean_x_b = float(np.mean(path_b[:, 0])) if len(path_b) > 0 else center_x
    if choose_left:
        candidate_pts = path_f if mean_x_f <= mean_x_b else path_b
        candidate_len = len_f  if mean_x_f <= mean_x_b else len_b
    else:
        candidate_pts = path_f if mean_x_f >= mean_x_b else path_b
        candidate_len = len_f  if mean_x_f >= mean_x_b else len_b
    shorter_pts = path_f if len_f <= len_b else path_b
    if loop_length_m > 0 and candidate_len > 0.60 * loop_length_m:
        return shorter_pts
    if abs(len_f - len_b) / max(loop_length_m, 1e-8) < 0.05:
        return shorter_pts
    return candidate_pts


def _fit_circle_radius(points: np.ndarray) -> float:
    """
    Algebraic least-squares circle fit on XZ projection of 3-D points.
    Solves  x² + z² + Ax + Bz + C = 0  in the least-squares sense.
    Returns radius in metres, or 0.0 on degenerate input.
    """
    if points is None or len(points) < 3:
        return 0.0
    x = points[:, 0].astype(float)
    z = points[:, 2].astype(float)
    A_mat = np.column_stack([x, z, np.ones(len(x))])
    b_vec = -(x**2 + z**2)
    try:
        coeffs, _, _, _ = np.linalg.lstsq(A_mat, b_vec, rcond=None)
    except np.linalg.LinAlgError:
        return 0.0
    A, B, C = coeffs
    r2 = A**2 / 4.0 + B**2 / 4.0 - C
    return float(np.sqrt(r2)) if r2 > 0 else 0.0


def _imf_patch_curvature(mesh: trimesh.Trimesh, arc_pts: np.ndarray, patch_radius_m: float = 0.015) -> Optional[float]:
    """
    Mean angular deviation of face normals in the IMF surface patch.
    Faces whose centroids lie within patch_radius of any arc point are included.
    Returns mean deviation in degrees (higher = more curved surface), or None.
    """
    if arc_pts is None or len(arc_pts) < 3:
        return None
    face_cents = mesh.vertices[mesh.faces].mean(axis=1)   # (F, 3)
    # (F, N) distance matrix — use vectorised broadcasting in blocks to save RAM
    min_dists = np.full(len(face_cents), np.inf)
    for pt in arc_pts:
        d = np.linalg.norm(face_cents - pt, axis=1)
        np.minimum(min_dists, d, out=min_dists)
    in_patch = min_dists < patch_radius_m
    if in_patch.sum() < 5:
        return None
    patch_normals = mesh.face_normals[in_patch]
    mean_n = patch_normals.mean(axis=0)
    mn_len = float(np.linalg.norm(mean_n))
    if mn_len < 1e-6:
        return None
    mean_n /= mn_len
    dots = np.clip(patch_normals @ mean_n, -1.0, 1.0)
    return round(float(np.mean(np.degrees(np.arccos(dots)))), 2)


def _estimate_confidence(loop_count: int, loop_vertices: int, is_watertight: bool) -> float:
    """Heuristic confidence score for Gate 2 extraction quality."""
    base = 0.5
    base += min(loop_vertices / 1500.0, 1.0) * 0.35
    if loop_count > 1:
        base -= 0.1
    if not is_watertight:
        base -= 0.1
    return round(float(np.clip(base, 0.0, 0.99)), 3)


def extract_gate2_measurements(mesh: trimesh.Trimesh, landmarks: Dict[str, List[float]]) -> Dict[str, Any]:
    """Extract base width and bilateral IMF arc lengths with diagnostics.

    Returns PASS only when slicing, snapping, and arc computation all succeed.
    """
    result: Dict[str, Any] = {
        "base_width_mm": None,
        "imf_arc_left_mm": None,
        "imf_arc_right_mm": None,
        "imf_curvature_radius_left_mm":  None,
        "imf_curvature_radius_right_mm": None,
        "gate2_status": GATE2_STATUS_FAIL,
        "gate2_failure_code": GATE2_FAIL_UNEXPECTED,
        "gate2_method": "imf_section_loop",
        "gate2_confidence": 0.0,
        "gate2_y_plane_m": None,
        "gate2_loop_vertices": 0,
    }

    # Convert user landmark payload into numpy arrays for vector math.
    lm = to_arrays(landmarks)
    imf_y = mean_y(lm, "imf_left", "imf_right", "imf_midpoint")
    if imf_y is None:
        result["gate2_failure_code"] = GATE2_FAIL_MISSING_IMF
        return result
    result["gate2_y_plane_m"] = float(imf_y)

    # Both side anchors are required because arc outputs are side-specific.
    if "imf_left" not in lm or "imf_right" not in lm:
        result["gate2_failure_code"] = GATE2_FAIL_MISSING_IMF
        return result

    try:
        loop = _slice_imf_loop(mesh, imf_y)
    except Exception:
        result["gate2_failure_code"] = GATE2_FAIL_NO_SECTION
        return result

    if loop is None:
        result["gate2_failure_code"] = GATE2_FAIL_NO_LOOP
        return result

    result["gate2_loop_vertices"] = int(len(loop))

    # Base width: trim by MAL bounds when available, otherwise loop x-range.
    x_values = loop[:, 0]
    if "mal_left" in lm and "mal_right" in lm:
        mal_min = min(float(lm["mal_left"][0]), float(lm["mal_right"][0]))
        mal_max = max(float(lm["mal_left"][0]), float(lm["mal_right"][0]))
        in_band = loop[(x_values >= mal_min) & (x_values <= mal_max)]
        if len(in_band) >= 2:
            base_width = float(np.max(in_band[:, 0]) - np.min(in_band[:, 0]))
        else:
            base_width = float(np.max(x_values) - np.min(x_values))
    else:
        base_width = float(np.max(x_values) - np.min(x_values))

    result["base_width_mm"] = round(base_width * MM_PER_METRE, 1)

    # Snap anatomical landmarks to the extracted loop to avoid off-loop drift.
    try:
        i_left = _nearest_index(loop, lm["imf_left"])
        i_right = _nearest_index(loop, lm["imf_right"])
        center_guess = np.array(
            [
                (float(lm["imf_left"][0]) + float(lm["imf_right"][0])) / 2.0,
                float(imf_y),
                (float(lm["imf_left"][2]) + float(lm["imf_right"][2])) / 2.0,
            ],
            dtype=float,
        )
        i_center = _nearest_index(loop, center_guess)
    except Exception:
        result["gate2_failure_code"] = GATE2_FAIL_SNAP_FAILED
        return result

    # Arcs are measured from each side IMF toward an IMF center anchor.
    center_x = float(loop[i_center][0])
    loop_length_m = _closed_loop_length(loop)
    left_arc_m = _arc_distance(
        loop, i_left, i_center, choose_left=True, center_x=center_x, loop_length_m=loop_length_m
    )
    right_arc_m = _arc_distance(
        loop, i_right, i_center, choose_left=False, center_x=center_x, loop_length_m=loop_length_m
    )

    result["imf_arc_left_mm"]  = round(left_arc_m  * MM_PER_METRE, 1)
    result["imf_arc_right_mm"] = round(right_arc_m * MM_PER_METRE, 1)

    # IMF curvature radius — best-fit circle on the arc point arrays
    left_pts  = _arc_points(loop, i_left,  i_center, choose_left=True,  center_x=center_x, loop_length_m=loop_length_m)
    right_pts = _arc_points(loop, i_right, i_center, choose_left=False, center_x=center_x, loop_length_m=loop_length_m)
    r_left  = _fit_circle_radius(left_pts)
    r_right = _fit_circle_radius(right_pts)
    if r_left  > 0:
        result["imf_curvature_radius_left_mm"]  = round(r_left  * MM_PER_METRE, 1)
    if r_right > 0:
        result["imf_curvature_radius_right_mm"] = round(r_right * MM_PER_METRE, 1)

    # IMF surface patch mean curvature (angular deviation of face normals)
    curv_l = _imf_patch_curvature(mesh, left_pts)
    curv_r = _imf_patch_curvature(mesh, right_pts)
    if curv_l is not None:
        result["imf_patch_curvature_left_deg"]  = curv_l
    if curv_r is not None:
        result["imf_patch_curvature_right_deg"] = curv_r

    result["gate2_status"] = GATE2_STATUS_PASS
    result["gate2_failure_code"] = GATE2_FAIL_NONE
    result["gate2_confidence"] = _estimate_confidence(
        loop_count=1,
        loop_vertices=int(len(loop)),
        is_watertight=bool(mesh.is_watertight),
    )
    return result
