"""
AURA PROJECT - Stage 2 Gate 1: Apex Detection
gate1_apex_detector.py

Purpose:
    Detects the breast apex (nipple projection point) as the local curvature
    maximum in the anterior breast region. The apex is a critical 3D landmark
    used to compute:
      - B4: base_height_mm (vertical: IMF to apex)
      - D1: projection_depth_mm (anterior: apex to chest wall)
      - E7: cup_band_ratio (derived from projection and base height)

    Gate 1 is CRITICAL for Stage 2 feature extraction. Without apex detection,
    cup height and depth cannot be specified, making pattern generation a
    manual guess.

Algorithm Approach:
    1. Define the breast region: anterior surface above IMF Y-level, within
       lateral bounds (C4L/C4R X-range), and restricted to Z > 0.1m (anterior).
    2. Compute local curvature for each vertex in the breast region using
       principal curvature analysis (Laplacian-based estimate).
    3. Find the vertex with maximum mean curvature.
    4. Return that vertex's 3D position as the apex.
    5. Optionally refine to the nearest mesh face centroid for smoothness.

Coordinate System:
    Y-up convention. Z points anterior (forward from chest). X is lateral.
    Units: metres (FitMatch native). Convert to mm in fit_graph.py.

Dependencies:
    - trimesh (mesh processing, Laplacian curvature)
    - numpy (numerical operations)
    - geometry_utils (shared coordinate utilities)

Limitations (Sprint 6 MVP):
    - Uses vertex-level Laplacian curvature (computationally simple)
    - Does NOT handle post-surgical or significant scarring morphologies
    - Assumes bilateral breasts (fails if one breast is missing)
    - Apex detection quality degrades on non-watertight meshes
      (but continues to run with degraded results)
"""

from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import trimesh

from utils.geometry_utils import MM_PER_METRE


# ── Gate 1 Status / Failure Codes ───────────────────────────────────────────

GATE1_STATUS_PASS = "PASS"
GATE1_STATUS_FALLBACK = "FALLBACK"
GATE1_STATUS_FAIL = "FAIL"

GATE1_FAIL_NONE = "NONE"
GATE1_FAIL_MISSING_IMF = "MISSING_IMF_LANDMARKS"
GATE1_FAIL_MISSING_NIPPLE = "MISSING_NIPPLE_LANDMARKS"
GATE1_FAIL_REGION_EMPTY = "REGION_EMPTY"
GATE1_FAIL_REGION_TOO_SMALL = "REGION_TOO_SMALL"
GATE1_FAIL_CURVATURE = "CURVATURE_COMPUTE_FAILED"
GATE1_FAIL_PROJECTION = "PROJECTION_BASELINE_NOT_FOUND"
GATE1_FAIL_PLAUSIBILITY = "PLAUSIBILITY_RANGE_FAIL"
GATE1_FAIL_UNEXPECTED = "UNEXPECTED_ERROR"


# ── Curvature Estimation ─────────────────────────────────────────────────────

def compute_vertex_curvatures(mesh: trimesh.Trimesh) -> np.ndarray:
    """
    Compute mean curvature at each vertex using the Laplacian-cotangent method.

    This is a simple proxy for local surface curvature. High curvature indicates
    a locally curved region (e.g., apex). Low curvature indicates a flat region
    (e.g., chest wall).

    Args:
        mesh: trimesh.Trimesh object (must have valid vertex normal data)

    Returns:
        np.ndarray of shape (n_vertices,) with mean curvature per vertex (scalar).
        Values are typically in range [0, ~1] for human-scale geometry.
        Higher values = more curved (sharper features).

    Notes:
        Uses trimesh's built-in vertex_normals and face connectivity.
        For each vertex, estimates curvature as the norm of the Laplacian
        of the surface normal (discrete differential geometry).
    """
    # Ensure mesh has vertex normals
    if not hasattr(mesh, 'vertex_normals') or mesh.vertex_normals is None:
        mesh.vertex_normals = mesh.vertex_normals  # Force recompute

    # Get the Laplacian of the vertex positions (sparse matrix)
    # This encodes local surface shape implicitly
    try:
        laplacian = trimesh.geometry.index_sparse(
            mesh.edges_unique,
            mesh.vertices,
            mesh.vertex_neighbors
        )
    except Exception:
        # Fallback: use a simpler mean curvature approximation
        laplacian = None

    if laplacian is None:
        # Fallback: compute curvature as deviation of vertex normal from
        # the average of neighboring vertex normals
        curvatures = np.zeros(len(mesh.vertices))
        for i, neighbors in enumerate(mesh.vertex_neighbors):
            if len(neighbors) == 0:
                continue
            neighbor_normals = mesh.vertex_normals[neighbors]
            my_normal = mesh.vertex_normals[i]
            # Curvature proxy: sum of angular deviations from neighbors
            deviations = np.linalg.norm(neighbor_normals - my_normal, axis=1)
            curvatures[i] = np.mean(deviations)
        return curvatures

    # If we have a Laplacian, compute the curvature via Laplacian norm
    # curvature ≈ ||Laplacian(vertex)||
    # For a mesh embedded in 3D, this is the mean curvature times the local area
    laplacian_positions = laplacian @ mesh.vertices
    curvatures = np.linalg.norm(laplacian_positions, axis=1)

    return curvatures


