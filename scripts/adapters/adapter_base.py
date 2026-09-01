# scripts/adapters/adapter_base.py
#
# ─────────────────────────────────────────────────────────────────────────────
# STAGE 5: MANUFACTURING OUTPUT — ADAPTER BASE CLASS
# Version: 1.0.0  |  Created: April 22, 2026
# ─────────────────────────────────────────────────────────────────────────────
#
# PURPOSE:
#   Abstract base class that defines the interface every factory adapter must
#   implement.  It provides:
#     - Canonical Comfort Spec field definitions and expected keys
#     - Unit conversion helpers (mm → inches, fractional notation)
#     - A structured translation contract (translate method)
#     - CSV and PDF export stubs (implemented in export_comfort_spec.py)
#
# WHY AN ABSTRACT BASE CLASS?
#   Every manufacturing partner has different field codes, units, and tolerance
#   conventions.  A shared base class enforces a consistent interface so that
#   export_comfort_spec.py can call any adapter identically, regardless of which
#   partner is active.  New partners are added by subclassing — nothing else in
#   the pipeline needs to change.
#
# CANONICAL COMFORT SPEC FIELD GROUPS (cs_* prefix, always mm):
#
#   Group A — Band
#     cs_band_relax_mm    : Band circumference relaxed (from A1 underbust_circ_mm)
#     cs_band_extend_mm   : Band circumference extended (stretch target, derived)
#     cs_band_height_mm   : Band vertical height at back wing (derived from mesh)
#     cs_band_taper       : Torso taper index = A1 / A2 (dimensionless ratio)
#
#   Group B — Cup
#     cs_cup_depth_mm     : Cup depth (from projection_depth_mm, Gate 1)
#     cs_cup_neckline_mm  : Cup neckline arc (approx from Gate 2 arc + apex)
#     cs_cup_underarm_mm  : Cup underarm seam (lateral arc IMF → apex)
#     cs_cup_base_mm      : Cup base width (from D4 imf_span_mm, Gate 2)
#     cs_cup_height_mm    : Cup height (from B4 base_height_mm, Gate 1)
#     cs_across_cup_mm    : Horizontal span across cup (from C1 nipple_span_mm)
#
#   Group C — Wire Channel
#     cs_wire_arc_left_mm : Left wire channel arc (from D2 imf_arc_left_mm)
#     cs_wire_arc_right_mm: Right wire channel arc (from D3 imf_arc_right_mm)
#     cs_wire_play_mm     : Wire end play clearance (factory default ~10mm until
#                           scan-derived computation is added in a later sprint)
#
#   Group D — Gore  [PLACEHOLDER — Sprint 7 gate addition required]
#     cs_gore_top_mm      : Gore top width (SN-to-nipple midpoint width)
#     cs_gore_height_mm   : Gore height (SN Y → IMF Y distance)
#     cs_gore_base_mm     : Gore base width curved (from D4 + midline split)
#
#   Group E — Strap  [cs_strap_slope_deg depends on Gate 4 E5, Sprint 7]
#     cs_strap_place_mm   : Strap placement back offset (from E5 when live)
#     cs_strap_slope_deg  : Shoulder slope angle (from E5 shoulder_slope_deg)
#     cs_strap_len_mm     : Strap length advisory (shoulder-to-apex arc)
#
#   Group F — Asymmetry
#     cs_asym_index       : Left/right asymmetry index (post Gate 1+2)
#     cs_cup_delta_l_mm   : Left cup delta from symmetric baseline
#     cs_cup_delta_r_mm   : Right cup delta from symmetric baseline
#
#   Group G — Metadata
#     cs_scan_id          : FitMatch scan identifier
#     cs_fit_graph_ver    : Fit Graph payload version (e.g. "0.3.2")
#     cs_maddie_offsets   : Dict of applied Maddie adjustment vectors
#     cs_partner_id       : Manufacturing partner code (empty until confirmed)
#     cs_overall_verdict  : PASS / WARN / FAIL from Fit Graph diagnostics
#
# FITMATACH DATA CONSTRAINT — LANDMARK GAP (confirmed April 22, 2026):
#   FitMatch delivers raw OBJ mesh geometry ONLY.  There is NO anatomical
#   labeling in their data — no named SN, IMF, MAL, nipple, or shoulder points.
#   Every cs_* field below ultimately traces back to landmarks that Aura must
#   derive algorithmically from raw vertex geometry (Sprint 6, scripts/
#   geometric_auditor.py + landmark_validator.py).  Until Sprint 6 landmark
#   detection runs on a live FitMatch scan, all values are computed from
#   the demo JSON payload only.  See manifold9_techpack_brief.txt Section 1.5.
#
# FIELD-TO-FIT-GRAPH MAPPING (cross-reference manifold5 and manifold9):
#   cs_band_relax_mm    ← measurements.underbust_circ_mm  (Gate 3, A1)
#   cs_cup_depth_mm     ← measurements.projection_depth_mm (Gate 1)
#   cs_cup_height_mm    ← measurements.base_height_mm      (Gate 1, B4)
#   cs_cup_base_mm      ← measurements.imf_span_mm         (Gate 2, D4)
#   cs_across_cup_mm    ← measurements.nipple_span_mm      (Gate 1, C1)
#   cs_wire_arc_left_mm ← measurements.imf_arc_left_mm     (Gate 2, D2) — Aura-derived IMF
#   cs_wire_arc_right_mm← measurements.imf_arc_right_mm    (Gate 2, D3) — Aura-derived IMF
#   cs_strap_slope_deg  ← measurements.shoulder_slope_deg  (Gate 4, E5 — null Sprint 6)
#   cs_gore_*           ← TBD new gate, Sprint 7
#   NOTE: ALL upstream gate values depend on Aura landmark detection, not FitMatch labels.
#
# TOLERANCE POLICY:
#   The canonical layer ships Aura-computed values + confidence flags.
#   Default tolerance = ±2mm for all fields if no partner override is present.
#   Partner adapters override tolerances from their mapping table JSON.
#
# GRADING POLICY:
#   MVP: one spec per scan (individual fit, no grading).
#   Post-MVP: Aura will compute a grade ladder from the base scan.
#
# ─────────────────────────────────────────────────────────────────────────────

