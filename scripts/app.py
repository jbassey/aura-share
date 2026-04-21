"""
AURA Fit Graph Application
==========================

Main CLI entry point for Stage 2 Fit Graph extraction pipeline.

Usage:
    python app.py --mesh "path/to/mesh.obj" --demo
    python app.py --mesh "path/to/mesh.obj" --landmarks landmarks.json --output out.json
"""

import argparse
import sys
from pathlib import Path

from services import FitGraphService
from gates.gate1_apex import Gate1Apex
from gates.gate2_imf_arc import Gate2IMFArc
from gates.gate4_shoulder import Gate4Shoulder
from landmark_validator import DEMO_LANDMARKS, validate_landmarks


def main():
    parser = argparse.ArgumentParser(
        description="Extract Stage 2 Fit Graph measurements from torso mesh.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Demo mode with built-in landmarks
  python app.py --mesh "sample objs/FitWomanHOH.obj" --demo

  # With external landmark file
  python app.py --mesh "mesh.obj" --landmarks landmarks.json

  # Specify output path
  python app.py --mesh "mesh.obj" --demo --output output.json
        """
    )

    parser.add_argument(
        "--mesh",
        required=True,
        help="Path to input OBJ mesh file",
    )
    parser.add_argument(
        "--landmarks",
        help="Path to JSON landmarks file (optional if --demo)",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Use built-in demo landmarks from landmark_validator.py",
    )
    parser.add_argument(
        "--output",
        help="Path to output JSON file (default: <mesh_base>_fit_graph.json)",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print detailed diagnostic output",
    )

    args = parser.parse_args()

    # Validate inputs
    if not Path(args.mesh).exists():
        print(f"Error: Mesh file not found: {args.mesh}", file=sys.stderr)
        sys.exit(1)

    # Load landmarks
    if args.demo:
        landmarks = DEMO_LANDMARKS
        if args.verbose:
            print(f"Using demo landmarks ({len(landmarks)} landmarks)")
    elif args.landmarks:
        try:
            import json
            with open(args.landmarks) as f:
                landmarks = json.load(f)
            if args.verbose:
                print(f"Loaded landmarks from {args.landmarks} ({len(landmarks)} landmarks)")
        except Exception as e:
            print(f"Error loading landmarks: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        print("Error: Must provide --landmarks or --demo flag", file=sys.stderr)
        sys.exit(1)

    # Validate landmark structure
    try:
        validate_landmarks(landmarks)
    except ValueError as e:
        print(f"Error: Invalid landmarks - {e}", file=sys.stderr)
        sys.exit(1)

    # Initialize service
    service = FitGraphService(version="0.3.2")

    # Register gates
    service.executor.register(Gate1Apex())
    service.executor.register(Gate2IMFArc())
    service.executor.register(Gate4Shoulder())

    try:
        # Extract payload
        if args.verbose:
            print(f"Extracting Fit Graph from {args.mesh}...")
        payload = service.extract(args.mesh, landmarks)

        # Save output
        output_path = service.save_payload(payload, args.output)
        print(f"Fit Graph JSON written: {output_path}")

        # Print summary
        if args.verbose:
            print(f"\nPayload Summary:")
            print(f"  Version: {payload.version}")
            print(f"  Overall Verdict: {payload.quality.overall_verdict}")
            print(f"  Live Fields: {len([v for v in payload.measurements.values() if v is not None])}/21")
            print(f"\n  Per-Gate Diagnostics:")
            for gate_name, diag in payload.quality.gate_diagnostics.items():
                print(f"    {gate_name}: {diag['status']} (confidence={diag['confidence']})")
            print()

    except Exception as e:
        print(f"Error during extraction: {e}", file=sys.stderr)
        if args.verbose:
            import traceback
            traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
