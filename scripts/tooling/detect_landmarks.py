"""
AURA PROJECT - Landmark Detector (geometry-only, no FitMatch labels)
detect_landmarks.py

Purpose:
    Detects all anatomical landmark positions from a raw torso OBJ mesh using
    vertex geometry and face normals alone.  No pre-labelled data required.

Landmarks produced (9 named points, 27 coordinates):
    suprasternal_notch   — base of neck, anterior midline
    imf_left             — left inframammary fold endpoint
    imf_right            — right inframammary fold endpoint
    imf_midpoint         — centre of IMF arc
    nipple_left          — left breast apex (max anterior projection)
    nipple_right         — right breast apex
    nipple_midpoint      — midpoint of nipple pair
    mal_left             — left mid-axillary line (lateral extent at bust level)
    mal_right            — right mid-axillary line
    shoulder_left        — left strap anchor (uppermost lateral surface)
    shoulder_right       — right strap anchor

Detection algorithms (priority order):
    1. SN    — highest Y vertex near midline, anterior surface, Y ∈ [0.58, 0.80]
    2. IMF   — Y-band angular-std sweep of face normals; fold = max-std Y level
    3. MAL   — widest-X vertex pair in the bust Y band [imf_y, sn_y]
    4. Nipple— max-Z vertex in breast zone per side (masked by IMF, SN, MAL)
    5. Shoulder — highest Y vertex in upper-lateral region above MAL

Coordinate system:
    Y-up, Z anterior (positive = toward viewer), X lateral.
    Units: metres (native FitMatch / trimesh convention).

Usage (run from project root or scripts/ folder):
    python scripts/tooling/detect_landmarks.py
    python scripts/tooling/detect_landmarks.py --mesh "sample objs/T-pose.obj"
    python scripts/tooling/detect_landmarks.py --all

Output:
    scripts/outputs/landmarks/<meshname>_landmarks.json
    Console: landmark table + validation result + key measurements
"""

import argparse
import json
import sys
from pathlib import Path
from datetime import datetime

import numpy as np
import trimesh

# ── path setup ────────────────────────────────────────────────────────────────
_HERE = Path(__file__).resolve().parent          # scripts/tooling/
_SCRIPTS = _HERE.parent                          # scripts/
_ROOT = _SCRIPTS.parent                          # project root
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from validators.landmark_validator import validate_landmarks, format_report

# ── constants ─────────────────────────────────────────────────────────────────
MM = 1000.0                                      # metres → mm
SAMPLE_DIR = _ROOT / "sample objs"
OUT_DIR = _SCRIPTS / "outputs" / "landmarks"

# Default OBJ if none specified
DEFAULT_MESH = SAMPLE_DIR / "T-pose.obj"

# ─────────────────────────────────────────────────────────────────────────────
# 0. BODY FRAME — normalise every Y range to this figure's proportions
# ─────────────────────────────────────────────────────────────────────────────
# Fractions measured from the BOTTOM of the mesh (feet level = y_min).
# Derived from DEMO_LANDMARKS (FitWomanHOH) and ANSUR-II body proportion data.
#   SN   : (0.68 - -1.0) / (0.96 - -1.0) = 1.68 / 1.96 = 0.857
#   nipple: 1.48 / 1.96 = 0.755
#   IMF  : 1.43 / 1.96 = 0.730
#   MAL  : 1.50 / 1.96 = 0.765
#   shoulder anchor (below SN, ~33mm): 1.65 / 1.96 = 0.842

_FRAC_SN       = 0.857
_FRAC_NIPPLE   = 0.755
_FRAC_IMF      = 0.730
_FRAC_MAL      = 0.765
_FRAC_SHOULDER = 0.840   # strap anchor — must stay well below SN


