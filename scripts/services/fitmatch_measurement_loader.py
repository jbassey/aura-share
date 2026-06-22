"""
FitMatch measurement loader
===========================

Supports both:
  - JSON payloads (existing Phase 1 contract path)
  - CSV exports from FitMatch sample scans (Field,Value,Unit format)

CSV values are normalized to the canonical FitMatch measurement keys used by
the Aura pipeline. Length/circumference values in inches are converted to
metres so existing FitGraphService scaling remains consistent.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, Optional


INCH_TO_METRE = 0.0254
LB_TO_KG = 0.45359237


def _to_float(value: str) -> Optional[float]:
    """Parse numeric CSV cell text; return None for blank/N/A/non-numeric."""
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"n/a", "na", "none", "null"}:
        return None
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _inches_to_metres(value: float) -> float:
    return float(value) * INCH_TO_METRE


CSV_TO_CANONICAL_MAP: Dict[str, str] = {
    "Ant Pos Chest": "torso.anterior_posterior_chest_breadth",
    "Transverse Chest": "torso.transverse_chest_breadth",
    "Waist": "torso.waist_breadth",
    "Hip Breadth": "torso.hip_breadth",
    "Body Roundness Index (BRI)": "physique_metrics.bri",
    "Waist to Hip Ratio": "ratios.waist_to_hip_ratio",
    "Seated Height": "height.seated_height",
    "Wing Span": "arm.wingspan",
    "Leg Length (Left)": "legs.leg_length_left",
    "Leg Length (Right)": "legs.leg_length_right",
    "Hip Circumference": "torso.hip_circumference",
    "Upper Thigh (Left)": "legs.upper_thigh_circumference_left",
    "Upper Thigh (Right)": "legs.upper_thigh_circumference_right",
    "Mid Thigh": "legs.mid_thigh_circumference",
    "Mid Thigh (Left)": "legs.mid_thigh_circumference_left",
    "Mid Thigh (Right)": "legs.mid_thigh_circumference_right",
    "Calf (Left)": "legs.calf_circumference_left",
    "Calf (Right)": "legs.calf_circumference_right",
    "Chest": "torso.chest_circumference",
    "Waist (Narrowest)": "torso.narrowest_waist_circumference",
    "Low Waist": "torso.waist_circumference",
    "Upper Arm (Left)": "arm.upper_arm_circumference_left",
    "Upper Arm (Right)": "arm.upper_arm_circumference_right",
    "Forearm (Left)": "arm.forearm_circumference_left",
    "Forearm (Right)": "arm.forearm_circumference_right",
    "Wrist (Left)": "arm.wrist_circumference_left",
    "Wrist (Right)": "arm.wrist_circumference_right",
    "Body Height (ft)": "user_inputs.height_ft",
    "Body Height (in)": "user_inputs.height_in",
}


def load_fitmatch_csv(path: str | Path) -> Dict[str, Any]:
    """Load FitMatch CSV export into canonical measurement keys."""
    csv_path = Path(path)
    measurements: Dict[str, Any] = {}

    with open(csv_path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.reader(handle)
        for row in reader:
            if len(row) < 2:
                continue

            field = str(row[0]).strip()
            value_raw = row[1]
            unit = str(row[2]).strip().lower() if len(row) > 2 and row[2] is not None else ""

            if not field or field.lower() == "field":
                continue

            numeric = _to_float(value_raw)
            if numeric is None:
                continue

            # Body weight is represented in two partner keys.
            if field == "Body Weight (lb)":
                measurements["user_inputs.weight"] = round(numeric, 3)
                measurements["physique_metrics.weight"] = round(numeric * LB_TO_KG, 3)
                continue

            canonical = CSV_TO_CANONICAL_MAP.get(field)
            if canonical is None:
                continue

            # Ratio and index keys are unitless; linear keys in inches become metres.
            if canonical in {"physique_metrics.bri", "ratios.waist_to_hip_ratio", "user_inputs.height_ft", "user_inputs.height_in"}:
                measurements[canonical] = round(numeric, 3)
            elif unit in {"in", "inch", "inches"}:
                measurements[canonical] = round(_inches_to_metres(numeric), 6)
            else:
                measurements[canonical] = round(numeric, 6)

    # Derive total standing height (metres) from ft + in when both are present.
    h_ft = measurements.get("user_inputs.height_ft")
    h_in = measurements.get("user_inputs.height_in")
    if isinstance(h_ft, (int, float)) and isinstance(h_in, (int, float)):
        total_inches = float(h_ft) * 12.0 + float(h_in)
        measurements["height.body_height"] = round(_inches_to_metres(total_inches), 6)

    return measurements


def load_fitmatch_measurements(path: str | Path) -> Dict[str, Any]:
    """Load FitMatch measurements from JSON or CSV based on file extension."""
    payload_path = Path(path)
    suffix = payload_path.suffix.lower()

    if suffix == ".csv":
        return load_fitmatch_csv(payload_path)

    with open(payload_path, encoding="utf-8") as handle:
        raw = json.load(handle)
    payload = raw.get("measurements", raw)
    if not isinstance(payload, dict):
        raise ValueError("FitMatch measurements payload must be a JSON object")
    return payload
