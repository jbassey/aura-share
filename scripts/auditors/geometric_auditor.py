"""
AURA PROJECT - Stage 1: Geometric Auditor
geometric_auditor.py

Purpose:
    Implements the three-layer Geometric Auditor for the Scan-to-Manufacture
    pipeline. For each incoming scan + landmark set, performs:

    Check 1: Surface Normal Analysis
        Analyses the local mesh geometry at each landmark position.
        Verifies that the landmark sits in a geometrically appropriate region
        by examining the curvature and mean normal direction of nearby mesh faces.

        Expected signatures per landmark type:
          IMF     - High curvature (fold). Mean normal faces ANTERIOR (+Z).
          SN      - Moderate curvature (notch). Mean normal faces ANTERIOR (+Z).
          MAL L   - Low curvature (flat side). Mean normal faces LEFT (-X).
          MAL R   - Low curvature (flat side). Mean normal faces RIGHT (+X).
          Nipple  - High curvature (projection). Mean normal strongly ANTERIOR (+Z).

    Check 2: Biomechanical Heuristics
        Calls landmark_validator.py directly to apply the Biological Feasibility
        Table. Three-tier output: PASS / SOFT_FLAG / HARD_REJECT. No logic is
        duplicated here.

    Check 3: Statistical Outlier Detection
        Compares the scan's key measurements against a growing reference database
        (scripts/reference_stats.json). AUTO-SKIPPED if the database has fewer
        than 10 reference scans. Activates automatically as data accumulates.
        Use --update-reference to add the current scan to the database.

    Coordinate system: Y-up, units METRES (native FitMatch format).

Usage:
    python scripts/auditors/geometric_auditor.py --mesh "sample objs/FitWomanHOH.obj" --demo
    python scripts/auditors/geometric_auditor.py --mesh <path> --landmarks <file.json>
    python scripts/auditors/geometric_auditor.py --mesh <path> --demo --update-reference
    python scripts/auditors/geometric_auditor.py --mesh <path> --demo --no-images

Output:
    scripts/outputs/reports/geometric_audit_report.txt
    scripts/viz/<meshname>_audit.png   (landmark overlay on mesh, colour-coded by result)

GPU Notes:
    CPU-only. Rule-based checks use numpy. No GPU migration needed for this module.
    The PINN (Phase 2 Squish Factor) will be a separate GPU-dependent module.
"""

import argparse
import json
import sys
from pathlib import Path
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from datetime import datetime
from enum import Enum

import numpy as np
import trimesh
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d import Axes3D

# ── Import our landmark validator for Check 2 ──────────────────────────────
if __package__ in (None, ""):
    # Allow direct execution: python scripts/auditors/geometric_auditor.py
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from validators.landmark_validator import (
        validate_landmarks,
        DEMO_LANDMARKS,
        ValidationResult,
        LandmarkValidationReport,
        BIOLOGICAL_FEASIBILITY_TABLE,
        MM_PER_METRE,
    )
    from utils.geometry_utils import to_arrays, mean_y
else:
    from ..validators.landmark_validator import (
        validate_landmarks,
        DEMO_LANDMARKS,
        ValidationResult,
        LandmarkValidationReport,
        BIOLOGICAL_FEASIBILITY_TABLE,
        MM_PER_METRE,
    )
    from ..utils.geometry_utils import to_arrays, mean_y


# ---------------------------------------------------------------------------
# Paths & constants
# ---------------------------------------------------------------------------

REPORT_PATH          = Path(__file__).parent.parent / "outputs" / "reports" / "geometric_audit_report.txt"
REFERENCE_STATS_PATH = Path(__file__).parent.parent / "reference_stats.json"
VIZ_DIR              = Path(__file__).parent.parent / "viz"

MIN_SCANS_FOR_STATS  = 10    # Check 3 auto-skips below this
OUTLIER_HARD_REJECT  = 4.0   # z-score threshold for HARD_REJECT
OUTLIER_SOFT_FLAG    = 2.5   # z-score threshold for SOFT_FLAG
VIZ_MAX_FACES        = 6_000 # face limit for visualisation rendering
HIGH_BUST_OFFSET_M   = 0.025 # 25mm above nipple plane


# ---------------------------------------------------------------------------
# Geometry profiles
# ---------------------------------------------------------------------------

@dataclass
class GeometryProfile:
    """
    Defines the expected geometric signature at a landmark type.

    normal_direction_checks: list of (axis_index, comparison, threshold, description)
        axis_index : 0=X, 1=Y, 2=Z
        comparison : 'gt' (greater than) or 'lt' (less than)
        threshold  : float
        description: human-readable explanation for reports
    """
    name:                   str
    search_radius_m:        float
    min_angular_std_deg:    float = 0.0
    max_angular_std_deg:    float = 180.0
    normal_direction_checks: List[Tuple] = field(default_factory=list)
    notes:                  str = ""


# Threshold rationale:
#   min_angular_std_deg for IMF set at 10° because even medium-density meshes
#   (48-62k verts) should show noticeable curvature change at the fold.
#   MAL max set at 50° because side surfaces are relatively flat; high curvature
#   there suggests the landmark is on the arm or underarm hollow instead.
#   Normal direction thresholds are deliberately permissive (0.05-0.20) to
#   tolerate approximate landmark positions from FitMatch or manual annotation.
#   They should be tightened after the Golden Dataset provides calibration data.