from __future__ import annotations

import json
import math
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any


# ─────────────────────────────────────────────────────────────────────────────
# CONSTANTS
# ─────────────────────────────────────────────────────────────────────────────

# Default tolerance (mm) applied to any field not overridden by partner table.
# Set at ±2mm based on typical bra manufacturing precision for MVP review.
DEFAULT_TOLERANCE_MM: float = 2.0

# Inches per millimetre — used for converting to imperial partner specs.
MM_PER_INCH: float = 25.4

# All canonical cs_* fields in their expected groups.
# Adapters should reference this to ensure complete output coverage.
CANONICAL_FIELD_GROUPS: dict[str, list[str]] = {
    "band":      ["cs_band_relax_mm", "cs_band_extend_mm",
                  "cs_band_height_mm", "cs_band_taper"],
    "cup":       ["cs_cup_depth_mm", "cs_cup_neckline_mm",
                  "cs_cup_underarm_mm", "cs_cup_base_mm",
                  "cs_cup_height_mm", "cs_across_cup_mm"],
    "wire":      ["cs_wire_arc_left_mm", "cs_wire_arc_right_mm",
                  "cs_wire_play_mm"],
    "gore":      ["cs_gore_top_mm", "cs_gore_height_mm",
                  "cs_gore_base_mm"],          # Sprint 7 gate addition
    "strap":     ["cs_strap_place_mm", "cs_strap_slope_deg",
                  "cs_strap_len_mm"],          # E5 null until Gate 4 Sprint 7
    "asymmetry": ["cs_asym_index", "cs_cup_delta_l_mm", "cs_cup_delta_r_mm"],
    "metadata":  ["cs_scan_id", "cs_fit_graph_ver", "cs_maddie_offsets",
                  "cs_partner_id", "cs_overall_verdict"],
}

# Flat list of all canonical fields, used for validation and CSV headers.
ALL_CANONICAL_FIELDS: list[str] = [
    f for fields in CANONICAL_FIELD_GROUPS.values() for f in fields
]


# ─────────────────────────────────────────────────────────────────────────────
# UNIT CONVERSION HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def mm_to_inches(value_mm: float) -> float:
    """Convert millimetres to decimal inches.

    Args:
        value_mm: Measurement in millimetres.

    Returns:
        Measurement in decimal inches.

    Example:
        mm_to_inches(25.4) → 1.0
    """
    return value_mm / MM_PER_INCH


