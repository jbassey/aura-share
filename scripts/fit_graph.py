"""
AURA PROJECT - Stage 2: Fit Graph Extractor
fit_graph.py

Purpose:
    Builds the Stage 2 Fit Graph payload from a mesh and landmark set.
    Includes Gate 1 apex integration with diagnostic status codes,
    confidence scoring, and fallback handling for edge poses.

    Current live fields (v0.3.2):
        20/21 fields with E5 (shoulder_slope_deg) deferred to Sprint 7.

Usage:
    python fit_graph.py --mesh "sample objs/FitWomanHOH.obj" --demo
    python fit_graph.py --mesh <path> --landmarks <file.json>
    python fit_graph.py --mesh <path> --demo --output scripts/out.json

Output:
    scripts/outputs/fit_graph/<meshname>_fit_graph.json  (default)

NOTE: For new CLI usage, use app.py instead:
    python app.py --mesh "mesh.obj" --demo
"""

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import trimesh

from .auditors.geometric_auditor import compute_circumferential_preview
from .utils.geometry_utils import (
    to_arrays,
    mean_y,
    axis_abs_delta_mm,
    mirror_point_across_yz,
    MM_PER_METRE,
)
from .validators.landmark_validator import DEMO_LANDMARKS, validate_landmarks
from extractors.gate1_apex_detector import extract_gate1_measurements
from extractors.gate2_imf_arc import extract_gate2_measurements
from extractors.gate4_shoulder_anchor import extract_gate4_measurements


FIT_GRAPH_VERSION = "0.3.3"  # Gate 4 mesh-only provisional mode enabled


def compute_core_measurements(
    mesh: trimesh.Trimesh,
    landmarks: Dict[str, List[float]],
) -> Dict[str, Optional[float]]:
    """
    Computes the first unlocked Fit Graph subset in millimetres.
    """
    lm = to_arrays(landmarks)
    measurements: Dict[str, Optional[float]] = {
        "underbust_circ_mm": None,
        "bust_circ_mm": None,
        "high_bust_circ_mm": None,
        "sn_to_imf_vertical_mm": None,
        "sn_to_nipple_vertical_mm": None,
        "nipple_to_imf_vertical_mm": None,
        "nipple_span_mm": None,
        "mal_span_mm": None,
        "imf_span_mm": None,
        "mal_to_nipple_left_mm": None,
        "mal_to_nipple_right_mm": None,
    }

    circum = compute_circumferential_preview(mesh, landmarks)
    for key in ("underbust_circ_mm", "bust_circ_mm", "high_bust_circ_mm"):
        entry = circum.get(key, {})
        if entry.get("status") == "PASS":
            measurements[key] = float(entry.get("circumference_mm"))

    sn = lm.get("suprasternal_notch")
    imf_y = mean_y(lm, "imf_left", "imf_right", "imf_midpoint")
    nipple_y = mean_y(lm, "nipple_left", "nipple_right", "nipple_midpoint")

    if sn is not None and imf_y is not None:
        measurements["sn_to_imf_vertical_mm"] = round((sn[1] - imf_y) * MM_PER_METRE, 1)
    if sn is not None and nipple_y is not None:
        measurements["sn_to_nipple_vertical_mm"] = round((sn[1] - nipple_y) * MM_PER_METRE, 1)
    if nipple_y is not None and imf_y is not None:
        measurements["nipple_to_imf_vertical_mm"] = round((nipple_y - imf_y) * MM_PER_METRE, 1)

    measurements["nipple_span_mm"] = axis_abs_delta_mm(lm, "nipple_left", "nipple_right", axis=0)
    measurements["mal_span_mm"] = axis_abs_delta_mm(lm, "mal_left", "mal_right", axis=0)
    measurements["imf_span_mm"] = axis_abs_delta_mm(lm, "imf_left", "imf_right", axis=0)
    measurements["mal_to_nipple_left_mm"] = axis_abs_delta_mm(lm, "mal_left", "nipple_left", axis=0)
    measurements["mal_to_nipple_right_mm"] = axis_abs_delta_mm(lm, "mal_right", "nipple_right", axis=0)

    return measurements