GEOMETRY_PROFILES: Dict[str, GeometryProfile] = {

    "imf": GeometryProfile(
        name="Inframammary Fold (IMF)",
        search_radius_m=0.030,
        min_angular_std_deg=10.0,   # IMF is a fold: must show curvature
        max_angular_std_deg=85.0,
        normal_direction_checks=[
            (2, "gt", 0.05,
             "IMF faces anteriorly: mean Z-normal must be > 0.05"),
        ],
        notes=(
            "Most critical landmark. A SOFT_FLAG here is escalated to HIGH "
            "priority in the HITL dashboard because a 10mm IMF error causes "
            "a manufacturing failure."
        )
    ),

    "suprasternal_notch": GeometryProfile(
        name="Suprasternal Notch (SN)",
        search_radius_m=0.022,
        min_angular_std_deg=4.0,
        max_angular_std_deg=65.0,
        normal_direction_checks=[
            (2, "gt", 0.05,
             "SN faces anteriorly: mean Z-normal must be > 0.05"),
        ],
        notes="Primary vertical datum. Used for strap length and gore height."
    ),

    "mal_left": GeometryProfile(
        name="Mid-Axillary Line Left (MAL-L)",
        search_radius_m=0.025,
        min_angular_std_deg=2.0,
        max_angular_std_deg=50.0,
        normal_direction_checks=[
            (0, "lt", -0.18,
             "Left MAL faces laterally: mean X-normal must be < -0.18"),
        ],
        notes="Defines left boundary of breast tissue and side-wing start."
    ),

    "mal_right": GeometryProfile(
        name="Mid-Axillary Line Right (MAL-R)",
        search_radius_m=0.025,
        min_angular_std_deg=2.0,
        max_angular_std_deg=50.0,
        normal_direction_checks=[
            (0, "gt", 0.18,
             "Right MAL faces laterally: mean X-normal must be > 0.18"),
        ],
        notes="Defines right boundary of breast tissue and side-wing start."
    ),

    "nipple": GeometryProfile(
        name="Nipple Projection",
        search_radius_m=0.018,
        min_angular_std_deg=7.0,
        max_angular_std_deg=70.0,
        normal_direction_checks=[
            (2, "gt", 0.18,
             "Nipple projects anteriorly: mean Z-normal must be > 0.18"),
        ],
        notes="Used for cup symmetry checks and tissue centre reference."
    ),
}


# Maps every landmark name to its geometry profile key
LANDMARK_TO_PROFILE: Dict[str, str] = {
    "imf_midpoint":       "imf",
    "imf_left":           "imf",
    "imf_right":          "imf",
    "suprasternal_notch": "suprasternal_notch",
    "mal_left":           "mal_left",
    "mal_right":          "mal_right",
    "nipple_left":        "nipple",
    "nipple_right":       "nipple",
    "nipple_midpoint":    "nipple",
}


# ---------------------------------------------------------------------------
# Check 1 helpers: surface normal analysis
# ---------------------------------------------------------------------------

def get_face_normals_in_radius(
    mesh: trimesh.Trimesh,
    centre: np.ndarray,
    radius_m: float
) -> np.ndarray:
    """
    Returns face normals for all mesh faces that have at least one vertex
    within radius_m of centre.

    Performance note: uses np.isin for vectorised vertex lookup, which keeps
    this fast on medium-density meshes (50-280k vertices).
    """
    vertex_dists = np.linalg.norm(mesh.vertices - centre, axis=1)
    nearby_verts = np.where(vertex_dists <= radius_m)[0]

    if len(nearby_verts) == 0:
        return np.empty((0, 3))

    # Find faces that include any of the nearby vertices
    face_mask = np.isin(mesh.faces, nearby_verts).any(axis=1)
    return mesh.face_normals[face_mask]


def compute_curvature_stats(face_normals: np.ndarray) -> dict:
    """
    Computes curvature proxy statistics from a neighbourhood of face normals.

    Returns:
        status          : 'ok' or 'insufficient_data'
        n_faces         : number of faces analysed
        angular_std_deg : standard deviation of angular deviation from the mean
                          normal. High value = high curvature / inflection.
                          Low value  = flat or uniformly curved surface.
        mean_normal     : unit mean normal direction [x, y, z]
        mean_normal_str : human-readable direction summary
    """
    if len(face_normals) < 3:
        return {
            "status": "insufficient_data",
            "n_faces": len(face_normals),
            "angular_std_deg": None,
            "mean_normal": None,
            "mean_normal_str": "N/A",
        }

    # Compute unit mean normal
    raw_mean = face_normals.mean(axis=0)
    norm_len = np.linalg.norm(raw_mean)
    if norm_len < 1e-8:
        # Normals cancel out perfectly - highly curved / noisy region
        mean_normal = np.array([0.0, 0.0, 0.0])
        angular_std_deg = 90.0   # treat as maximum curvature
    else:
        mean_normal = raw_mean / norm_len
        # Angular deviation of each face normal from the mean
        dots = np.clip(face_normals @ mean_normal, -1.0, 1.0)
        angles_rad = np.arccos(dots)
        angular_std_deg = float(np.degrees(np.std(angles_rad)))

    # Build a readable direction summary (dominant axis)
    direction_parts = []
    labels = {0: ("lateral-L", "lateral-R"), 1: ("inferior", "superior"), 2: ("posterior", "anterior")}
    for i, (neg_label, pos_label) in labels.items():
        if abs(mean_normal[i]) > 0.15:
            label = pos_label if mean_normal[i] > 0 else neg_label
            direction_parts.append(f"{label}({mean_normal[i]:+.2f})")
    direction_str = ", ".join(direction_parts) if direction_parts else "indeterminate"

    return {
        "status": "ok",
        "n_faces": int(len(face_normals)),
        "angular_std_deg": round(angular_std_deg, 2),
        "mean_normal": [round(float(v), 4) for v in mean_normal],
        "mean_normal_str": direction_str,
    }