def inches_to_fraction(value_inches: float, denominator: int = 16) -> str:
    """Convert decimal inches to a fractional string (e.g. 1.0625 → '1 1/16').

    This is the notation used by most US/UK bra manufacturing tech packs
    (e.g. Victoria's Secret internal spec uses fractions like '5/8', '3/16').

    Args:
        value_inches : Decimal inches value.
        denominator  : Fraction resolution. Default 16 gives 1/16" precision,
                       matching the VS tech pack reference.

    Returns:
        String in the form "whole numerator/denominator" or "whole" if exact.
        Returns empty string if value is None or non-positive.

    Example:
        inches_to_fraction(1.0625) → '1 1/16'
        inches_to_fraction(0.625)  → '5/8'  (after simplification)
    """
    if value_inches is None or value_inches <= 0:
        return ""

    whole = int(value_inches)
    fractional = value_inches - whole
    numerator = round(fractional * denominator)

    # Simplify the fraction by dividing by GCD
    if numerator > 0:
        gcd = math.gcd(numerator, denominator)
        numerator //= gcd
        denom_simplified = denominator // gcd
        frac_str = f"{numerator}/{denom_simplified}"
        return f"{whole} {frac_str}".strip() if whole > 0 else frac_str
    else:
        return str(whole)


def mm_to_inches_fraction(value_mm: float, denominator: int = 16) -> str:
    """Convenience: convert mm directly to fractional inches string.

    Args:
        value_mm    : Value in millimetres.
        denominator : Fraction resolution (default 1/16").

    Returns:
        Fractional inches string (e.g. '6 3/4').
    """
    return inches_to_fraction(mm_to_inches(value_mm), denominator)


# ─────────────────────────────────────────────────────────────────────────────
# COMFORT SPEC BUILDER — converts Fit Graph payload → canonical cs_* dict
# ─────────────────────────────────────────────────────────────────────────────

# Band elastic stretch, measured from on-body tracking sheets (2026-08-31).
# Observed ratios: 1.057 / 1.134 / 1.134 / 1.209 (n=4). Revisit as data grows.
BAND_STRETCH_RATIO = 1.134

# Plausibility envelopes for provisional gore estimates, in mm.
# These guard against absurd output; they must stay wide enough that normal
# anatomy never sits on a bound, otherwise the field stops tracking the scan.
GORE_BASE_RANGE_MM = (10.0, 120.0)
GORE_TOP_RANGE_MM = (2.0, 60.0)
# Cap kept at 90 mm: the cup-height fallback below overshoots against measured
# gore heights (mean ~57 mm, n=3), and there is not yet enough ground truth to
# retune the coefficient itself.
GORE_HEIGHT_RANGE_MM = (15.0, 90.0)


def _clamp(value: float, bounds: tuple[float, float]) -> float:
    low, high = bounds
    return max(low, min(high, value))


