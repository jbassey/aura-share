# scripts/adapters/adapter_generic.py
#
# ─────────────────────────────────────────────────────────────────────────────
# STAGE 5: MANUFACTURING OUTPUT — GENERIC / CANONICAL ADAPTER
# Version: 1.0.0  |  Created: April 22, 2026
# ─────────────────────────────────────────────────────────────────────────────
#
# PURPOSE:
#   The Generic Adapter is the default Comfort Spec output adapter.
#   It performs NO partner-specific translation:
#     - All values remain in millimetres (Aura canonical units)
#     - Field names remain cs_* (Aura canonical names)
#     - No manufacturer codes are applied
#     - Default ±2mm tolerances are used throughout
#
#   This adapter is used:
#     a) For MVP output BEFORE the manufacturing/sewing partner is confirmed
#     b) As an internal design review format
#     c) As a reference output to validate that the Comfort Spec is correct
#        before any partner-specific translation is applied
#
# WHEN TO REPLACE THIS:
#   Once the manufacturing partner is confirmed, create:
#     scripts/adapters/adapter_<partner_id>.py
#   subclassing AdapterBase and supplying a mapping JSON.
#   The generic adapter remains as the fallback default.
#
# OUTPUT FORMAT:
#   translate() returns a list of row dicts with keys:
#     field, code, name, value, unit, tol_plus, tol_minus, note
#   This structure is consumed by export_comfort_spec.py to produce CSV + PDF.
#
# ─────────────────────────────────────────────────────────────────────────────

from __future__ import annotations

from typing import Any

from scripts.adapters.adapter_base import (
    AdapterBase,
    CANONICAL_FIELD_GROUPS,
    DEFAULT_TOLERANCE_MM,
)


# ─────────────────────────────────────────────────────────────────────────────
# FIELD DISPLAY NAMES
# Used so the CSV/PDF output has human-readable labels even without a partner
# mapping table.  These names are Aura-internal and will be replaced by partner
# codes when a real adapter is in use.
# ─────────────────────────────────────────────────────────────────────────────

FIELD_DISPLAY_NAMES: dict[str, str] = {
    # Band
    "cs_band_relax_mm":     "Band Circumference - Relaxed",
    "cs_band_extend_mm":    "Band Circumference - Extended (est.)",
    "cs_band_height_mm":    "Band Height (back wing)",
    "cs_band_taper":        "Torso Taper Index (underbust/bust)",
    # Cup
    "cs_cup_depth_mm":      "Cup Depth",
    "cs_cup_neckline_mm":   "Cup Neckline Arc",
    "cs_cup_underarm_mm":   "Cup Underarm Seam",
    "cs_cup_base_mm":       "Cup Base Width (at IMF)",
    "cs_cup_height_mm":     "Cup Height (IMF to Apex)",
    "cs_across_cup_mm":     "Across Cup (nipple span)",
    # Wire
    "cs_wire_arc_left_mm":  "Wire Channel - Left Arc",
    "cs_wire_arc_right_mm": "Wire Channel - Right Arc",
    "cs_wire_play_mm":      "Wire End Play (factory default)",
    # Gore
    "cs_gore_top_mm":       "Gore Top Width",
    "cs_gore_height_mm":    "Gore Height",
    "cs_gore_base_mm":      "Gore Base Width (curved)",
    # Strap
    "cs_strap_place_mm":    "Strap Placement - Back Offset",
    "cs_strap_slope_deg":   "Shoulder Slope Angle (deg)",
    "cs_strap_len_mm":      "Strap Length (advisory)",
    # Asymmetry
    "cs_asym_index":        "Asymmetry Index (0=symmetric)",
    "cs_cup_delta_l_mm":    "Cup Delta - Left",
    "cs_cup_delta_r_mm":    "Cup Delta - Right",
    # Metadata (not in measurement rows — handled separately in output)
    "cs_scan_id":           "Scan ID",
    "cs_fit_graph_ver":     "Fit Graph Version",
    "cs_maddie_offsets":    "Maddie Offsets Applied",
    "cs_partner_id":        "Partner ID",
    "cs_overall_verdict":   "QA Verdict",
}

# Fields that are non-numeric (metadata group) and are not emitted as
# measurement rows — they appear in the output header/footer instead.
METADATA_FIELDS: set[str] = set(CANONICAL_FIELD_GROUPS["metadata"])

# Fields whose unit is degrees rather than mm.
DEGREE_FIELDS: set[str] = {"cs_strap_slope_deg", "cs_band_taper", "cs_asym_index"}

# Fields that are currently deferred/None due to unfinished gates.
# These will be emitted as rows with a DEFERRED note rather than omitted.
DEFERRED_FIELDS: set[str] = {
    "cs_band_height_mm",    # Sprint 7 mesh section
    "cs_cup_neckline_mm",   # Sprint 7 arc derivation
    "cs_cup_underarm_mm",   # Sprint 7 arc derivation
    "cs_gore_top_mm",       # Sprint 7 new gate
    "cs_gore_height_mm",    # Sprint 7 new gate
    "cs_gore_base_mm",      # Sprint 7 new gate
    "cs_strap_place_mm",    # Sprint 7 / Gate 4
    "cs_strap_slope_deg",   # Sprint 7 / Gate 4 E5
    "cs_strap_len_mm",      # Sprint 7 / Gate 4
}