def body_frame(verts: np.ndarray) -> dict:
    """
    Compute proportion-based Y estimates and search tolerances from the
    mesh bounding box.  All values in the same unit as the mesh (metres).

    Also estimates torso half-width: ~10.5% of standing height, capped at
    220 mm — this suppresses arm / hip geometry in lateral landmark searches.
    """
    y_min = float(verts[:, 1].min())
    y_max = float(verts[:, 1].max())
    h = y_max - y_min

    # Torso half-width: shoulder span ≈ 23% of height, half ≈ 11.5%; cap at 0.22 m
    torso_hw = min(0.105 * h, 0.220)

    return {
        "y_min":       y_min,
        "y_max":       y_max,
        "height":      h,
        "y_sn":        y_min + _FRAC_SN       * h,
        "y_nipple":    y_min + _FRAC_NIPPLE   * h,
        "y_imf":       y_min + _FRAC_IMF      * h,
        "y_mal":       y_min + _FRAC_MAL      * h,
        "y_shoulder":  y_min + _FRAC_SHOULDER * h,
        # Search half-windows
        "tol_sn":        0.030 * h,
        "tol_nipple":    0.040 * h,
        "tol_imf":       0.055 * h,   # wider: IMF sweep is fine-grained inside
        "tol_mal":       0.040 * h,
        "tol_shoulder":  0.025 * h,
        "torso_hw":      torso_hw,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 1. SUPRASTERNAL NOTCH (SN)
# ─────────────────────────────────────────────────────────────────────────────

def detect_sn(verts: np.ndarray, bf: dict) -> list:
    """
    Most anterior (max-Z) vertex near the body midline in the SN Y band.

    The sternal notch is the forward-most point on the upper sternum.
    Searching max-Z (not max-Y) avoids picking up the chin/jaw which sits
    higher but further back.  Y band is proportion-based to handle any figure
    scale.
    """
    y_c, tol = bf["y_sn"], bf["tol_sn"]

    for x_tol in [0.04, 0.06, 0.09]:
        mask = (
            (np.abs(verts[:, 0]) < x_tol) &
            (verts[:, 1] >= y_c - tol) &
            (verts[:, 1] <= y_c + tol) &
            (verts[:, 2] > -0.06)
        )
        cands = verts[mask]
        if len(cands) >= 5:
            # Cluster around max-Z point (anterior face of sternum)
            peak_idx = np.argmax(cands[:, 2])
            peak = cands[peak_idx]
            dist = np.linalg.norm(cands - peak, axis=1)
            cluster = cands[dist < 0.020]
            pt = cluster.mean(axis=0)
            return [round(float(pt[0]), 4), round(float(pt[1]), 4), round(float(pt[2]), 4)]

    # Fallback: highest-Y midline vertex in the SN band
    mask = (np.abs(verts[:, 0]) < 0.12) & (verts[:, 1] >= y_c - tol * 1.5)
    if mask.sum() > 0:
        pt = verts[mask][np.argmax(verts[mask][:, 1])]
        return [round(float(pt[0]), 4), round(float(pt[1]), 4), round(float(pt[2]), 4)]
    return [0.0, round(bf["y_sn"], 4), -0.01]


# ─────────────────────────────────────────────────────────────────────────────
# 2. INFRAMAMMARY FOLD (IMF)
# ─────────────────────────────────────────────────────────────────────────────

def detect_imf(mesh: trimesh.Trimesh, bf: dict) -> dict:
    """
    Angular-std sweep of face normals in the proportion-based IMF Y band.
    IMF Y = the Y level with maximum angular standard deviation (fold peak).

    L/R endpoints are capped at ±torso_hw to exclude arm / hip geometry.
    """
    verts = mesh.vertices
    face_cents = verts[mesh.faces].mean(axis=1)
    face_norms = mesh.face_normals

    # Restrict to anterior torso surface
    front = (face_cents[:, 2] > -0.05) & (np.abs(face_cents[:, 0]) <= bf["torso_hw"] * 1.4)

    y_c, tol = bf["y_imf"], bf["tol_imf"]
    y_lo = y_c - tol
    y_hi = y_c + tol
    slab_hw = 0.012   # ±12 mm slab half-width
    y_steps = np.arange(y_lo, y_hi, 0.005)
    std_profile = np.zeros(len(y_steps))

    for i, y in enumerate(y_steps):
        slab = front & (face_cents[:, 1] >= y - slab_hw) & (face_cents[:, 1] < y + slab_hw)
        if slab.sum() < 10:
            continue
        norms = face_norms[slab]
        mean_n = norms.mean(axis=0)
        mn_len = np.linalg.norm(mean_n)
        if mn_len < 1e-6:
            continue
        mean_n /= mn_len
        dots = np.clip(norms @ mean_n, -1.0, 1.0)
        std_profile[i] = float(np.std(np.degrees(np.arccos(dots))))

    # Prefer the max-std peak within ±40 mm of the body-proportion estimate.
    # Only fall back to global max if nothing qualifies there.
    sub = (y_steps >= y_c - 0.040) & (y_steps <= y_c + 0.040)
    if sub.any() and std_profile[sub].max() > 5.0:
        sub_idx = np.where(sub)[0]
        best_i = int(sub_idx[np.argmax(std_profile[sub])])
    else:
        best_i = int(np.argmax(std_profile))
    imf_y = float(y_steps[best_i])
    confidence = round(float(std_profile[best_i]), 2)

    # Vertices in ±18 mm band at detected IMF Y, within torso width
    hw = bf["torso_hw"]
    band_mask = (
        (verts[:, 1] >= imf_y - 0.018) &
        (verts[:, 1] <  imf_y + 0.018) &
        (np.abs(verts[:, 0]) <= hw)
    )
    band_v = verts[band_mask]

    if len(band_v) < 6:
        return {
            "imf_left":      [-hw,  imf_y, 0.06],
            "imf_right":     [ hw,  imf_y, 0.06],
            "imf_midpoint":  [0.0,  imf_y, 0.07],
            "_imf_std_peak": confidence,
            "_imf_method":   "fallback_no_vertices",
        }

    mid_z = round(float(np.median(band_v[:, 2])), 4)

    def lateral_point(pts, side):
        # Only consider vertices on the anterior-facing surface (Z > -0.005).
        # This keeps IMF endpoints on the breast fold, not the posterior wall.
        ante = pts[pts[:, 2] > -0.005]
        if len(ante) == 0:
            ante = pts                       # fall back if nothing anterior
        pct = np.percentile(ante[:, 0], 8 if side == "L" else 92)
        lat = ante[ante[:, 0] <= pct] if side == "L" else ante[ante[:, 0] >= pct]
        if len(lat) == 0:
            lat = ante
        return [
            round(float(np.median(lat[:, 0])), 4),
            round(float(np.median(lat[:, 1])), 4),
            round(float(np.median(lat[:, 2])), 4),
        ]

    left_v  = band_v[band_v[:, 0] < -0.015]
    right_v = band_v[band_v[:, 0] >  0.015]

    return {
        "imf_left":      lateral_point(left_v,  "L"),
        "imf_right":     lateral_point(right_v, "R"),
        "imf_midpoint":  [0.0, round(imf_y, 4), mid_z],
        "_imf_std_peak": confidence,
        "_imf_method":   "angular_std_sweep",
    }


# ─────────────────────────────────────────────────────────────────────────────
# 3. MID-AXILLARY LINE (MAL)
# ─────────────────────────────────────────────────────────────────────────────

def detect_mal(verts: np.ndarray, bf: dict, imf_y: float) -> dict:
    """
    Maximum anterior-facing lateral extent of the torso in the MAL Y band.

    Capped at ±torso_hw to exclude arm geometry in T-/A-pose meshes.
    Z > -0.01 retains the anterior/side surface and discards the back.
    """
    y_c, tol = bf["y_mal"], bf["tol_mal"]
    hw = bf["torso_hw"]

    band_mask = (
        (verts[:, 1] >= y_c - tol) &
        (verts[:, 1] <  y_c + tol) &
        (np.abs(verts[:, 0]) <= hw) &
        (verts[:, 2] > -0.01)
    )
    band_v = verts[band_mask]

    if len(band_v) < 10:
        return {"mal_left": [-hw, round(y_c, 4), 0.00],
                "mal_right": [ hw, round(y_c, 4), 0.00]}

    left_v  = band_v[band_v[:, 0] < 0]
    right_v = band_v[band_v[:, 0] > 0]

    def mal_point(pts, side):
        if len(pts) < 3:
            return [-hw if side == "L" else hw, round(y_c, 4), 0.00]
        n = min(15, len(pts))
        sorted_x = np.sort(pts[:, 0])
        thresh = sorted_x[-n] if side == "R" else sorted_x[n - 1]
        lat = pts[pts[:, 0] >= thresh] if side == "R" else pts[pts[:, 0] <= thresh]
        if len(lat) == 0:
            lat = pts
        return [
            round(float(np.median(lat[:, 0])), 4),
            round(float(np.median(lat[:, 1])), 4),
            round(float(np.median(lat[:, 2])), 4),
        ]

    return {
        "mal_left":  mal_point(left_v,  "L"),
        "mal_right": mal_point(right_v, "R"),
    }


# ─────────────────────────────────────────────────────────────────────────────
# 4. NIPPLE APEX
# ─────────────────────────────────────────────────────────────────────────────

def detect_nipple(verts: np.ndarray, bf: dict, imf_y: float, sn_y: float, mal_x: float) -> dict:
    """
    Most anteriorly-projecting vertex per side in the breast Y band.

    Key constraints:
    - Y range: [max(imf_y + 25 mm, y_nipple - tol), y_nipple + tol]
      The lower bound is pinned to actual detected IMF + 25 mm so the nipple
      is never reported at or below the fold.
    - Z > 0.025 m (25 mm minimum) — excludes arm/hip surface geometry
    - Lateral bound: min(|mal_x| * 1.05, torso_hw) — stays within torso
    - 20 mm neighbourhood median to suppress noise spikes
    """
    y_c   = bf["y_nipple"]
    tol   = bf["tol_nipple"]
    hw    = bf["torso_hw"]
    lat_b = min(abs(mal_x) * 1.05, hw)

    y_lo = max(imf_y + 0.025, y_c - tol)
    y_hi = y_c + tol

    breast_mask = (
        (verts[:, 1] >= y_lo) &
        (verts[:, 1] <  y_hi) &
        (np.abs(verts[:, 0]) <= lat_b) &
        (verts[:, 2] > 0.025)           # must project clearly forward
    )
    breast_v = verts[breast_mask]

    # If strict Z>25mm gives nothing, relax to Z>0
    if len(breast_v) < 6:
        breast_mask = (
            (verts[:, 1] >= y_lo) &
            (verts[:, 1] <  y_hi) &
            (np.abs(verts[:, 0]) <= lat_b) &
            (verts[:, 2] > 0.0)
        )
        breast_v = verts[breast_mask]

    if len(breast_v) < 6:
        fallback_y = round(y_c, 4)
        return {
            "nipple_left":     [-0.09, fallback_y, 0.10],
            "nipple_right":    [ 0.09, fallback_y, 0.10],
            "nipple_midpoint": [ 0.00, fallback_y, 0.10],
        }

    left_v  = breast_v[breast_v[:, 0] < -0.005]
    right_v = breast_v[breast_v[:, 0] >  0.005]

    def apex_point(pts, fallback_x):
        if len(pts) < 3:
            return [round(fallback_x, 4), round(y_c, 4), 0.10]
        peak_idx = np.argmax(pts[:, 2])
        peak = pts[peak_idx]
        dist = np.linalg.norm(pts - peak, axis=1)
        neighbourhood = pts[dist < 0.020]
        if len(neighbourhood) == 0:
            neighbourhood = pts[[peak_idx]]
        return [
            round(float(np.median(neighbourhood[:, 0])), 4),
            round(float(np.median(neighbourhood[:, 1])), 4),
            round(float(np.median(neighbourhood[:, 2])), 4),
        ]

    nl = apex_point(left_v,  -0.09)
    nr = apex_point(right_v,  0.09)
    mid = [0.0, round((nl[1] + nr[1]) / 2, 4), round((nl[2] + nr[2]) / 2, 4)]

    return {"nipple_left": nl, "nipple_right": nr, "nipple_midpoint": mid}


# ─────────────────────────────────────────────────────────────────────────────
# 4b. UPPER POLE APEX (UPA)
# ─────────────────────────────────────────────────────────────────────────────

def detect_upa(
    verts: np.ndarray,
    bf: dict,
    imf_y: float,
    sn_y: float,
    nipple_y: float,
    mal_x: float,
) -> dict:
    """
    Upper Pole Apex (UPA): most anteriorly-projecting vertex per side in the
    upper breast zone (Y > nipple level, Y < sternal notch).

    Same algorithm as detect_nipple (max-Z with neighbourhood median) applied
    to the upper half of the breast mound.  No additional landmarks required.

    Aligns with 100-pt spec:
      ID 46 — Left Upper Pole Apex Height  (uPA_left)
      ID 47 — Right Upper Pole Apex Height (uPA_right)
    Downstream enables:
      ID 48/49 — Upper Pole Height (UPA→Nipple)
      ID 50/51 — Breast Fullness Ratio (UP:LP)
    """
    hw    = bf["torso_hw"]
    lat_b = min(abs(mal_x) * 1.05, hw)

    # Upper breast zone: 10 mm above nipple level to 50 mm below SN
    y_lo = nipple_y + 0.010
    y_hi = sn_y    - 0.050

    fallback_y = round((nipple_y + sn_y) / 2, 4)
    if y_lo >= y_hi:
        return {
            "uPA_left":  [-0.060, fallback_y, 0.080],
            "uPA_right": [ 0.060, fallback_y, 0.080],
        }

    upper_mask = (
        (verts[:, 1] >= y_lo) &
        (verts[:, 1] <  y_hi) &
        (np.abs(verts[:, 0]) <= lat_b) &
        (verts[:, 2] > 0.010)
    )
    upper_v = verts[upper_mask]

    if len(upper_v) < 6:
        return {
            "uPA_left":  [-0.060, fallback_y, 0.080],
            "uPA_right": [ 0.060, fallback_y, 0.080],
        }

    left_v  = upper_v[upper_v[:, 0] < -0.005]
    right_v = upper_v[upper_v[:, 0] >  0.005]

    def apex_point(pts, fallback_x):
        if len(pts) < 3:
            return [round(fallback_x, 4), fallback_y, 0.080]
        peak_idx = np.argmax(pts[:, 2])
        peak = pts[peak_idx]
        dist = np.linalg.norm(pts - peak, axis=1)
        neighbourhood = pts[dist < 0.020]
        if len(neighbourhood) == 0:
            neighbourhood = pts[[peak_idx]]
        return [
            round(float(np.median(neighbourhood[:, 0])), 4),
            round(float(np.median(neighbourhood[:, 1])), 4),
            round(float(np.median(neighbourhood[:, 2])), 4),
        ]

    return {
        "uPA_left":  apex_point(left_v,  -0.060),
        "uPA_right": apex_point(right_v,  0.060),
    }


# ─────────────────────────────────────────────────────────────────────────────
# 5. SHOULDER ANCHOR
# ─────────────────────────────────────────────────────────────────────────────

def detect_shoulder(verts: np.ndarray, bf: dict, sn_y: float) -> dict:
    """
    Highest anterior-facing lateral surface in the shoulder-girdle Y band.

    Capped below sn_y so raised arms (A-/HOH-pose) are never chosen.
    X range: inner edge at ±30 mm from midline, outer edge at ±torso_hw.
    """
    y_c  = bf["y_shoulder"]
    tol  = bf["tol_shoulder"]
    hw   = bf["torso_hw"]
    y_hi = min(y_c + tol, sn_y - 0.010)   # never above the sternal notch
    y_lo = y_c - tol

    left_mask = (
        (verts[:, 0] < -0.030) & (verts[:, 0] >= -hw) &
        (verts[:, 1] >= y_lo)  & (verts[:, 1] <  y_hi) &
        (verts[:, 2] > -0.06)
    )
    right_mask = (
        (verts[:, 0] >  0.030) & (verts[:, 0] <= hw) &
        (verts[:, 1] >= y_lo)  & (verts[:, 1] <  y_hi) &
        (verts[:, 2] > -0.06)
    )

    def shoulder_point(pts, default_x):
        if len(pts) < 3:
            return [round(default_x, 4), round(y_c, 4), 0.00]
        n = min(8, len(pts))
        top_idx = np.argsort(pts[:, 1])[-n:]
        cluster = pts[top_idx]
        return [
            round(float(np.median(cluster[:, 0])), 4),
            round(float(np.median(cluster[:, 1])), 4),
            round(float(np.median(cluster[:, 2])), 4),
        ]

    return {
        "shoulder_left":  shoulder_point(verts[left_mask],  -hw * 0.6),
        "shoulder_right": shoulder_point(verts[right_mask],  hw * 0.6),
    }


# ─────────────────────────────────────────────────────────────────────────────
# ORCHESTRATOR
# ─────────────────────────────────────────────────────────────────────────────

def detect_all_landmarks(mesh_path: Path) -> dict:
    """
    Run the full detection pipeline on one OBJ.
    Returns a dict with landmark coords + internal metadata.
    """
    print(f"\n  Loading mesh: {mesh_path.name} ... ", end="", flush=True)
    mesh = trimesh.load(str(mesh_path), process=False, force="mesh")
    verts = np.asarray(mesh.vertices, dtype=np.float64)
    print(f"  {len(verts):,} vertices, {len(mesh.faces):,} faces")

    # ── Step 0: Body frame (proportion-based Y estimates) ───────────────────
    bf = body_frame(verts)
    print(f"  Body frame: height={bf['height']*MM:.0f} mm  "
          f"y_sn≈{bf['y_sn']*MM:.0f}  y_nipple≈{bf['y_nipple']*MM:.0f}  "
          f"y_imf≈{bf['y_imf']*MM:.0f}  torso_hw≈{bf['torso_hw']*MM:.0f} mm")

    # ── Step 1: SN ──────────────────────────────────────────────────────────
    sn = detect_sn(verts, bf)
    sn_y = sn[1]

    # ── Step 2: IMF ─────────────────────────────────────────────────────────
    imf_result = detect_imf(mesh, bf)
    imf_y = imf_result["imf_midpoint"][1]
    imf_internal = {k: v for k, v in imf_result.items() if k.startswith("_")}

    # ── Step 3: MAL ─────────────────────────────────────────────────────────
    mal_result = detect_mal(verts, bf, imf_y)
    mal_x = mal_result["mal_right"][0]

    # ── Step 4: Nipple ──────────────────────────────────────────────────────
    nipple_result = detect_nipple(verts, bf, imf_y, sn_y, mal_x)
    nipple_y = nipple_result["nipple_midpoint"][1]

    # ── Step 4b: Upper Pole Apex (UPA) ──────────────────────────────────────
    upa_result = detect_upa(verts, bf, imf_y, sn_y, nipple_y, mal_x)
    # ── Step 5: Shoulder ────────────────────────────────────────────────────
    shoulder_result = detect_shoulder(verts, bf, sn_y)

    # ── Assemble ─────────────────────────────────────────────────────────────
    landmarks = {
        "suprasternal_notch": sn,
        "imf_left":           imf_result["imf_left"],
        "imf_right":          imf_result["imf_right"],
        "imf_midpoint":       imf_result["imf_midpoint"],
        "nipple_left":        nipple_result["nipple_left"],
        "nipple_right":       nipple_result["nipple_right"],
        "nipple_midpoint":    nipple_result["nipple_midpoint"],
        "uPA_left":           upa_result["uPA_left"],
        "uPA_right":          upa_result["uPA_right"],
        "mal_left":           mal_result["mal_left"],
        "mal_right":          mal_result["mal_right"],
        "shoulder_left":      shoulder_result["shoulder_left"],
        "shoulder_right":     shoulder_result["shoulder_right"],
    }

    return {
        "landmarks": landmarks,
        "_meta": {
            "mesh": mesh_path.name,
            "vertex_count": len(verts),
            "face_count": len(mesh.faces),
            "detected_at": datetime.now().isoformat(timespec="seconds"),
            **imf_internal,
        },
    }


# ─────────────────────────────────────────────────────────────────────────────
# DERIVED MEASUREMENTS
# ─────────────────────────────────────────────────────────────────────────────

def compute_measurements(lm: dict) -> dict:
    """Compute the key FitGraph measurements from detected landmarks (in mm)."""
    sn   = np.array(lm["suprasternal_notch"])
    iml  = np.array(lm["imf_left"])
    imr  = np.array(lm["imf_right"])
    imm  = np.array(lm["imf_midpoint"])
    nl   = np.array(lm["nipple_left"])
    nr   = np.array(lm["nipple_right"])
    nm   = np.array(lm["nipple_midpoint"])
    mall = np.array(lm["mal_left"])
    malr = np.array(lm["mal_right"])
    upal = np.array(lm.get("uPA_left",  [0.0, 0.0, 0.0]))
    upar = np.array(lm.get("uPA_right", [0.0, 0.0, 0.0]))

    sn_to_imf_mm      = abs(sn[1] - imm[1]) * MM
    sn_to_nipple_mm   = abs(sn[1] - nm[1]) * MM
    nipple_to_imf_mm  = (nm[1] - imm[1]) * MM     # positive = ptosis
    nipple_span_mm    = abs(nl[0] - nr[0]) * MM
    imf_width_mm      = abs(iml[0] - imr[0]) * MM
    mal_span_mm       = abs(mall[0] - malr[0]) * MM
    proj_depth_l_mm   = nl[2] * MM                  # Z of nipple ≈ projection depth
    proj_depth_r_mm   = nr[2] * MM
    asym_y_mm         = abs(nl[1] - nr[1]) * MM
    asym_z_mm         = abs(nl[2] - nr[2]) * MM

    # UPA-derived measurements (100-pt spec IDs 48–51, 36–37)
    upper_pole_h_l_mm = abs(upal[1] - nl[1]) * MM   # ID 48: UPA→nipple L
    upper_pole_h_r_mm = abs(upar[1] - nr[1]) * MM   # ID 49: UPA→nipple R
    lower_pole_h_l_mm = abs(nl[1] - iml[1]) * MM    # ID 36: nipple→IMF L
    lower_pole_h_r_mm = abs(nr[1] - imr[1]) * MM    # ID 37: nipple→IMF R
    # ID 50/51: Fullness Ratio UP:LP  (>1 = upper-dominant, <1 = lower/ptotic)
    fullness_l = round(upper_pole_h_l_mm / lower_pole_h_l_mm, 3) if lower_pole_h_l_mm > 1.0 else None
    fullness_r = round(upper_pole_h_r_mm / lower_pole_h_r_mm, 3) if lower_pole_h_r_mm > 1.0 else None

    return {
        "sn_to_imf_mm":          round(sn_to_imf_mm,       1),
        "sn_to_nipple_mm":       round(sn_to_nipple_mm,     1),
        "nipple_to_imf_mm":      round(nipple_to_imf_mm,    1),
        "nipple_span_mm":        round(nipple_span_mm,      1),
        "imf_width_mm":          round(imf_width_mm,        1),
        "mal_span_mm":           round(mal_span_mm,         1),
        "proj_depth_left_mm":    round(proj_depth_l_mm,     1),
        "proj_depth_right_mm":   round(proj_depth_r_mm,     1),
        "nipple_asym_y_mm":      round(asym_y_mm,           1),
        "nipple_asym_z_mm":      round(asym_z_mm,           1),
        # UPA-derived
        "upper_pole_height_left_mm":  round(upper_pole_h_l_mm, 1),
        "upper_pole_height_right_mm": round(upper_pole_h_r_mm, 1),
        "lower_pole_height_left_mm":  round(lower_pole_h_l_mm, 1),
        "lower_pole_height_right_mm": round(lower_pole_h_r_mm, 1),
        "fullness_ratio_left":  fullness_l,
        "fullness_ratio_right": fullness_r,
    }


# ─────────────────────────────────────────────────────────────────────────────
# REPORT PRINTER
# ─────────────────────────────────────────────────────────────────────────────

def print_results(result: dict, validation_report=None):
    lm   = result["landmarks"]
    meta = result["_meta"]

    print(f"\n{'═'*68}")
    print(f"  AURA LANDMARK DETECTION — {meta['mesh']}")
    print(f"  Detected: {meta['detected_at']}")
    print(f"  IMF method: {meta.get('_imf_method','?')}  "
          f"std_peak: {meta.get('_imf_std_peak','?')}°")
    print(f"{'═'*68}")
    print(f"  {'LANDMARK':<24}  {'X (mm)':>8}  {'Y (mm)':>8}  {'Z (mm)':>8}")
    print(f"  {'─'*24}  {'─'*8}  {'─'*8}  {'─'*8}")

    for name, coords in lm.items():
        x_mm = coords[0] * MM
        y_mm = coords[1] * MM
        z_mm = coords[2] * MM
        print(f"  {name:<24}  {x_mm:>8.1f}  {y_mm:>8.1f}  {z_mm:>8.1f}")

    measurements = compute_measurements(lm)
    print(f"\n  {'─'*68}")
    print(f"  {'DERIVED MEASUREMENTS':}")
    print(f"  {'─'*68}")
    for k, v in measurements.items():
        label = k.replace("_", " ").title()
        print(f"  {label:<32}  {v:>7.1f} mm")

    if validation_report:
        print(f"\n  {'─'*68}")
        print(f"  VALIDATION: {validation_report.overall}")
        flagged = [r for r in validation_report.results if r.get("result") != "PASS"]
        if flagged:
            for r in flagged:
                print(f"    [{r.get('result')}] {r.get('rule', r.get('rule_name', '?'))} — {r.get('value_mm', '?')} mm")
        else:
            print("    All biological feasibility rules: PASS")

    print(f"{'═'*68}\n")


# ─────────────────────────────────────────────────────────────────────────────
# SAVE OUTPUT
# ─────────────────────────────────────────────────────────────────────────────

def save_output(result: dict, measurements: dict):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stem = Path(result["_meta"]["mesh"]).stem
    out_path = OUT_DIR / f"{stem}_landmarks.json"

    payload = {
        "landmarks":    result["landmarks"],
        "measurements": measurements,
        "meta":         {k: v for k, v in result["_meta"].items() if not k.startswith("_")},
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    print(f"  Saved → {out_path.relative_to(_ROOT)}")
    return out_path


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────

def run_one(mesh_path: Path):
    result = detect_all_landmarks(mesh_path)
    measurements = compute_measurements(result["landmarks"])

    # Only pass the 9-key subset that landmark_validator.py expects
    _VALIDATOR_KEYS = {
        "suprasternal_notch", "imf_left", "imf_right", "imf_midpoint",
        "nipple_left", "nipple_right", "nipple_midpoint",
        "mal_left", "mal_right",
    }
    lm_for_validation = {k: v for k, v in result["landmarks"].items() if k in _VALIDATOR_KEYS}

    try:
        val_report = validate_landmarks(lm_for_validation, scan_id=mesh_path.stem)
    except Exception as e:
        val_report = None
        print(f"  [warning] validation skipped: {e}")

    print_results(result, val_report)
    save_output(result, measurements)


def main():
    parser = argparse.ArgumentParser(
        description="Aura geometry-only landmark detector for torso OBJ meshes"
    )
    parser.add_argument(
        "--mesh", type=str, default=None,
        help="Path to a single OBJ file (relative to project root or absolute)."
    )
    parser.add_argument(
        "--all", action="store_true",
        help="Detect landmarks for all OBJ files in 'sample objs/'."
    )
    args = parser.parse_args()

    if args.all:
        objs = sorted(SAMPLE_DIR.glob("*.obj"))
        if not objs:
            print(f"No .obj files found in {SAMPLE_DIR}")
            sys.exit(1)
        for obj in objs:
            run_one(obj)
    else:
        if args.mesh:
            p = Path(args.mesh)
            if not p.is_absolute():
                # try relative to root, then relative to cwd
                candidates = [_ROOT / p, Path.cwd() / p, p]
                p = next((c for c in candidates if c.exists()), None)
                if p is None:
                    print(f"Could not find mesh: {args.mesh}")
                    sys.exit(1)
        else:
            p = DEFAULT_MESH

        if not p.exists():
            print(f"Mesh not found: {p}")
            sys.exit(1)

        run_one(p)


if __name__ == "__main__":
    main()
