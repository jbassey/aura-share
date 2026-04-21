"""
AURA PROJECT - Stage 1: Raw Data Audit
mesh_auditor.py

Purpose:
    Performs a geometric health inspection on incoming OBJ scan files.
    Answers the three audit questions before any pipeline logic is written:
        1. What is the scale? (mm vs cm vs inches)
        2. Where is the origin / coordinate system orientation?
        3. What is the mesh density and quality?
    Also renders and saves front / side / top view PNG images of each mesh.

Usage:
    conda activate aura
    python scripts/validators/mesh_auditor.py

    OR to inspect a single file:
    python scripts/validators/mesh_auditor.py --file "sample objs/A-pose.obj"

    To skip saving images:
    python scripts/validators/mesh_auditor.py --no-images

    To open an interactive 3D viewer window per mesh:
    python scripts/validators/mesh_auditor.py --interactive

Notes:
    - All mesh work runs on CPU at this stage (no GPU needed for inspection).
    - When this project moves to a GPU platform, PyTorch3D will slot in as the
      primary geometry backend. trimesh stays for lightweight auditing tasks.
    - Output is printed to console and saved to scripts/outputs/reports/audit_report.txt.
    - Images are saved to scripts/viz/<meshname>_views.png
"""

import argparse
import os
import sys
from pathlib import Path
from datetime import datetime

import numpy as np
import trimesh
import matplotlib
matplotlib.use("Agg")          # non-interactive backend - safe on all platforms
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

SAMPLE_DIR = Path(__file__).parent.parent.parent / "sample objs"
REPORT_PATH = Path(__file__).parent.parent / "outputs" / "reports" / "audit_report.txt"
VIZ_DIR = Path(__file__).parent.parent / "viz"

# Maximum faces for visualization rendering (downsampled for performance)
VIZ_MAX_FACES = 8_000

# Heuristic scale detector:
# A human torso bounding box height is roughly 550-750mm (55-75cm).
# We use the tallest axis of the bounding box to infer units.
HUMAN_HEIGHT_RANGE_MM = (400, 900)     # reasonable scan crop range in mm
HUMAN_HEIGHT_RANGE_CM = (40, 90)       # same in cm
HUMAN_HEIGHT_RANGE_M  = (0.4, 0.9)    # same in metres


# ---------------------------------------------------------------------------
# Core audit function
# ---------------------------------------------------------------------------