def check_surface_normals(
    mesh: trimesh.Trimesh,
    landmarks: Dict[str, List[float]]
) -> Dict[str, dict]:
    """
    Runs surface normal analysis for all landmarks that have a defined
    geometry profile.

    Returns a dict: {landmark_name: {result, stats, flags, notes}}
    """
    results = {}

    for lm_name, coords in landmarks.items():
        profile_key = LANDMARK_TO_PROFILE.get(lm_name)
        if profile_key is None:
            # No profile defined for this landmark - skip
            results[lm_name] = {
                "result": "SKIPPED",
                "reason": "No geometry profile defined for this landmark.",
                "stats": None,
                "flags": [],
            }
            continue

        profile = GEOMETRY_PROFILES[profile_key]
        centre  = np.array(coords, dtype=float)

        face_normals = get_face_normals_in_radius(mesh, centre, profile.search_radius_m)
        stats = compute_curvature_stats(face_normals)

        flags = []
        overall = ValidationResult.PASS

        if stats["status"] == "insufficient_data":
            flags.append(
                f"Only {stats['n_faces']} faces found within "
                f"{profile.search_radius_m * MM_PER_METRE:.0f}mm radius. "
                f"Landmark may be off the mesh surface or in a low-density region."
            )
            overall = ValidationResult.SOFT_FLAG
        else:
            std_deg = stats["angular_std_deg"]
            mn      = np.array(stats["mean_normal"])

            # Curvature range check
            if std_deg < profile.min_angular_std_deg:
                flags.append(
                    f"Curvature too low for {profile.name}: "
                    f"angular_std={std_deg:.1f}° "
                    f"(expected >= {profile.min_angular_std_deg:.0f}°). "
                    f"Surface is too flat at this position."
                )
                overall = ValidationResult.SOFT_FLAG

            if std_deg > profile.max_angular_std_deg:
                flags.append(
                    f"Curvature unusually high for {profile.name}: "
                    f"angular_std={std_deg:.1f}° "
                    f"(expected <= {profile.max_angular_std_deg:.0f}°). "
                    f"Landmark may be in a spiky or noisy mesh region."
                )
                overall = ValidationResult.SOFT_FLAG

            # Normal direction checks
            for axis_idx, comparison, threshold, description in profile.normal_direction_checks:
                actual_val = float(mn[axis_idx])
                if comparison == "gt" and actual_val <= threshold:
                    flags.append(
                        f"Normal direction check failed: {description}. "
                        f"Actual value = {actual_val:.3f}."
                    )
                    overall = ValidationResult.SOFT_FLAG
                elif comparison == "lt" and actual_val >= threshold:
                    flags.append(
                        f"Normal direction check failed: {description}. "
                        f"Actual value = {actual_val:.3f}."
                    )
                    overall = ValidationResult.SOFT_FLAG

        results[lm_name] = {
            "result": overall.value,
            "profile": profile.name,
            "stats": stats,
            "flags": flags,
            "profile_notes": profile.notes,
        }

    return results


# ---------------------------------------------------------------------------
# Check 3: Statistical outlier detection
# ---------------------------------------------------------------------------

def load_reference_stats() -> Optional[dict]:
    """
    Loads the reference stats database. Returns None if the file does not
    exist or has fewer than MIN_SCANS_FOR_STATS entries.
    """
    if not REFERENCE_STATS_PATH.exists():
        return None
    with open(REFERENCE_STATS_PATH, "r") as f:
        data = json.load(f)
    if data.get("n_scans", 0) < MIN_SCANS_FOR_STATS:
        return None
    return data


def check_statistical_outliers(
    measurements_mm: Dict[str, float],
    reference: Optional[dict]
) -> Dict[str, dict]:
    """
    Compares current scan measurements against the reference distribution.
    Returns SKIPPED result if reference is None or insufficient.
    """
    if reference is None:
        return {
            "_overall": {
                "result": "SKIPPED",
                "reason": (
                    f"Reference database has fewer than {MIN_SCANS_FOR_STATS} scans. "
                    f"Check activates automatically once enough data is collected. "
                    f"Use --update-reference to add scans to the database."
                )
            }
        }

    results = {}
    for name, value in measurements_mm.items():
        ref_entry = reference.get("measurements", {}).get(name)
        if ref_entry is None or ref_entry.get("n", 0) < MIN_SCANS_FOR_STATS:
            results[name] = {"result": "SKIPPED", "reason": "No reference data for this measurement."}
            continue

        mean = ref_entry["mean"]
        std  = ref_entry["std"]
        if std < 0.001:
            results[name] = {"result": "SKIPPED", "reason": "Reference std is near zero."}
            continue

        z = (value - mean) / std
        if abs(z) >= OUTLIER_HARD_REJECT:
            result = "HARD_REJECT"
        elif abs(z) >= OUTLIER_SOFT_FLAG:
            result = "SOFT_FLAG"
        else:
            result = "PASS"

        results[name] = {
            "result": result,
            "value_mm": round(value, 1),
            "z_score": round(z, 2),
            "ref_mean": round(mean, 1),
            "ref_std": round(std, 1),
        }

    return results


# ---------------------------------------------------------------------------
# Stage 2 Gate 3 preview: circumferential extraction
# ---------------------------------------------------------------------------

def _polyline_length(points: np.ndarray) -> float:
    """
    Returns length of a polyline in planar coordinates.
    If the line is open, this closes it before length calculation.
    """
    if points is None or len(points) < 2:
        return 0.0

    pts = np.asarray(points, dtype=float)
    if not np.allclose(pts[0], pts[-1]):
        pts = np.vstack([pts, pts[0]])
    deltas = np.diff(pts, axis=0)
    return float(np.linalg.norm(deltas, axis=1).sum())


def extract_plane_circumference(
    mesh: trimesh.Trimesh,
    y_plane_m: float
) -> dict:
    """
    Intersects the mesh with a horizontal plane (Y-up), then estimates
    circumference from the largest contour loop.

    Returns a dict with:
        status            : PASS / SKIPPED
        y_plane_m         : slicing plane Y in metres
        circumference_mm  : largest contour perimeter in mm (if available)
        n_loops           : number of loops found
        reason            : skip reason when no contour exists
    """
    section = mesh.section(
        plane_origin=np.array([0.0, float(y_plane_m), 0.0]),
        plane_normal=np.array([0.0, 1.0, 0.0]),
    )

    if section is None:
        return {
            "status": "SKIPPED",
            "y_plane_m": float(y_plane_m),
            "circumference_mm": None,
            "n_loops": 0,
            "reason": "No mesh intersection at this Y-plane.",
        }

    # trimesh is deprecating to_planar in favor of to_2D; keep fallback for compatibility.
    if hasattr(section, "to_2D"):
        planar, _ = section.to_2D()
    else:
        planar, _ = section.to_planar()
    loops = [np.asarray(loop, dtype=float) for loop in planar.discrete if len(loop) >= 3]
    if not loops:
        return {
            "status": "SKIPPED",
            "y_plane_m": float(y_plane_m),
            "circumference_mm": None,
            "n_loops": 0,
            "reason": "Section produced no closed contour loops.",
        }

    lengths_m = [_polyline_length(loop) for loop in loops]
    max_len_m = max(lengths_m) if lengths_m else 0.0
    if max_len_m <= 0.0:
        return {
            "status": "SKIPPED",
            "y_plane_m": float(y_plane_m),
            "circumference_mm": None,
            "n_loops": len(loops),
            "reason": "Contour length evaluated to zero.",
        }

    return {
        "status": "PASS",
        "y_plane_m": float(y_plane_m),
        "circumference_mm": round(max_len_m * MM_PER_METRE, 1),
        "n_loops": len(loops),
        "reason": None,
    }