def find_breast_region_mask(
    mesh: trimesh.Trimesh,
    landmarks: Dict[str, List[float]],
) -> np.ndarray:
    """
    Identify vertices that are in the anterior breast region.

    Region is defined as:
      - Y > IMF_Y (above the inframammary fold)
      - X within [min(C4L_X, C4R_X), max(C4L_X, C4R_X)]  (within nipple horizontal bounds)
      - Z > Z_THRESHOLD (anterior surface, facing forward)

    Args:
        mesh: trimesh.Trimesh object
        landmarks: dict with keys 'imf_left', 'imf_right', 'nipple_left', 'nipple_right'

    Returns:
        Boolean np.ndarray of shape (n_vertices,) indicating which vertices
        are in the breast region.
    """
    lm = {k: np.array(v, dtype=float) for k, v in landmarks.items()}

    # Determine IMF Y-level
    if "imf_left" in lm and "imf_right" in lm:
        imf_y = (lm["imf_left"][1] + lm["imf_right"][1]) / 2.0
    elif "imf_midpoint" in lm:
        imf_y = lm["imf_midpoint"][1]
    else:
        raise ValueError("No IMF landmarks provided")

    # Determine X bounds from nipple lateral extent
    if "nipple_left" in lm and "nipple_right" in lm:
        x_min = min(lm["nipple_left"][0], lm["nipple_right"][0])
        x_max = max(lm["nipple_left"][0], lm["nipple_right"][0])
    elif "nipple_midpoint" in lm:
        # Both left and right at nipple_midpoint X position; use ±50mm as estimate
        x_centers = lm["nipple_midpoint"][0]
        x_min = x_centers - 0.05  # 50mm estimate in metres
        x_max = x_centers + 0.05
    else:
        raise ValueError("No nipple landmarks provided")

    Z_THRESHOLD = 0.10  # 100mm anterior to the mesh centroid/origin

    vertices = mesh.vertices
    mask = (
        (vertices[:, 1] > imf_y) &  # Above IMF
        (vertices[:, 0] >= x_min) & (vertices[:, 0] <= x_max) &  # Within X bounds
        (vertices[:, 2] > Z_THRESHOLD)  # Anterior surface
    )

    return mask


def detect_apex(
    mesh: trimesh.Trimesh,
    landmarks: Dict[str, List[float]],
) -> Optional[Tuple[np.ndarray, float, int, float]]:
    """
    Detect the breast apex (nipple projection point) as the high-curvature
    maximum in the anterior breast region.

    Args:
        mesh: trimesh.Trimesh object
        landmarks: dict with landmark positions (metres)

    Returns:
        Tuple of
          (apex_position: np.ndarray([x, y, z]),
           curvature_value: float,
           region_vertex_count: int,
           curvature_p95: float)
        or None if no apex could be detected (e.g., invalid region mask).

    Raises:
        ValueError if required landmarks are missing.

    Notes:
        - Apex position is returned in metres (same as mesh)
        - For fitting into fit_graph.py, multiply coordinates by MM_PER_METRE
        - If the breast region contains fewer than 10 vertices, returns None
          (likely a degenerate mesh or incorrect region bounds)
    """
    # Compute curvature at each vertex
    curvatures = compute_vertex_curvatures(mesh)

    # Identify vertices in the breast region
    breast_region_mask = find_breast_region_mask(mesh, landmarks)
    region_vertex_count = int(np.sum(breast_region_mask))
    if region_vertex_count < 10:
        return None

    # Filter to breast region only
    breast_region_curvatures = curvatures.copy()
    breast_region_curvatures[~breast_region_mask] = -np.inf  # Exclude non-breast vertices

    # Find the index of maximum curvature in the breast region
    apex_vertex_idx = np.argmax(breast_region_curvatures)

    # Safety check: if the max curvature is -inf, no valid apex was found
    if breast_region_curvatures[apex_vertex_idx] == -np.inf:
        return None

    # Retrieve apex coordinates
    apex_position = mesh.vertices[apex_vertex_idx].copy()
    apex_curvature = curvatures[apex_vertex_idx]
    region_curvatures = curvatures[breast_region_mask]
    curvature_p95 = float(np.percentile(region_curvatures, 95)) if len(region_curvatures) > 0 else 0.0

    # Optional: snap to nearest face centroid for smoothness
    # (This can help avoid single vertex outliers.)
    # For MVP, we'll use the vertex directly.

    return apex_position, float(apex_curvature), region_vertex_count, curvature_p95