def audit_mesh(file_path: Path) -> dict:
    """
    Loads an OBJ file and returns a dictionary of audit results.
    """
    results = {"file": str(file_path), "errors": []}

    try:
        mesh = trimesh.load(str(file_path), force="mesh")
    except Exception as e:
        results["errors"].append(f"Failed to load: {e}")
        return results

    # --- Basic geometry stats ---
    results["vertex_count"]     = len(mesh.vertices)
    results["face_count"]       = len(mesh.faces)
    results["is_watertight"]    = mesh.is_watertight
    results["is_winding_consistent"] = mesh.is_winding_consistent

    # --- Bounding box ---
    bounds = mesh.bounds          # shape (2, 3): [[xmin, ymin, zmin], [xmax, ymax, zmax]]
    extents = mesh.extents        # shape (3,):    [width, height, depth]
    center  = mesh.centroid       # centre of mass

    results["bounds_min"]  = bounds[0].tolist()
    results["bounds_max"]  = bounds[1].tolist()
    results["extents_xyz"] = extents.tolist()
    results["centroid"]    = center.tolist()

    # --- Axis orientation guess ---
    # Convention check: in most body scanners Y is "up" (vertical axis).
    # We flag the tallest axis and note if it matches Y.
    tallest_axis_index = int(np.argmax(extents))
    axis_labels = ["X", "Y", "Z"]
    results["tallest_axis"] = axis_labels[tallest_axis_index]
    results["tallest_axis_extent"] = float(extents[tallest_axis_index])
    results["y_is_up_convention"] = (tallest_axis_index == 1)

    # --- Scale inference ---
    height = results["tallest_axis_extent"]
    # Test the tallest axis extent against three sets of human-height ranges.
    # The first range that matches determines the inferred unit.
    # Pipeline constant: our sample meshes are confirmed in METRES.
    if HUMAN_HEIGHT_RANGE_MM[0] <= height <= HUMAN_HEIGHT_RANGE_MM[1]:
        inferred_unit = "mm  (millimetres) - LIKELY CORRECT for bra manufacturing"
    elif HUMAN_HEIGHT_RANGE_CM[0] <= height <= HUMAN_HEIGHT_RANGE_CM[1]:
        inferred_unit = "cm  (centimetres)"
    elif HUMAN_HEIGHT_RANGE_M[0] <= height <= HUMAN_HEIGHT_RANGE_M[1]:
        inferred_unit = "m   (metres)"
    else:
        inferred_unit = "UNKNOWN - height value outside all expected human ranges. Check file."
    results["inferred_unit"] = inferred_unit

    # --- Mesh density / resolution quality ---
    # Rough guide: under 10k vertices = low-poly, 10k-100k = medium, 100k+ = high-res
    v = results["vertex_count"]
    if v < 10_000:
        density_grade = "LOW  - may be insufficient for IMF curvature detection"
    elif v < 100_000:
        density_grade = "MEDIUM - acceptable for MVP landmark extraction"
    else:
        density_grade = "HIGH - sufficient for detailed surface normal analysis"
    results["density_grade"] = density_grade

    # --- Surface normal sample (first 5 face normals for orientation sanity) ---
    try:
        sample_normals = mesh.face_normals[:5].tolist()
        results["sample_face_normals"] = sample_normals
    except Exception:
        results["sample_face_normals"] = "Could not extract"

    return results


# ---------------------------------------------------------------------------
# Visualization
# ---------------------------------------------------------------------------