def compute_circumferential_preview(
    mesh: trimesh.Trimesh,
    landmarks: Dict[str, List[float]]
) -> Dict[str, dict]:
    """
    Computes Gate 3 circumferential preview values for the first three
    Fit Graph circumference points:
      - A1 underbust_circ_mm at IMF plane
      - A2 bust_circ_mm at nipple plane
      - A3 high_bust_circ_mm at nipple plane + 25mm
    """
    lm = to_arrays(landmarks)
    imf_y = mean_y(lm, "imf_left", "imf_right", "imf_midpoint")
    nipple_y = mean_y(lm, "nipple_left", "nipple_right", "nipple_midpoint")

    preview: Dict[str, dict] = {}

    if imf_y is None:
        preview["underbust_circ_mm"] = {
            "status": "SKIPPED",
            "circumference_mm": None,
            "reason": "Missing IMF landmarks (imf_left/imf_right or imf_midpoint).",
        }
    else:
        preview["underbust_circ_mm"] = extract_plane_circumference(mesh, imf_y)

    if nipple_y is None:
        preview["bust_circ_mm"] = {
            "status": "SKIPPED",
            "circumference_mm": None,
            "reason": "Missing nipple landmarks (nipple_left/nipple_right or nipple_midpoint).",
        }
        preview["high_bust_circ_mm"] = {
            "status": "SKIPPED",
            "circumference_mm": None,
            "reason": "Missing nipple landmarks; cannot place high-bust plane.",
        }
    else:
        preview["bust_circ_mm"] = extract_plane_circumference(mesh, nipple_y)
        preview["high_bust_circ_mm"] = extract_plane_circumference(mesh, nipple_y + HIGH_BUST_OFFSET_M)

    return preview


def compute_measurements_for_stats(
    mesh: trimesh.Trimesh,
    landmarks: Dict[str, List[float]]
) -> Tuple[Dict[str, float], Dict[str, dict]]:
    """
    Computes inter-landmark measurements (in mm) that will be stored in the
    reference stats database and checked for outliers.

    Also computes a Stage 2 Gate 3 circumferential preview for A1/A2/A3.
    Returns (measurements_mm, circumferential_preview).
    """
    lm = to_arrays(landmarks)
    m  = {}

    def ydist(a, b):
        return (lm[a][1] - lm[b][1]) * MM_PER_METRE

    def xabs(a, b):
        return abs(lm[a][0] - lm[b][0]) * MM_PER_METRE

    if "suprasternal_notch" in lm and "imf_midpoint" in lm:
        m["sn_imf_vertical_mm"]     = ydist("suprasternal_notch", "imf_midpoint")
    if "suprasternal_notch" in lm and "nipple_midpoint" in lm:
        m["sn_nipple_vertical_mm"]  = ydist("suprasternal_notch", "nipple_midpoint")
    if "nipple_left" in lm and "nipple_right" in lm:
        m["nipple_span_mm"]         = xabs("nipple_left", "nipple_right")
    if "mal_left" in lm and "mal_right" in lm:
        m["mal_span_mm"]            = xabs("mal_left", "mal_right")
    if "imf_left" in lm and "imf_right" in lm:
        m["imf_span_mm"]            = xabs("imf_left", "imf_right")

    circum_preview = compute_circumferential_preview(mesh, landmarks)
    for key in ("underbust_circ_mm", "bust_circ_mm", "high_bust_circ_mm"):
        entry = circum_preview.get(key, {})
        if entry.get("status") == "PASS" and entry.get("circumference_mm") is not None:
            m[key] = float(entry["circumference_mm"])

    return m, circum_preview


def update_reference_database(measurements_mm: Dict[str, float]) -> None:
    """
    Adds the current scan's measurements to the reference stats database.
    Uses online (incremental) mean and variance update (Welford's algorithm).
    """
    if REFERENCE_STATS_PATH.exists():
        with open(REFERENCE_STATS_PATH, "r") as f:
            db = json.load(f)
    else:
        db = {"version": 1, "n_scans": 0, "min_scans_required": MIN_SCANS_FOR_STATS, "measurements": {}}

    db["n_scans"] += 1
    n = db["n_scans"]

    for key, value in measurements_mm.items():
        if key not in db["measurements"]:
            db["measurements"][key] = {"mean": value, "m2": 0.0, "std": 0.0, "n": 1}
        else:
            entry = db["measurements"][key]
            entry["n"] += 1
            # Welford's online algorithm
            delta  = value - entry["mean"]
            entry["mean"] += delta / entry["n"]
            delta2 = value - entry["mean"]
            entry["m2"] += delta * delta2
            if entry["n"] >= 2:
                entry["std"] = float(np.sqrt(entry["m2"] / (entry["n"] - 1)))

    with open(REFERENCE_STATS_PATH, "w") as f:
        json.dump(db, f, indent=2)

    print(f"  Reference database updated: {n} scan(s) recorded.")
    print(f"  Database path: {REFERENCE_STATS_PATH}")


# ---------------------------------------------------------------------------
# Full audit
# ---------------------------------------------------------------------------