def classify_ptosis_grade(nipple_to_imf_vertical_mm: Optional[float]) -> Optional[str]:
    """Return discrete ptosis grade from nipple-to-IMF vertical offset in mm.

    Convention used here:
    - Negative values mean nipple is above IMF plane.
    - Increasing positive values indicate increasing descent below IMF.
    """
    if nipple_to_imf_vertical_mm is None:
        return None
    if nipple_to_imf_vertical_mm <= -5.0:
        return "Grade0"
    if nipple_to_imf_vertical_mm <= 30.0:
        return "Grade1"
    if nipple_to_imf_vertical_mm <= 60.0:
        return "Grade2"
    return "Grade3"


def compute_derived_fields(measurements: Dict[str, Optional[float]]) -> Dict[str, Optional[float]]:
    """Compute derived fields that depend on previously extracted base measurements.

    This function intentionally avoids deriving values from missing inputs and
    returns ``None`` when prerequisites are unavailable.
    """
    underbust = measurements.get("underbust_circ_mm")
    bust = measurements.get("bust_circ_mm")
    nipple_to_imf = measurements.get("nipple_to_imf_vertical_mm")

    torso_taper_ratio = None
    if isinstance(underbust, (int, float)) and isinstance(bust, (int, float)) and bust > 0:
        torso_taper_ratio = round(float(underbust) / float(bust), 3)

    return {
        "torso_taper_ratio": torso_taper_ratio,
        "positional_asymmetry_index_mm": None,
        "ptosis_grade": classify_ptosis_grade(nipple_to_imf),
    }


def compute_positional_asymmetry_index_mm(
    landmarks: Dict[str, List[float]]
) -> Optional[float]:
    """
    E3: 3D Euclidean distance between left nipple and the mirrored right nipple
    across the YZ midplane.
    """
    lm = to_arrays(landmarks)
    if "nipple_left" not in lm or "nipple_right" not in lm:
        return None

    left = lm["nipple_left"]
    right_mirror = mirror_point_across_yz(lm["nipple_right"])
    delta_mm = np.linalg.norm((left - right_mirror) * MM_PER_METRE)
    return round(float(delta_mm), 1)


def extract_quality_flags(validation_report) -> List[str]:
    """Flatten validator rule outcomes into user-readable quality flag strings."""
    flags: List[str] = []
    for entry in validation_report.results:
        if entry.get("result") in ("SOFT_FLAG", "HARD_REJECT"):
            value_mm = entry.get("value_mm")
            if value_mm is None:
                flags.append(entry["rule"])
            else:
                flags.append(f"{entry['rule']}: {value_mm:.1f}mm")
    return flags