def build_comfort_spec(fit_graph_payload: dict) -> dict[str, Any]:
    """Map a Stage 2/4 Fit Graph JSON payload to the canonical Comfort Spec.

    This function is the bridge between the Fit Graph measurement universe
    (gate-based, anatomical field names) and the manufacturing output universe
    (component-group field names with cs_* prefix).

    It does NOT perform any computation — all maths happened in Stage 2 gates
    and Stage 4 Maddie offsets.  This is a pure rename/restructure operation.

    Fields that depend on deferred gates (E5, gore) are set to None with a
    note. They will be populated automatically once those gates are live.

    Args:
        fit_graph_payload: The JSON dict produced by fit_graph.py (v0.3.2+).
                           Expected keys: "measurements", "quality",
                           "mesh_filename", "version".

    Returns:
        Dict with all cs_* keys. Values are floats (mm), None if not yet
        computable, or string/dict for metadata fields.
    """
    # Support both the older flat "measurements" dict format and the current
    # nested format (circumferential / vertical_distances / horizontal_distances
    # / breast_geometry / derived).
    if "measurements" in fit_graph_payload:
        _flat     = fit_graph_payload["measurements"]
        m_circ    = _flat
        m_vert    = _flat
        m_horiz   = _flat
        m_breast  = _flat
        m_derived = _flat
    else:
        m_circ    = fit_graph_payload.get("circumferential",     {})
        m_vert    = fit_graph_payload.get("vertical_distances",  {})
        m_horiz   = fit_graph_payload.get("horizontal_distances",{})
        m_breast  = fit_graph_payload.get("breast_geometry",     {})
        m_derived = fit_graph_payload.get("derived",             {})
    q = fit_graph_payload.get("quality", {})

    # ── Group A: Band ─────────────────────────────────────────────────────
    # cs_band_relax_mm: relaxed band circumference = underbust circumference
    #   at IMF level (Gate 3, A1). This is the primary band size driver.

    band_relax = m_circ.get("underbust_circ_mm")  # circumferential.underbust_circ_mm

    # cs_band_extend_mm: extended (stretched) band target.
    #   Ratio measured from on-body tracking sheets (2026-08-31): mean 1.134
    #   across 4 models, replacing the previous 1.25 industry placeholder.
    band_extend = (band_relax * BAND_STRETCH_RATIO) if band_relax else None

    # cs_band_height_mm: vertical height of the back band.
    #   Not yet extracted by any gate. Fallback: heuristic based on underbust circumference.
    #   Industry standard: 0.08–0.10 × underbust_circ_mm (typically 80–100mm for sizes 34–44).
    band_height = None
    if band_relax is not None:
        # Fallback heuristic: 9% of underbust circumference
        band_height = round(band_relax * 0.09, 1)

    # cs_band_taper: torso taper index = underbust / bust circumference.
    #   Values < 1.0 = normal taper. Values > 1.0 = reverse taper (rare).
    #   Used to flag band ride-up risk in Pressure/Comfort Physics (5.18).

    bust_circ  = m_circ.get("bust_circ_mm")
    band_taper = m_derived.get("torso_taper_ratio") or (
        (band_relax / bust_circ) if (band_relax and bust_circ) else None
    )

    # ── Group B: Cup ──────────────────────────────────────────────────────
    # cs_cup_depth_mm: perpendicular distance from apex to chest wall plane.
    #   Sourced from Gate 1 projection_depth_mm. Primary cup volume driver.

    cup_depth = m_breast.get("projection_depth_mm")  # breast_geometry.projection_depth_mm

    # cs_cup_base_mm: horizontal width of the cup base at IMF level.
    #   Primary source: Gate 2 imf_span_mm (D4).
    #   Provisional fallback: 0.90 * average wire arc when IMF span is missing.

    cup_base = m_horiz.get("imf_span_mm")  # horizontal_distances.imf_span_mm

    # cs_cup_neckline_mm: arc length of cup neckline edge (incl wire channel).
    #   Fallback: estimate from shoulder span at SN level.
    #   Uses landmarks if available; otherwise defaults to cup_base estimate.
    cup_neckline = None
    lm = fit_graph_payload.get("landmarks", {})
    if lm.get("shoulder_left") and lm.get("shoulder_right"):
        # Shoulder span at SN level (X coordinates, in metres)
        shoulder_left_x = lm["shoulder_left"][0]
        shoulder_right_x = lm["shoulder_right"][0]
        cup_neckline = round(abs(shoulder_left_x - shoulder_right_x) * 1000, 1)
    elif cup_base is not None:
        # Fallback: neckline ≈ 0.85 × cup base (typical proportion)
        cup_neckline = round(cup_base * 0.85, 1)

    # cs_cup_underarm_mm: cup underarm seam length.
    #   Fallback: estimate from MAL (mid-axillary line) lateral distances.
    #   Uses landmarks if available; otherwise proportional fallback.
    cup_underarm = None
    if lm.get("mal_left") and lm.get("mal_right"):
        # Average distance from midline (X=0) to each MAL, in millimetres
        mal_left_x = abs(lm["mal_left"][0]) * 1000
        mal_right_x = abs(lm["mal_right"][0]) * 1000
        cup_underarm = round((mal_left_x + mal_right_x) / 2.0, 1)
    elif cup_base is not None:
        # Fallback: underarm arc ≈ 0.9 × cup base (typical proportion)
        cup_underarm = round(cup_base * 0.9, 1)

    # cs_cup_height_mm: vertical height of the cup from IMF to apex.
    #   Sourced from Gate 1 base_height_mm (B4).

    cup_height = m_vert.get("base_height_mm")  # vertical_distances.base_height_mm

    # cs_across_cup_mm: horizontal span across both cups (nipple to nipple).
    #   Primary source: Gate 1 / C1 nipple_span_mm.
    #   Provisional fallback: 1.15 * cup_base.

    across_cup = m_horiz.get("nipple_span_mm")  # horizontal_distances.nipple_span_mm

    # ── Group C: Wire Channel ─────────────────────────────────────────────
    # cs_wire_arc_left_mm: left IMF arc length = left wire channel sweep.
    #   Sourced from Gate 2 imf_arc_left_mm (D2). Direct match to VS code 1263.

    wire_left = m_breast.get("imf_arc_left_mm")  # breast_geometry.imf_arc_left_mm

    # cs_wire_arc_right_mm: right IMF arc length = right wire channel sweep.
    #   Sourced from Gate 2 imf_arc_right_mm (D3).

    wire_right = m_breast.get("imf_arc_right_mm")  # breast_geometry.imf_arc_right_mm

    # cs_wire_play_mm: clearance at each end of the wire inside the channel.
    #   ~10mm is a factory-standard default for underwire bras.
    #   This is not scan-derived — it is a manufacturing constant until
    #   a material/channel-specific study determines scan-derived values.
    wire_play = 10.0  # mm — factory default per VS tech pack code 1264 (~9.5mm)

    # Provisional cup fallbacks if primary landmarks are missing.
    if cup_base is None and wire_left is not None and wire_right is not None:
        cup_base = round(((wire_left + wire_right) / 2.0) * 0.90, 1)

    if across_cup is None and cup_base is not None:
        across_cup = round(cup_base * 1.15, 1)

    # ── Group D: Gore ─────────────────────────────────────────────────────
    # Provisional mesh-only estimates for center-front gore geometry.
    # These are advisory and should be validated with partner tech-pack rules.
    # VS tech pack reference codes: 1225 (top width), 1222 (height), 1219 (base).
    sn_to_imf_vertical = m_vert.get("sn_to_imf_vertical_mm")

    gore_base = None
    if cup_base is not None:
        # Center-front base is typically a fraction of cup base width.
        gore_base = round(_clamp(cup_base * 0.30, GORE_BASE_RANGE_MM), 1)

    gore_top = None
    if gore_base is not None:
        # Gore narrows toward top on most constructions.
        gore_top = round(_clamp(gore_base * 0.70, GORE_TOP_RANGE_MM), 1)

    gore_height = None
    if sn_to_imf_vertical is not None:
        # Approximate center-front height as a portion of SN->IMF vertical.
        gore_height = round(_clamp(sn_to_imf_vertical * 0.30, GORE_HEIGHT_RANGE_MM), 1)
    elif cup_height is not None:
        # In practice this fallback always runs: no gate currently emits
        # sn_to_imf_vertical_mm, so the branch above is unreachable today.
        gore_height = round(_clamp(cup_height * 0.30, GORE_HEIGHT_RANGE_MM), 1)

    # ── Group E: Strap ────────────────────────────────────────────────────
    # cs_strap_slope_deg: shoulder slope angle.
    #   Fallback: compute from UPA to shoulder landmarks (atan2 from vertical).
    #   Uses landmarks if available; otherwise None until Gate 4 is live.
    strap_slope = m_derived.get("shoulder_slope_deg")  # None until Gate 4 Sprint 7
    if strap_slope is None and lm.get("shoulder_left") and lm.get("uPA_left") and \
                               lm.get("shoulder_right") and lm.get("uPA_right"):
        import numpy as np
        # Left strap angle: from UPA_left to shoulder_left
        upa_left_x = lm["uPA_left"][0]
        upa_left_y = lm["uPA_left"][1]
        shoulder_left_x = lm["shoulder_left"][0]
        shoulder_left_y = lm["shoulder_left"][1]
        delta_x_left = abs(shoulder_left_x - upa_left_x) * 1000  # mm
        delta_y_left = abs(shoulder_left_y - upa_left_y) * 1000  # mm
        angle_left = float(np.degrees(np.arctan2(delta_x_left, delta_y_left)))
        
        # Right strap angle: from UPA_right to shoulder_right
        upa_right_x = lm["uPA_right"][0]
        upa_right_y = lm["uPA_right"][1]
        shoulder_right_x = lm["shoulder_right"][0]
        shoulder_right_y = lm["shoulder_right"][1]
        delta_x_right = abs(shoulder_right_x - upa_right_x) * 1000  # mm
        delta_y_right = abs(shoulder_right_y - upa_right_y) * 1000  # mm
        angle_right = float(np.degrees(np.arctan2(delta_x_right, delta_y_right)))
        
        # Average of left and right
        strap_slope = round((angle_left + angle_right) / 2.0, 1)

    # cs_strap_place_mm: back strap placement offset from hook-and-eye.
    #   Provisional estimate from rib cage width + shoulder slope.
    rib_cage_width = m_circ.get("rib_cage_width_mm") or m_derived.get("rib_cage_width_mm")
    strap_place = None
    if rib_cage_width is not None:
        slope_factor = 1.0
        if isinstance(strap_slope, (int, float)):
            slope_factor = max(0.85, min(1.15, float(strap_slope) / 20.0))
        strap_place = round(max(35.0, min(140.0, rib_cage_width * 0.30 * slope_factor)), 1)

    # cs_strap_len_mm: advisory total strap length.
    #   Provisional estimate based on cup geometry and strap placement proxy.
    strap_len = None
    if cup_height is not None and cup_depth is not None:
        place_component = strap_place if strap_place is not None else 80.0
        strap_len = round(max(220.0, min(650.0, cup_height + cup_depth + (0.5 * place_component))), 1)

    # ── Group F: Asymmetry ────────────────────────────────────────────────
    # cs_asym_index: overall left-right asymmetry score (0=symmetric).
    #   Derived from left/right arc difference as a fraction of average arc.
    asym_index = None   # DEFERRED RC-5: auto-populates when wire arcs live (Sprint 6). No new code.
    cup_delta_l = None  # DEFERRED RC-5: same as asym_index.
    cup_delta_r = None  # DEFERRED RC-5: same as asym_index.
    if wire_left is not None and wire_right is not None:
        avg_arc = (wire_left + wire_right) / 2.0
        delta = abs(wire_left - wire_right)
        # Asymmetry index: 0.0 = perfectly symmetric, 1.0 = fully asymmetric.
        asym_index = round(delta / avg_arc, 3) if avg_arc > 0 else None
        # Cup deltas: positive = larger side, negative = smaller side.
        midpoint = (wire_left + wire_right) / 2.0
        cup_delta_l = round(wire_left  - midpoint, 1)
        cup_delta_r = round(wire_right - midpoint, 1)

    # ── Group G: Metadata ─────────────────────────────────────────────────
    scan_id       = fit_graph_payload.get("mesh_filename", "unknown")
    scan_id       = fit_graph_payload.get("scan_id") or fit_graph_payload.get("mesh_filename", "unknown")
    fit_graph_ver = fit_graph_payload.get("pipeline_version") or fit_graph_payload.get("version", "unknown")
    # Maddie offsets: populated at Stage 4. If bypass run (demo), will be empty.
    maddie_offsets = fit_graph_payload.get("maddie_offsets", {})
    overall_verdict = q.get("overall_verdict", "UNKNOWN")

    return {
        # Band
        "cs_band_relax_mm":     band_relax,
        "cs_band_extend_mm":    round(band_extend, 1) if band_extend else None,
        "cs_band_height_mm":    band_height,
        "cs_band_taper":        round(band_taper, 3) if band_taper else None,
        # Cup
        "cs_cup_depth_mm":      cup_depth,
        "cs_cup_neckline_mm":   cup_neckline,
        "cs_cup_underarm_mm":   cup_underarm,
        "cs_cup_base_mm":       cup_base,
        "cs_cup_height_mm":     cup_height,
        "cs_across_cup_mm":     across_cup,
        # Wire
        "cs_wire_arc_left_mm":  wire_left,
        "cs_wire_arc_right_mm": wire_right,
        "cs_wire_play_mm":      wire_play,
        # Gore (Sprint 7)
        "cs_gore_top_mm":       gore_top,
        "cs_gore_height_mm":    gore_height,
        "cs_gore_base_mm":      gore_base,
        # Strap (Sprint 7 / Gate 4)
        "cs_strap_place_mm":    strap_place,
        "cs_strap_slope_deg":   strap_slope,
        "cs_strap_len_mm":      strap_len,
        # Asymmetry
        "cs_asym_index":        asym_index,
        "cs_cup_delta_l_mm":    cup_delta_l,
        "cs_cup_delta_r_mm":    cup_delta_r,
        # Metadata
        "cs_scan_id":           scan_id,
        "cs_fit_graph_ver":     fit_graph_ver,
        "cs_maddie_offsets":    maddie_offsets,
        "cs_partner_id":        "",  # Populated by adapter after partner confirmed
        "cs_overall_verdict":   overall_verdict,
    }


