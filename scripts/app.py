"""
AURA Fit Graph Application
==========================

Main CLI entry point for Stage 2 Fit Graph extraction pipeline.

Usage:
    python app.py --mesh "path/to/mesh.obj" --fitmatch-measurements payload.json --pose a-pose
    python app.py --mesh "path/to/mesh.obj" --fitmatch-measurements payload.json --landmarks landmarks.json
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from gates.gate1_apex import Gate1Apex
from gates.gate2_imf_arc import Gate2IMFArc
from gates.gate3_circumference import Gate3Circumference
from gates.gate4_shoulder import Gate4Shoulder
from services import FitGraphService
from services.fitmatch_measurement_loader import load_fitmatch_measurements
from tooling.detect_landmarks import compute_measurements, detect_all_landmarks
from validators.landmark_validator import DEMO_LANDMARKS, validate_landmarks

# Intake contract constants are centralized so behavior stays deterministic
# across future CLI and service entry points.
SUPPORTED_POSES = {"a-pose", "hands-on-hips"}
POSE_ALIAS_MAP = {
    "a": "a-pose",
    "a-pose": "a-pose",
    "apose": "a-pose",
    "hands-on-hips": "hands-on-hips",
    "handsonhips": "hands-on-hips",
    "hoh": "hands-on-hips",
}

# Aura-specific underbust can arrive under partner-specific key names.
UNDERBUST_KEYS = (
    "torso.underbust_circumference",
    "torso.under_bust_circumference",
    "aura.underbust_circumference",
    "underbust_circumference",
    "underbust_circ_mm",
    "underbust",
)

LANDMARK_OUTPUT_DIR = Path(__file__).resolve().parent / "outputs" / "landmarks"
FIT_GRAPH_OUTPUT_DIR = Path(__file__).resolve().parent / "outputs" / "fit_graph"
LANDMARK_SCHEMA_VERSION = "landmark_contract_v1"


def _reject_intake(reason_code: str, message: str) -> None:
    """Exit with a deterministic intake rejection code and message."""
    print(f"INTAKE_REJECT::{reason_code}::{message}", file=sys.stderr)
    sys.exit(2)


def _normalize_pose(raw_pose: Optional[str]) -> Optional[str]:
    """Normalize pose text into canonical intake values, if possible."""
    if raw_pose is None:
        return None
    return POSE_ALIAS_MAP.get(raw_pose.strip().lower())


def _infer_pose_from_mesh(mesh_path: str) -> Optional[str]:
    """Infer pose from mesh filename/path when explicit pose is not passed."""
    text = mesh_path.lower()
    if "a-pose" in text or "apose" in text:
        return "a-pose"
    if "hands-on-hips" in text or "handsonhips" in text or "hoh" in text:
        return "hands-on-hips"
    return None


def _resolve_pose(explicit_pose: Optional[str], mesh_path: str) -> Tuple[Optional[str], str]:
    """Resolve pose from explicit argument first, then filename inference."""
    normalized = _normalize_pose(explicit_pose)
    if explicit_pose is not None:
        # If user passed --pose explicitly and it does not normalize,
        # treat it as invalid instead of silently inferring from filename.
        if normalized:
            return normalized, "explicit"
        return "__invalid_explicit_pose__", "explicit"

    inferred = _infer_pose_from_mesh(mesh_path)
    if inferred:
        return inferred, "inferred"
    return None, "unknown"


def _extract_underbust(measurements: Dict[str, Any]) -> Tuple[Optional[str], Optional[float]]:
    """Return first valid underbust key/value from measurement payload."""
    for key in UNDERBUST_KEYS:
        raw_value = measurements.get(key)
        if raw_value is None:
            continue
        try:
            value = float(raw_value)
        except (TypeError, ValueError):
            continue
        if value > 0:
            return key, value
    return None, None


def _approx_equal(a: float, b: float, tol: float = 1e-3) -> bool:
    return abs(float(a) - float(b)) <= tol


def _flagged_rule_names(validation_report: Any) -> List[str]:
    flagged = []
    for result in validation_report.results:
        if result.get("result") != "PASS":
            flagged.append(str(result.get("rule", "")).lower())
    return flagged


def _build_landmark_quality(
    landmarks: Dict[str, Any],
    measurements: Dict[str, Any],
    detection_result: Dict[str, Any],
    validation_report: Any,
) -> Dict[str, Dict[str, Any]]:
    flagged_rules = _flagged_rule_names(validation_report)
    imf_method = str(detection_result.get("_meta", {}).get("_imf_method", ""))
    imf_peak = float(detection_result.get("_meta", {}).get("_imf_std_peak", 0.0) or 0.0)

    flagged_landmark_keys = set()
    for rule in flagged_rules:
        if "imf" in rule:
            flagged_landmark_keys.update({"imf_left", "imf_right", "imf_midpoint"})
        if "nipple" in rule:
            flagged_landmark_keys.update({"nipple_left", "nipple_right", "nipple_midpoint"})
        if "mal" in rule:
            flagged_landmark_keys.update({"mal_left", "mal_right"})
        if "sn " in f"{rule} ":
            flagged_landmark_keys.add("suprasternal_notch")

    quality: Dict[str, Dict[str, Any]] = {}
    global_base = 0.92
    if validation_report.overall == "SOFT_FLAG":
        global_base = 0.78
    elif validation_report.overall == "HARD_REJECT":
        global_base = 0.45

    for name, coords in landmarks.items():
        score = global_base
        fallback_used = False
        fallback_reason = None

        if name in flagged_landmark_keys:
            score -= 0.18

        if name.startswith("imf_"):
            # Fold-sharpness-driven confidence for IMF family.
            imf_score = min(max((imf_peak - 8.0) / 22.0, 0.25), 0.98)
            score = 0.5 * score + 0.5 * imf_score
            if "fallback" in imf_method:
                fallback_used = True
                fallback_reason = imf_method

        if name in {"nipple_left", "nipple_right"}:
            if _approx_equal(abs(coords[0]), 0.09) and _approx_equal(coords[2], 0.10):
                fallback_used = True
                fallback_reason = "nipple_default_apex"
                score = min(score, 0.55)

        if name in {"uPA_left", "uPA_right"}:
            if _approx_equal(abs(coords[0]), 0.06) and _approx_equal(coords[2], 0.08):
                fallback_used = True
                fallback_reason = "upa_default_apex"
                score = min(score, 0.55)

        if name == "nipple_midpoint":
            asym_y = float(measurements.get("nipple_asym_y_mm", 0.0) or 0.0)
            asym_z = float(measurements.get("nipple_asym_z_mm", 0.0) or 0.0)
            score -= min((asym_y + asym_z) / 60.0, 0.15)

        quality[name] = {
            "confidence": round(max(min(score, 0.99), 0.05), 3),
            "fallback_used": fallback_used,
            "fallback_reason": fallback_reason,
        }

    return quality


def _persist_detected_landmarks(
    mesh_path: Path,
    detection_result: Dict[str, Any],
    validation_report: Any,
) -> Path:
    """Save runtime-detected landmarks and validation metadata to disk."""
    scan_output_dir = LANDMARK_OUTPUT_DIR / mesh_path.stem
    scan_output_dir.mkdir(parents=True, exist_ok=True)
    output_path = scan_output_dir / f"{mesh_path.stem}_landmarks.json"

    landmarks = detection_result["landmarks"]
    measurements = compute_measurements(landmarks)
    landmark_quality = _build_landmark_quality(
        landmarks=landmarks,
        measurements=measurements,
        detection_result=detection_result,
        validation_report=validation_report,
    )

    payload = {
        "scan_id": mesh_path.stem,
        "schema_version": LANDMARK_SCHEMA_VERSION,
        "coordinates_unit": "metres",
        "source": "deterministic_auto_detect",
        "landmarks": landmarks,
        "measurements": measurements,
        "landmark_quality": landmark_quality,
        "routing": {
            "overall_validation": validation_report.overall,
            "policy": {
                "PASS": "allow",
                "SOFT_FLAG": "allow_with_flag",
                "HARD_REJECT": "block",
            },
            "decision": (
                "block"
                if validation_report.overall == "HARD_REJECT"
                else "allow_with_flag"
                if validation_report.overall == "SOFT_FLAG"
                else "allow"
            ),
        },
        "meta": {
            **detection_result.get("_meta", {}),
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "source": "auto_detected_runtime",
        },
        "validation": {
            "overall": validation_report.overall,
            "missing_landmarks": validation_report.missing_landmarks,
            "results": validation_report.results,
        },
        "provenance": {
            "detector_version": "track_a_v1",
            "label_schema_version": LANDMARK_SCHEMA_VERSION,
        },
    }

    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)

    return output_path


def main():
    """Run CLI flow: parse args, enforce intake contract, execute extraction."""
    parser = argparse.ArgumentParser(
        description="Extract Stage 2 Fit Graph measurements from torso mesh.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Contract-compliant run with explicit pose
  python app.py --mesh "sample objs/FitWomanHOH.obj" --fitmatch-measurements fitmatch.json --pose hands-on-hips

  # Contract-compliant run with inferred pose from mesh name
  python app.py --mesh "sample objs/A-pose.obj" --fitmatch-measurements fitmatch.json

  # Demo mode bypasses mandatory FitMatch intake checks
  python app.py --mesh "sample objs/FitWomanHOH.obj" --demo
        """
    )

    parser.add_argument("--mesh", required=True, help="Path to input OBJ mesh file")
    parser.add_argument("--landmarks", help="Path to JSON landmarks file (optional)")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Use built-in demo landmarks from validators.landmark_validator",
    )
    parser.add_argument(
        "--fitmatch-measurements",
        help="JSON file containing FitMatch measurement key/value pairs (required for non-demo Phase 1)",
    )
    parser.add_argument(
        "--pose",
        help="Scan pose (accepted: a-pose | hands-on-hips). If omitted, app will infer from mesh filename.",
    )
    parser.add_argument(
        "--output",
        help="Path to output JSON file (default: scripts/outputs/fit_graph/<mesh_base>_fit_graph.json)",
    )
    parser.add_argument("--verbose", action="store_true", help="Print detailed diagnostic output")

    args = parser.parse_args()

    # Intake check 1/4: mesh file must exist.
    if not Path(args.mesh).exists():
        _reject_intake("MISSING_MESH", f"Mesh file not found: {args.mesh}")

    # Intake check 2/4: pose must be one of the Phase 1 supported positions.
    resolved_pose, pose_source = _resolve_pose(args.pose, args.mesh)
    if resolved_pose not in SUPPORTED_POSES:
        _reject_intake(
            "UNSUPPORTED_POSE",
            "Supported poses are A-pose and hands-on-hips only; pass --pose or use a recognizable mesh name",
        )

    # Intake check 3/4: FitMatch payload is required for non-demo runs.
    if not args.fitmatch_measurements and not args.demo:
        _reject_intake(
            "MISSING_MEASUREMENT_PAYLOAD",
            "Missing --fitmatch-measurements (required for Phase 1 non-demo processing)",
        )

    # Landmarks are optional at intake. If absent, gate diagnostics document
    # which geometry paths are unavailable for this run.
    landmarks: Dict[str, Any]
    if args.demo:
        landmarks = DEMO_LANDMARKS
        if args.verbose:
            print(f"Using demo landmarks ({len(landmarks)} landmarks)")
    elif args.landmarks:
        try:
            with open(args.landmarks) as f:
                raw = json.load(f)
            # Support both flat {name: [x,y,z], ...} and payload wrappers.
            landmarks = raw.get("landmarks", raw)
            if args.verbose:
                print(f"Loaded landmarks from {args.landmarks} ({len(landmarks)} landmarks)")
        except Exception as exc:
            _reject_intake("INVALID_LANDMARK_PAYLOAD", f"Error loading landmarks: {exc}")
    else:
        try:
            detection_result = detect_all_landmarks(Path(args.mesh))
            landmarks = detection_result["landmarks"]
            validation_report = validate_landmarks(landmarks, scan_id=Path(args.mesh).stem)
            detected_landmark_path = _persist_detected_landmarks(
                Path(args.mesh), detection_result, validation_report
            )

            if validation_report.overall == "HARD_REJECT":
                _reject_intake(
                    "AUTO_DETECTED_LANDMARKS_HARD_REJECT",
                    f"Auto-detected landmarks failed validation; review {detected_landmark_path}",
                )

            if args.verbose:
                print(
                    f"Auto-detected landmarks for {args.mesh} "
                    f"({len(landmarks)} landmarks, verdict={validation_report.overall})"
                )
                print(f"Saved auto-detected landmarks: {detected_landmark_path}")
        except SystemExit:
            raise
        except Exception as exc:
            _reject_intake("AUTO_LANDMARK_DETECTION_FAILED", f"Error auto-detecting landmarks: {exc}")

    fitmatch_measurements: Optional[Dict[str, Any]] = None
    if args.fitmatch_measurements:
        try:
            fitmatch_measurements = load_fitmatch_measurements(args.fitmatch_measurements)
            if args.verbose:
                print(
                    f"Loaded FitMatch measurement payload from {args.fitmatch_measurements} "
                    f"({len(fitmatch_measurements)} keys)"
                )
        except Exception as exc:
            _reject_intake("INVALID_MEASUREMENT_PAYLOAD", f"Error loading FitMatch measurements: {exc}")

    # Intake check 4/4: underbust must be present for Aura's personalized
    # Phase 1 delivery contract, except in demo mode.
    underbust_key = None
    underbust_value = None
    if fitmatch_measurements is not None:
        underbust_key, underbust_value = _extract_underbust(fitmatch_measurements)
    if underbust_value is None and not args.demo:
        _reject_intake(
            "MISSING_UNDERBUST",
            f"Underbust is required. Accepted keys: {', '.join(UNDERBUST_KEYS)}",
        )

    # Structural validation catches malformed coordinate arrays before execution.
    # We only validate when landmarks are present.
    if landmarks:
        try:
            validate_landmarks(landmarks)
        except ValueError as exc:
            _reject_intake("INVALID_LANDMARKS", f"Invalid landmarks: {exc}")

    # Service orchestrates gate execution and payload normalization.
    service = FitGraphService(version="0.3.3")

    # Register gates in deterministic order for stable diagnostics.
    service.executor.register(Gate1Apex())
    service.executor.register(Gate2IMFArc())
    service.executor.register(Gate3Circumference())
    service.executor.register(Gate4Shoulder())

    try:
        # Execute extraction pipeline.
        if args.verbose:
            print(f"Intake accepted: pose={resolved_pose} (source={pose_source})")
            if underbust_key is not None:
                print(f"Intake accepted: underbust source key={underbust_key} value={underbust_value}")
            print(f"Extracting Fit Graph from {args.mesh}...")

        payload = service.extract(
            args.mesh,
            landmarks,
            fitmatch_measurements=fitmatch_measurements,
        )

        # Persist output JSON using explicit path or default naming scheme.
        output_path = args.output
        if output_path is None:
            FIT_GRAPH_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            output_path = str(FIT_GRAPH_OUTPUT_DIR / f"{Path(args.mesh).stem}_fit_graph.json")
        output_path = service.save_payload(payload, output_path)
        print(f"Fit Graph JSON written: {output_path}")

        # Verbose summary is intended for QA runs and sprint demos.
        if args.verbose:
            live_fields = len([v for v in payload.measurements.values() if v is not None])
            print("\nPayload Summary:")
            print(f"  Version: {payload.version}")
            print(f"  Overall Verdict: {payload.quality.overall_verdict}")
            print(f"  Live Fields: {live_fields}/21")
            print("\n  Per-Gate Diagnostics:")
            for gate_name, diag in payload.quality.gate_diagnostics.items():
                print(f"    {gate_name}: {diag['status']} (confidence={diag['confidence']})")
            print()

    except Exception as exc:
        print(f"Error during extraction: {exc}", file=sys.stderr)
        if args.verbose:
            import traceback

            traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
