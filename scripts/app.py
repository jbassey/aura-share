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
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from gates.gate1_apex import Gate1Apex
from gates.gate2_imf_arc import Gate2IMFArc
from gates.gate3_circumference import Gate3Circumference
from gates.gate4_shoulder import Gate4Shoulder
from services import FitGraphService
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
        landmarks = {}
        if args.verbose:
            print("No landmark payload provided; proceeding with empty landmark dict")

    fitmatch_measurements: Optional[Dict[str, Any]] = None
    if args.fitmatch_measurements:
        try:
            with open(args.fitmatch_measurements) as f:
                raw_fitmatch = json.load(f)
            fitmatch_measurements = raw_fitmatch.get("measurements", raw_fitmatch)
            if not isinstance(fitmatch_measurements, dict):
                raise ValueError("FitMatch measurements payload must be a JSON object")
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
    service = FitGraphService(version="0.3.2")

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
        output_path = service.save_payload(payload, args.output)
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
