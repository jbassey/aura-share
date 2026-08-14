"""
csv_payload_loader.py
=====================
Loads a Go Aura master dataset CSV and returns a dict keyed by scan UUID
mapping to a measurement payload dict with all values converted to mm.

Usage:
    from tooling.csv_payload_loader import load_csv_payloads

    payloads = load_csv_payloads(Path("path/to/Go Aura Results - Master Dataset.csv"))
    payload  = payloads.get("01044ba0-541d-4e31-8d7b-5009315870af")  # UUID only, no prefix
"""

from __future__ import annotations

import csv
from pathlib import Path

_IN_TO_MM = 25.4
_FT_TO_MM = 304.8


def _parse(val: str) -> float | None:
    """Return float or None for blank / N/A values."""
    v = val.strip()
    if not v or v.upper() == "N/A":
        return None
    try:
        return float(v)
    except ValueError:
        return None


def _band_size(underbust_mm: float) -> float:
    """Standard band-size rounding: nearest even inch, minimum 28."""
    inches = underbust_mm / _IN_TO_MM
    band = round(inches)
    if band % 2 != 0:
        band += 1
    return float(max(28, band))


def load_csv_payloads(csv_path: Path) -> dict[str, dict]:
    """
    Parse the master dataset CSV and return a mapping:
        { scan_uuid (str) : payload_dict }

    All circumference/dimension values are stored in mm.
    Fields with N/A or blank source values are stored as None.
    """
    if not csv_path.exists():
        raise FileNotFoundError(f"CSV not found: {csv_path}")

    payloads: dict[str, dict] = {}

    with open(csv_path, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            scan_id = row.get("Scan ID", "").strip()
            if not scan_id:
                continue

            # ── Circumference measurements (inches → mm) ──────────────────
            chest_in     = _parse(row.get("Chest (inches)", ""))
            underbust_in = _parse(row.get("Underbust (inches)", ""))
            waist_n_in   = _parse(row.get("Waist (Narrowest) (inches)", ""))
            waist_in     = _parse(row.get("Waist (inches)", ""))
            hip_in       = _parse(row.get("Hip Circumference (inches)", ""))

            # ── Chest geometry (inches → mm) ───────────────────────────────
            ap_depth_in  = _parse(row.get("Ant Pos Chest (inches)", ""))
            transverse_in = _parse(row.get("Transverse Chest (inches)", ""))

            # ── Body stature (ft + in → mm) ────────────────────────────────
            ht_ft = _parse(row.get("Body Height (ft)", ""))
            ht_in = _parse(row.get("Body Height (in)", ""))
            height_mm = None
            if ht_ft is not None and ht_in is not None:
                height_mm = round(ht_ft * _FT_TO_MM + ht_in * _IN_TO_MM, 1)
            elif ht_ft is not None:
                height_mm = round(ht_ft * _FT_TO_MM, 1)

            weight_lb = _parse(row.get("Body Weight (lb)", ""))

            # ── Compute mm values ──────────────────────────────────────────
            bust_circ_mm      = round(chest_in     * _IN_TO_MM, 1) if chest_in     else None
            underbust_circ_mm = round(underbust_in * _IN_TO_MM, 1) if underbust_in else None
            waist_narrow_mm   = round(waist_n_in   * _IN_TO_MM, 1) if waist_n_in   else None
            waist_mm          = round(waist_in     * _IN_TO_MM, 1) if waist_in     else None
            hip_circ_mm       = round(hip_in       * _IN_TO_MM, 1) if hip_in       else None
            ap_depth_mm       = round(ap_depth_in  * _IN_TO_MM, 1) if ap_depth_in  else None
            transverse_mm     = round(transverse_in * _IN_TO_MM, 1) if transverse_in else None

            band_size = _band_size(underbust_circ_mm) if underbust_circ_mm else None

            payloads[scan_id] = {
                # Direct ground-truth circumferences
                "bust_circ_mm":       bust_circ_mm,
                "underbust_circ_mm":  underbust_circ_mm,
                "waist_circ_mm":      waist_narrow_mm or waist_mm,
                "hip_circ_mm":        hip_circ_mm,
                # Chest geometry
                "rib_cage_ap_depth_mm": ap_depth_mm,
                "rib_cage_width_mm":    transverse_mm,
                # Band size (derived from underbust when available)
                "band_size_inches":   band_size,
                # Stature
                "body_height_mm":     height_mm,
                "body_weight_lb":     weight_lb,
                # Subject metadata
                "subject": {
                    "scan_date":  row.get("Scan Date", "").strip(),
                    "first_name": row.get("First Name", "").strip(),
                    "last_name":  row.get("Last Name", "").strip(),
                    "gender":     row.get("Gender", "").strip(),
                    "age_years":  _parse(row.get("Age (years)", "")),
                    "athlete_id": row.get("Athlete ID", "").strip(),
                },
            }

    return payloads