def build_fit_graph_payload(
    mesh: trimesh.Trimesh,
    landmarks: Dict[str, List[float]],
    scan_id: str,
) -> dict:
    """Build the full Stage 2 payload, including diagnostics and missing fields.

    The payload is organized by measurement families so downstream consumers can
    safely read only the subsets they need.
    """
    validation_report = validate_landmarks(landmarks, scan_id=scan_id)
    # Core + derived extraction is split so each stage is testable in isolation.
    core = compute_core_measurements(mesh, landmarks)
    derived = compute_derived_fields(core)
    derived["positional_asymmetry_index_mm"] = compute_positional_asymmetry_index_mm(landmarks)
    
    # Gate 1: Extract apex-derived measurements
    gate1_results = extract_gate1_measurements(mesh, landmarks)
    base_height_mm = gate1_results.get("base_height_mm")
    projection_depth_mm = gate1_results.get("projection_depth_mm")
    cup_band_ratio = gate1_results.get("cup_band_ratio")

    gate1_diag: Dict[str, Any] = {
        "status": gate1_results.get("gate1_status"),
        "failure_code": gate1_results.get("gate1_failure_code"),
        "method": gate1_results.get("gate1_method"),
        "confidence": gate1_results.get("gate1_confidence"),
        "apex": {
            "x_m": gate1_results.get("apex_x_m"),
            "y_m": gate1_results.get("apex_y_m"),
            "z_m": gate1_results.get("apex_z_m"),
            "curvature": gate1_results.get("apex_curvature"),
        },
    }

    # Gate 2: Extract IMF arc-derived measurements
    gate2_results = extract_gate2_measurements(mesh, landmarks)
    base_width_mm = gate2_results.get("base_width_mm")
    imf_arc_left_mm = gate2_results.get("imf_arc_left_mm")
    imf_arc_right_mm = gate2_results.get("imf_arc_right_mm")

    gate2_diag: Dict[str, Any] = {
        "status": gate2_results.get("gate2_status"),
        "failure_code": gate2_results.get("gate2_failure_code"),
        "method": gate2_results.get("gate2_method"),
        "confidence": gate2_results.get("gate2_confidence"),
        "y_plane_m": gate2_results.get("gate2_y_plane_m"),
        "loop_vertices": gate2_results.get("gate2_loop_vertices"),
    }

    # Gate 4: Shoulder anchor extraction (mesh-only provisional mode).
    gate4_results = extract_gate4_measurements(mesh, landmarks)
    shoulder_slope_deg = gate4_results.get("shoulder_slope_deg")

    gate4_diag: Dict[str, Any] = {
        "status": gate4_results.get("gate4_status"),
        "failure_code": gate4_results.get("gate4_failure_code"),
        "method": gate4_results.get("gate4_method"),
        "confidence": gate4_results.get("gate4_confidence"),
        "left_anchor": gate4_results.get("left_anchor"),
        "right_anchor": gate4_results.get("right_anchor"),
    }

    payload = {
        "scan_id": scan_id,
        "pipeline_version": FIT_GRAPH_VERSION,
        "circumferential": {
            "underbust_circ_mm": core["underbust_circ_mm"],
            "bust_circ_mm": core["bust_circ_mm"],
            "high_bust_circ_mm": core["high_bust_circ_mm"],
            "back_band_arc_mm": None,
        },
        "vertical_distances": {
            "sn_to_imf_vertical_mm": core["sn_to_imf_vertical_mm"],
            "sn_to_nipple_vertical_mm": core["sn_to_nipple_vertical_mm"],
            "nipple_to_imf_vertical_mm": core["nipple_to_imf_vertical_mm"],
            "base_height_mm": base_height_mm,
            "sn_height_mm": None,
        },
        "horizontal_distances": {
            "nipple_span_mm": core["nipple_span_mm"],
            "mal_span_mm": core["mal_span_mm"],
            "imf_span_mm": core["imf_span_mm"],
            "mal_to_nipple_left_mm": core["mal_to_nipple_left_mm"],
            "mal_to_nipple_right_mm": core["mal_to_nipple_right_mm"],
        },
        "breast_geometry": {
            "projection_depth_mm": projection_depth_mm,
            "base_width_mm": base_width_mm,
            "imf_arc_left_mm": imf_arc_left_mm,
            "imf_arc_right_mm": imf_arc_right_mm,
            "upper_pole_arc_mm": None,
            "lateral_arc_left_mm": None,
            "lateral_arc_right_mm": None,
            "volume_proxy_left_ml": None,
            "volume_proxy_right_ml": None,
        },
        "derived": {
            "torso_taper_ratio": derived["torso_taper_ratio"],
            "volume_asymmetry_index": None,
            "positional_asymmetry_index_mm": derived["positional_asymmetry_index_mm"],
            "ptosis_grade": derived["ptosis_grade"],
            "shoulder_slope_deg": shoulder_slope_deg,
            "band_tension_target_n": None,
            "cup_band_ratio": cup_band_ratio,
        },
        "quality": {
            "overall_verdict": validation_report.overall,
            "flags": extract_quality_flags(validation_report),
            "missing_landmarks": validation_report.missing_landmarks,
            "gate_diagnostics": {
                "gate1_apex": gate1_diag,
                "gate2_imf_arc": gate2_diag,
                "gate4_shoulder": gate4_diag,
            },
        },
        "missing_fields": [],
    }

    # Record all unresolved values explicitly for dashboards and QA reporting.
    missing_fields: List[str] = []
    for section_name in ("circumferential", "vertical_distances", "horizontal_distances", "breast_geometry", "derived"):
        section = payload[section_name]
        for key, value in section.items():
            if value is None:
                missing_fields.append(key)
    payload["missing_fields"] = missing_fields
    return payload