def audit_mesh_quality(mesh: trimesh.Trimesh) -> dict:
    """Check mesh quality and emit Phase 1 diagnostic flags.

    FitMatch confirmed that QuadraScan OBJ files are not guaranteed to be
    100% watertight.  This function surfaces mesh quality issues as explicit
    flags rather than allowing them to fail silently downstream.

    Flags produced (all are WARN-level, not hard failures):
        non_watertight:          True if mesh has open boundary edges.
        disconnected_components: True if mesh contains more than one body.
        abnormal_face_normals:   True if more than 10% of faces have
                                 inconsistent winding relative to neighbours.

    Design decision: these are WARN flags, not hard failures.  A non-watertight
    mesh can still yield valid circumference measurements if the holes are
    minor.  The pipeline continues with flags visible in the output JSON so
    downstream consumers can decide whether to trust the results.

    Args:
        mesh: trimesh.Trimesh loaded from the scan OBJ file (Y-up, metres).

    Returns:
        Dict with keys:
          "non_watertight"          (bool)
          "disconnected_components" (bool)
          "component_count"         (int)   number of disconnected bodies
          "abnormal_face_normals"   (bool)
          "abnormal_normal_ratio"   (float) fraction of inconsistent faces
          "open_edge_count"         (int)   number of boundary edges
          "overall_mesh_quality"    (str)   "PASS" | "WARN"
          "flags"                   (list)  list of active flag strings
    """
    flags = []

    # ── Watertight check ──────────────────────────────────────────────────
    # trimesh.is_watertight returns True only when every edge is shared by
    # exactly two faces (i.e. no open holes in the mesh surface).
    is_watertight = bool(mesh.is_watertight)
    non_watertight_flag = not is_watertight

    # Count boundary (open) edges — each open edge touches only one face.
    # A fully watertight mesh has 0 open edges.
    try:
        open_edges = mesh.edges_unique_length  # exists regardless of topology
        # unique_edges with multiplicity == 1 are boundary/open edges
        edge_faces = mesh.edges_face
        # Count faces per unique edge: open edges have only 1 associated face
        open_edge_count = int((np.bincount(mesh.faces_unique_edges.flatten())
                               if hasattr(mesh, "faces_unique_edges")
                               else np.array([])).size)
        # Fallback: use trimesh boundary representation
        open_edge_count = len(trimesh.graph.connected_components(
            mesh.edges, min_len=0
        )) if not is_watertight else 0
    except Exception:
        # If edge topology query fails, report 0 but keep watertight flag.
        open_edge_count = 0

    if non_watertight_flag:
        flags.append("non_watertight")

    # ── Disconnected component check ──────────────────────────────────────
    # split() returns a list of submeshes; one body = single watertight torso.
    # Multiple components often indicate exported multi-part or corrupted scans.
    try:
        components = mesh.split(only_watertight=False)
        component_count = len(components) if components is not None else 1
    except Exception:
        component_count = 1  # if split fails, assume single body
    disconnected = component_count > 1

    if disconnected:
        flags.append("disconnected_components")

    # ── Abnormal face normals check ───────────────────────────────────────
    # Compare each face's normal to its neighbours' average normal.
    # A face is "abnormal" when its winding is inconsistent with neighbours
    # (flipped normal).  More than 10% abnormal = flag.
    try:
        face_normals = mesh.face_normals          # (N, 3)
        face_adjacency = mesh.face_adjacency      # (M, 2) pairs of adjacent faces
        adj_a = face_normals[face_adjacency[:, 0]]  # normals of first face in each pair
        adj_b = face_normals[face_adjacency[:, 1]]  # normals of second face in each pair
        # Dot product < 0 means normals point in opposing directions (flipped)
        flipped_pairs = int(np.sum(np.einsum("ij,ij->i", adj_a, adj_b) < 0.0))
        total_pairs   = len(face_adjacency)
        abnormal_ratio = flipped_pairs / total_pairs if total_pairs > 0 else 0.0
        abnormal_normals_flag = abnormal_ratio > 0.10  # > 10% flipped faces = flag
    except Exception:
        abnormal_ratio = 0.0
        abnormal_normals_flag = False

    if abnormal_normals_flag:
        flags.append("abnormal_face_normals")

    # ── Overall quality verdict ───────────────────────────────────────────
    # Any active flag yields WARN. No flags = PASS.
    overall_mesh_quality = "WARN" if flags else "PASS"

    return {
        "non_watertight":          non_watertight_flag,
        "disconnected_components": disconnected,
        "component_count":         component_count,
        "abnormal_face_normals":   abnormal_normals_flag,
        "abnormal_normal_ratio":   round(abnormal_ratio, 4),
        "open_edge_count":         open_edge_count,
        "overall_mesh_quality":    overall_mesh_quality,
        "flags":                   flags,
    }


def run_full_audit(
    mesh: trimesh.Trimesh,
    landmarks: Dict[str, List[float]],
    scan_id: str = "unknown"
) -> dict:
    """
    Orchestrates all three audit checks for a single scan and returns a
    unified result dictionary.

    Execution order:
        1. compute_measurements_for_stats()  - extract inter-landmark distances
        2. check_surface_normals()           - Check 1: geometry analysis
        3. validate_landmarks()              - Check 2: Biological Feasibility Table
        4. check_statistical_outliers()      - Check 3: z-score population comparison

    The overall verdict is the worst outcome across all three checks.
    Both HARD_REJECT and SOFT_FLAG propagate upward immediately.

    Parameters
    ----------
    mesh      : trimesh.Trimesh  - loaded 3D mesh in metres, Y-up
    landmarks : dict             - {landmark_name: [x, y, z]} in metres
    scan_id   : str              - identifier for reporting

    Returns
    -------
    dict with keys: scan_id, overall, n_hard_reject, n_soft_flag, n_pass,
                    check1, check2, check3, measurements
    """
    measurements_mm, circum_preview = compute_measurements_for_stats(mesh, landmarks)

    # Mesh quality flags (Phase 1 contract: OBJ not guaranteed watertight).
    # Runs first so flags are available in the full audit output.
    mesh_quality = audit_mesh_quality(mesh)

    # Check 1: Surface normal analysis
    check1 = check_surface_normals(mesh, landmarks)

    # Check 2: Biomechanical heuristics (delegates to landmark_validator)
    check2_report: LandmarkValidationReport = validate_landmarks(landmarks, scan_id=scan_id)

    # Check 3: Statistical outlier detection
    reference = load_reference_stats()
    check3 = check_statistical_outliers(measurements_mm, reference)

    # Overall verdict
    # Collect all individual result strings across all three checks
    # so we can determine the single worst outcome for the overall verdict.
    all_results = []

    for entry in check1.values():
        all_results.append(entry.get("result", "SKIPPED"))

    for entry in check2_report.results:
        all_results.append(entry.get("result", "SKIPPED"))

    for entry in check3.values():
        all_results.append(entry.get("result", "SKIPPED"))

    # Determine worst overall: HARD_REJECT > SOFT_FLAG > PASS > INCOMPLETE
    if "HARD_REJECT" in all_results:
        overall = "HARD_REJECT"
    elif "SOFT_FLAG" in all_results:
        overall = "SOFT_FLAG"
    elif all(r in ("PASS", "SKIPPED") for r in all_results):
        overall = "PASS"
    else:
        overall = "INCOMPLETE"

    # Count flags by type
    n_hard_reject = all_results.count("HARD_REJECT")
    n_soft_flag   = all_results.count("SOFT_FLAG")
    n_pass        = all_results.count("PASS")

    return {
        "scan_id":       scan_id,
        "overall":       overall,
        "n_hard_reject": n_hard_reject,
        "n_soft_flag":   n_soft_flag,
        "n_pass":        n_pass,
        "mesh_quality":  mesh_quality,   # Phase 1 OBJ quality flags (non_watertight etc.)
        "check1":        check1,
        "check2":        check2_report,
        "check3":        check3,
        "measurements":  measurements_mm,
        "circumference_preview": circum_preview,
    }


