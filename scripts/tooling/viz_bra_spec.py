"""
viz_bra_spec.py — Quick visual: comfort-spec landmarks on FitWomanHOH bra zone.
Solid shaded mesh, cropped to bra area only, front view + side view.
Demo/internal use only — not a production artefact.
"""

import sys
from pathlib import Path
import numpy as np
import trimesh
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

ROOT = Path(__file__).resolve().parent.parent.parent
MESH_PATH = ROOT / "sample objs" / "FitWomanHOH.obj"
OUT_PATH  = ROOT / "scripts" / "viz" / "bra_spec_overlay.png"

# ── Demo landmark coords (metres, Y-up) ────────────────────────────────────
# Colour / role legend:
#   CYAN   = direct comfort-spec input (drives a cs_* field NOW in MVP Sprint 5-6)
#   YELLOW = reference landmark (used as anchor for cs_gore / cs_strap in Sprint 7)
LANDMARKS = {
    # CYAN — directly drive cs_* fields
    "IMF left\n(cs_cup_base, cs_wire)":   ([-0.09, 0.43, 0.06], "#00e5ff"),
    "IMF right\n(cs_cup_base, cs_wire)":  ([ 0.09, 0.43, 0.06], "#00e5ff"),
    "Nipple L\n(cs_cup_depth, cs_cup_H)": ([-0.09, 0.48, 0.12], "#00e5ff"),
    "Nipple R\n(cs_cup_depth, cs_cup_H)": ([ 0.09, 0.48, 0.12], "#00e5ff"),
    "MAL left\n(cs_band_relax, side)":    ([-0.14, 0.50, 0.00], "#00e5ff"),
    "MAL right\n(cs_band_relax, side)":   ([ 0.14, 0.50, 0.00], "#00e5ff"),
    # YELLOW — reference only, Sprint 7 gore/strap target
    "SN\n[ref: cs_gore_H, cs_strap_L]":   ([ 0.00, 0.68, -0.01], "#ffe033"),
}

# Bra zone Y crop (metres): from 30mm below IMF to 30mm above SN
Y_MIN = 0.38
Y_MAX = 0.76

VIZ_MAX_FACES = 12_000

# ── Load mesh ───────────────────────────────────────────────────────────────
print(f"Loading {MESH_PATH.name}...")
mesh = trimesh.load(str(MESH_PATH), force="mesh")

verts  = np.array(mesh.vertices)
faces  = np.array(mesh.faces)

# Crop to bra zone by face centroid Y
centroids = verts[faces].mean(axis=1)          # (N,3)
mask      = (centroids[:, 1] >= Y_MIN) & (centroids[:, 1] <= Y_MAX)
faces_crop = faces[mask]
print(f"  Faces in bra zone: {len(faces_crop):,} / {len(faces):,}")