def render_mesh_views(mesh: trimesh.Trimesh, name: str, output_dir: Path) -> str:
    """
    Renders front, side, and top views of the mesh as a single PNG.
    Downsamples the mesh to VIZ_MAX_FACES faces for performance.
    Returns the saved file path as a string, or an error message.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / f"{name}_views.png"

    try:
        verts = np.array(mesh.vertices)
        faces = np.array(mesh.faces)

        # --- Downsample by stride if needed (no extra library required) ---
        if len(faces) > VIZ_MAX_FACES:
            stride = max(1, len(faces) // VIZ_MAX_FACES)
            faces = faces[::stride]

        # Build triangle array
        triangles = verts[faces]  # (N, 3, 3)

        # Coordinate system realignment for matplotlib's Z-up 3D axes:
        # Our meshes are Y-up (FitMatch native format: Y = vertical axis).
        # matplotlib's 3D projection treats Z as the vertical axis.
        # Re-index columns [0, 2, 1] to swap Y and Z:
        #   Original: col0=X (lateral), col1=Y (up), col2=Z (depth)
        #   After:    col0=X (lateral), col1=Z (depth), col2=Y becomes Z (up)
        # This makes the body stand upright in matplotlib's view without
        # needing any rotation transform.
        triangles = triangles[:, :, [0, 2, 1]]
        verts_disp = verts[:, [0, 2, 1]]

        # Compute simple diffuse shading
        normals = np.cross(
            triangles[:, 1] - triangles[:, 0],
            triangles[:, 2] - triangles[:, 0]
        )
        norms_len = np.linalg.norm(normals, axis=1, keepdims=True)
        norms_len[norms_len == 0] = 1
        normals = normals / norms_len
        light = np.array([0.5, 0.5, 1.0])
        light = light / np.linalg.norm(light)
        shade = np.clip(normals @ light, 0.15, 1.0)

        # Three views: (elev, azim) for Z-up after Y<->Z coordinate swap
        # Front view:  looking from front of body (-Y direction)
        # Side view:   looking from right of body (+X direction)
        # Top view:    looking down from above (+Z direction)
        views = [
            ("Front View",    5,  -90),
            ("Side View",     5,    0),
            ("Top View",     90,  -90),
        ]

        fig = plt.figure(figsize=(15, 5), facecolor="#1a1a2e")
        fig.suptitle(f"Aura Mesh Audit  |  {name}", color="white", fontsize=13,
                     fontweight="bold", y=1.01)

        for col, (title, elev, azim) in enumerate(views, start=1):
            ax = fig.add_subplot(1, 3, col, projection="3d",
                                 facecolor="#16213e")

            # Build face colours from shading
            face_colours = plt.cm.cool(shade)    # cool palette suits anatomical meshes

            poly = Poly3DCollection(triangles, zsort="average", linewidth=0)
            poly.set_facecolor(face_colours)
            poly.set_edgecolor("none")
            ax.add_collection3d(poly)

            # Set axis limits from bounding box of display-space vertices
            mins = verts_disp.min(axis=0)
            maxs = verts_disp.max(axis=0)
            mid  = (mins + maxs) / 2
            span = (maxs - mins).max() / 2 * 1.05
            ax.set_xlim(mid[0] - span, mid[0] + span)
            ax.set_ylim(mid[1] - span, mid[1] + span)
            ax.set_zlim(mid[2] - span, mid[2] + span)

            ax.view_init(elev=elev, azim=azim)
            ax.set_title(title, color="white", fontsize=10, pad=6)
            ax.tick_params(colors="#888888", labelsize=6)
            for spine in ax.spines.values():
                spine.set_edgecolor("#888888")
            ax.xaxis.pane.fill = False
            ax.yaxis.pane.fill = False
            ax.zaxis.pane.fill = False
            ax.set_xlabel("X", color="#888888", fontsize=7)
            ax.set_ylabel("Y", color="#888888", fontsize=7)
            ax.set_zlabel("Z", color="#888888", fontsize=7)

        plt.tight_layout()
        plt.savefig(str(out_path), dpi=150, bbox_inches="tight",
                    facecolor=fig.get_facecolor())
        plt.close(fig)
        return str(out_path)

    except Exception as e:
        return f"Visualization failed: {e}"


def open_interactive_viewer(mesh: trimesh.Trimesh) -> None:
    """
    Opens trimesh's interactive 3D viewer window.
    Requires a display (works on Windows desktop / Linux with X11).
    """
    try:
        # Switch back to a display-capable backend temporarily
        matplotlib.use("TkAgg") if sys.platform == "win32" else None
        mesh.show()
    except Exception as e:
        print(f"  Interactive viewer unavailable: {e}")


# ---------------------------------------------------------------------------
# Report formatter
# ---------------------------------------------------------------------------

def format_report(all_results: list) -> str:
    """
    Formats a list of audit result dicts into a human-readable text report.

    Parameters
    ----------
    all_results : list of dicts
        Each dict is the return value of audit_mesh() for one OBJ file.
        May include a 'viz_path' key if visualization was generated.

    Returns
    -------
    str
        Multi-line string ready to print to console or write to a file.
    """
    lines = []
    lines.append("=" * 72)
    lines.append("AURA PROJECT - Mesh Audit Report")
    lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("=" * 72)

    for r in all_results:
        lines.append("")
        lines.append(f"FILE: {Path(r['file']).name}")
        lines.append("-" * 72)

        if r.get("errors"):
            for err in r["errors"]:
                lines.append(f"  ERROR: {err}")
            continue

        lines.append(f"  Vertex count         : {r['vertex_count']:,}")
        lines.append(f"  Face count           : {r['face_count']:,}")
        lines.append(f"  Density grade        : {r['density_grade']}")
        lines.append(f"  Watertight (no holes): {r['is_watertight']}")
        lines.append(f"  Winding consistent   : {r['is_winding_consistent']}")
        lines.append("")
        lines.append(f"  Bounding box min     : {[f'{v:.2f}' for v in r['bounds_min']]}")
        lines.append(f"  Bounding box max     : {[f'{v:.2f}' for v in r['bounds_max']]}")
        lines.append(f"  Extents (X, Y, Z)    : {[f'{v:.2f}' for v in r['extents_xyz']]}")
        lines.append(f"  Centroid             : {[f'{v:.2f}' for v in r['centroid']]}")
        lines.append("")
        lines.append(f"  Tallest axis         : {r['tallest_axis']}  ({r['tallest_axis_extent']:.2f} units)")
        lines.append(f"  Y-up convention      : {r['y_is_up_convention']}")
        lines.append(f"  Inferred units       : {r['inferred_unit']}")
        lines.append("")
        lines.append(f"  Sample face normals  :")
        if isinstance(r['sample_face_normals'], list):
            for n in r['sample_face_normals']:
                lines.append(f"    {[f'{v:.4f}' for v in n]}")
        else:
            lines.append(f"    {r['sample_face_normals']}")

        if r.get("viz_path"):
            lines.append("")
            lines.append(f"  Saved render         : {r['viz_path']}")

    lines.append("")
    lines.append("=" * 72)
    lines.append("INTERPRETATION GUIDE")
    lines.append("-" * 72)
    lines.append("  Scale:    If extents are ~500-750, units are mm (correct for mfg).")
    lines.append("            If extents are ~50-75, units are cm (multiply by 10).")
    lines.append("  Origin:   Centroid near (0,0,0) = already centred. If far off,")
    lines.append("            we need a normalization transform as Item 2 of the roadmap.")
    lines.append("  Density:  HIGH-res meshes can detect IMF curvature via surface normals.")
    lines.append("            LOW-res meshes will need landmark interpolation.")
    lines.append("  Watertight: Must be True for volumetric calculations (cup volume).")
    lines.append("            False = holes in mesh = unreliable volume estimates.")
    lines.append("=" * 72)

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    """
    CLI entry point. Parses arguments, runs audits on all matching OBJ files,
    renders visualizations if requested, prints the report to console, and
    saves it to scripts/audit_report.txt.
    """
    parser = argparse.ArgumentParser(description="Aura Mesh Audit Tool")
    parser.add_argument(
        "--file", type=str, default=None,
        help="Path to a specific OBJ file. If omitted, audits all OBJs in sample objs/."
    )
    parser.add_argument(
        "--no-images", action="store_true",
        help="Skip saving PNG renders of each mesh."
    )
    parser.add_argument(
        "--interactive", action="store_true",
        help="Open an interactive 3D viewer window for each mesh (requires display)."
    )
    args = parser.parse_args()

    if args.file:
        files = [Path(args.file)]
    else:
        files = sorted(SAMPLE_DIR.glob("*.obj"))
        if not files:
            print(f"No OBJ files found in: {SAMPLE_DIR}")
            sys.exit(1)

    print(f"Auditing {len(files)} file(s)...\n")

    all_results = []
    for f in files:
        print(f"  Processing: {f.name}")
        result = audit_mesh(f)

        # Visualization
        if not args.no_images and not result.get("errors"):
            print(f"    Rendering views...")
            mesh = trimesh.load(str(f), force="mesh")
            viz_path = render_mesh_views(mesh, f.stem, VIZ_DIR)
            result["viz_path"] = viz_path
            print(f"    Saved: {viz_path}")

            if args.interactive:
                print(f"    Opening interactive viewer (close window to continue)...")
                open_interactive_viewer(mesh)

        all_results.append(result)

    report = format_report(all_results)

    # Print to console
    print("\n" + report)

    # Save to file
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as fh:
        fh.write(report)

    print(f"\nReport saved to: {REPORT_PATH}")
    if not args.no_images:
        print(f"Images saved to: {VIZ_DIR}")


if __name__ == "__main__":
    main()