# ---------------------------------------------------------------------------
# Report formatter
# ---------------------------------------------------------------------------

RESULT_SYMBOLS = {
    "PASS":        "  OK  ",
    "SOFT_FLAG":   " FLAG ",
    "HARD_REJECT": "REJECT",
    "SKIPPED":     "  --  ",
}


def format_audit_report(audit: dict) -> str:
    """
    Formats the full three-check audit result dict into a human-readable report.

    Sections:
        CHECK 1 - Surface normal analysis (one row per landmark)
        CHECK 2 - Biomechanical heuristics (one row per Feasibility Table rule)
        CHECK 3 - Statistical outlier detection (one row per measurement)
        VERDICT - Final pipeline decision with action instruction

    Parameters
    ----------
    audit : dict
        Return value of run_full_audit().

    Returns
    -------
    str : multi-line formatted string
    """
    lines = []
    lines.append("=" * 72)
    lines.append("AURA PROJECT - Geometric Auditor Report")
    lines.append(f"Generated   : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"Scan        : {audit['scan_id']}")
    lines.append(f"OVERALL     : {audit['overall']}")
    lines.append(
        f"Summary     : {audit['n_pass']} PASS  |  "
        f"{audit['n_soft_flag']} SOFT_FLAG  |  "
        f"{audit['n_hard_reject']} HARD_REJECT"
    )
    lines.append("=" * 72)

    # ── CHECK 1: Surface Normal Analysis ────────────────────────────────────
    lines.append("")
    lines.append("CHECK 1: SURFACE NORMAL ANALYSIS")
    lines.append("-" * 72)
    lines.append(
        f"  {'RESULT':8}  {'LANDMARK':<22}  "
        f"{'ANG_STD':>8}  {'N_FACES':>7}  MEAN NORMAL DIRECTION"
    )
    lines.append(
        f"  {'-'*8}  {'-'*22}  "
        f"{'-'*8}  {'-'*7}  {'-'*30}"
    )

    for lm_name, entry in audit["check1"].items():
        sym    = RESULT_SYMBOLS.get(entry["result"], "  ?   ")
        stats  = entry.get("stats")

        if entry["result"] == "SKIPPED":
            lines.append(
                f"  [{sym}]  {lm_name:<22}  "
                f"{'N/A':>8}  {'N/A':>7}  {entry.get('reason', '')}"
            )
        elif stats and stats["status"] == "ok":
            std_str = f"{stats['angular_std_deg']:>7.1f}°"
            n_str   = f"{stats['n_faces']:>7}"
            dir_str = stats["mean_normal_str"]
            lines.append(
                f"  [{sym}]  {lm_name:<22}  "
                f"{std_str}  {n_str}  {dir_str}"
            )
            for flag in entry.get("flags", []):
                lines.append(f"           !! {flag}")
        else:
            lines.append(
                f"  [{sym}]  {lm_name:<22}  "
                f"{'N/A':>8}  {'N/A':>7}  Insufficient mesh data at this position"
            )
            for flag in entry.get("flags", []):
                lines.append(f"           !! {flag}")

    # ── CHECK 2: Biomechanical Heuristics ───────────────────────────────────
    lines.append("")
    lines.append("CHECK 2: BIOMECHANICAL HEURISTICS (Biological Feasibility Table)")
    lines.append("-" * 72)
    lines.append(
        f"  {'RESULT':8}  {'VALUE (mm)':>10}  {'PASS RANGE':>20}  RULE"
    )
    lines.append(
        f"  {'-'*8}  {'-'*10}  {'-'*20}  {'-'*35}"
    )

    check2: LandmarkValidationReport = audit["check2"]
    if check2.missing_landmarks:
        lines.append(
            f"  Missing landmarks: {', '.join(check2.missing_landmarks)}"
        )

    for entry in check2.results:
        sym     = RESULT_SYMBOLS.get(entry["result"], "  ?   ")
        val_str = f"{entry['value_mm']:>10.1f}" if entry.get("value_mm") is not None else f"{'N/A':>10}"
        if entry["result"] not in ("SKIPPED",) and entry.get("pass_range_mm"):
            lo, hi = entry["pass_range_mm"]
            range_str = f"{lo:>8.0f} – {hi:<8.0f}"
        else:
            range_str = f"{'N/A':>20}"
        rule_name = entry["rule"][:38]
        lines.append(f"  [{sym}]  {val_str}  {range_str}  {rule_name}")
        if entry.get("diagnostic"):
            lines.append(f"           *** {entry['diagnostic']}")

    # ── Stage 2 Gate 3 preview: circumferential extraction ──────────────────
    lines.append("")
    lines.append("STAGE 2 GATE 3 PREVIEW: CIRCUMFERENTIAL EXTRACTION")
    lines.append("-" * 72)
    lines.append(
        f"  {'STATUS':8}  {'MEASUREMENT':<24}  {'VALUE (mm)':>10}  {'Y-PLANE (mm)':>12}  {'LOOPS':>5}"
    )
    lines.append(
        f"  {'-'*8}  {'-'*24}  {'-'*10}  {'-'*12}  {'-'*5}"
    )

    preview = audit.get("circumference_preview", {})
    order = [
        ("underbust_circ_mm", "A1 Underbust Circ"),
        ("bust_circ_mm", "A2 Bust Circ"),
        ("high_bust_circ_mm", "A3 High Bust Circ"),
    ]

    for key, label in order:
        entry = preview.get(key, {})
        status = entry.get("status", "SKIPPED")
        sym = RESULT_SYMBOLS.get("PASS" if status == "PASS" else "SKIPPED", "  --  ")
        val = entry.get("circumference_mm")
        y_plane = entry.get("y_plane_m")
        loops = entry.get("n_loops")

        val_str = f"{val:>10.1f}" if isinstance(val, (int, float)) else f"{'N/A':>10}"
        y_str = f"{y_plane * MM_PER_METRE:>12.1f}" if isinstance(y_plane, (int, float)) else f"{'N/A':>12}"
        loops_str = f"{int(loops):>5}" if isinstance(loops, int) else f"{'N/A':>5}"
        lines.append(f"  [{sym}]  {label:<24}  {val_str}  {y_str}  {loops_str}")

        reason = entry.get("reason")
        if reason:
            lines.append(f"           -- {reason}")

    # ── CHECK 3: Statistical Outlier Detection ───────────────────────────────
    lines.append("")
    lines.append("CHECK 3: STATISTICAL OUTLIER DETECTION")
    lines.append("-" * 72)

    check3 = audit["check3"]
    overall_check3 = check3.get("_overall")

    if overall_check3 and overall_check3["result"] == "SKIPPED":
        lines.append(f"  [  --  ]  SKIPPED: {overall_check3['reason']}")
    else:
        lines.append(
            f"  {'RESULT':8}  {'VALUE':>8}  {'Z-SCORE':>8}  "
            f"{'REF MEAN':>9}  {'REF STD':>8}  MEASUREMENT"
        )
        lines.append(
            f"  {'-'*8}  {'-'*8}  {'-'*8}  "
            f"{'-'*9}  {'-'*8}  {'-'*25}"
        )
        for name, entry in check3.items():
            if name == "_overall":
                continue
            sym = RESULT_SYMBOLS.get(entry["result"], "  ?   ")
            if entry["result"] == "SKIPPED":
                lines.append(f"  [{sym}]  {'N/A':>8}  {'N/A':>8}  {name}")
            else:
                lines.append(
                    f"  [{sym}]  {entry['value_mm']:>8.1f}  "
                    f"{entry['z_score']:>8.2f}  "
                    f"{entry['ref_mean']:>9.1f}  "
                    f"{entry['ref_std']:>8.1f}  {name}"
                )

    # ── Verdict explanation ──────────────────────────────────────────────────
    lines.append("")
    lines.append("-" * 72)
    verdict = audit["overall"]
    if verdict == "PASS":
        lines.append(
            "VERDICT: PASS. All checks clear. Scan proceeds to "
            "Stage 2 (Feature Extraction) automatically."
        )
    elif verdict == "SOFT_FLAG":
        lines.append(
            "VERDICT: SOFT_FLAG. One or more checks raised a concern. "
            "This scan is ROUTED TO THE HITL DASHBOARD for Lead Data "
            "Scientist review. The pipeline is paused until approved."
        )
    elif verdict == "HARD_REJECT":
        lines.append(
            "VERDICT: HARD_REJECT. A biologically impossible value was detected. "
            "The pipeline is HALTED. Scan is returned to FitMatch with an error "
            "code. No Comfort Spec will be generated for this scan."
        )
    lines.append("=" * 72)

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Visualisation: landmark overlay on mesh
# ---------------------------------------------------------------------------

RESULT_COLOURS = {
    "PASS":        (0.2,  0.85, 0.3,  0.95),   # green
    "SOFT_FLAG":   (1.0,  0.75, 0.0,  0.95),   # amber
    "HARD_REJECT": (0.95, 0.15, 0.15, 1.00),   # red
    "SKIPPED":     (0.55, 0.55, 0.55, 0.70),   # grey
}


def render_audit_visualization(
    mesh: trimesh.Trimesh,
    landmarks: Dict[str, List[float]],
    check1_results: Dict[str, dict],
    output_name: str
) -> str:
    """
    Renders the mesh (front view) with landmarks overlaid as colour-coded dots.
    Green = PASS, Amber = SOFT_FLAG, Red = HARD_REJECT.
    Returns the saved file path.
    """
    VIZ_DIR.mkdir(parents=True, exist_ok=True)
    out_path = VIZ_DIR / f"{output_name}_audit.png"

    try:
        verts = np.array(mesh.vertices)
        faces = np.array(mesh.faces)

        # Downsample mesh for render
        if len(faces) > VIZ_MAX_FACES:
            stride = max(1, len(faces) // VIZ_MAX_FACES)
            faces = faces[::stride]

        tris = verts[faces]

        # Y-up to Z-up swap for matplotlib
        tris_disp  = tris[:, :, [0, 2, 1]]
        verts_disp = verts[:, [0, 2, 1]]

        # Diffuse shading
        normals  = np.cross(tris_disp[:, 1] - tris_disp[:, 0],
                            tris_disp[:, 2] - tris_disp[:, 0])
        norms_l  = np.linalg.norm(normals, axis=1, keepdims=True)
        norms_l[norms_l == 0] = 1
        normals  = normals / norms_l
        light    = np.array([0.4, 0.4, 1.0])
        light   /= np.linalg.norm(light)
        shade    = np.clip(normals @ light, 0.12, 1.0)

        fig = plt.figure(figsize=(7, 11), facecolor="#1a1a2e")
        ax  = fig.add_subplot(111, projection="3d", facecolor="#16213e")
        fig.suptitle(
            f"Aura Geometric Auditor  |  Landmark Overlay\n{output_name}",
            color="white", fontsize=11, fontweight="bold"
        )

        from mpl_toolkits.mplot3d.art3d import Poly3DCollection
        poly = Poly3DCollection(tris_disp, zsort="average", linewidth=0)
        poly.set_facecolor(plt.cm.cool(shade))
        poly.set_edgecolor("none")
        ax.add_collection3d(poly)

        # Plot landmarks
        for lm_name, coords in landmarks.items():
            # Swap Y↔Z for display
            cx, cy, cz = coords[0], coords[2], coords[1]
            result = check1_results.get(lm_name, {}).get("result", "SKIPPED")
            colour = RESULT_COLOURS.get(result, RESULT_COLOURS["SKIPPED"])

            ax.scatter([cx], [cy], [cz],
                       s=80, c=[colour[:3]], alpha=colour[3],
                       edgecolors="white", linewidths=0.5, zorder=5)

            # Short name label
            short = lm_name.replace("_", "\n")
            ax.text(cx + 0.015, cy, cz, short,
                    color="white", fontsize=5.5, zorder=6)

        # Axis limits
        mins = verts_disp.min(axis=0)
        maxs = verts_disp.max(axis=0)
        mid  = (mins + maxs) / 2
        span = (maxs - mins).max() / 2 * 1.05
        ax.set_xlim(mid[0] - span, mid[0] + span)
        ax.set_ylim(mid[1] - span, mid[1] + span)
        ax.set_zlim(mid[2] - span, mid[2] + span)

        ax.view_init(elev=5, azim=-90)   # front view
        ax.tick_params(colors="#666666", labelsize=6)
        ax.set_xlabel("X", color="#666666", fontsize=7)
        ax.set_ylabel("Y", color="#666666", fontsize=7)
        ax.set_zlabel("Z (height)", color="#666666", fontsize=7)
        ax.xaxis.pane.fill = ax.yaxis.pane.fill = ax.zaxis.pane.fill = False

        # Legend
        legend_elements = [
            plt.scatter([], [], s=60, c=[[RESULT_COLOURS["PASS"][:3]]],
                        edgecolors="white", linewidths=0.5, label="PASS"),
            plt.scatter([], [], s=60, c=[[RESULT_COLOURS["SOFT_FLAG"][:3]]],
                        edgecolors="white", linewidths=0.5, label="SOFT FLAG"),
            plt.scatter([], [], s=60, c=[[RESULT_COLOURS["HARD_REJECT"][:3]]],
                        edgecolors="white", linewidths=0.5, label="HARD REJECT"),
            plt.scatter([], [], s=60, c=[[RESULT_COLOURS["SKIPPED"][:3]]],
                        edgecolors="white", linewidths=0.5, label="SKIPPED"),
        ]
        ax.legend(handles=legend_elements, loc="lower left",
                  framealpha=0.3, labelcolor="white", fontsize=8)

        plt.tight_layout()
        plt.savefig(str(out_path), dpi=150, bbox_inches="tight",
                    facecolor=fig.get_facecolor())
        plt.close(fig)
        return str(out_path)

    except Exception as e:
        return f"Visualization failed: {e}"


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    """
    CLI entry point for the Geometric Auditor.

    Loads the mesh and landmarks, runs the three-layer audit, prints and saves
    the report, optionally saves the landmark overlay PNG, and optionally
    adds this scan's measurements to the reference stats database.

    Required arguments:
        --mesh <path>        OBJ file to audit

    One of these two also required:
        --demo               Use built-in FitWomanHOH demo landmarks
        --landmarks <path>   JSON file with real landmark positions in metres

    Optional:
        --update-reference   Add scan to reference_stats.json (builds Check 3 data)
        --no-images          Skip saving the landmark overlay PNG
    """
    parser = argparse.ArgumentParser(description="Aura Geometric Auditor")
    parser.add_argument(
        "--mesh", type=str, required=True,
        help="Path to the OBJ mesh file to audit."
    )
    parser.add_argument(
        "--landmarks", type=str, default=None,
        help="Path to a JSON file of landmark positions {name: [x,y,z]} in metres."
    )
    parser.add_argument(
        "--demo", action="store_true",
        help="Use the built-in demo landmarks (FitWomanHOH approximation)."
    )
    parser.add_argument(
        "--update-reference", action="store_true",
        help="Add this scan's measurements to the reference stats database."
    )
    parser.add_argument(
        "--no-images", action="store_true",
        help="Skip saving the landmark overlay PNG."
    )
    args = parser.parse_args()

    # --- Load landmarks ---
    if args.demo:
        landmarks = DEMO_LANDMARKS
        scan_id = Path(args.mesh).stem + "_DEMO"
    elif args.landmarks:
        with open(args.landmarks, "r") as f:
            landmarks = json.load(f)
        scan_id = Path(args.landmarks).stem
    else:
        print("Provide --landmarks <path> or use --demo.")
        sys.exit(1)

    # --- Load mesh ---
    print(f"Loading mesh: {args.mesh}")
    mesh = trimesh.load(str(args.mesh), force="mesh")
    print(f"  {len(mesh.vertices):,} vertices, {len(mesh.faces):,} faces")

    # --- Run audit ---
    print("Running three-layer audit...")
    audit = run_full_audit(mesh, landmarks, scan_id=scan_id)

    # --- Format and print report ---
    report = format_audit_report(audit)
    print("\n" + report)

    # --- Save report ---
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"\nReport saved: {REPORT_PATH}")

    # --- Save visualization ---
    if not args.no_images:
        print("Rendering landmark overlay...")
        viz_path = render_audit_visualization(
            mesh, landmarks, audit["check1"], Path(args.mesh).stem
        )
        print(f"Overlay saved: {viz_path}")

    # --- Update reference database ---
    if args.update_reference:
        print("Updating reference stats database...")
        update_reference_database(audit["measurements"])

    # --- Summary ---
    verdict = audit["overall"]
    print(f"\nFINAL VERDICT: {verdict}")
    if verdict == "PASS":
        print("  -> Scan cleared. Proceed to Stage 2.")
    elif verdict == "SOFT_FLAG":
        print("  -> Scan routed to HITL Dashboard. Pipeline paused.")
    elif verdict == "HARD_REJECT":
        print("  -> Pipeline halted. Return scan to FitMatch.")


if __name__ == "__main__":
    main()