# ─────────────────────────────────────────────────────────────────────────────
# ADAPTER BASE CLASS
# ─────────────────────────────────────────────────────────────────────────────

class AdapterBase(ABC):
    """Abstract base class for all manufacturing partner adapters.

    Subclass this for each confirmed manufacturing/sewing partner.
    Override `partner_id`, `_load_mapping`, and `translate`.

    The base class provides:
      - build_comfort_spec() — converts Fit Graph payload to cs_* dict
      - Unit conversion helpers (mm_to_inches_fraction etc.)
      - A validate() method to flag missing required fields
      - Abstract translate() that subclasses must implement
    """

    # Override in each subclass with the partner's short identifier.
    # Used as file prefix for mapping tables and in output metadata.
    partner_id: str = "generic"

    # Path to the adapters package (for locating mapping JSON files).
    _BASE_DIR = Path(__file__).parent

    def __init__(self) -> None:
        """Initialise adapter and load the partner mapping table if one exists.

        Mapping tables live at:
            scripts/adapters/mappings/<partner_id>_mapping.json

        If no mapping file exists (as for the generic adapter), mapping is empty
        and the adapter outputs canonical cs_* fields with no code translation.
        """
        self._mapping: dict[str, dict] = {}
        mapping_path = self._BASE_DIR / "mappings" / f"{self.partner_id}_mapping.json"
        if mapping_path.exists():
            with open(mapping_path, encoding="utf-8") as f:
                self._mapping = json.load(f)

    def build_comfort_spec(self, fit_graph_payload: dict) -> dict:
        """Convert Fit Graph JSON payload to canonical Comfort Spec dict.

        Delegates to the module-level build_comfort_spec() function.
        Included here so adapters can call self.build_comfort_spec() directly.

        Args:
            fit_graph_payload: Full Fit Graph JSON (from fit_graph.py output).

        Returns:
            Dict of all cs_* canonical fields.
        """
        spec = build_comfort_spec(fit_graph_payload)
        spec["cs_partner_id"] = self.partner_id
        return spec

    def validate(self, comfort_spec: dict) -> list[str]:
        """Check the Comfort Spec for missing required fields.

        A field is considered 'missing' if its value is None AND it is in the
        core required set (band + cup groups — the minimum viable spec).

        Args:
            comfort_spec: Dict of cs_* fields (output of build_comfort_spec).

        Returns:
            List of field names with missing (None) values. Empty list = clean.
        """
        # Minimum required fields for a usable manufacturing output.
        # Gore and strap are advisory until partner spec confirms requirements.
        required_core = [
            "cs_band_relax_mm",
            "cs_cup_depth_mm",
            "cs_cup_height_mm",
            "cs_cup_base_mm",
            "cs_wire_arc_left_mm",
            "cs_wire_arc_right_mm",
        ]
        return [f for f in required_core if comfort_spec.get(f) is None]

    @abstractmethod
    def translate(self, comfort_spec: dict) -> dict:
        """Translate canonical cs_* fields to partner-specific output format.

        Each partner subclass must implement this method.  It should:
          1. Map cs_* field names to partner measurement codes
          2. Convert units (mm → inches or other)
          3. Apply partner-specific tolerances from the mapping table
          4. Return a list of row dicts ready for CSV/PDF output

        Args:
            comfort_spec: Dict of canonical cs_* fields (from build_comfort_spec).

        Returns:
            List of row dicts, each with keys:
              - 'field'     : Aura canonical field name (cs_*)
              - 'code'      : Partner measurement code (e.g. "1271") or ""
              - 'name'      : Partner field name or Aura field name if no mapping
              - 'value'     : Numeric value in partner units
              - 'unit'      : Unit string (e.g. "mm" or "in")
              - 'tol_plus'  : Tolerance + (in partner units)
              - 'tol_minus' : Tolerance - (in partner units)
              - 'note'      : Any flag (e.g. "DEFERRED", "FACTORY DEFAULT")
        """

    def _get_tolerance(self, cs_field: str, default_mm: float = DEFAULT_TOLERANCE_MM
                       ) -> tuple[float, float]:
        """Retrieve partner tolerance for a field, or return Aura default.

        Args:
            cs_field   : Canonical cs_* field name.
            default_mm : Default tolerance in mm if no partner override.

        Returns:
            Tuple of (tol_plus, tol_minus) in mm.
        """
        entry = self._mapping.get(cs_field, {})
        tol_plus  = entry.get("tol_plus_mm",  default_mm)
        tol_minus = entry.get("tol_minus_mm", default_mm)
        return float(tol_plus), float(tol_minus)

    def _get_partner_code(self, cs_field: str) -> str:
        """Return the partner's measurement code for a cs_* field.

        Args:
            cs_field: Canonical cs_* field name.

        Returns:
            Partner code string (e.g. "1271") or empty string if no mapping.
        """
        return self._mapping.get(cs_field, {}).get("mfg_code", "")

    def _get_partner_name(self, cs_field: str) -> str:
        """Return the partner's display name for a cs_* field.

        Falls back to the Aura cs_* field name if no mapping entry exists.

        Args:
            cs_field: Canonical cs_* field name.

        Returns:
            Partner field name string.
        """
        return self._mapping.get(cs_field, {}).get("mfg_name", cs_field)

    def audit_standard_keys(
        self, measurements: dict[str, Any]
    ) -> dict[str, list[str]]:
        """Audit a measurement payload against the 59-key QuadraScan standard list.

        Compares the incoming measurement keys against the confirmed standard
        output list from GoAura_QuadraScan Measurement List_061726.xlsx.
        Returns which keys are present, missing, and which are extras outside
        the standard list (Aura-internal or personalized fields).

        This is Phase 1 contract enforcement: the pipeline should flag
        missing standard keys as warnings so scan quality is always visible.

        Args:
            measurements: Flat dict of incoming measurement keys and values
                          (from FitMatch payload or merged pipeline output).

        Returns:
            Dict with three lists:
              "present":  standard keys found in measurements.
              "missing":  standard keys absent from measurements.
              "extra":    keys in measurements not in the standard list.
        """
        # The 59 keys confirmed from the attached QuadraScan measurement list.
        quadrascan_standard: frozenset = frozenset({
            "torso.shoulder_breadth",
            "torso.anterior_posterior_chest_breadth",
            "torso.transverse_chest_breadth",
            "torso.waist_breadth",
            "torso.hip_breadth",
            "arm.elbow_breadth",
            "arm.elbow_breadth_left",
            "arm.elbow_breadth_right",
            "user_inputs.height_ft",
            "user_inputs.height_in",
            "height.body_height",
            "user_inputs.weight",
            "physique_metrics.weight",
            "physique_metrics.bmi",
            "physique_metrics.bri",
            "ratios.waist_to_height_ratio",
            "ratios.waist_to_hip_ratio",
            "physique_metrics.phv",
            "height.predicted_adult_height_parents",
            "height.seated_height",
            "ratios.seated_to_standing_ratio",
            "physique_metrics.lean_mass",
            "physique_metrics.total_fat",
            "physique_metrics.total_fat_percent",
            "physique_metrics.bone_mineral_content",
            "ratios.muscle_to_bone_ratio",
            "arm.wingspan",
            "height.shoulder_height",
            "ratios.shoulder_to_hip_ratio",
            "legs.leg_length",
            "legs.leg_length_left",
            "legs.leg_length_right",
            "arm.arm_length",
            "arm.arm_length_left",
            "arm.arm_length_right",
            "torso.hip_circumference",
            "legs.upper_thigh_circumference",
            "legs.upper_thigh_circumference_left",
            "legs.upper_thigh_circumference_right",
            "legs.mid_thigh_circumference",
            "legs.mid_thigh_circumference_left",
            "legs.mid_thigh_circumference_right",
            "legs.calf_circumference",
            "legs.calf_circumference_left",
            "legs.calf_circumference_right",
            "legs.ankle_circumference",
            "legs.ankle_circumference_left",
            "legs.ankle_circumference_right",
            "torso.chest_circumference",
            "torso.waist_circumference",
            "torso.narrowest_waist_circumference",
            "arm.upper_arm_circumference",
            "arm.upper_arm_circumference_left",
            "arm.upper_arm_circumference_right",
            "arm.forearm_circumference",
            "arm.forearm_circumference_left",
            "arm.forearm_circumference_right",
            "arm.wrist_circumference_left",
            "arm.wrist_circumference_right",
        })

        incoming_keys = set(measurements.keys())
        present = sorted(quadrascan_standard & incoming_keys)
        missing = sorted(quadrascan_standard - incoming_keys)
        extra   = sorted(incoming_keys - quadrascan_standard)

        return {
            "present": present,
            "missing": missing,
            "extra": extra,
        }
