"""
AURA PROJECT - Stage 2 Gate 2: Continuous IMF Arc Detection
gate2_imf_arc.py

Purpose:
    Extracts IMF-arc-derived measurements from a horizontal slice at IMF Y-level.
    The inframammary fold (IMF) is the crease at the bottom of the breast mound.
    Measuring its arc length and curvature is critical for wire and cup-base sizing.

    Gate 2 unlocks:
      - D2 base_width_mm        — span of the IMF from left to right endpoint
      - D3 imf_arc_left_mm      — arc length from left IMF endpoint to IMF midpoint
      - D4 imf_arc_right_mm     — arc length from right IMF endpoint to IMF midpoint
      - imf_curvature_radius_*  — best-fit circle radius of each arc (wire sizing)
      - imf_patch_curvature_*   — angular deviation of face normals at the fold

Approach (Sprint 6 MVP):
    1) Slice the mesh with a horizontal plane at the detected IMF Y level.
       This produces a closed contour loop at the fold level.
    2) Select the dominant (longest perimeter) closed contour loop.
       This is the body torso contour; other loops are arm-holes or artefacts.
    3) Trim the loop to within the MAL lateral bounds when available.
    4) Snap the imf_left, imf_right, and midpoint landmarks to the loop.
       This ensures arc measurements follow the actual mesh contour, not
       straight-line distances between the landmark coordinates.
    5) Compute left and right arc lengths along the loop from each IMF
       endpoint to the IMF midpoint anchor.
    6) Fit a best-fit circle radius to each arc (wire channel sizing).
    7) Compute the IMF surface patch mean curvature (fold tightness).

Why slice at IMF Y, not trace the fold on the surface?
    Surface tracing (geodesic following curvature) is much more complex and
    sensitive to mesh quality.  A horizontal slice at the detected IMF Y level
    gives a consistent, reproducible contour that approximates the fold well
    for bra measurement purposes.

Notes:
    - Contour-path arc lengths are used as a practical IMF arc approximation.
    - The arc computation handles both forward and backward directions around
      the closed loop and selects the anatomically correct direction.
    - The main entry point is extract_gate2_measurements(); all helpers are
      module-private (prefixed with _).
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
    """
    Compute the total length of an open polyline (a sequence of 3D points).

    The length is the sum of Euclidean distances between consecutive points:
      L = Σ ||p[i+1] - p[i]||  for i in 0..N-2

    Args:
        points: (N, 3) array of 3D coordinates in metres

    Returns:
        Total polyline length in metres, or 0.0 if fewer than 2 points.
    """
    if points is None or len(points) < 2:
        return 0.0
    seg = np.diff(points, axis=0)  # (N-1, 3) segment vectors
    return float(np.linalg.norm(seg, axis=1).sum())  # sum of segment lengths


def _nearest_index(points: np.ndarray, target: np.ndarray) -> int:
    """
    Find the index in `points` that is closest to `target`.

    Used to snap anatomical landmark coordinates (which may not lie exactly
    on the extracted mesh section contour) to the nearest contour vertex.
    This ensures arc measurements travel along the actual mesh surface rather
    than through empty space.

    Args:
        points: (N, 3) array of contour vertex positions
        target: (3,) target position to snap

    Returns:
        Index into `points` of the nearest vertex.
    """
    d = np.linalg.norm(points - target.reshape(1, 3), axis=1)  # distances to all contour pts
    return int(np.argmin(d))


def _closed_loop_length(points: np.ndarray) -> float:
    """
    Compute the perimeter of a closed contour loop.

    Extends _polyline_length by connecting the last point back to the first,
    making the loop closed.

    Args:
        points: (N, 3) array of loop vertex positions

    Returns:
        Closed loop perimeter in metres.
    """
    if len(points) < 3:
        return 0.0
    # np.vstack appends the first point at the end to close the loop
    return _polyline_length(np.vstack([points, points[0]]))


def _slice_imf_loop(mesh: trimesh.Trimesh, imf_y: float) -> Optional[np.ndarray]:
    """
    Slice the mesh with a horizontal plane at Y = imf_y and return the
    dominant closed contour loop as a 3D point array.

    The "dominant loop" is the one with the longest perimeter.  For a torso
    mesh in T-pose, this is the body contour at the IMF level.  Smaller loops
    are arm holes, mesh holes, or other artefacts that should be ignored.

    Why use trimesh.section() rather than a vertex band?
      section() computes a true planar cross-section, giving a smooth,
      continuous contour at exactly Y = imf_y regardless of mesh resolution.
      A vertex band (vertices near Y = imf_y) would produce a jagged,
      resolution-dependent outline.

    Args:
        mesh:  trimesh.Trimesh (Y-up, metres)
        imf_y: Y coordinate of the horizontal slice plane (metres)

    Returns:
        (N, 3) array of loop vertices, or None if no valid loop found.
    """
    # Cut the mesh with a horizontal plane at the IMF Y level.
    # plane_origin: any point on the plane (we use the midline, X=0, Z=0)
    # plane_normal: direction the plane faces (Y axis = horizontal cut)
    section = mesh.section(
        plane_origin=np.array([0.0, float(imf_y), 0.0]),
        plane_normal=np.array([0.0, 1.0, 0.0]),
    )
    if section is None:
        return None

    # Convert all contour entities to discrete point arrays and filter small ones
    loops = [np.asarray(loop, dtype=float) for loop in section.discrete if len(loop) >= 3]
    if not loops:
        return None

    # Pick the loop with the longest perimeter = the main body contour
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
    Compute the arc distance between two points on a closed loop, choosing
    the anatomically correct direction (forward vs. backward around the loop).

    The problem:
      A closed loop has two paths between any two points: forward (increasing
      index) and backward (decreasing index).  We need the path that follows
      the IMF arc on the breast side, not the back-of-the-torso side.

    Algorithm:
      1. Build both forward and backward index paths from i_start to i_end.
      2. Compute the mean X coordinate of each path.
      3. Choose the path whose mean X is on the correct side (left path =
         more-negative mean X, right path = more-positive mean X).

    Guardrails:
      - If the side-aligned path is more than 60% of the full loop perimeter,
        it's wrapping around the body instead of following the breast arc.
        Fall back to the shorter path in this case.
      - If both paths are within 5% of each other in length (ambiguous split),
        choose the shorter path to be conservative.

    Args:
        loop:          (N, 3) closed loop vertices in order
        i_start:       index of the start point (IMF endpoint)
        i_end:         index of the end point (IMF midpoint)
        choose_left:   True = prefer left side (negative X), False = right side
        center_x:      X coordinate of the IMF midpoint (fallback for empty paths)
        loop_length_m: full perimeter of the closed loop (metres)

    Returns:
        Arc length in metres.
    """
    n = len(loop)
    if n < 2:
        return 0.0

    # Build forward path (i_start → i_end stepping +1 each time)
    idx_f = []
    i = i_start
    while True:
        idx_f.append(i)
        if i == i_end:
            break
        i = (i + 1) % n  # wrap around the end of the array

    # Build backward path (i_start → i_end stepping -1 each time)
    idx_b = []
    i = i_start
    while True:
        idx_b.append(i)
        if i == i_end:
            break
        i = (i - 1 + n) % n  # wrap around the beginning of the array

    path_f = loop[np.array(idx_f)]  # (M, 3) forward path vertices
    path_b = loop[np.array(idx_b)]  # (K, 3) backward path vertices

    len_f = _polyline_length(path_f)
    len_b = _polyline_length(path_b)

    # Mean X of each path — used to identify which side each path traverses
    mean_x_f = float(np.mean(path_f[:, 0])) if len(path_f) > 0 else center_x
    mean_x_b = float(np.mean(path_b[:, 0])) if len(path_b) > 0 else center_x

    # Choose the path that is on the correct anatomical side.
    # For the left IMF arc: we want the path that is more to the left (lower X).
    # For the right IMF arc: we want the path that is more to the right (higher X).
    if choose_left:
        candidate = len_f if mean_x_f <= mean_x_b else len_b
    else:
        candidate = len_f if mean_x_f >= mean_x_b else len_b

    shorter = min(len_f, len_b)

    # Guardrail: if side-aligned path is disproportionately large, choose shorter path.
    # This prevents selecting a wrap-around arc that goes the long way around the torso.
    if loop_length_m > 0 and candidate > 0.60 * loop_length_m:
        return shorter

    # If path choice is nearly ambiguous, prefer shorter path to be conservative.
    if abs(len_f - len_b) / max(loop_length_m, 1e-8) < 0.05:
        return shorter

    return candidate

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
    Fit a best-fit circle to 3D points projected onto the XZ plane, and return
    the radius of that circle.

    Why XZ projection for IMF circle fitting?
      The IMF arc lies in a roughly horizontal plane (near constant Y).  Fitting
      a circle in XZ captures the lateral curvature of the fold — i.e., how
      tightly the wire channel wraps around the torso wall.  A small radius =
      tight wire channel, a large radius = wide/gradual wrap.

    Algebraic circle fit (Kasa method):
      The general circle equation: (x-a)^2 + (z-b)^2 = r^2
      Expanded:  x^2 + z^2 - 2ax - 2bz + (a^2 + b^2 - r^2) = 0
      Let:  A = -2a,  B = -2b,  C = a^2 + b^2 - r^2
      Then: x^2 + z^2 + Ax + Bz + C = 0
      This is a linear system in (A, B, C), solved with least-squares.

    Args:
        points: (N, 3) array of 3D points on the arc

    Returns:
        Best-fit circle radius in metres, or 0.0 on degenerate input (< 3 pts
        or negative r^2).
    """
    if points is None or len(points) < 3:
        return 0.0
    x = points[:, 0].astype(float)  # X coordinates of arc points
    z = points[:, 2].astype(float)  # Z coordinates of arc points
    # Build the linear system: each row is [x, z, 1], RHS = -(x^2 + z^2)
    A_mat = np.column_stack([x, z, np.ones(len(x))])
    b_vec = -(x**2 + z**2)
    try:
        # Solve the least-squares system for coefficients [A, B, C]
        coeffs, _, _, _ = np.linalg.lstsq(A_mat, b_vec, rcond=None)
    except np.linalg.LinAlgError:
        return 0.0
    A, B, C = coeffs
    # Radius formula derived from A^2/4 + B^2/4 - C = r^2
    # (comes from completing the square on the circle equation)
    r2 = A**2 / 4.0 + B**2 / 4.0 - C
    return float(np.sqrt(r2)) if r2 > 0 else 0.0


def _imf_patch_curvature(mesh: trimesh.Trimesh, arc_pts: np.ndarray, patch_radius_m: float = 0.015) -> Optional[float]:
    """
    Compute the mean angular deviation of face normals in the IMF surface patch.

    This is essentially the same algorithm as Gate 1's _patch_curvature(), but
    applied to an entire arc (multiple query points) rather than a single point.
    Any face whose centroid lies within patch_radius of ANY arc point is included.

    This gives a measure of how tightly curved the IMF fold surface is:
      - Low values (2-5°): shallow fold, gradual transition from breast to torso
      - High values (10-20°): sharp fold, tight IMF crease
    A tighter fold generally requires a more curved underwire channel.

    Args:
        mesh:           trimesh.Trimesh
        arc_pts:        (N, 3) array of 3D positions along the IMF arc
        patch_radius_m: faces within this distance of any arc point are included
                        (default 15 mm, a bit narrower than the Gate 1 patch)

    Returns:
        Mean angular deviation in degrees, or None if < 5 faces in the patch.
    """
    if arc_pts is None or len(arc_pts) < 3:
        return None
    face_cents = mesh.vertices[mesh.faces].mean(axis=1)   # (F, 3) face centroids
    # For each face, compute the minimum distance to any arc point.
    # We iterate over arc points rather than using a full (F, N) matrix to
    # avoid excessive memory use on high-resolution meshes.
    min_dists = np.full(len(face_cents), np.inf)
    for pt in arc_pts:
        d = np.linalg.norm(face_cents - pt, axis=1)
        np.minimum(min_dists, d, out=min_dists)  # keep minimum across all arc pts
    in_patch = min_dists < patch_radius_m  # faces within patch radius of the arc
    if in_patch.sum() < 5:
        return None
    patch_normals = mesh.face_normals[in_patch]  # (M, 3) normals of patch faces
    mean_n = patch_normals.mean(axis=0)  # mean normal direction of the fold
    mn_len = float(np.linalg.norm(mean_n))
    if mn_len < 1e-6:
        return None
    mean_n /= mn_len  # normalise to unit vector
    # Angle between each face normal and the mean normal
    dots = np.clip(patch_normals @ mean_n, -1.0, 1.0)
    return round(float(np.mean(np.degrees(np.arccos(dots)))), 2)


def _estimate_confidence(loop_count: int, loop_vertices: int, is_watertight: bool) -> float:
    """
    Heuristic confidence score for Gate 2 extraction quality.

    Score components:
      base       = 0.50  (minimum for a successful extraction)
      loop_vert  = up to 0.35  (more vertices = higher confidence in arc length)
      multi_loop = -0.10  (multiple loops at IMF level = ambiguous section)
      watertight = -0.10  (holes in mesh can cause section artefacts)

    Args:
        loop_count:    number of closed loops found in the IMF section
        loop_vertices: number of vertices in the dominant loop
        is_watertight: whether the mesh has no holes

    Returns:
        Confidence score in [0.0, 0.99].
    """
    base = 0.5
    base += min(loop_vertices / 1500.0, 1.0) * 0.35  # more vertices = more confident
    if loop_count > 1:
        base -= 0.1   # multiple loops = ambiguous section (artefacts present)
    if not is_watertight:
        base -= 0.1   # mesh holes can cause incorrect section lines
    return round(float(np.clip(base, 0.0, 0.99)), 3)


def extract_gate2_measurements(mesh: trimesh.Trimesh, landmarks: Dict[str, List[float]]) -> Dict[str, Any]:
    """
    Main entry point for Gate 2.  Extract IMF arc lengths, curvature radius,
    and fold curvature from the mesh at the IMF level.

    Returns a flat dict containing all measurement values and diagnostic fields.
    Returns PASS only when slicing, snapping, and arc computation all succeed.

    On any failure, the dict contains the appropriate failure_code and all
    measurement values are None.  The gate wrapper (gate2_imf_arc.py) converts
    this dict into a DiagnosticContract + MeasurementResult.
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

    # ── Input validation ────────────────────────────────────────────────────
    # Convert user landmark payload into numpy arrays for vector math.
    lm = to_arrays(landmarks)
    # Compute the Y level of the IMF plane.  mean_y() returns the average Y
    # across whichever of the named landmarks are present.
    imf_y = mean_y(lm, "imf_left", "imf_right", "imf_midpoint")
    if imf_y is None:
        result["gate2_failure_code"] = GATE2_FAIL_MISSING_IMF
        return result
    result["gate2_y_plane_m"] = float(imf_y)  # log the plane Y level for diagnostics

    # Both side anchors are required because arc outputs are side-specific.
    if "imf_left" not in lm or "imf_right" not in lm:
        result["gate2_failure_code"] = GATE2_FAIL_MISSING_IMF
        return result

    # ── Step 1: Slice mesh at IMF Y level ─────────────────────────────────────
    try:
        loop = _slice_imf_loop(mesh, imf_y)
    except Exception:
        result["gate2_failure_code"] = GATE2_FAIL_NO_SECTION
        return result

    if loop is None:
        result["gate2_failure_code"] = GATE2_FAIL_NO_LOOP
        return result

    result["gate2_loop_vertices"] = int(len(loop))  # for confidence estimation

    # ── Step 2: Compute base width ─────────────────────────────────────────────
    # Base width = X span of the IMF at fold level.
    # When MAL landmarks are available, trim the loop to the torso width
    # (avoids measuring width through the arm armpits in T-pose scans).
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
        # No MAL available — use full loop X span as fallback
        base_width = float(np.max(x_values) - np.min(x_values))

    result["base_width_mm"] = round(base_width * MM_PER_METRE, 1)

    # ── Step 3: Snap landmarks to the loop ─────────────────────────────────────
    # The detected landmarks (imf_left, imf_right) may not lie exactly on the
    # section contour.  _nearest_index() snaps them to their closest contour
    # vertex so that the arc measurement travels along the actual mesh surface.
    try:
        i_left  = _nearest_index(loop, lm["imf_left"])
        i_right = _nearest_index(loop, lm["imf_right"])
        # Compute a midpoint between left and right IMF landmarks
        center_guess = np.array(
            [
                (float(lm["imf_left"][0]) + float(lm["imf_right"][0])) / 2.0,
                float(imf_y),
                (float(lm["imf_left"][2]) + float(lm["imf_right"][2])) / 2.0,
            ],
            dtype=float,
        )
        i_center = _nearest_index(loop, center_guess)  # snap midpoint to loop
    except Exception:
        result["gate2_failure_code"] = GATE2_FAIL_SNAP_FAILED
        return result

    # ── Step 4: Compute arc lengths ────────────────────────────────────────────
    # Each arc goes from its side endpoint to the midpoint anchor.
    # _arc_distance() chooses the correct direction around the closed loop
    # (the breast-side path, not the back-of-torso path).
    center_x      = float(loop[i_center][0])  # X coord of the midpoint anchor
    loop_length_m = _closed_loop_length(loop)  # full perimeter (used for guardrails)
    left_arc_m  = _arc_distance(
        loop, i_left,  i_center, choose_left=True,  center_x=center_x, loop_length_m=loop_length_m
    )
    right_arc_m = _arc_distance(
        loop, i_right, i_center, choose_left=False, center_x=center_x, loop_length_m=loop_length_m
    )

    result["imf_arc_left_mm"]  = round(left_arc_m  * MM_PER_METRE, 1)
    result["imf_arc_right_mm"] = round(right_arc_m * MM_PER_METRE, 1)

    # ── Step 5: IMF curvature radius (best-fit circle on each arc) ──────────
    # Extract the 3D point arrays for each arc, then fit a circle in XZ.
    # The fit radius is used to size the wire channel curve — a smaller radius
    # means a tighter-wrapping underwire is needed.
    left_pts  = _arc_points(loop, i_left,  i_center, choose_left=True,  center_x=center_x, loop_length_m=loop_length_m)
    right_pts = _arc_points(loop, i_right, i_center, choose_left=False, center_x=center_x, loop_length_m=loop_length_m)
    r_left  = _fit_circle_radius(left_pts)
    r_right = _fit_circle_radius(right_pts)
    if r_left  > 0:
        result["imf_curvature_radius_left_mm"]  = round(r_left  * MM_PER_METRE, 1)
    if r_right > 0:
        result["imf_curvature_radius_right_mm"] = round(r_right * MM_PER_METRE, 1)

    # ── Step 6: IMF surface patch curvature ─────────────────────────────────────
    # Angular deviation of face normals in the mesh surface patch around the
    # IMF arc.  Measures the sharpness of the fold itself (not just the arc shape).
    curv_l = _imf_patch_curvature(mesh, left_pts)
    curv_r = _imf_patch_curvature(mesh, right_pts)
    if curv_l is not None:
        result["imf_patch_curvature_left_deg"]  = curv_l
    if curv_r is not None:
        result["imf_patch_curvature_right_deg"] = curv_r

    # ── Finalise diagnostic fields ───────────────────────────────────────────────
    result["gate2_status"] = GATE2_STATUS_PASS
    result["gate2_failure_code"] = GATE2_FAIL_NONE
    result["gate2_confidence"] = _estimate_confidence(
        loop_count=1,               # we selected only one loop
        loop_vertices=int(len(loop)),
        is_watertight=bool(mesh.is_watertight),
    )
    return result