def fallback_apex_from_landmarks(landmarks: Dict[str, List[float]]) -> Optional[np.ndarray]:
    """
    Fallback apex estimate when curvature-based detection fails.

    Priority:
      1) nipple_midpoint
      2) average(nipple_left, nipple_right)
    """
    lm = {k: np.array(v, dtype=float) for k, v in landmarks.items()}

    if "nipple_midpoint" in lm:
        return lm["nipple_midpoint"].copy()
    if "nipple_left" in lm and "nipple_right" in lm:
        return ((lm["nipple_left"] + lm["nipple_right"]) / 2.0).astype(float)
    return None


def estimate_gate1_confidence(
    region_vertex_count: int,
    apex_curvature: Optional[float],
    curvature_p95: Optional[float],
    is_watertight: bool,
    used_fallback: bool,
) -> float:
    """
    Heuristic confidence score in [0, 1] for Gate 1 output quality.
    """
    if used_fallback:
        return 0.35 if is_watertight else 0.25

    if apex_curvature is None or curvature_p95 is None:
        return 0.0

    density_term = min(region_vertex_count / 2500.0, 1.0) * 0.25
    curvature_scale = max(curvature_p95, 1e-8)
    peak_ratio = min(float(apex_curvature) / curvature_scale, 2.0)
    shape_term = min(peak_ratio / 2.0, 1.0) * 0.45
    base = 0.30 + density_term + shape_term
    if not is_watertight:
        base -= 0.10
    return round(float(np.clip(base, 0.0, 0.99)), 3)


# ── Apex-Derived Measurements ────────────────────────────────────────────────

def compute_base_height_mm(
    apex_position: np.ndarray,
    landmarks: Dict[str, List[float]],
) -> Optional[float]:
    """
    Compute B4: base_height_mm.

    Vertical distance from IMF to apex (in mm).

    Args:
        apex_position: 3D apex coordinates in metres
        landmarks: dict with 'imf_left', 'imf_right', 'imf_midpoint', etc.

    Returns:
        Base height in mm, or None if IMF Y-level cannot be determined.
    """
    lm = {k: np.array(v, dtype=float) for k, v in landmarks.items()}

    # Determine IMF Y-level
    if "imf_left" in lm and "imf_right" in lm:
        imf_y = (lm["imf_left"][1] + lm["imf_right"][1]) / 2.0
    elif "imf_midpoint" in lm:
        imf_y = lm["imf_midpoint"][1]
    else:
        return None

    apex_y = apex_position[1]

    # B4 = vertical distance from IMF to apex
    base_height_m = apex_y - imf_y
    base_height_mm = round(base_height_m * MM_PER_METRE, 1)

    return base_height_mm


