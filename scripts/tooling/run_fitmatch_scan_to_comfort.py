"""
Exploratory pipeline: FitMatch scan artifacts -> Comfort Spec
=============================================================

This tool is intended for integration exploration with real FitMatch sample
artifacts (OBJ + CSV). It does not replace the strict Phase 1 intake checks in
app.py; instead it helps Aura evaluate what can be computed today.

Flow:
  1. Load FitMatch measurements from CSV/JSON.
  2. Detect landmarks from OBJ mesh (geometry-only detector).
  3. Run full mesh/landmark audit.
  4. Run FitGraphService extraction with gate outputs + FitMatch measurements.
  5. Export generic comfort spec CSV and an exploration report JSON.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

import trimesh


# ─ Path setup ─────────────────────────────────────────────────────────────
# Allow imports from scripts/ when running this tool from project root or from tooling/ dir.
_HERE = Path(__file__).resolve().parent          # scripts/tooling/
_SCRIPTS = _HERE.parent                          # scripts/
_ROOT = _SCRIPTS.parent                          # project root
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from auditors.geometric_auditor import run_full_audit
from gates.gate1_apex import Gate1Apex
from gates.gate2_imf_arc import Gate2IMFArc
from gates.gate3_circumference import Gate3Circumference
from gates.gate4_shoulder import Gate4Shoulder
from services.fit_graph_service import FitGraphService
from services.fitmatch_measurement_loader import load_fitmatch_measurements
from tooling.detect_landmarks import detect_all_landmarks
from tooling.export_comfort_spec import export_comfort_spec


def _quality_to_dict(quality_obj: Any) -> Dict[str, Any]:
    """Serialize quality metadata whether object-like or dict-like."""
    if hasattr(quality_obj, "to_dict"):
        return quality_obj.to_dict()
    if isinstance(quality_obj, dict):
        return quality_obj
    return {"overall_verdict": "UNKNOWN", "gate_diagnostics": {}}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run exploratory FitMatch OBJ+CSV -> Comfort Spec pipeline"
    )
    parser.add_argument("--mesh", required=True, help="Path to input OBJ mesh (relative to project root)")
    parser.add_argument(
        "--fitmatch-measurements",
        required=True,
        help="Path to FitMatch measurement file (.csv or .json, relative to project root)",
    )
    parser.add_argument(
        "--out-dir",
        default="scripts/outputs/fitmatch_exploration",
        help="Output directory for payloads and reports (relative to project root)",
    )
    args = parser.parse_args()

    # Resolve paths relative to project root
    mesh_path = _ROOT / args.mesh
    measurement_path = _ROOT / args.fitmatch_measurements
    out_dir = _ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    if not mesh_path.exists():
        raise FileNotFoundError(f"Mesh not found: {mesh_path}")
    if not measurement_path.exists():
        raise FileNotFoundError(f"Measurement file not found: {measurement_path}")

    fitmatch_measurements = load_fitmatch_measurements(measurement_path)
    landmark_result = detect_all_landmarks(mesh_path)
    landmarks = landmark_result["landmarks"]

    mesh = trimesh.load(str(mesh_path), force="mesh")
    audit = run_full_audit(mesh, landmarks, scan_id=mesh_path.stem)

    service = FitGraphService(version="0.3.2")
    service.executor.register(Gate1Apex())
    service.executor.register(Gate2IMFArc())
    service.executor.register(Gate3Circumference())
    service.executor.register(Gate4Shoulder())

    payload = service.extract(
        mesh_path=str(mesh_path),
        landmarks=landmarks,
        fitmatch_measurements=fitmatch_measurements,
    )

    fit_graph_path = out_dir / f"{mesh_path.stem}_fit_graph_exploration.json"
    service.save_payload(payload, str(fit_graph_path))

    export_results = export_comfort_spec(
        payload_path=fit_graph_path,
        adapter_id="generic",
        out_dir=out_dir,
        formats=["csv"],
    )

    quality = _quality_to_dict(payload.quality)
    live_measurements = sorted([k for k, v in payload.measurements.items() if v is not None])
    deferred_measurements = sorted([k for k, v in payload.measurements.items() if v is None])

    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mesh": str(mesh_path),
        "measurement_file": str(measurement_path),
        "fitmatch_measurement_keys_loaded": len(fitmatch_measurements),
        "landmark_count": len(landmarks),
        "audit_overall": audit.get("overall"),
        "mesh_quality": audit.get("mesh_quality", {}),
        "fit_graph_overall_verdict": quality.get("overall_verdict"),
        "fit_graph_live_measurement_count": len(live_measurements),
        "fit_graph_deferred_measurement_count": len(deferred_measurements),
        "fit_graph_live_measurements": live_measurements,
        "fit_graph_deferred_measurements": deferred_measurements,
        "fit_graph_output": str(fit_graph_path),
        "comfort_spec_csv": str(export_results.get("csv", "")),
    }

    report_path = out_dir / f"{mesh_path.stem}_scan_to_comfort_report.json"
    with open(report_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)

    print("[Exploration Complete]")
    print(f"  FitMatch measurements loaded: {len(fitmatch_measurements)}")
    print(f"  Landmarks detected: {len(landmarks)}")
    print(f"  Audit overall: {report['audit_overall']}")
    print(f"  Fit Graph verdict: {report['fit_graph_overall_verdict']}")
    print(f"  Fit Graph live fields: {report['fit_graph_live_measurement_count']}")
    print(f"  Fit Graph deferred fields: {report['fit_graph_deferred_measurement_count']}")
    print(f"  Fit Graph JSON: {fit_graph_path}")
    print(f"  Comfort Spec CSV: {export_results.get('csv')}")
    print(f"  Report JSON: {report_path}")


if __name__ == "__main__":
    main()