# Downsample if still large
if len(faces_crop) > VIZ_MAX_FACES:
    stride = max(1, len(faces_crop) // VIZ_MAX_FACES)
    faces_crop = faces_crop[::stride]

triangles = verts[faces_crop]                  # (N,3,3)

# Reorder axes: Y-up → Z-up for matplotlib (swap col 1 and 2)
tri_disp  = triangles[:, :, [0, 2, 1]]        # X, Z(was Y), Y(was Z=depth)
verts_disp = verts[:, [0, 2, 1]]

# Compute solid Phong-style shading (two lights)
edge1 = tri_disp[:, 1] - tri_disp[:, 0]
edge2 = tri_disp[:, 2] - tri_disp[:, 0]
normals = np.cross(edge1, edge2)
norm_len = np.linalg.norm(normals, axis=1, keepdims=True)
norm_len[norm_len == 0] = 1
normals = normals / norm_len

key_light = np.array([0.4, 0.9, 0.6]);  key_light /= np.linalg.norm(key_light)
fill_light = np.array([-0.3, 0.5, 1.0]); fill_light /= np.linalg.norm(fill_light)
shade = (
    0.60 * np.clip(normals @ key_light,  0, 1) +
    0.25 * np.clip(normals @ fill_light, 0, 1) +
    0.15
)

# Base skin tone colours
r = np.clip(0.85 * shade + 0.05, 0, 1)
g = np.clip(0.68 * shade + 0.02, 0, 1)
b = np.clip(0.55 * shade + 0.02, 0, 1)
face_colours = np.stack([r, g, b, np.ones_like(r)], axis=1)  # RGBA, fully opaque

# ── View parameters ─────────────────────────────────────────────────────────
# For display-space verts (col order [0,2,1]):
#   disp_x = X (lateral, left-right)
#   disp_y = Z (depth, front-back)
#   disp_z = Y (height, up-down)

views = [
    ("Front View",  2,  -90),   # elev=2, azim=-90 → looking from front (+Z side)
    ("Side View",   5,    0),   # elev=5, azim=0   → looking from right (+X side)
]

# Axis limits from cropped zone
crop_verts = verts[(verts[:, 1] >= Y_MIN) & (verts[:, 1] <= Y_MAX)]
crop_disp  = crop_verts[:, [0, 2, 1]]
mins = crop_disp.min(axis=0)
maxs = crop_disp.max(axis=0)
mid  = (mins + maxs) / 2
span = (maxs - mins).max() / 2 * 1.15   # slight padding

# Landmark coords in display space
def to_disp(pt_metres):
    p = np.array(pt_metres)
    return [p[0], p[2], p[1]]   # [X, Z(depth), Y(height)]

# ── Plot ─────────────────────────────────────────────────────────────────────
fig = plt.figure(figsize=(14, 8), facecolor="#111827")
fig.suptitle(
    "Aura Comfort Spec — Bra Zone Landmark Overlay  |  FitWomanHOH (demo)",
    color="white", fontsize=13, fontweight="bold", y=0.98
)

for col, (title, elev, azim) in enumerate(views, start=1):
    ax = fig.add_subplot(1, 2, col, projection="3d", facecolor="#1f2937")

    poly = Poly3DCollection(tri_disp, zsort="average", linewidth=0)
    poly.set_facecolor(face_colours)
    poly.set_edgecolor("none")
    ax.add_collection3d(poly)

    # Plot landmarks with annotate-style leader lines to avoid overlap
    # Each entry: label_key -> (dx, dy, dz) nudge in display-space (metres)
    NUDGES = {
        "IMF left\n(cs_cup_base, cs_wire)":   (-0.14,  0.00, -0.06),
        "IMF right\n(cs_cup_base, cs_wire)":  ( 0.12,  0.00, -0.06),
        "Nipple L\n(cs_cup_depth, cs_cup_H)": (-0.16,  0.00,  0.04),
        "Nipple R\n(cs_cup_depth, cs_cup_H)": ( 0.14,  0.00,  0.04),
        "MAL left\n(cs_band_relax, side)":    (-0.18,  0.00,  0.06),
        "MAL right\n(cs_band_relax, side)":   ( 0.16,  0.00,  0.06),
        "SN\n[ref: cs_gore_H, cs_strap_L]":   ( 0.12,  0.00,  0.05),
    }
    for label, (coords, colour) in LANDMARKS.items():
        dp = to_disp(coords)
        ax.scatter(*dp, s=90, c=colour, edgecolors="white", linewidths=0.7,
                   zorder=10, depthshade=False)
        nx, ny, nz = NUDGES.get(label, (0.05, 0, 0.03))
        tx, ty, tz = dp[0]+nx, dp[1]+ny, dp[2]+nz
        # Leader line from dot to label
        ax.plot([dp[0], tx], [dp[1], ty], [dp[2], tz],
                color=colour, linewidth=0.6, alpha=0.7, zorder=9)
        ax.text(tx, ty, tz,
                label, color=colour, fontsize=6.8, fontweight="bold",
                ha="center", va="center",
                bbox=dict(boxstyle="round,pad=0.2", fc="#111827", alpha=0.75, ec=colour, lw=0.4))

    ax.set_xlim(mid[0]-span, mid[0]+span)
    ax.set_ylim(mid[1]-span, mid[1]+span)
    ax.set_zlim(mid[2]-span, mid[2]+span)
    ax.view_init(elev=elev, azim=azim)
    ax.set_title(title, color="white", fontsize=11, pad=8)

    ax.set_xlabel("X (lateral)", color="#9ca3af", fontsize=7, labelpad=4)
    ax.set_ylabel("Z (depth)",   color="#9ca3af", fontsize=7, labelpad=4)
    ax.set_zlabel("Y (height)",  color="#9ca3af", fontsize=7, labelpad=4)
    ax.tick_params(colors="#6b7280", labelsize=6)
    ax.xaxis.pane.fill = False
    ax.yaxis.pane.fill = False
    ax.zaxis.pane.fill = False
    for spine in ax.spines.values():
        spine.set_edgecolor("#374151")

# Legend
legend_items = [
    matplotlib.patches.Patch(color="#00e5ff", label="Cyan = direct cs_* input (active MVP)"),
    matplotlib.patches.Patch(color="#ffe033", label="Yellow = reference landmark (Sprint 7 target)"),
]
fig.legend(handles=legend_items, loc="lower center", ncol=2, fontsize=9,
           facecolor="#1f2937", edgecolor="#374151", labelcolor="white",
           framealpha=0.9, bbox_to_anchor=(0.5, 0.01))

plt.tight_layout(rect=[0, 0.06, 1, 0.96])
OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
plt.savefig(str(OUT_PATH), dpi=160, bbox_inches="tight", facecolor=fig.get_facecolor())
plt.close(fig)
print(f"Saved: {OUT_PATH}")