def compute_projection_depth_mm(
    mesh: trimesh.Trimesh,
    apex_position: np.ndarray,
) -> Optional[float]:
    """
    Compute D1: projection_depth_mm.

    Anterior distance from apex to the chest wall baseline at the same XY position.

    The chest wall baseline is approximated as the posterior (lowest Z) surface
    point of the mesh at the same X and Y as the apex (within a small tolerance).

    Args:
        mesh: trimesh.Trimesh object
        apex_position: 3D apex coordinates in metres

    Returns:
        Projection depth in mm, or None if the baseline cannot be computed.

    Notes:
        Uses a band around apex XY ± 5mm (0.005m) to find the chest wall surface.
    """
    apex_x, apex_y, apex_z = apex_position

    BAND_RADIUS = 0.005  # ±5mm search band around apex XY

    # Find all vertices within the XY band of the apex
    vertices = mesh.vertices
    xy_distance = np.sqrt((vertices[:, 0] - apex_x) ** 2 + (vertices[:, 1] - apex_y) ** 2)
    band_mask = xy_distance <= BAND_RADIUS

    if np.sum(band_mask) == 0:
        # No vertices found in band; expand search
        BAND_RADIUS = 0.010  # ±10mm
        band_mask = xy_distance <= BAND_RADIUS

    if np.sum(band_mask) == 0:
        return None

    # Find the minimum Z in the band (posterior/lowest surface)
    z_Values_in_band = vertices[band_mask, 2]
    chest_wall_z = np.min(z_Values_in_band)

    # D1 = projection depth = apex Z - chest wall Z
    projection_depth_m = apex_z - chest_wall_z
    projection_depth_mm = round(projection_depth_m * MM_PER_METRE, 1)

    return projection_depth_mm


def compute_cup_band_ratio(
    base_height_mm: Optional[float],
    projection_depth_mm: Optional[float],
) -> Optional[float]:
    """
    Compute E7: cup_band_ratio.

    Derived measure: ratio of projection_depth to base_height.
    Indicates the cup's depth relative to its height.

    E7 = D1 (projection depth) / B4 (base height)

    A high ratio (e.g., 0.8) indicates a deep, narrow cup (like a torpedo shape).
    A low ratio (e.g., 0.3) indicates a shallow, tall cup (like a full-cup shape).

    Args:
        base_height_mm: B4 value (mm)
        projection_depth_mm: D1 value (mm)

    Returns:
        Cup-band ratio (dimensionless float), or None if either input is None.
    """
    if base_height_mm is None or projection_depth_mm is None:
        return None

    if base_height_mm <= 0:
        return None  # Safety check

    ratio = round(projection_depth_mm / base_height_mm, 3)
    return ratio


def enforce_gate1_plausibility(result: Dict[str, Any]) -> None:
    """
    Apply conservative plausibility checks to Gate 1 outputs.

    This prevents low-confidence fallback estimates from propagating extreme
    values into downstream cup geometry logic.
    """
    base_height = result.get("base_height_mm")
    projection = result.get("projection_depth_mm")
    cup_band = result.get("cup_band_ratio")

    # Conservative MVP guardrails (mm)
    if isinstance(base_height, (int, float)) and not (80.0 <= float(base_height) <= 450.0):
        result["base_height_mm"] = None
        base_height = None
        if result.get("gate1_failure_code") == GATE1_FAIL_NONE:
            result["gate1_failure_code"] = GATE1_FAIL_PLAUSIBILITY

    if isinstance(projection, (int, float)) and not (30.0 <= float(projection) <= 350.0):
        result["projection_depth_mm"] = None
        projection = None
        if result.get("gate1_failure_code") == GATE1_FAIL_NONE:
            result["gate1_failure_code"] = GATE1_FAIL_PLAUSIBILITY

    if isinstance(cup_band, (int, float)) and not (0.10 <= float(cup_band) <= 1.50):
        result["cup_band_ratio"] = None
        if result.get("gate1_failure_code") == GATE1_FAIL_NONE:
            result["gate1_failure_code"] = GATE1_FAIL_PLAUSIBILITY

    # Recompute E7 if either source changed.
    result["cup_band_ratio"] = compute_cup_band_ratio(
        result.get("base_height_mm"),
        result.get("projection_depth_mm"),
    )


# ── Integration Wrapper ──────────────────────────────────────────────────────