# Fields that can be populated by mesh-only heuristics when primary landmarks
# are missing. These should remain clearly labeled as advisory.
PROVISIONAL_FIELDS: set[str] = {
    "cs_cup_base_mm",
    "cs_across_cup_mm",
    "cs_gore_top_mm",
    "cs_gore_height_mm",
    "cs_gore_base_mm",
    "cs_strap_place_mm",
    "cs_strap_slope_deg",
    "cs_strap_len_mm",
}


class GenericAdapter(AdapterBase):
    """Canonical passthrough adapter — mm output, no partner codes.

    This is the default adapter used before a manufacturing partner is confirmed.
    It emits all cs_* fields in millimetres with Aura-internal display names
    and default ±2mm tolerances.

    Deferred fields (Gore, Strap, some Cup) are included in the output as rows
    with a 'DEFERRED - Sprint 7' note rather than being silently omitted.
    This ensures the output is audit-complete and stakeholders can see what
    is still pending.
    """

    # Partner ID for the generic adapter.
    # Appears in cs_partner_id and in output file labelling.
    partner_id: str = "generic"

    def translate(self, comfort_spec: dict) -> list[dict[str, Any]]:
        """Translate canonical cs_* dict to output row list (mm, no codes).

        Iterates all canonical measurement fields in group order (band → cup →
        wire → gore → strap → asymmetry).  Metadata fields are excluded from
        rows (they appear in the output header/footer in export_comfort_spec.py).

        Args:
            comfort_spec: Dict of cs_* canonical fields (from build_comfort_spec).

        Returns:
            List of row dicts, each with:
              field     : canonical cs_* field name
              code      : "" (no partner codes for generic adapter)
              name      : Human-readable Aura display name
              value     : Numeric value (mm or deg) or None if deferred
              unit      : "mm" or "deg" or "ratio"
              tol_plus  : +2.0 mm default (or 0.0 for ratios/metadata)
              tol_minus : -2.0 mm default
              note      : "DEFERRED - Sprint 7" if not yet computable,
                          "FACTORY DEFAULT" if hardcoded engineering value,
                          "" otherwise
        """
        rows: list[dict[str, Any]] = []

        # Iterate groups in display order, skipping metadata (handled separately)
        group_order = ["band", "cup", "wire", "gore", "strap", "asymmetry"]

        for group in group_order:
            fields = CANONICAL_FIELD_GROUPS[group]
            for cs_field in fields:
                if cs_field in METADATA_FIELDS:
                    continue  # Metadata goes into header/footer, not rows

                value = comfort_spec.get(cs_field)

                # Determine unit string for this field
                if cs_field in DEGREE_FIELDS:
                    unit = "deg" if "slope" in cs_field else "ratio"
                else:
                    unit = "mm"

                # Tolerances: 0 for dimensionless ratios, default mm otherwise
                if unit in ("ratio",):
                    tol_plus = tol_minus = 0.0
                else:
                    tol_plus, tol_minus = self._get_tolerance(cs_field)

                # Build the note string
                if cs_field in DEFERRED_FIELDS and value is None:
                    note = "DEFERRED - Sprint 7"
                elif cs_field in PROVISIONAL_FIELDS and value is not None:
                    note = "PROVISIONAL - mesh-only estimate; validate with production scans"
                elif cs_field == "cs_wire_play_mm":
                    # Wire play is a hardcoded factory engineering default,
                    # not scan-derived. Flag it so the factory knows to verify.
                    note = "FACTORY DEFAULT (10mm) - verify with partner"
                elif cs_field == "cs_band_extend_mm" and value is not None:
                    note = "ESTIMATE: relaxed × 1.25 (verify stretch ratio)"
                else:
                    note = ""

                rows.append({
                    "field":     cs_field,
                    "code":      "",  # No partner codes in generic adapter
                    "name":      FIELD_DISPLAY_NAMES.get(cs_field, cs_field),
                    "value":     value,
                    "unit":      unit,
                    "tol_plus":  tol_plus,
                    "tol_minus": tol_minus,
                    "note":      note,
                })

        return rows

    def get_metadata(self, comfort_spec: dict) -> dict[str, Any]:
        """Extract the metadata fields for use in output headers/footers.

        Args:
            comfort_spec: Dict of cs_* canonical fields.

        Returns:
            Dict of metadata values (scan_id, version, verdict, etc.)
        """
        return {
            "scan_id":        comfort_spec.get("cs_scan_id",         "unknown"),
            "fit_graph_ver":  comfort_spec.get("cs_fit_graph_ver",   "unknown"),
            "maddie_offsets": comfort_spec.get("cs_maddie_offsets",  {}),
            "partner_id":     comfort_spec.get("cs_partner_id",      "generic"),
            "overall_verdict":comfort_spec.get("cs_overall_verdict", "UNKNOWN"),
            "adapter":        "GenericAdapter v1.0.0 - canonical mm, no partner codes",
        }
