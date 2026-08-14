"""
gen_end_to_end_packs.py
=======================
Generate complete end-to-end output packs for all 4 test OBJ scans.

For each scan the following files are written under
  scripts/outputs/end_to_end_implementation_test/<scan_name>/

  <scan>_landmarks.json          — raw detected landmarks + body-frame meta
  <scan>_landmark_measurements.json  — derived inter-landmark measurements
  <scan>_validation.json         — landmark plausibility validation report
  <scan>_fit_graph.json          — Gate 1 / Gate 2 / Gate 4 measurements
  <scan>_comfort_spec.json       — canonical cs_* comfort spec dict
  <scan>_comfort_spec.xlsx       — formatted Excel tech pack
  <scan>_comfort_spec.pdf        — formatted PDF tech pack
  <scan>_100pt_fit_system.xlsx   — 100-point xlsx copy + "Value / Blocker" column H

A summary index _pack_index.json is written at the root of the output dir.

Usage (from project root):
    python scripts/tooling/gen_end_to_end_packs.py
"""

from __future__ import annotations

import json
import sys
import shutil
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

# ── path bootstrap ────────────────────────────────────────────────────────────
_HERE    = Path(__file__).resolve().parent          # scripts/tooling/
_SCRIPTS = _HERE.parent                             # scripts/
_ROOT    = _SCRIPTS.parent                          # project root