def extract_gate1_measurements(
    mesh: trimesh.Trimesh,
    landmarks: Dict[str, List[float]],
) -> Dict[str, Any]:
    """
    Extract all Gate 1 measurements (apex and derived fields).

    This is the main entry point for Gate 1 in the fit_graph extraction pipeline.

    Args:
        mesh: trimesh.Trimesh object
        landmarks: dict with landmark positions (metres)

    Returns:
        Dict with keys:
          - "apex_x_m", "apex_y_m", "apex_z_m": apex position (metres)
          - "base_height_mm": B4
          - "projection_depth_mm": D1
          - "cup_band_ratio": E7
          - "apex_curvature": (diagnostic, not in Fit Graph)

        All values that could not be computed are None.
    """
    result: Dict[str, Any] = {
        "apex_x_m": None,
        "apex_y_m": None,
        "apex_z_m": None,
        "base_height_mm": None,
        "projection_depth_mm": None,
        "cup_band_ratio": None,
        "apex_curvature": None,
        "gate1_status": GATE1_STATUS_FAIL,
        "gate1_failure_code": GATE1_FAIL_UNEXPECTED,
        "gate1_method": None,
        "gate1_confidence": 0.0,
    }

    # Quick landmark completeness pre-checks for explicit error codes
    has_imf = (
        ("imf_left" in landmarks and "imf_right" in landmarks)
        or "imf_midpoint" in landmarks
    )
    has_nipple = (
        ("nipple_left" in landmarks and "nipple_right" in landmarks)
        or "nipple_midpoint" in landmarks
    )
    if not has_imf:
        result["gate1_failure_code"] = GATE1_FAIL_MISSING_IMF
        return result
    if not has_nipple:
        result["gate1_failure_code"] = GATE1_FAIL_MISSING_NIPPLE
        return result

    apex_position: Optional[np.ndarray] = None
    apex_curvature: Optional[float] = None
    region_vertex_count = 0
    curvature_p95: Optional[float] = None
    used_fallback = False

    # Detect apex
    try:
        apex_detection = detect_apex(mesh, landmarks)
        if apex_detection is not None:
            apex_position, apex_curvature, region_vertex_count, curvature_p95 = apex_detection
            result["gate1_status"] = GATE1_STATUS_PASS
            result["gate1_failure_code"] = GATE1_FAIL_NONE
            result["gate1_method"] = "curvature_peak"
        else:
            fallback_apex = fallback_apex_from_landmarks(landmarks)
            if fallback_apex is None:
                result["gate1_failure_code"] = GATE1_FAIL_REGION_EMPTY
                return result
            apex_position = fallback_apex
            used_fallback = True
            result["gate1_status"] = GATE1_STATUS_FALLBACK
            result["gate1_failure_code"] = GATE1_FAIL_REGION_TOO_SMALL
            result["gate1_method"] = "landmark_fallback"
    except Exception as e:
        print(f"[Gate 1] Apex detection failed: {e}")
        fallback_apex = fallback_apex_from_landmarks(landmarks)
        if fallback_apex is None:
            result["gate1_failure_code"] = GATE1_FAIL_CURVATURE
            return result
        apex_position = fallback_apex
        used_fallback = True
        result["gate1_status"] = GATE1_STATUS_FALLBACK
        result["gate1_failure_code"] = GATE1_FAIL_CURVATURE
        result["gate1_method"] = "landmark_fallback"

    if apex_position is None:
        return result

    # Store apex coordinates
    result["apex_x_m"] = float(apex_position[0])
    result["apex_y_m"] = float(apex_position[1])
    result["apex_z_m"] = float(apex_position[2])
    if apex_curvature is not None:
        result["apex_curvature"] = float(apex_curvature)

    # Compute B4
    try:
        base_height = compute_base_height_mm(apex_position, landmarks)
        result["base_height_mm"] = base_height
    except Exception as e:
        print(f"[Gate 1] Base height computation failed: {e}")

    # Compute D1
    try:
        projection_depth = compute_projection_depth_mm(mesh, apex_position)
        result["projection_depth_mm"] = projection_depth
        if projection_depth is None and result["gate1_failure_code"] == GATE1_FAIL_NONE:
            result["gate1_failure_code"] = GATE1_FAIL_PROJECTION
    except Exception as e:
        print(f"[Gate 1] Projection depth computation failed: {e}")
        if result["gate1_failure_code"] == GATE1_FAIL_NONE:
            result["gate1_failure_code"] = GATE1_FAIL_PROJECTION

    # Compute E7 (derived)
    try:
        cup_band = compute_cup_band_ratio(result["base_height_mm"], result["projection_depth_mm"])
        result["cup_band_ratio"] = cup_band
    except Exception as e:
        print(f"[Gate 1] Cup-band ratio computation failed: {e}")

    # Confidence is derived from detection quality and mesh quality.
    result["gate1_confidence"] = estimate_gate1_confidence(
        region_vertex_count=region_vertex_count,
        apex_curvature=apex_curvature,
        curvature_p95=curvature_p95,
        is_watertight=bool(mesh.is_watertight),
        used_fallback=used_fallback,
    )

    enforce_gate1_plausibility(result)

    return result
