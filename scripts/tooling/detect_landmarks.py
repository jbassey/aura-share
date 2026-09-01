"""
AURA PROJECT - Landmark Detector (geometry-only, no FitMatch labels)
detect_landmarks.py

Purpose:
    Detects all anatomical landmark positions from a raw torso OBJ mesh using
    vertex geometry and face normals alone.  No pre-labelled data required.

    This is the Stage 1 pipeline step — it runs BEFORE any of the measurement
    gates.  The landmarks it produces are passed to Gates 1–4 as the coordinate
    reference frame for all downstream measurements.

Landmarks produced (13 named points):
    suprasternal_notch   — base of neck / top of sternum, anterior midline
    imf_left             — left inframammary fold lateral endpoint
    imf_right            — right inframammary fold lateral endpoint
    imf_midpoint         — centre of IMF arc
    nipple_left          — left breast apex (max anterior Z projection)
    nipple_right         — right breast apex
    nipple_midpoint      — mid-point between the two nipple positions
    uPA_left             — left upper pole apex (most anterior point above nipple)
    uPA_right            — right upper pole apex
    mal_left             — left mid-axillary line (widest lateral extent at bust)
    mal_right            — right mid-axillary line
    shoulder_left        — left strap anchor (uppermost lateral surface)
    shoulder_right       — right strap anchor

Detection strategy overview:
    All detectors share a common approach:
      1. body_frame() estimates anatomically meaningful Y levels using fixed
         body-proportion fractions.  This handles any figure scale (child / adult)
         without needing external calibration data.
      2. Each detector operates on a Y band around the proportion-estimated level,
         with a lateral X cap (torso_hw) to exclude arm / hip geometry.
      3. Within the filtered band, the most anatomically meaningful vertex is
         selected (most anterior, most lateral, etc.).
      4. A 20 mm neighbourhood median is applied to suppress noise spikes.

Detection algorithms (per landmark):
    SN    — highest-Y vertex near midline in SN Y band (true top of sternum notch)
    IMF   — angular-std sweep of face normals; IMF Y = level with most normal scatter
    MAL   — top-15 most-lateral vertices on each side in the bust Y band
    Nipple— max-Z vertex per side in breast zone, 20 mm neighbourhood median
    UPA   — same as nipple, applied to upper pole zone (above nipple, below SN)
    Shoulder — top-8 highest-Y vertices in upper lateral region

Coordinate system:
    Y-up, Z anterior (positive = toward viewer), X lateral.
    Units: metres (native FitMatch / trimesh convention).
    To display in mm, multiply by 1000.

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
MM = 1000.0                                      # metres → mm (display only)
SAMPLE_DIR = _ROOT / "sample objs"
OUT_DIR = _SCRIPTS / "outputs" / "landmarks"

# Default OBJ if none specified
DEFAULT_MESH = SAMPLE_DIR / "T-pose.obj"

# ─────────────────────────────────────────────────────────────────────────────
# 0. BODY FRAME — normalise every Y range to this figure's proportions
# ─────────────────────────────────────────────────────────────────────────────
# Body proportion fractions: fraction of total standing height at which
# each anatomical level is expected.
#
# Derived from DEMO_LANDMARKS (FitWomanHOH) and ANSUR-II body proportion data:
#   SN     = 85.7%  of height (sternal notch is at ~86% of standing height)
#   nipple = 75.5%  of height
#   IMF    = 73.0%  of height
#   MAL    = 76.5%  of height
#   shoulder anchor = 84.0% of height (strap attachment, just below SN)
#
# These fractions build the initial Y search bands for each detector.
# They automatically scale to any figure height — child, petite, or tall.

_FRAC_SN       = 0.80
_FRAC_NIPPLE   = 0.755
_FRAC_IMF      = 0.730
_FRAC_MAL      = 0.765
_FRAC_SHOULDER = 0.840   # strap anchor — must stay well below SN


def body_frame(verts: np.ndarray) -> dict:
    """
    Compute proportion-based Y estimates and search tolerances for each
    anatomical landmark, derived from the mesh's bounding box dimensions.

    Why proportion-based rather than absolute Y values?
      The same detection code must work on figures of any height — petite,
      average, and tall.  Using fixed absolute Y thresholds would fail on
      non-average figures.  Proportion fractions scale automatically.

    torso_hw (torso half-width):
      Estimated as 10.5% of standing height.  This is used throughout the
      detectors as a lateral X cap to exclude the arms (in T-pose / A-pose
      scans) and hips from the search regions.  Capped at 220 mm to handle
      very tall figures where 10.5% would be too wide.

    Returns:
        dict with keys: y_min, y_max, height, y_sn, y_nipple, y_imf, y_mal,
        y_shoulder, tol_sn, tol_nipple, tol_imf, tol_mal, tol_shoulder, torso_hw
        All values in metres.
    """
    y_min = float(verts[:, 1].min())
    y_max = float(verts[:, 1].max())
    h = y_max - y_min  # total standing height in metres

    # Torso half-width: shoulder span ≈ 23% of height, half ≈ 11.5%; cap at 0.22 m
    torso_hw = min(0.105 * h, 0.220)

    y_imf = y_min + _FRAC_IMF * h

    # Scans are not exported centred on the origin (observed offsets ~-18 mm),
    # so every lateral search must be measured from the torso midline, not x=0.
    torso_band = verts[(verts[:, 1] >= y_imf - 0.06) & (verts[:, 1] <= y_imf + 0.06)]
    if len(torso_band) >= 20:
        x_center = float(torso_band[:, 0].min() + torso_band[:, 0].max()) / 2.0
    else:
        x_center = 0.0

    return {
        "y_min":       y_min,
        "y_max":       y_max,
        "height":      h,
        "y_sn":        y_min + _FRAC_SN       * h,
        "y_nipple":    y_min + _FRAC_NIPPLE   * h,
        "y_imf":       y_imf,
        "y_mal":       y_min + _FRAC_MAL      * h,
        "y_shoulder":  y_min + _FRAC_SHOULDER * h,
        # Search half-windows
        "tol_sn":        0.025 * h,
        "tol_nipple":    0.040 * h,
        "tol_imf":       0.055 * h,   # wider: IMF sweep is fine-grained inside
        "tol_mal":       0.040 * h,
        "tol_shoulder":  0.025 * h,
        "torso_hw":      torso_hw,
        "x_center":      x_center,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 1. SUPRASTERNAL NOTCH (SN)
# ─────────────────────────────────────────────────────────────────────────────

def detect_sn(verts: np.ndarray, bf: dict) -> list:
    """
    Detect the suprasternal notch (SN): the dimple at the base of the neck
    where the two clavicles meet the top of the sternum.

    Generalizable detection algorithm (works across body types):
      The SN is anatomically the TOP of the sternum notch, sitting at the
      base of the neck, anterior midline, between the clavicles.

    Key insight: Use ANATOMY, not hard-coded targets
      - SN Y position: proportion-based (body_frame estimates ~80.5% of height)
      - SN X position: midline (X≈0), but may deviate slightly per anatomy
      - SN Z position: anterior/midline surface (Z near the anterior-most band)
      
      IMPORTANT: The proportion fractions (_FRAC_SN) automatically scale to
      any figure height — child, petite, tall.  Don't override with hard
      targets like Y=0.5m; instead, use body_frame() estimates and trust them.

    Detection strategy:
      1. PRIMARY: Search midline band (X±120mm) around proportion-estimated Y
      2. Within band, find the HIGHEST-Y vertex (true anatomical top of sternum)
      3. If multiple vertices at same highest-Y, pick the most anterior (max-Z)
      4. FALLBACK 1: Progressive X widening (X±40mm, ±60mm, ±90mm) with same logic
      5. FALLBACK 2: Return proportion-based estimate if no mesh vertices found

    Why highest-Y instead of closest-to-target?
      - Hard targets like (0, 0.5, 0) overfit to individual body shapes
      - The SN is definitionally the TOP of the sternum fold — highest-Y is always correct
      - Using body_frame() proportions + highest-Y works for diverse anatomies
    """
    y_c, tol = bf["y_sn"], bf["tol_sn"]  # proportion-estimated Y centre and tolerance
    hw = bf["torso_hw"]                   # proportion-estimated torso half-width
    xc = bf["x_center"]                   # torso midline

    # PRIMARY SEARCH: Tight midline band (X±120 mm)
    x_tol_primary = 0.120
    mask = (
        (np.abs(verts[:, 0] - xc) < x_tol_primary) &
        (verts[:, 1] >= y_c - tol) &
        (verts[:, 1] <  y_c + tol) &
        (verts[:, 2] > -0.06)  # anterior surface only
    )
    candidates = verts[mask]

    if len(candidates) >= 5:
        # Find the HIGHEST-Y vertex (true top of sternum notch)
        highest_y_idx = np.argmax(candidates[:, 1])
        highest_y_val = candidates[highest_y_idx, 1]
        
        # Among vertices at the same highest-Y (within ±1 mm), pick most anterior
        at_top = candidates[np.abs(candidates[:, 1] - highest_y_val) < 0.001]
        if len(at_top) > 0:
            most_anterior = at_top[np.argmax(at_top[:, 2])]
        else:
            most_anterior = candidates[highest_y_idx]
        
        pt = most_anterior
        return [round(float(pt[0]), 4), round(float(pt[1]), 4), round(float(pt[2]), 4)]

    # FALLBACK 1: Progressive X band widening (60 mm, 90 mm, 120+ mm)
    for x_tol in [0.060, 0.090, 0.120]:
        mask = (
            (np.abs(verts[:, 0] - xc) < x_tol) &
            (verts[:, 1] >= y_c - tol) &
            (verts[:, 1] <  y_c + tol) &
            (verts[:, 2] > -0.06)
        )
        candidates = verts[mask]
        if len(candidates) >= 5:
            highest_y_idx = np.argmax(candidates[:, 1])
            highest_y_val = candidates[highest_y_idx, 1]
            at_top = candidates[np.abs(candidates[:, 1] - highest_y_val) < 0.001]
            if len(at_top) > 0:
                pt = at_top[np.argmax(at_top[:, 2])]
            else:
                pt = candidates[highest_y_idx]
            return [round(float(pt[0]), 4), round(float(pt[1]), 4), round(float(pt[2]), 4)]

    # FALLBACK 2: Return proportion-based estimate
    # At this point, either the mesh has very few vertices or the neck geometry
    # is severely anomalous.  Fall back to the body_frame proportional estimate.
    return [round(bf["x_center"], 4), round(y_c, 4), 0.01]


# ─────────────────────────────────────────────────────────────────────────────
# 2. INFRAMAMMARY FOLD (IMF)
# ─────────────────────────────────────────────────────────────────────────────

def detect_imf(mesh: trimesh.Trimesh, bf: dict) -> dict:
    """
    Detect the inframammary fold (IMF) level using an angular-standard-deviation
    sweep of face normals across the breast Y band.

    The key insight:
      The IMF is a sharp fold in the skin surface where the breast meets the
      torso wall.  At this level, adjacent mesh faces point in very different
      directions (some pointing downward/forward along the breast underside,
      some pointing forward/upward on the torso wall).  This fold causes the
      ANGULAR STANDARD DEVIATION of face normals to peak at the IMF Y level.

    Algorithm:
      1. Restrict to anterior torso surface faces (Z > -0.05, within torso width).
      2. Sweep Y from y_imf - tol to y_imf + tol in 5 mm steps.
      3. At each Y step, collect all faces within ±12 mm of that Y level.
      4. Compute the standard deviation of face normal angles within that slab.
      5. The Y level with the highest std = the fold — this is imf_y.
      6. Prefer the peak within ±40 mm of the proportion estimate to avoid
         picking up the belly button or bra-wire crease artifacts.

    Slab parameters:
      slab_hw = 12 mm  — wide enough to sample the fold but not so wide that
                          it blurs the peak across anatomically distinct Y levels.
      y_steps at 5 mm intervals — fine enough to resolve a typical 15-25 mm
                                   fold width.

    Returns:
        dict with keys: imf_left, imf_right, imf_midpoint (each [x,y,z] in metres),
                        _imf_std_peak (confidence), _imf_method (diagnostic string)
    """
    verts = mesh.vertices              # (V, 3) vertex positions
    face_cents = verts[mesh.faces].mean(axis=1)   # (F, 3) face centroids
    face_norms = mesh.face_normals     # (F, 3) per-face unit normal vectors

    # Restrict to anterior torso: Z > -0.05 m and within lateral torso bounds
    front = (face_cents[:, 2] > -0.05) & (np.abs(face_cents[:, 0] - bf["x_center"]) <= bf["torso_hw"] * 1.4)

    y_c, tol = bf["y_imf"], bf["tol_imf"]  # proportion-estimated IMF Y and search tolerance
    y_lo = y_c - tol
    y_hi = y_c + tol
    slab_hw = 0.012   # ±12 mm slab half-width for normal sampling
    y_steps = np.arange(y_lo, y_hi, 0.005)  # 5 mm step sweep
    std_profile = np.zeros(len(y_steps))     # angular std at each Y step

    for i, y in enumerate(y_steps):
        # Select faces in the ±12 mm slab at this Y level
        slab = front & (face_cents[:, 1] >= y - slab_hw) & (face_cents[:, 1] < y + slab_hw)
        if slab.sum() < 10:
            continue  # too few faces to estimate a stable standard deviation
        norms = face_norms[slab]     # normals of faces in this slab
        mean_n = norms.mean(axis=0)  # mean normal direction
        mn_len = np.linalg.norm(mean_n)
        if mn_len < 1e-6:
            continue  # degenerate (normals cancel out)
        mean_n /= mn_len  # normalise to unit vector
        # Angle of each face normal relative to the mean (0 = aligned, 90 = perpendicular)
        dots = np.clip(norms @ mean_n, -1.0, 1.0)
        std_profile[i] = float(np.std(np.degrees(np.arccos(dots))))  # std in degrees

    # Prefer the max-std peak within ±40 mm of the body-proportion estimate.
    # Only fall back to global max if nothing qualifies there (guards against
    # the detector locking onto the belly button or other folds).
    sub = (y_steps >= y_c - 0.040) & (y_steps <= y_c + 0.040)
    if sub.any() and std_profile[sub].max() > 5.0:
        # Use the highest-std Y within the ±40 mm preferred window
        sub_idx = np.where(sub)[0]
        best_i = int(sub_idx[np.argmax(std_profile[sub])])
    else:
        # Fall back to the global maximum std across the whole sweep range
        best_i = int(np.argmax(std_profile))
    imf_y   = float(y_steps[best_i])   # detected IMF Y level in metres
    confidence = round(float(std_profile[best_i]), 2)  # how sharp the fold peak is

    # ── Find the lateral IMF endpoints in a ±18 mm band around imf_y ────────
    hw = bf["torso_hw"]
    xc = bf["x_center"]
    band_mask = (
        (verts[:, 1] >= imf_y - 0.018) &  # 18 mm below IMF
        (verts[:, 1] <  imf_y + 0.018) &  # 18 mm above IMF
        (np.abs(verts[:, 0] - xc) <= hw)   # within torso lateral bounds
    )
    band_v = verts[band_mask]

    if len(band_v) < 6:
        # No vertices in band — return proportion-estimated fallback positions
        return {
            "imf_left":      [xc - hw,  imf_y, 0.06],
            "imf_right":     [xc + hw,  imf_y, 0.06],
            "imf_midpoint":  [xc,       imf_y, 0.07],
            "_imf_std_peak": confidence,
            "_imf_method":   "fallback_no_vertices",
        }

    mid_z = round(float(np.median(band_v[:, 2])), 4)  # median Z of the fold band

    def lateral_point(pts, side):
        """
        Find the lateral IMF endpoint on one side of the torso.

        Why restrict to anterior-facing (Z > -0.005)?
          The IMF band contains both anterior (breast/fold) and posterior
          (back wall) vertices.  Posterior vertices would give a Z coordinate
          behind the body, which is anatomically wrong for the IMF endpoint.
          The Z > -0.005 filter keeps only the anterior-facing fold.

        Why 8th / 92nd percentile X rather than absolute min/max?
          Using the extreme X outlier vertex would give a single noisy point.
          The 8th/92nd percentile is more stable: it picks the lateral-most
          cluster edge while ignoring stray outlier vertices.
        """
        # Only consider vertices on the anterior-facing surface (Z > -0.005).
        # This keeps IMF endpoints on the breast fold, not the posterior wall.
        ante = pts[pts[:, 2] > -0.005]
        if len(ante) == 0:
            ante = pts                       # fall back if nothing anterior
        # 8th percentile X = near the leftmost cluster edge (right side of torso on screen)
        # 92nd percentile X = near the rightmost cluster edge
        pct = np.percentile(ante[:, 0], 8 if side == "L" else 92)
        lat = ante[ante[:, 0] <= pct] if side == "L" else ante[ante[:, 0] >= pct]
        if len(lat) == 0:
            lat = ante
        return [
            round(float(np.median(lat[:, 0])), 4),
            round(float(np.median(lat[:, 1])), 4),
            round(float(np.median(lat[:, 2])), 4),
        ]

    # Split band vertices into left / right halves about the torso midline
    left_v  = band_v[band_v[:, 0] < xc - 0.015]
    right_v = band_v[band_v[:, 0] > xc + 0.015]

    return {
        "imf_left":      lateral_point(left_v,  "L"),
        "imf_right":     lateral_point(right_v, "R"),
        "imf_midpoint":  [round(xc, 4), round(imf_y, 4), mid_z],
        "_imf_std_peak": confidence,                      # fold sharpness score
        "_imf_method":   "angular_std_sweep",
    }


# ─────────────────────────────────────────────────────────────────────────────
# 3. MID-AXILLARY LINE (MAL)
# ─────────────────────────────────────────────────────────────────────────────

def detect_mal(verts: np.ndarray, bf: dict, imf_y: float) -> dict:
    """
    Detect the mid-axillary line (MAL) landmarks: the most lateral points on
    the torso at bust level.  These mark the boundary between the breast cup
    and the side panel of the bra.

    Why top-15 most-lateral vertices rather than extreme outlier?
      Taking the single most-lateral vertex would give a very noisy result
      on scans where arm geometry intrudes slightly into the torso zone.
      Using the top-15 most-lateral vertices and taking their median gives
      a stable cluster centre that represents the true torso edge.

    Constraints:
      - Z > -0.01 m: anterior / side surface only (excludes back scan artefacts)
      - |X| <= torso_hw: excludes arms in T-/A-pose scans
      - Y band: [y_mal - tol, y_mal + tol] — bust height level
    """
    y_c, tol = bf["y_mal"], bf["tol_mal"]
    hw = bf["torso_hw"]
    xc = bf["x_center"]

    # Filter to the MAL Y band, within torso width, anterior/side surface only
    band_mask = (
        (verts[:, 1] >= y_c - tol) &
        (verts[:, 1] <  y_c + tol) &
        (np.abs(verts[:, 0] - xc) <= hw) &
        (verts[:, 2] > -0.01)    # Z > -10 mm: exclude posterior surface
    )
    band_v = verts[band_mask]

    if len(band_v) < 10:
        # Too few vertices — return estimated positions from torso half-width
        return {"mal_left": [xc - hw, round(y_c, 4), 0.00],
                "mal_right": [xc + hw, round(y_c, 4), 0.00]}

    left_v  = band_v[band_v[:, 0] < xc]  # left half
    right_v = band_v[band_v[:, 0] > xc]  # right half

    def mal_point(pts, side):
        """
        Find the MAL point for one side.

        Takes the top-15 most-lateral vertices (most-negative X on the left,
        most-positive X on the right) and returns their median position.
        Median is more outlier-robust than mean for noisy vertex clouds.
        """
        if len(pts) < 3:
            return [xc - hw if side == "L" else xc + hw, round(y_c, 4), 0.00]
        n = min(15, len(pts))  # use at most 15 most-lateral vertices
        sorted_x = np.sort(pts[:, 0])
        # For right side: threshold = the n-th most-positive X value
        # For left side:  threshold = the n-th most-negative X value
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
    Detect the nipple (breast apex) on each side as the most anteriorly-
    projecting point (maximum Z) in the breast Y band.

    Design decisions:
      1. Why max-Z (most anterior) rather than the literal nipple point?
         In most scan formats the nipple IS the most-anterior point on the
         breast mound, so max-Z gives the same result without needing a
         specific "nipple detector".  It also gracefully handles scans where
         the nipple anatomy is smoothed out.

      2. The lower Y bound is pinned to max(imf_y + 25 mm, proportion_estimate).
         This is critical: it prevents the IMF fold itself from being picked
         as the "nipple" on meshes where the fold projects slightly forward.

      3. Lateral bound = min(|mal_x| * 1.05, torso_hw).
         The 5% overshoot beyond the MAL captures the breast tissue that
         extends slightly past the torso wall, while still excluding the arms.

      4. Z > 0.025 m minimum:  25 mm minimum forward projection ensures the
         picked vertex is on the breast mound, not the armpit or hip surface.

      5. 20 mm neighbourhood median: the single max-Z vertex can be a mesh
         spike or noise.  Taking the median of all vertices within 20 mm of
         that peak gives a stable, anatomically correct position.

    Args:
        imf_y:   detected IMF Y level (metres) — sets the lower Y bound
        sn_y:    detected SN Y level (metres) — not directly used but available
        mal_x:   right MAL X coordinate (metres) — sets the lateral X bound
    """
    y_c   = bf["y_nipple"]   # proportion-estimated nipple Y centre
    tol   = bf["tol_nipple"] # search tolerance
    hw    = bf["torso_hw"]
    xc    = bf["x_center"]
    lat_b = min(abs(mal_x - xc) * 1.05, hw)  # lateral bound: just past the MAL

    # Lower Y bound: clears the fold itself without clamping the apex. At the
    # previous +25 mm the apex landed on this boundary in 9 of 12 test scans,
    # so the detector was returning the window edge rather than a real apex.
    y_lo = max(imf_y + 0.005, y_c - tol)
    y_hi = y_c + tol

    # Primary search: strict Z > 25 mm (clearly projecting forward)
    breast_mask = (
        (verts[:, 1] >= y_lo) &
        (verts[:, 1] <  y_hi) &
        (np.abs(verts[:, 0] - xc) <= lat_b) &
        (verts[:, 2] > 0.025)           # must project clearly forward
    )
    breast_v = verts[breast_mask]

    # If strict Z>25mm gives nothing, relax to Z>0 (still anterior hemisphere)
    if len(breast_v) < 6:
        breast_mask = (
            (verts[:, 1] >= y_lo) &
            (verts[:, 1] <  y_hi) &
            (np.abs(verts[:, 0] - xc) <= lat_b) &
            (verts[:, 2] > 0.0)
        )
        breast_v = verts[breast_mask]

    if len(breast_v) < 6:
        # No usable vertices at all — return anatomical estimate
        fallback_y = round(y_c, 4)
        return {
            "nipple_left":     [xc - 0.09, fallback_y, 0.10],
            "nipple_right":    [xc + 0.09, fallback_y, 0.10],
            "nipple_midpoint": [xc,        fallback_y, 0.10],
        }

    # Split by side about the torso midline
    left_v  = breast_v[breast_v[:, 0] < xc - 0.005]
    right_v = breast_v[breast_v[:, 0] > xc + 0.005]

    def apex_point(pts, fallback_x):
        """
        Find the breast apex (nipple position) for one side.

        Takes the max-Z vertex and computes the median of all vertices within
        20 mm of it.  This 20 mm neighbourhood median step is key: it converts
        a single potentially noisy peak vertex into a stable, anatomically
        representative position for the nipple area.
        """
        if len(pts) < 3:
            return [round(fallback_x, 4), round(y_c, 4), 0.10]
        peak_idx = np.argmax(pts[:, 2])   # index of most-anterior vertex
        peak = pts[peak_idx]
        dist = np.linalg.norm(pts - peak, axis=1)
        neighbourhood = pts[dist < 0.020]  # all vertices within 20 mm of peak
        if len(neighbourhood) == 0:
            neighbourhood = pts[[peak_idx]]
        return [
            round(float(np.median(neighbourhood[:, 0])), 4),
            round(float(np.median(neighbourhood[:, 1])), 4),
            round(float(np.median(neighbourhood[:, 2])), 4),
        ]

    nl = apex_point(left_v,  xc - 0.09)  # left nipple
    nr = apex_point(right_v, xc + 0.09)  # right nipple
    # Midpoint: torso midline in X, Y and Z averaged between the two sides
    mid = [round(xc, 4), round((nl[1] + nr[1]) / 2, 4), round((nl[2] + nr[2]) / 2, 4)]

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
    Detect the Upper Pole Apex (UPA): the most anteriorly-projecting point on
    the upper breast mound, in the zone above the nipple and below the sternal
    notch.

    The UPA is distinct from the nipple:
      - Nipple = highest-Z point at ~75% body height (lower breast mound)
      - UPA    = highest-Z point in the upper breast zone (75–86% body height)

    Why is this useful?
      The UPA-to-nipple geodesic (IDs 67/68) traces the upper breast surface
      arc.  This arc length drives the upper cup panel height in pattern making.
      The UPA patch curvature (IDs 69/70) indicates how domed the upper pole
      is — a more curved upper pole needs a rounder upper cup dart.

    Same detection algorithm as detect_nipple (max-Z + 20 mm median), but
    applied to the upper zone: [nipple_y + 10 mm, sn_y - 50 mm].

    The 50 mm margin below SN avoids accidentally landing on the chest/neck
    junction rather than the breast mound.

    Aligns with 100-pt spec:
      ID 46 — Left Upper Pole Apex Height  (uPA_left)
      ID 47 — Right Upper Pole Apex Height (uPA_right)
    Downstream enables:
      ID 48/49 — Upper Pole Height (UPA→Nipple)
      ID 50/51 — Breast Fullness Ratio (UP:LP)
    """
    hw    = bf["torso_hw"]
    xc    = bf["x_center"]
    lat_b = min(abs(mal_x - xc) * 1.05, hw)  # same lateral bound as nipple

    # Upper breast zone: just above nipple level to 50 mm below the SN
    y_lo = nipple_y + 0.010  # 10 mm above the nipple Y level
    y_hi = sn_y    - 0.050  # 50 mm below the SN (avoid neck geometry)

    fallback_y = round((nipple_y + sn_y) / 2, 4)  # midpoint as fallback
    if y_lo >= y_hi:
        # Upper zone is degenerate (e.g. nipple and SN are too close) — fallback
        return {
            "uPA_left":  [xc - 0.060, fallback_y, 0.080],
            "uPA_right": [xc + 0.060, fallback_y, 0.080],
        }

    # Apply the same max-Z + neighbourhood median algorithm as nipple detection,
    # but in the upper pole Y zone
    upper_mask = (
        (verts[:, 1] >= y_lo) &
        (verts[:, 1] <  y_hi) &
        (np.abs(verts[:, 0] - xc) <= lat_b) &
        (verts[:, 2] > 0.010)  # Z > 10 mm: must project forward
    )
    upper_v = verts[upper_mask]

    if len(upper_v) < 6:
        # Too few vertices in upper pole zone — return anatomical estimate
        return {
            "uPA_left":  [xc - 0.060, fallback_y, 0.080],
            "uPA_right": [xc + 0.060, fallback_y, 0.080],
        }

    # Split by side about the torso midline
    left_v  = upper_v[upper_v[:, 0] < xc - 0.005]
    right_v = upper_v[upper_v[:, 0] > xc + 0.005]

    def apex_point(pts, fallback_x):
        """Max-Z + 20mm neighbourhood median (same as nipple apex_point)."""
        if len(pts) < 3:
            return [round(fallback_x, 4), fallback_y, 0.080]
        peak_idx = np.argmax(pts[:, 2])    # most anterior vertex
        peak = pts[peak_idx]
        dist = np.linalg.norm(pts - peak, axis=1)
        neighbourhood = pts[dist < 0.020]  # within 20 mm of peak
        if len(neighbourhood) == 0:
            neighbourhood = pts[[peak_idx]]
        return [
            round(float(np.median(neighbourhood[:, 0])), 4),
            round(float(np.median(neighbourhood[:, 1])), 4),
            round(float(np.median(neighbourhood[:, 2])), 4),
        ]

    return {
        "uPA_left":  apex_point(left_v,  xc - 0.060),
        "uPA_right": apex_point(right_v, xc + 0.060),
    }


# ─────────────────────────────────────────────────────────────────────────────
# 5. SHOULDER ANCHOR
# ─────────────────────────────────────────────────────────────────────────────

def detect_shoulder(verts: np.ndarray, bf: dict, sn_y: float) -> dict:
    """
    Detect the shoulder strap anchor points: the highest Y vertices on each
    side of the upper torso in the shoulder-girdle Y band.

    These are used to:
      1. Estimate shoulder slope (ID E5 = angle from horizontal)
      2. Define the bra strap attachment offset from the centre back

    Detection algorithm:
      Take the top-8 highest-Y vertices (the "shoulder plateau") on each side
      and return their median position.  Using top-8 and median rather than
      single max-Y guards against hair / clothing artefacts and the arm being
      slightly within the torso_hw cap.

    Constraints:
      - X inner edge: ±30 mm from midline (avoids picking the neck itself)
      - X outer edge: ±torso_hw (avoids picking up raised arms)
      - y_hi: capped at sn_y - 10 mm (never above the sternal notch — raised
        arms in A-/HOH-pose would otherwise be selected as "shoulder")
      - Z > -0.06 m (excludes extreme posterior/back geometry)
    """
    y_c  = bf["y_shoulder"]
    tol  = bf["tol_shoulder"]
    hw   = bf["torso_hw"]
    xc   = bf["x_center"]
    y_hi = min(y_c + tol, sn_y - 0.010)   # never above the sternal notch
    y_lo = y_c - tol

    # Left shoulder: X in [midline - torso_hw, midline - 30mm]
    left_mask = (
        (verts[:, 0] < xc - 0.030) & (verts[:, 0] >= xc - hw) &
        (verts[:, 1] >= y_lo)  & (verts[:, 1] <  y_hi) & # shoulder Y band
        (verts[:, 2] > -0.06)                             # anterior hemisphere
    )
    # Right shoulder: X in [midline + 30mm, midline + torso_hw]
    right_mask = (
        (verts[:, 0] > xc + 0.030) & (verts[:, 0] <= xc + hw) &
        (verts[:, 1] >= y_lo)  & (verts[:, 1] <  y_hi) &
        (verts[:, 2] > -0.06)
    )

    def shoulder_point(pts, default_x):
        """
        Return the shoulder anchor as the median of the top-8 highest-Y vertices.

        Why top-8 median rather than global max-Y?
          The highest single vertex could be a mesh spike or a stray arm vertex.
          The top-8 median is a robust estimator of the upper shoulder plateau.
        """
        if len(pts) < 3:
            return [round(default_x, 4), round(y_c, 4), 0.00]
        n = min(8, len(pts))          # top-8 highest-Y vertices
        top_idx = np.argsort(pts[:, 1])[-n:]  # indices of the top-n by Y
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