for _p in [str(_SCRIPTS), str(_ROOT)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

# ── pipeline imports ──────────────────────────────────────────────────────────
from tooling.detect_landmarks import detect_all_landmarks, compute_measurements
from validators.landmark_validator import validate_landmarks, format_report
from services.fit_graph_service import FitGraphService
from gates.gate1_apex import Gate1Apex
from gates.gate2_imf_arc import Gate2IMFArc
from gates.gate3_circumference import Gate3Circumference
from gates.gate4_shoulder import Gate4Shoulder
from adapters.adapter_base import build_comfort_spec, CANONICAL_FIELD_GROUPS
from adapters.adapter_generic import GenericAdapter, FIELD_DISPLAY_NAMES, DEFERRED_FIELDS

# ── constants ─────────────────────────────────────────────────────────────────
MM = 1000.0

SAMPLE_DIR = _ROOT / "sample objs"
OUT_ROOT   = _SCRIPTS / "outputs" / "end_to_end_implementation_test"

SOURCE_100PT_XLSX = (
    _ROOT
    / "aura drive documents"
    / "OneDrive_2026-04-18"
    / "Aura MVP Phase 1 Project Delivery"
    / "Aura 100 Point Fit System_Work In Progress_v6 colored.xlsx"
)

MESHES = {
    "T-pose":           SAMPLE_DIR / "T-pose.obj",
    "A-pose":           SAMPLE_DIR / "A-pose.obj",
    "FitWomanHOH":      SAMPLE_DIR / "FitWomanHOH.obj",
    "AthleticWomanHOH": SAMPLE_DIR / "AthleticWomanHOH.obj",
}

# ─────────────────────────────────────────────────────────────────────────────
# 100-POINT FEATURE MAPPING
#
# Each entry maps an ID (1-100) to either:
#   - A callable: value_fn(lm, lm_m, fg_m, cs) → numeric value or string
#   - A string  : blocker / deferred reason (when computation not possible)
#
# lm   = landmarks dict   {"suprasternal_notch": [x,y,z], ...}
# lm_m = landmark measurements dict from compute_measurements()
# fg_m = fit graph measurements dict  (payload["measurements"])
# cs   = comfort spec cs_* dict
# ─────────────────────────────────────────────────────────────────────────────

def _pt(lm: dict, key: str) -> np.ndarray:
    """Get landmark as numpy array (metres)."""
    v = lm.get(key)
    return np.array(v) if v else np.zeros(3)

def _mm3(arr: np.ndarray) -> str:
    """Format [x,y,z] metres as 'x, y, z mm'."""
    return f"[{arr[0]*MM:.1f}, {arr[1]*MM:.1f}, {arr[2]*MM:.1f}] mm"

def _get(d: dict, *keys) -> Any:
    """Try multiple keys, return first non-None value."""
    for k in keys:
        v = d.get(k)
        if v is not None:
            return v
    return None


def _regnault_grade(nipple_y: float, imf_y: float) -> str:
    """Regnault ptosis grading from nipple and IMF Y coords (metres, Y-up)."""
    drop_mm = (imf_y - nipple_y) * MM   # positive = nipple below fold
    if drop_mm <= 0:
        return "Grade 0 — no ptosis (nipple above IMF)"
    elif drop_mm <= 10:
        return f"Grade 1 — mild ptosis ({round(drop_mm, 1)} mm drop)"
    elif drop_mm <= 30:
        return f"Grade 2 — moderate ptosis ({round(drop_mm, 1)} mm drop)"
    else:
        return f"Grade 3 — severe ptosis ({round(drop_mm, 1)} mm drop)"


FEATURE_MAP: dict[int, Any] = {
    # ── GROUP A: Torso & Frame Foundation ──────────────────────────────────
    1:  lambda lm, lm_m, fg_m, cs: _get(fg_m, "underbust_circ_mm"),
    2:  lambda lm, lm_m, fg_m, cs: _get(fg_m, "bust_circ_mm"),
    3:  lambda lm, lm_m, fg_m, cs: _get(fg_m, "band_size_inches"),
    4:  lambda lm, lm_m, fg_m, cs: _get(fg_m, "rib_cage_width_mm"),
    5:  lambda lm, lm_m, fg_m, cs: _get(fg_m, "rib_cage_ap_depth_mm"),
    6:  lambda lm, lm_m, fg_m, cs: (
        round(_get(fg_m, "rib_cage_width_mm") / _get(fg_m, "rib_cage_ap_depth_mm"), 3)
        if _get(fg_m, "rib_cage_width_mm") and _get(fg_m, "rib_cage_ap_depth_mm")
        else None
    ),
    7:  lambda lm, lm_m, fg_m, cs: (
        round((_get(fg_m, "bust_circ_mm") - _get(fg_m, "underbust_circ_mm")) /
              _get(fg_m, "underbust_circ_mm") * 100, 2)
        if _get(fg_m, "bust_circ_mm") and _get(fg_m, "underbust_circ_mm") else None
    ),  # bust-underbust taper % (positive = bust wider than band)
    8:  lambda lm, lm_m, fg_m, cs: _get(fg_m, "underbust_area_mm2"),
    9:  lambda lm, lm_m, fg_m, cs: _get(fg_m, "waist_circ_mm"),
    10: lambda lm, lm_m, fg_m, cs: (
        round(_get(fg_m, "underbust_circ_mm") / 2.0, 1)
        if _get(fg_m, "underbust_circ_mm") else "Sprint 7 — requires anterior/posterior arc split"
    ),
    11: lambda lm, lm_m, fg_m, cs: (
        round(_get(fg_m, "underbust_circ_mm") / 2.0, 1)
        if _get(fg_m, "underbust_circ_mm") else "Sprint 7 — derived from ID 10 (posterior = total - anterior)"
    ),
    12: "Phase 2 — requires xiphoid process (P_XP) detection; not in current landmark set",
    13: lambda lm, lm_m, fg_m, cs: (
        f"L {_get(fg_m, 'underbust_area_left_mm2'):.0f} / R {_get(fg_m, 'underbust_area_right_mm2'):.0f} mm²"
        if _get(fg_m, "underbust_area_left_mm2") and _get(fg_m, "underbust_area_right_mm2") else None
    ),
    14: lambda lm, lm_m, fg_m, cs: (
        round(_get(fg_m, "waist_circ_mm") / _get(fg_m, "underbust_circ_mm") * 100, 1)
        if _get(fg_m, "waist_circ_mm") and _get(fg_m, "underbust_circ_mm") else None
    ),  # waist-to-underbust ratio (%)

    # ── GROUP B: Breast Topology & Projection ──────────────────────────────
    15: lambda lm, lm_m, fg_m, cs: _get(fg_m, "projection_depth_left_mm"),
    16: lambda lm, lm_m, fg_m, cs: _get(fg_m, "projection_depth_right_mm"),
    17: "Sprint 7 — requires breast root boundary detection (lateral/medial extent of root curve)",
    18: "Sprint 7 — requires breast root boundary detection (right side)",
    19: lambda lm, lm_m, fg_m, cs: _get(fg_m, "base_height_left_mm"),
    20: lambda lm, lm_m, fg_m, cs: _get(fg_m, "base_height_right_mm"),
    21: "Phase 2 — requires root boundary polygon extraction + Shoelace area (left)",
    22: "Phase 2 — requires root boundary polygon extraction + Shoelace area (right)",
    23: "Phase 2 — requires depth-weighted surface integral over left breast mesh region",
    24: "Phase 2 — requires depth-weighted surface integral over right breast mesh region",
    25: "Phase 2 — requires isolated breast surface region + vertex centroid (left)",
    26: "Phase 2 — requires isolated breast surface region + vertex centroid (right)",
    27: lambda lm, lm_m, fg_m, cs: round(
        float(sum((a - b)**2 for a, b in zip(_pt(lm, "nipple_left"), _pt(lm, "nipple_right")))**0.5) * MM, 1
    ),  # true 3D Euclidean nipple-to-nipple distance
    28: lambda lm, lm_m, fg_m, cs: round(abs(_pt(lm, "nipple_left")[0])  * MM, 1),  # x=0 IS midline
    29: lambda lm, lm_m, fg_m, cs: round(abs(_pt(lm, "nipple_right")[0]) * MM, 1),
    30: lambda lm, lm_m, fg_m, cs: _get(fg_m, "sn_to_nipple_geodesic_left_mm"),
    31: lambda lm, lm_m, fg_m, cs: _get(fg_m, "sn_to_nipple_geodesic_right_mm"),
    32: "Sprint 7 — requires IDs 17+18 (breast base widths) to compute separation index",

    # ── GROUP C: Inframammary Fold & Lower Pole ─────────────────────────────
    33: lambda lm, lm_m, fg_m, cs: _pt(lm, "imf_left")[1] * MM,
    34: lambda lm, lm_m, fg_m, cs: _pt(lm, "imf_right")[1] * MM,
    35: lambda lm, lm_m, fg_m, cs: abs(_pt(lm, "imf_left")[1] - _pt(lm, "imf_right")[1]) * MM,
    36: lambda lm, lm_m, fg_m, cs: lm_m.get("lower_pole_height_left_mm"),
    37: lambda lm, lm_m, fg_m, cs: lm_m.get("lower_pole_height_right_mm"),
    38: lambda lm, lm_m, fg_m, cs: _get(fg_m, "imf_arc_left_mm"),
    39: lambda lm, lm_m, fg_m, cs: _get(fg_m, "imf_arc_right_mm"),
    40: lambda lm, lm_m, fg_m, cs: _get(fg_m, "imf_curvature_radius_left_mm"),
    41: lambda lm, lm_m, fg_m, cs: _get(fg_m, "imf_curvature_radius_right_mm"),
    42: lambda lm, lm_m, fg_m, cs: _get(fg_m, "imf_arc_left_mm"),   # proxy: IMF arc ≈ lower-pole arc
    43: lambda lm, lm_m, fg_m, cs: _get(fg_m, "imf_arc_right_mm"),
    44: lambda lm, lm_m, fg_m, cs: (
        round((_get(fg_m, "underbust_circ_mm") / (2 * 3.14159) - abs(_pt(lm, "imf_midpoint")[1] * MM)), 1)
        if _get(fg_m, "underbust_circ_mm") else "Sprint 7 — requires underbust plane height to compute IMF drop"
    ),

    # ── GROUP D: Nipple-Areolar Complex ─────────────────────────────────────
    45: lambda lm, lm_m, fg_m, cs: lm_m.get("nipple_asym_y_mm"),
    46: lambda lm, lm_m, fg_m, cs: _pt(lm, "uPA_left")[1] * MM,
    47: lambda lm, lm_m, fg_m, cs: _pt(lm, "uPA_right")[1] * MM,
    48: lambda lm, lm_m, fg_m, cs: lm_m.get("upper_pole_height_left_mm"),
    49: lambda lm, lm_m, fg_m, cs: lm_m.get("upper_pole_height_right_mm"),
    50: lambda lm, lm_m, fg_m, cs: lm_m.get("fullness_ratio_left"),
    51: lambda lm, lm_m, fg_m, cs: lm_m.get("fullness_ratio_right"),
    52: "Phase 2 — requires medial breast boundary detection; breast medial line not in landmark set",

    # ── GROUP E: Asymmetry & Bilateral Geometry ──────────────────────────────
    53: lambda lm, lm_m, fg_m, cs: (
        (_get(fg_m, "projection_depth_left_mm") or 0) - (_get(fg_m, "projection_depth_right_mm") or 0)
        if _get(fg_m, "projection_depth_left_mm") and _get(fg_m, "projection_depth_right_mm")
        else None
    ),
    54: "Sprint 7 — requires IDs 17+18 (left and right breast base widths)",
    55: "Phase 2 — requires IDs 23+24 (breast volume proxies)",
    56: lambda lm, lm_m, fg_m, cs: lm_m.get("nipple_asym_y_mm"),
    57: lambda lm, lm_m, fg_m, cs: abs(_pt(lm, "imf_left")[1] - _pt(lm, "imf_right")[1]) * MM,
    58: lambda lm, lm_m, fg_m, cs: (
        round(abs((lm_m.get("fullness_ratio_left") or 0) - (lm_m.get("fullness_ratio_right") or 0)), 3)
        if lm_m.get("fullness_ratio_left") and lm_m.get("fullness_ratio_right") else None
    ),  # fullness asymmetry index (|FR_L - FR_R|; 0 = symmetric)
    59: "Phase 2 — requires ID 25 (left breast 3D centroid)",
    60: "Phase 2 — requires ID 26 (right breast 3D centroid)",
    61: lambda lm, lm_m, fg_m, cs: (
        round(abs((lm_m.get("upper_pole_height_left_mm") or 0) - (lm_m.get("upper_pole_height_right_mm") or 0)), 1)
        if lm_m.get("upper_pole_height_left_mm") and lm_m.get("upper_pole_height_right_mm") else None
    ),  # upper-pole height bilateral delta (mm)
    62: "Phase 2 — requires ID 52 (LB:MB ratios per side)",
    63: "Phase 2 — requires IDs 21+22 (breast base areas)",
    64: "Phase 2 — composite score requires IDs 55, 17/18, 3, 45, 35 (several Phase 2)",

    # ── GROUP F: Upper Pole & Ptosis ─────────────────────────────────────────
    65: lambda lm, lm_m, fg_m, cs: _regnault_grade(_pt(lm, "nipple_left")[1],  _pt(lm, "imf_left")[1]),
    66: lambda lm, lm_m, fg_m, cs: _regnault_grade(_pt(lm, "nipple_right")[1], _pt(lm, "imf_right")[1]),
    67: lambda lm, lm_m, fg_m, cs: _get(fg_m, "upa_to_nipple_geodesic_left_mm"),
    68: lambda lm, lm_m, fg_m, cs: _get(fg_m, "upa_to_nipple_geodesic_right_mm"),
    69: lambda lm, lm_m, fg_m, cs: _get(fg_m, "upper_pole_patch_curvature_left_deg"),
    70: lambda lm, lm_m, fg_m, cs: _get(fg_m, "upper_pole_patch_curvature_right_deg"),
    71: "Phase 2 — requires ID 17 (breast base width left) to compute shape index proj/BW",
    72: "Phase 2 — requires ID 18 (breast base width right)",

    # ── GROUP G: Surface Geometry & Curvature ────────────────────────────────
    73: lambda lm, lm_m, fg_m, cs: _get(fg_m, "imf_patch_curvature_left_deg"),
    74: lambda lm, lm_m, fg_m, cs: _get(fg_m, "imf_patch_curvature_right_deg"),
    75: lambda lm, lm_m, fg_m, cs: _get(fg_m, "side_seam_curvature_left_deg"),
    76: lambda lm, lm_m, fg_m, cs: _get(fg_m, "side_seam_curvature_right_deg"),
    77: "Sprint 8 — requires axillary tail region isolation (near MAL upper zone)",
    78: "Sprint 8 — same as ID 77 (right side)",

    # ── GROUP H: Strap & Shoulder Geometry ──────────────────────────────────
    79: lambda lm, lm_m, fg_m, cs: _mm3(_pt(lm, "shoulder_left")),
    80: lambda lm, lm_m, fg_m, cs: _mm3(_pt(lm, "shoulder_right")),
    81: lambda lm, lm_m, fg_m, cs: round(
        float(np.linalg.norm(_pt(lm, "shoulder_left") - _pt(lm, "uPA_left"))) * MM, 1
    ),  # strap length proxy: shoulder anchor → upper pole apex (left)
    82: lambda lm, lm_m, fg_m, cs: round(
        float(np.linalg.norm(_pt(lm, "shoulder_right") - _pt(lm, "uPA_right"))) * MM, 1
    ),  # strap length proxy: shoulder anchor → upper pole apex (right)
    83: lambda lm, lm_m, fg_m, cs: round(
        float(np.degrees(np.arctan2(
            abs(_pt(lm, "shoulder_left")[0]  - _pt(lm, "uPA_left")[0]),
            _pt(lm, "shoulder_left")[1]  - _pt(lm, "uPA_left")[1],
        ))), 1
    ),  # strap frontal-plane angle from vertical (left)
    84: lambda lm, lm_m, fg_m, cs: round(
        float(np.degrees(np.arctan2(
            abs(_pt(lm, "shoulder_right")[0] - _pt(lm, "uPA_right")[0]),
            _pt(lm, "shoulder_right")[1] - _pt(lm, "uPA_right")[1],
        ))), 1
    ),  # strap frontal-plane angle from vertical (right)
    85: "Sprint 7 — requires shoulder anchor (available), cup top, IMF anchor; Gate 4 + Sprint 7",
    86: "Sprint 7 — requires cup top attachment point coordinates; Gate 4",

    # ── GROUP I: Band & Wire Engineering ────────────────────────────────────
    87: "Phase 2 — requires volume proxy (IDs 23+24) + tissue density constant + biomechanical model",
    88: lambda lm, lm_m, fg_m, cs: (
        (_get(fg_m, "imf_arc_left_mm") + 10.0) if _get(fg_m, "imf_arc_left_mm") else None
    ),
    89: lambda lm, lm_m, fg_m, cs: (
        (_get(fg_m, "imf_arc_right_mm") + 10.0) if _get(fg_m, "imf_arc_right_mm") else None
    ),
    90: lambda lm, lm_m, fg_m, cs: (
        round(
            _get(fg_m, "projection_depth_left_mm") * (1 + 0.15 * (1 - (lm_m.get("fullness_ratio_left") or 0.5))),
            1,
        )
        if _get(fg_m, "projection_depth_left_mm") else None
    ),
    91: lambda lm, lm_m, fg_m, cs: (
        round(
            _get(fg_m, "projection_depth_right_mm") * (1 + 0.15 * (1 - (lm_m.get("fullness_ratio_right") or 0.5))),
            1,
        )
        if _get(fg_m, "projection_depth_right_mm") else None
    ),
    92: lambda lm, lm_m, fg_m, cs: round(
        (abs(_pt(lm, "nipple_left")[0]) + abs(_pt(lm, "nipple_right")[0])) * MM, 1
    ),  # total nipple-to-midline span (IDs 28+29 are now live)

    # ── GROUP I continued ────────────────────────────────────────────────────
    93: lambda lm, lm_m, fg_m, cs: (
        round(_get(fg_m, "imf_curvature_radius_left_mm") / _get(fg_m, "rib_cage_width_mm") * 1000, 3)
        if _get(fg_m, "imf_curvature_radius_left_mm") and _get(fg_m, "rib_cage_width_mm") else None
    ),  # wire channel curvature normalised by rib cage width
    94: lambda lm, lm_m, fg_m, cs: (
        round(_get(fg_m, "rib_cage_width_mm") / _get(fg_m, "rib_cage_ap_depth_mm") *
              (1 + ((_get(fg_m, "bust_circ_mm") - _get(fg_m, "underbust_circ_mm")) /
                    _get(fg_m, "underbust_circ_mm")) * 0.5), 3)
        if (_get(fg_m, "rib_cage_width_mm") and _get(fg_m, "rib_cage_ap_depth_mm")
            and _get(fg_m, "bust_circ_mm") and _get(fg_m, "underbust_circ_mm"))
        else None
    ),  # wire channel curvature proxy: ellipticity weighted by bust-band taper

    # ── GROUP J: Biomechanical & Pressure Proxies ────────────────────────────
    95: "Phase 2 — requires volume proxy (ID 23) + strap angle (ID 81) + shoulder contact area model",
    96: "Phase 2 — requires volume proxy (ID 24) + strap angle (ID 82)",
    97: "Phase 2 — requires volume proxy (IDs 23+24) + lower cup area measurement",
    98: lambda lm, lm_m, fg_m, cs: (
        round(
            ((_get(fg_m, "imf_curvature_radius_left_mm") + _get(fg_m, "imf_curvature_radius_right_mm")) / 2.0)
            / (_get(fg_m, "rib_cage_width_mm") / _get(fg_m, "rib_cage_ap_depth_mm")),
            1,
        )
        if (_get(fg_m, "imf_curvature_radius_left_mm") and _get(fg_m, "imf_curvature_radius_right_mm")
            and _get(fg_m, "rib_cage_width_mm") and _get(fg_m, "rib_cage_ap_depth_mm"))
        else None
    ),  # wire channel curvature norm: mean IMF radius / rib ellipticity (mm; lower = tighter channel)
    99: "Phase 2 — requires Maddie contextual data (age, hormonal status, surgical history)",
    100: lambda lm, lm_m, fg_m, cs: _compute_confidence(fg_m, cs),
}


def _compute_confidence(fg_m: dict, cs: dict) -> float:
    """
    Compute an overall confidence score [0–1] for the generated Comfort Spec.
    Formula matches 100-pt spec ID 100:
      CS_conf = (N_direct_validated / N_total_direct) × (1 − max_proxy_uncertainty)
    """
    live_fields = [
        "projection_depth_left_mm", "projection_depth_right_mm",
        "base_height_left_mm", "base_height_right_mm",
        "imf_arc_left_mm", "imf_arc_right_mm",
        "underbust_circ_mm", "bust_circ_mm",
        "rib_cage_width_mm", "rib_cage_ap_depth_mm",
    ]
    n_live = sum(1 for f in live_fields if fg_m.get(f) is not None)
    n_total = len(live_fields)
    base = n_live / n_total if n_total else 0.0
    # Proxy uncertainty: if any field fell back or failed, small penalty
    max_uncertainty = 0.05 if n_live == n_total else 0.20
    return round(base * (1 - max_uncertainty), 3)


def resolve_feature_value(
    feat_id: int,
    lm: dict,
    lm_m: dict,
    fg_m: dict,
    cs: dict,
) -> str:
    """Return the formatted value or blocker string for a feature ID."""
    entry = FEATURE_MAP.get(feat_id)
    if entry is None:
        return "Not mapped"
    if callable(entry):
        try:
            val = entry(lm, lm_m, fg_m, cs)
        except Exception as exc:
            return f"Computation error: {exc}"
        if val is None:
            return "Not computed — value returned None (check gate status)"
        if isinstance(val, float):
            return f"{val:.2f} mm"
        return str(val)
    # String → blocker reason
    return str(entry)


# ─────────────────────────────────────────────────────────────────────────────
# PIPELINE RUNNER
# ─────────────────────────────────────────────────────────────────────────────

def run_pipeline(scan_name: str, mesh_path: Path, csv_payload: dict | None = None) -> dict:
    """Run the full detection + fit-graph + comfort-spec pipeline for one scan.

    csv_payload: optional dict from csv_payload_loader.load_csv_payloads().
    When provided, ground-truth tape measurements override Gate3 mesh estimates
    for bust_circ, underbust_circ, waist_circ, rib_cage geometry, and band_size.
    New fields (hip_circ_mm, body_height_mm, subject metadata) are also injected.
    """
    print(f"\n{'='*68}")
    print(f"  Processing: {scan_name}")
    print(f"{'='*68}")

    result = {"scan_name": scan_name, "mesh_path": str(mesh_path)}

    # ── Step 1: Landmark detection ───────────────────────────────────────────
    print("\n[1/4] Detecting landmarks...")
    lm_result = detect_all_landmarks(mesh_path)
    lm_measurements = compute_measurements(lm_result["landmarks"])
    result["landmarks"]        = lm_result["landmarks"]
    result["lm_meta"]          = lm_result["_meta"]
    result["lm_measurements"]  = lm_measurements
    print(f"      → {len(lm_result['landmarks'])} landmarks detected")

    # ── Step 2: Validation ───────────────────────────────────────────────────
    print("\n[2/4] Validating landmarks...")
    try:
        validation = validate_landmarks(lm_result["landmarks"])
        report_str = format_report(validation)
        result["validation"] = {
            "verdict":             validation.overall,
            "missing_landmarks":   validation.missing_landmarks,
            "results":             validation.results,
            "report_text":         report_str,
        }
        print(f"      → Verdict: {validation.overall}")
    except Exception as exc:
        result["validation"] = {"verdict": "ERROR", "error": str(exc)}
        print(f"      → Validation error: {exc}")

    # ── Step 3: Fit Graph ────────────────────────────────────────────────────
    print("\n[3/4] Running Fit Graph (Gate 1 + Gate 2 + Gate 3 + Gate 4)...")
    try:
        service = FitGraphService(version="0.3.2")
        service.executor.register(Gate1Apex())
        service.executor.register(Gate2IMFArc())
        service.executor.register(Gate3Circumference())
        service.executor.register(Gate4Shoulder())
        payload = service.extract(str(mesh_path), lm_result["landmarks"])
        fg_dict = payload.to_dict()
        result["fit_graph"] = fg_dict
        live = sum(1 for v in fg_dict["measurements"].values() if v is not None)
        print(f"      → {live}/{len(fg_dict['measurements'])} measurement fields populated")
        print(f"      → Overall verdict: {fg_dict['quality']['overall_verdict']}")
    except Exception as exc:
        print(f"      → Fit Graph error: {exc}")
        traceback.print_exc()
        result["fit_graph"] = {
            "version": "0.3.2",
            "mesh_filename": mesh_path.name,
            "measurements": {},
            "quality": {"overall_verdict": "FAIL", "gate_diagnostics": {}},
            "_error": str(exc),
        }

    # ── Step 3½: Inject CSV ground-truth measurements ───────────────────────
    if csv_payload:
        m = result["fit_graph"]["measurements"]
        overrides = {
            "bust_circ_mm":         csv_payload.get("bust_circ_mm"),
            "underbust_circ_mm":    csv_payload.get("underbust_circ_mm"),
            "waist_circ_mm":        csv_payload.get("waist_circ_mm"),
            "rib_cage_ap_depth_mm": csv_payload.get("rib_cage_ap_depth_mm"),
            "rib_cage_width_mm":    csv_payload.get("rib_cage_width_mm"),
            "band_size_inches":     csv_payload.get("band_size_inches"),
            # New fields not produced by any gate
            "hip_circ_mm":          csv_payload.get("hip_circ_mm"),
            "body_height_mm":       csv_payload.get("body_height_mm"),
            "body_weight_lb":       csv_payload.get("body_weight_lb"),
        }
        injected = []
        for k, v in overrides.items():
            if v is not None:
                m[k] = v
                injected.append(k)
        result["fit_graph"]["subject"] = csv_payload.get("subject", {})
        live_after = sum(1 for v in m.values() if v is not None)
        print(f"\n[3½] CSV payload injected: {injected}")
        print(f"      → {live_after}/{len(m)} measurement fields now populated")

    # ── Step 4: Comfort Spec ─────────────────────────────────────────────────
    print("\n[4/4] Building Comfort Spec...")
    try:
        # Include landmarks in fit_graph for fallback comfort spec computations
        result["fit_graph"]["landmarks"] = result["landmarks"]
        cs = build_comfort_spec(result["fit_graph"])
        adapter = GenericAdapter()
        rows = adapter.translate(cs)
        result["comfort_spec"] = cs
        result["comfort_spec_rows"] = rows
        live_cs = sum(1 for r in rows if r["value"] is not None)
        print(f"      → {live_cs}/{len(rows)} cs_* fields populated")
    except Exception as exc:
        print(f"      → Comfort Spec error: {exc}")
        traceback.print_exc()
        result["comfort_spec"] = {}
        result["comfort_spec_rows"] = []

    return result


# ─────────────────────────────────────────────────────────────────────────────
# JSON WRITERS
# ─────────────────────────────────────────────────────────────────────────────

def _jdump(path: Path, data: Any) -> None:
    """Write JSON, converting numpy types to native Python."""
    def _default(o):
        if isinstance(o, (np.floating, np.float32, np.float64)):
            return float(o)
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, np.ndarray):
            return o.tolist()
        raise TypeError(f"Not serialisable: {type(o)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=_default)


def write_jsons(scan_dir: Path, r: dict) -> list[str]:
    """Write all JSON outputs for one scan. Returns list of written paths."""
    n = r["scan_name"]
    written = []

    p = scan_dir / f"{n}_landmarks.json"
    _jdump(p, {
        "scan_id":   n,
        "generated": datetime.now().isoformat(timespec="seconds"),
        "landmarks": r["landmarks"],
        "_meta":     r["lm_meta"],
    })
    written.append(str(p))

    p = scan_dir / f"{n}_landmark_measurements.json"
    _jdump(p, {
        "scan_id":      n,
        "generated":    datetime.now().isoformat(timespec="seconds"),
        "measurements": r["lm_measurements"],
    })
    written.append(str(p))

    p = scan_dir / f"{n}_validation.json"
    _jdump(p, {"scan_id": n, **r["validation"]})
    written.append(str(p))

    p = scan_dir / f"{n}_fit_graph.json"
    _jdump(p, r["fit_graph"])
    written.append(str(p))

    p = scan_dir / f"{n}_comfort_spec.json"
    _jdump(p, {
        "scan_id":   n,
        "generated": datetime.now().isoformat(timespec="seconds"),
        **r["comfort_spec"],
    })
    written.append(str(p))

    return written


# ─────────────────────────────────────────────────────────────────────────────
# COMFORT SPEC EXCEL
# ─────────────────────────────────────────────────────────────────────────────

def write_comfort_spec_xlsx(scan_dir: Path, r: dict) -> str:
    """Write a formatted Excel comfort spec for one scan."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    n    = r["scan_name"]
    rows = r["comfort_spec_rows"]
    cs   = r["comfort_spec"]
    fg   = r["fit_graph"]

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Comfort Spec"

    # ── Colour palette ────────────────────────────────────────────────────
    DARK_BLUE  = PatternFill("solid", fgColor="1A5276")
    MID_BLUE   = PatternFill("solid", fgColor="2E86C1")
    TEAL       = PatternFill("solid", fgColor="0E6655")
    LIGHT_GREY = PatternFill("solid", fgColor="F2F3F4")
    GREEN_FILL = PatternFill("solid", fgColor="C6EFCE")
    YELLOW_FILL= PatternFill("solid", fgColor="FFEB9C")
    RED_FILL   = PatternFill("solid", fgColor="FFC7CE")
    WHITE      = PatternFill("solid", fgColor="FFFFFF")

    thin = Border(
        left=Side(style="thin"),  right=Side(style="thin"),
        top=Side(style="thin"),   bottom=Side(style="thin"),
    )

    def hdr(ws, row, col, text, fill=DARK_BLUE, bold=True, color="FFFFFF"):
        c = ws.cell(row=row, column=col, value=text)
        c.fill  = fill
        c.font  = Font(bold=bold, color=color)
        c.alignment = Alignment(wrap_text=True, vertical="center")
        c.border = thin
        return c

    def cell(ws, row, col, value, fill=WHITE, bold=False, color="000000", wrap=False):
        c = ws.cell(row=row, column=col, value=value)
        c.fill  = fill
        c.font  = Font(bold=bold, color=color)
        c.alignment = Alignment(wrap_text=wrap, vertical="center")
        c.border = thin
        return c

    # ── Title block ───────────────────────────────────────────────────────
    ws.merge_cells("A1:H1")
    t = ws.cell(row=1, column=1, value="AURA COMFORT SPEC — CANONICAL MANUFACTURING OUTPUT")
    t.fill  = DARK_BLUE
    t.font  = Font(bold=True, color="FFFFFF", size=14)
    t.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    # ── Metadata block ────────────────────────────────────────────────────
    meta = [
        ("Scan ID",       n),
        ("Fit Graph Ver", fg.get("version", "0.3.2")),
        ("QA Verdict",    fg.get("quality", {}).get("overall_verdict", "—")),
        ("Adapter",       "generic"),
        ("Generated",     datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        ("Notes",         "Values in mm unless unit column states otherwise. "
                          "DEFERRED = not yet computed; see note column for sprint/phase blocker."),
    ]
    for i, (label, value) in enumerate(meta):
        r_idx = i + 2
        hdr(ws, r_idx, 1, label, fill=MID_BLUE)
        c2 = ws.cell(row=r_idx, column=2, value=str(value))
        c2.font = Font(bold=(label == "QA Verdict"))
        c2.border = thin
        ws.merge_cells(f"B{r_idx}:H{r_idx}")
    ws.row_dimensions[7].height = 30

    # ── Column headers ────────────────────────────────────────────────────
    HDR_ROW = len(meta) + 2
    headers = ["Field (cs_*)", "Display Name", "Value", "Unit", "+Tol", "−Tol", "Status", "Note"]
    for col, h in enumerate(headers, start=1):
        hdr(ws, HDR_ROW, col, h, fill=TEAL)
    ws.row_dimensions[HDR_ROW].height = 20

    # ── Data rows ─────────────────────────────────────────────────────────
    group_labels = {
        "band": "── BAND ──", "cup": "── CUP ──",
        "wire": "── WIRE CHANNEL ──", "gore": "── GORE ──",
        "strap": "── STRAP ──", "asymmetry": "── ASYMMETRY ──",
    }
    field_to_group = {f: g for g, fl in CANONICAL_FIELD_GROUPS.items() for f in fl}
    current_group  = None
    data_row = HDR_ROW + 1

    for row_d in rows:
        grp = field_to_group.get(row_d["field"], "asymmetry")
        if grp != current_group:
            current_group = grp
            # Group separator
            ws.merge_cells(f"A{data_row}:H{data_row}")
            sep = ws.cell(row=data_row, column=1, value=group_labels.get(grp, grp.upper()))
            sep.fill  = PatternFill("solid", fgColor="D5E8D4")
            sep.font  = Font(bold=True, color="0E5232", size=9)
            sep.alignment = Alignment(horizontal="left", vertical="center")
            data_row += 1

        val   = row_d["value"]
        note  = row_d.get("note", "")
        is_live    = val is not None
        is_factory = "FACTORY DEFAULT" in note
        is_sprint7 = "Sprint 7" in note or row_d["field"] in DEFERRED_FIELDS
        is_phase2  = False  # comfort spec rows don't have phase 2

        val_str = (
            f"{val:.2f}" if isinstance(val, (int, float))
            else ("DEFERRED" if val is None else str(val))
        )

        if is_live:
            row_fill = GREEN_FILL if not is_factory else PatternFill("solid", fgColor="E8F5E9")
            status   = "LIVE" if not is_factory else "FACTORY DEFAULT"
        else:
            row_fill = YELLOW_FILL
            status   = "DEFERRED — Sprint 7"

        cell(ws, data_row, 1, row_d["field"],  fill=LIGHT_GREY, bold=False)
        cell(ws, data_row, 2, FIELD_DISPLAY_NAMES.get(row_d["field"], row_d["field"]))
        cell(ws, data_row, 3, val_str,         fill=row_fill, bold=is_live)
        cell(ws, data_row, 4, row_d["unit"])
        cell(ws, data_row, 5, row_d.get("tol_plus", ""))
        cell(ws, data_row, 6, row_d.get("tol_minus", ""))
        cell(ws, data_row, 7, status,          fill=row_fill)
        cell(ws, data_row, 8, note,            wrap=True)
        data_row += 1

    # ── Column widths ─────────────────────────────────────────────────────
    col_widths = [28, 30, 14, 8, 8, 8, 22, 45]
    for i, w in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    out_path = scan_dir / f"{n}_comfort_spec.xlsx"
    wb.save(str(out_path))
    return str(out_path)


# ─────────────────────────────────────────────────────────────────────────────
# COMFORT SPEC PDF
# ─────────────────────────────────────────────────────────────────────────────

def write_comfort_spec_pdf(scan_dir: Path, r: dict) -> str:
    """Write a formatted PDF comfort spec for one scan."""
    try:
        from fpdf import FPDF
    except ImportError:
        print("  [PDF] fpdf2 not installed; skipping PDF. Run: pip install fpdf2")
        return ""

    n    = r["scan_name"]
    rows = r["comfort_spec_rows"]
    fg   = r["fit_graph"]

    verdict = fg.get("quality", {}).get("overall_verdict", "-")

    VERDICT_COLOR = {
        "PASS": (40, 167, 69),
        "WARN": (255, 193, 7),
        "FAIL": (220, 53, 69),
    }.get(verdict, (100, 100, 100))

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_margins(15, 15, 15)
    USABLE_W = 180  # A4 minus margins

    # ── Title ─────────────────────────────────────────────────────────────
    pdf.set_fill_color(26, 82, 118)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(USABLE_W, 10, "AURA COMFORT SPEC", align="C", fill=True)
    pdf.ln(10)
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(USABLE_W, 6, "Canonical Manufacturing Output - Generic Adapter (Pre-Partner)", align="C", fill=True)
    pdf.ln(9)

    # ── Metadata table ────────────────────────────────────────────────────
    pdf.set_fill_color(46, 134, 193)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(USABLE_W, 7, " SCAN METADATA", fill=True)
    pdf.ln(7)

    pdf.set_fill_color(240, 240, 240)
    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Helvetica", "", 9)
    meta_rows = [
        ("Scan ID",        n),
        ("Fit Graph Ver",  fg.get("version", "0.3.2")),
        ("QA Verdict",     verdict),
        ("Adapter",        "generic"),
        ("Generated",      datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    ]
    for label, val in meta_rows:
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(45, 6, f"  {label}", border=1, fill=True)
        pdf.set_font("Helvetica", "", 9)
        if label == "QA Verdict":
            pdf.set_text_color(*VERDICT_COLOR)
            pdf.cell(USABLE_W - 45, 6, f"  {val}", border=1, fill=False)
            pdf.ln(6)
            pdf.set_text_color(0, 0, 0)
        else:
            pdf.cell(USABLE_W - 45, 6, f"  {val}", border=1, fill=False)
            pdf.ln(6)
    pdf.ln(4)

    # ── Measurement rows ──────────────────────────────────────────────────
    group_titles = {
        "band":      "A - BAND",
        "cup":       "B - CUP",
        "wire":      "C - WIRE CHANNEL",
        "gore":      "D - GORE",
        "strap":     "E - STRAP",
        "asymmetry": "F - ASYMMETRY",
    }
    field_to_group = {f: g for g, fl in CANONICAL_FIELD_GROUPS.items() for f in fl}
    current_group  = None

    # Column widths
    col_w = [50, 20, 15, 15, 80]  # Name | Value | Unit | Status | Note

    for row_d in rows:
        grp = field_to_group.get(row_d["field"], "asymmetry")

        if grp != current_group:
            current_group = grp
            pdf.set_fill_color(14, 102, 85)
            pdf.set_text_color(255, 255, 255)
            pdf.set_font("Helvetica", "B", 9)
            pdf.cell(USABLE_W, 7, f"  {group_titles.get(grp, grp.upper())}", fill=True)
            pdf.ln(7)
            # Sub-header
            pdf.set_fill_color(200, 230, 220)
            pdf.set_text_color(0, 0, 0)
            pdf.set_font("Helvetica", "B", 8)
            for w, h in zip(col_w, ["Measurement Name", "Value", "Unit", "Status", "Note"]):
                pdf.cell(w, 6, f" {h}", border=1, fill=True)
            pdf.ln(6)

        val   = row_d["value"]
        note  = row_d.get("note", "")
        is_live = val is not None
        val_str = f"{val:.2f}" if isinstance(val, (int, float)) else ("DEFERRED" if val is None else str(val))
        status  = "LIVE" if is_live else "DEFERRED"

        # Row background
        if is_live and "FACTORY DEFAULT" not in note:
            pdf.set_fill_color(198, 239, 206)   # green
        elif is_live:
            pdf.set_fill_color(232, 245, 233)
        else:
            pdf.set_fill_color(255, 235, 156)   # yellow

        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(0, 0, 0)

        display = FIELD_DISPLAY_NAMES.get(row_d["field"], row_d["field"])
        data = [display, val_str, row_d["unit"], status, note]
        for w, d in zip(col_w, data):
            pdf.cell(w, 6, f" {d[:40]}", border=1, fill=True)
        pdf.ln(6)

    # ── Footer ────────────────────────────────────────────────────────────
    pdf.ln(6)
    pdf.set_font("Helvetica", "I", 8)
    pdf.set_text_color(120, 120, 120)
    live_count = sum(1 for row_d in rows if row_d["value"] is not None)
    pdf.cell(USABLE_W, 5,
        f"Aura Fit Graph v{fg.get('version','0.3.2')}  |  "
        f"{live_count}/{len(rows)} cs_* fields live  |  "
        f"GREEN=computed  YELLOW=Sprint 7 deferred  |  "
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        align="C"
    )
    pdf.ln(5)

    out_path = scan_dir / f"{n}_comfort_spec.pdf"
    pdf.output(str(out_path))
    return str(out_path)


# ─────────────────────────────────────────────────────────────────────────────
# 100-POINT FIT SYSTEM XLSX
# ─────────────────────────────────────────────────────────────────────────────

def write_100pt_xlsx(scan_dir: Path, r: dict) -> str:
    """Copy 100-pt source xlsx and add column H with computed value or blocker."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    n   = r["scan_name"]
    lm  = r["landmarks"]
    lm_m = r["lm_measurements"]
    fg  = r["fit_graph"]
    cs  = r["comfort_spec"]
    fg_m = fg.get("measurements", {})

    out_path = scan_dir / f"{n}_100pt_fit_system.xlsx"
    shutil.copy2(str(SOURCE_100PT_XLSX), str(out_path))

    wb = openpyxl.load_workbook(str(out_path))
    ws = wb.active

    # ── Column H header ───────────────────────────────────────────────────
    thin = Border(
        left  =Side(style="thin"), right =Side(style="thin"),
        top   =Side(style="thin"), bottom=Side(style="thin"),
    )

    def style_cell(c, value, fill_hex, bold=False, wrap=True, font_color="000000"):
        c.value     = value
        c.fill      = PatternFill("solid", fgColor=fill_hex)
        c.font      = Font(bold=bold, color=font_color, size=9)
        c.alignment = Alignment(wrap_text=wrap, vertical="top")
        c.border    = thin

    # Header row — find which row is the "header" row (look for row with ID/Feature Name labels)
    # Based on our earlier analysis, data starts at row 4, so row 3 is the header
    HDR_ROW   = 3
    DATA_START = 4
    DATA_END   = 103

    style_cell(
        ws.cell(row=HDR_ROW, column=8),
        f"Value / Blocker\n({n})",
        "1A5276", bold=True, font_color="FFFFFF",
    )
    ws.row_dimensions[HDR_ROW].height = 30

    # ── Feature rows ──────────────────────────────────────────────────────
    for row_idx in range(DATA_START, DATA_END + 1):
        feat_id_cell = ws.cell(row=row_idx, column=1)
        feat_id = feat_id_cell.value
        if feat_id is None:
            continue
        try:
            feat_id = int(feat_id)
        except (ValueError, TypeError):
            continue

        # Get color of col G to determine status
        g_cell = ws.cell(row=row_idx, column=7)
        fgc = ""
        if g_cell.fill and g_cell.fill.fgColor:
            fgc = str(g_cell.fill.fgColor.rgb)

        is_green  = "C6EF" in fgc
        is_yellow = "FFEB" in fgc
        is_red    = "FFC7" in fgc

        value_str = resolve_feature_value(feat_id, lm, lm_m, fg_m, cs)

        # Colour column H based on whether a value was actually computed,
        # not on the static source-xlsx colour (which reflects the spec roadmap
        # state, not the current pipeline output).
        _entry = FEATURE_MAP.get(feat_id)
        _is_live = (
            callable(_entry)
            and not value_str.startswith(
                ("Not computed", "Not mapped", "Computation error")
            )
        )
        if _is_live:
            fill_hex = "C6EFCE"   # GREEN — live computed value
        elif is_green:
            fill_hex = "C6EFCE"
        elif is_yellow:
            fill_hex = "FFEB9C"
        else:
            fill_hex = "FFC7CE"

        style_cell(
            ws.cell(row=row_idx, column=8),
            value_str,
            fill_hex,
        )
        # Mirror the same colour onto column G so the row reads consistently
        ws.cell(row=row_idx, column=7).fill = PatternFill("solid", fgColor=fill_hex)

    # ── Column width ──────────────────────────────────────────────────────
    ws.column_dimensions["H"].width = 55

    wb.save(str(out_path))
    return str(out_path)


# ─────────────────────────────────────────────────────────────────────────────
# MAIN LOOP
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    OUT_ROOT.mkdir(parents=True, exist_ok=True)

    pack_index = {
        "generated":   datetime.now().isoformat(timespec="seconds"),
        "pipeline_ver": "0.3.2",
        "scans": {},
    }

    for scan_name, mesh_path in MESHES.items():
        scan_dir = OUT_ROOT / scan_name
        scan_dir.mkdir(parents=True, exist_ok=True)

        try:
            r = run_pipeline(scan_name, mesh_path)
        except Exception as exc:
            print(f"\n  ERROR during pipeline for {scan_name}: {exc}")
            traceback.print_exc()
            pack_index["scans"][scan_name] = {"status": "PIPELINE_ERROR", "error": str(exc)}
            continue

        print(f"\n  Writing outputs to {scan_dir} ...")

        written = {}
        try:
            written["jsons"]          = write_jsons(scan_dir, r)
            written["comfort_xlsx"]   = write_comfort_spec_xlsx(scan_dir, r)
            written["comfort_pdf"]    = write_comfort_spec_pdf(scan_dir, r)
            written["fit_system_xlsx"]= write_100pt_xlsx(scan_dir, r)
        except Exception as exc:
            print(f"  ERROR writing outputs: {exc}")
            traceback.print_exc()
            written["output_error"] = str(exc)

        pack_index["scans"][scan_name] = {
            "status":    r["fit_graph"].get("quality", {}).get("overall_verdict", "—"),
            "scan_dir":  str(scan_dir),
            "outputs":   written,
        }

        print(f"  ✓ {scan_name} complete")

    # ── Summary index ─────────────────────────────────────────────────────
    idx_path = OUT_ROOT / "_pack_index.json"
    _jdump(idx_path, pack_index)
    print(f"\n{'='*68}")
    print(f"  All packs written. Summary index: {idx_path}")
    print(f"  Output root: {OUT_ROOT}")
    print(f"{'='*68}\n")


if __name__ == "__main__":
    main()