def main():
    """CLI entry point for standalone extraction from mesh + landmarks input."""
    parser = argparse.ArgumentParser(description="Aura Fit Graph extractor")
    parser.add_argument("--mesh", type=str, required=True, help="Path to OBJ mesh file.")
    parser.add_argument("--landmarks", type=str, default=None, help="Path to JSON landmarks file.")
    parser.add_argument("--demo", action="store_true", help="Use built-in FitWomanHOH demo landmarks.")
    parser.add_argument("--output", type=str, default=None, help="Optional output JSON path.")
    args = parser.parse_args()

    if args.demo:
        # Demo mode guarantees a reproducible path for smoke tests.
        landmarks = DEMO_LANDMARKS
        scan_id = Path(args.mesh).stem + "_DEMO"
    elif args.landmarks:
        with open(args.landmarks, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
        # Support both flat {name: [x,y,z]} and detect_landmarks.py envelope format
        landmarks = raw.get("landmarks", raw)
        scan_id = Path(args.landmarks).stem
    else:
        print("Provide --landmarks <path> or use --demo.")
        raise SystemExit(1)

    # Trimesh load uses force="mesh" to avoid path scenes for single OBJ inputs.
    mesh = trimesh.load(str(args.mesh), force="mesh")
    payload = build_fit_graph_payload(mesh, landmarks, scan_id=scan_id)

    output_path = (
        Path(args.output)
        if args.output
        else Path(__file__).parent / "outputs" / "fit_graph" / f"{Path(args.mesh).stem}_fit_graph.json"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)

    print(f"Fit Graph JSON written: {output_path}")
    print("Unlocked fields:")
    print("  - circumferential: underbust_circ_mm, bust_circ_mm, high_bust_circ_mm")
    print("  - vertical_distances: sn_to_imf_vertical_mm, sn_to_nipple_vertical_mm, nipple_to_imf_vertical_mm, base_height_mm")
    print("  - horizontal_distances: nipple_span_mm, mal_span_mm, imf_span_mm, mal_to_nipple_left_mm, mal_to_nipple_right_mm")
    print("  - breast_geometry: projection_depth_mm, base_width_mm, imf_arc_left_mm, imf_arc_right_mm")
    print("  - derived: torso_taper_ratio, positional_asymmetry_index_mm, ptosis_grade, shoulder_slope_deg, cup_band_ratio")
    gate1 = payload["quality"]["gate_diagnostics"]["gate1_apex"]
    gate2 = payload["quality"]["gate_diagnostics"]["gate2_imf_arc"]
    print(f"Gate 1 apex status: {gate1.get('status')} ({gate1.get('failure_code')}, confidence={gate1.get('confidence')})")
    print(f"Gate 2 IMF status: {gate2.get('status')} ({gate2.get('failure_code')}, confidence={gate2.get('confidence')})")
    print(f"Gate 4 shoulder: DEFERRED to Sprint 7")
    print(f"Overall verdict: {payload['quality']['overall_verdict']}")


if __name__ == "__main__":
    main()