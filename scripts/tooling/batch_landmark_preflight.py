"""
Batch landmark preflight for OBJ folders.

Runs Stage 1 landmark detection plus biological feasibility validation for each
OBJ in a directory, then writes a JSON summary suitable for intake triage.

Usage:
    python scripts/tooling/batch_landmark_preflight.py --input-dir "sample objs/newobjs/drive-download-20260809T125905Z-1-001"
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

# Allow running from repo root without packaging setup.
_HERE = Path(__file__).resolve().parent
_SCRIPTS = _HERE.parent
_ROOT = _SCRIPTS.parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from tooling.detect_landmarks import detect_all_landmarks
from validators.landmark_validator import validate_landmarks


def _to_serializable(value: Any) -> Any:
    """Convert objects into JSON-safe values."""
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, list):
        return [_to_serializable(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _to_serializable(v) for k, v in value.items()}
    return str(value)


def run_preflight(input_dir: Path, out_dir: Path) -> Path:
    objs = sorted(input_dir.glob("*.obj"))
    if not objs:
        raise FileNotFoundError(f"No OBJ files found in: {input_dir}")

    counts = {"PASS": 0, "SOFT_FLAG": 0, "HARD_REJECT": 0, "ERROR": 0}
    results: list[dict[str, Any]] = []

    for mesh_path in objs:
        row: dict[str, Any] = {
            "scan_id": mesh_path.stem,
            "mesh": mesh_path.as_posix(),
        }

        try:
            detected = detect_all_landmarks(mesh_path)
            landmarks = detected.get("landmarks", {})
            report = validate_landmarks(landmarks, scan_id=mesh_path.stem)

            failed_rules = [
                r.get("rule") for r in report.results if r.get("result") != "PASS"
            ]

            row.update(
                {
                    "overall": report.overall,
                    "landmark_count": len(landmarks),
                    "missing_landmarks": report.missing_landmarks,
                    "failed_rules": failed_rules,
                    "detector_meta": _to_serializable(detected.get("_meta", {})),
                }
            )
            counts[report.overall] = counts.get(report.overall, 0) + 1
        except Exception as exc:
            row.update(
                {
                    "overall": "ERROR",
                    "error": str(exc),
                }
            )
            counts["ERROR"] += 1

        results.append(row)

    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = out_dir / f"{input_dir.name}_landmark_preflight_summary.json"
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "input_dir": input_dir.as_posix(),
        "total_meshes": len(objs),
        "counts": counts,
        "results": results,
    }
    summary_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return summary_path


def main() -> None:
    today = datetime.now().strftime("%Y-%m-%d")
    parser = argparse.ArgumentParser(description="Batch landmark preflight for OBJ folders")
    parser.add_argument("--input-dir", required=True, help="Folder containing OBJ files")
    parser.add_argument(
        "--out-dir",
        default=f"scripts/outputs/{today}/landmark_preflight",
        help="Output folder for preflight summary JSON",
    )
    args = parser.parse_args()

    input_dir = (_ROOT / args.input_dir).resolve() if not Path(args.input_dir).is_absolute() else Path(args.input_dir)
    out_dir = (_ROOT / args.out_dir).resolve() if not Path(args.out_dir).is_absolute() else Path(args.out_dir)

    if not input_dir.exists() or not input_dir.is_dir():
        raise FileNotFoundError(f"Input directory not found: {input_dir}")

    summary_path = run_preflight(input_dir=input_dir, out_dir=out_dir)
    summary = json.loads(summary_path.read_text(encoding="utf-8"))

    print("[Preflight Complete]")
    print(f"  Input dir: {summary['input_dir']}")
    print(f"  Total meshes: {summary['total_meshes']}")
    print(f"  Counts: {summary['counts']}")
    print(f"  Summary JSON: {summary_path.as_posix()}")


if __name__ == "__main__":
    main()