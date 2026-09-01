"""
Run end-to-end pipeline and landmark plots for all OBJ files in a folder.

Outputs are date-scoped by default:
- E2E packs: scripts/outputs/YYYY-MM-DD/end_to_end/<scan_id>/...
- Landmark plots: my docs/copilot/YYYY-MM-DD/Tester_Landmark_Plots/<scan_id>/...

Usage:
  python scripts/tooling/run_batch_e2e_with_landmark_plots.py \
      --input-dir "sample objs/newobjs/drive-download-20260809T125905Z-1-001"
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import trimesh

# Path bootstrap
_HERE = Path(__file__).resolve().parent          # scripts/tooling/
_SCRIPTS = _HERE.parent                          # scripts/
_ROOT = _SCRIPTS.parent                          # project root

for _p in [str(_SCRIPTS), str(_ROOT)]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tooling.gen_end_to_end_packs import (
    _jdump,
    run_pipeline,
    write_100pt_xlsx,
    write_comfort_spec_pdf,
    write_comfort_spec_xlsx,
    write_jsons,
)
from tooling.detect_landmarks import detect_all_landmarks
from tooling.batch_report import generate_batch_report
from tooling.csv_payload_loader import load_csv_payloads

LANDMARK_ORDER = [
    "suprasternal_notch",
    "imf_midpoint",
    "imf_left",
    "imf_right",
    "nipple_left",
    "nipple_right",
    "nipple_midpoint",
    "uPA_left",
    "uPA_right",
    "mal_left",
    "mal_right",
    "shoulder_left",
    "shoulder_right",
]

VIEWING_ANGLES = [
    {"elev": 10, "azim": 0, "name": "front"},
    {"elev": 10, "azim": 90, "name": "right_side"},
    {"elev": 10, "azim": 270, "name": "left_side"},
    {"elev": 90, "azim": 0, "name": "top_down"},
]


def _resolve_path(p: str) -> Path:
    path = Path(p)
    if path.is_absolute():
        return path
    return (_ROOT / path).resolve()


def generate_landmark_plots(mesh_path: Path, landmarks: dict, out_dir: Path) -> int:
    """Generate Sarah-style plots: 13 landmarks x 4 views (fast scatter renderer)."""
    mesh = trimesh.load(str(mesh_path), process=False, force="mesh")
    vertices = np.asarray(mesh.vertices)

    out_dir.mkdir(parents=True, exist_ok=True)
    plot_count = 0

    # Downsample point cloud for plotting speed on dense scans.
    max_points = 16000
    if len(vertices) > max_points:
        idx = np.linspace(0, len(vertices) - 1, num=max_points, dtype=int)
        plot_vertices = vertices[idx]
    else:
        plot_vertices = vertices

    max_range = np.array([
        vertices[:, 0].max() - vertices[:, 0].min(),
        vertices[:, 1].max() - vertices[:, 1].min(),
        vertices[:, 2].max() - vertices[:, 2].min(),
    ]).max() / 2.0
    mid_x = (vertices[:, 0].max() + vertices[:, 0].min()) * 0.5
    mid_y = (vertices[:, 1].max() + vertices[:, 1].min()) * 0.5
    mid_z = (vertices[:, 2].max() + vertices[:, 2].min()) * 0.5

    for idx, landmark_name in enumerate(LANDMARK_ORDER, start=1):
        if landmark_name not in landmarks:
            continue
        landmark_coord = np.array(landmarks[landmark_name], dtype=float)

        for angle in VIEWING_ANGLES:
            fig = plt.figure(figsize=(12, 10))
            ax = fig.add_subplot(111, projection="3d")

            ax.scatter(
                plot_vertices[:, 0],
                plot_vertices[:, 1],
                plot_vertices[:, 2],
                c="#999999",
                s=0.8,
                alpha=0.55,
                marker=".",
            )

            for name, coord in landmarks.items():
                if name == landmark_name:
                    continue
                c = np.array(coord, dtype=float)
                ax.scatter(*c, s=30, c="gray", alpha=0.3, marker="o")

            ax.scatter(
                *landmark_coord,
                s=70,
                c="red",
                marker="o",
                edgecolors="darkred",
                linewidth=1.5,
                label=landmark_name,
                zorder=10,
            )

            ax.set_xlabel("X (Left-Right)")
            ax.set_ylabel("Y (Top-Bottom)")
            ax.set_zlabel("Z (Front-Back)")
            ax.set_title(
                f"Landmark {idx}/13: {landmark_name} | {angle['name'].replace('_', ' ').title()}"
            )
            ax.legend(loc="upper right", fontsize=9)

            ax.set_xlim(mid_x - max_range, mid_x + max_range)
            ax.set_ylim(mid_y - max_range, mid_y + max_range)
            ax.set_zlim(mid_z - max_range, mid_z + max_range)
            ax.view_init(elev=angle["elev"], azim=angle["azim"])

            out_path = out_dir / f"{idx:02d}_{angle['name']}_landmark_{landmark_name}.png"
            plt.tight_layout()
            plt.savefig(out_path, dpi=140, bbox_inches="tight")
            plt.close()
            plot_count += 1

            if plot_count % 8 == 0:
                print(f"[Plots] {mesh_path.stem}: {plot_count}/52")

    return plot_count


def run_batch(input_dir: Path, e2e_out_root: Path, plots_out_root: Path, plots_only: bool = False, max_scans: int = 0, skip_plots: bool = False) -> Path:
    objs = sorted(input_dir.glob("*.obj"))
    if not objs:
        raise FileNotFoundError(f"No OBJ files found in: {input_dir}")

    if max_scans and max_scans > 0:
        objs = objs[:max_scans]

    # Auto-detect CSV payload in input directory
    csv_files = list(input_dir.glob("*.csv"))
    csv_payloads: dict = {}
    if csv_files:
        csv_path = csv_files[0]
        if len(csv_files) > 1:
            print(f"[CSV] Multiple CSVs found — using: {csv_path.name}")
        try:
            csv_payloads = load_csv_payloads(csv_path)
            print(f"[CSV] Loaded {len(csv_payloads)} payloads from {csv_path.name}")
        except Exception as csv_exc:
            print(f"[CSV] WARNING: could not load CSV payload — {csv_exc}")
    else:
        print("[CSV] No CSV found in input directory — running mesh-only pipeline")

    e2e_out_root.mkdir(parents=True, exist_ok=True)
    plots_out_root.mkdir(parents=True, exist_ok=True)

    index = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "input_dir": input_dir.as_posix(),
        "counts": {
            "total": len(objs),
            "pipeline_ok": 0,
            "pipeline_error": 0,
            "plot_ok": 0,
            "plot_error": 0,
        },
        "scans": {},
    }

    for mesh_path in objs:
        scan_name = mesh_path.stem
        print("\n" + "=" * 72)
        print(f"[Batch] {scan_name}")
        print("=" * 72)

        scan_dir = e2e_out_root / scan_name
        plot_dir = plots_out_root / scan_name
        scan_dir.mkdir(parents=True, exist_ok=True)
        plot_dir.mkdir(parents=True, exist_ok=True)

        row = {
            "mesh": mesh_path.as_posix(),
            "scan_dir": scan_dir.as_posix(),
            "plot_dir": plot_dir.as_posix(),
            "status": "UNKNOWN",
            "outputs": {},
        }

        try:
            if plots_only:
                lm_result = detect_all_landmarks(mesh_path)
                r = {
                    "landmarks": lm_result["landmarks"],
                    "fit_graph": {"quality": {"overall_verdict": "PLOTS_ONLY"}},
                }
                row["status"] = "PLOTS_ONLY"
                row["outputs"] = {"jsons": []}
            else:
                # Strip 'processed_' prefix to match CSV Scan ID UUIDs
                scan_uuid = scan_name.replace("processed_", "")
                csv_payload = csv_payloads.get(scan_uuid)
                r = run_pipeline(scan_name=scan_name, mesh_path=mesh_path, csv_payload=csv_payload)
                outputs = {
                    "jsons": write_jsons(scan_dir, r),
                    "comfort_xlsx": write_comfort_spec_xlsx(scan_dir, r),
                    "comfort_pdf": write_comfort_spec_pdf(scan_dir, r),
                    "fit_system_xlsx": write_100pt_xlsx(scan_dir, r),
                }
                row["outputs"] = outputs
                row["status"] = r.get("fit_graph", {}).get("quality", {}).get("overall_verdict", "UNKNOWN")
                index["counts"]["pipeline_ok"] += 1

            try:
                if skip_plots:
                    row["plot_count"] = 0
                    print("[Plots] skipped (--skip-plots)")
                else:
                    plot_count = generate_landmark_plots(mesh_path, r["landmarks"], plot_dir)
                    row["plot_count"] = plot_count
                    index["counts"]["plot_ok"] += 1
                    print(f"[Plots] Generated {plot_count} plots -> {plot_dir.as_posix()}")
            except Exception as plot_exc:
                row["plot_error"] = str(plot_exc)
                index["counts"]["plot_error"] += 1
                print(f"[Plots] ERROR: {plot_exc}")
                traceback.print_exc()

        except Exception as exc:
            row["status"] = "PIPELINE_ERROR"
            row["error"] = str(exc)
            index["counts"]["pipeline_error"] += 1
            print(f"[Pipeline] ERROR: {exc}")
            traceback.print_exc()

        index["scans"][scan_name] = row

    summary_path = e2e_out_root / "_batch_index.json"
    _jdump(summary_path, index)
    return summary_path


def main() -> None:
    today = datetime.now().strftime("%Y-%m-%d")

    parser = argparse.ArgumentParser(description="Batch E2E runner with landmark plots")
    parser.add_argument("--input-dir", required=True, help="Folder containing OBJ files")
    parser.add_argument(
        "--e2e-out-dir",
        default=f"scripts/outputs/{today}/end_to_end",
        help="Output root for end-to-end packs",
    )
    parser.add_argument(
        "--plots-out-dir",
        default=f"scripts/outputs/{today}/landmark_plots",
        help="Output root for landmark plot PNGs",
    )
    parser.add_argument(
        "--plots-only",
        action="store_true",
        help="Skip end-to-end pack generation and produce landmark plots only.",
    )
    parser.add_argument(
        "--skip-plots",
        action="store_true",
        help="Regenerate end-to-end packs without re-rendering landmark plots.",
    )
    parser.add_argument(
        "--max-scans",
        type=int,
        default=0,
        help="Optional cap on number of OBJ scans to process (0 = all).",
    )
    args = parser.parse_args()

    input_dir = _resolve_path(args.input_dir)
    e2e_out_dir = _resolve_path(args.e2e_out_dir)
    plots_out_dir = _resolve_path(args.plots_out_dir)

    if not input_dir.exists() or not input_dir.is_dir():
        raise FileNotFoundError(f"Input directory not found: {input_dir}")

    summary_path = run_batch(
        input_dir=input_dir,
        e2e_out_root=e2e_out_dir,
        plots_out_root=plots_out_dir,
        plots_only=args.plots_only,
        max_scans=args.max_scans,
        skip_plots=args.skip_plots,
    )
    summary = json.loads(summary_path.read_text(encoding="utf-8"))

    print("\n[Batch Complete]")
    print(f"  Input: {summary['input_dir']}")
    print(f"  Total: {summary['counts']['total']}")
    print(f"  Pipeline OK: {summary['counts']['pipeline_ok']}")
    print(f"  Pipeline ERROR: {summary['counts']['pipeline_error']}")
    print(f"  Plots OK: {summary['counts']['plot_ok']}")
    print(f"  Plots ERROR: {summary['counts']['plot_error']}")
    print(f"  Index: {summary_path.as_posix()}")

    if not args.plots_only:
        print("\n[Report] Generating client batch report...")
        try:
            generate_batch_report(
                e2e_out_root=e2e_out_dir,
                out_dir=e2e_out_dir.parent,
                date_str=today,
            )
        except Exception as exc:
            print(f"[Report] WARNING: report generation failed — {exc}")


if __name__ == "__main__":
    main()
