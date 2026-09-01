"""
AURA PROJECT - Stage 1: Geometric Auditor - Landmark Validator
landmark_validator.py

Purpose:
    Defines the Biological Feasibility Table for Aura's Geometric Auditor.
    Accepts a dictionary of anatomical landmark positions (from FitMatch or
    any other scanning partner), computes inter-landmark distances, and
    classifies each against three tiers:

        PASS          - Within the normal operating range. Proceed to pipeline.
        SOFT_FLAG     - Statistically unusual but medically valid. Route to HITL
                        dashboard for Lead Data Scientist review.
        HARD_REJECT   - Biologically impossible value. Halt pipeline immediately.

    All landmark coordinates are expected in METRES (the native unit of the
    sample meshes). All range table values are stored in metres but printed
    in mm for human readability.

    NOTE: This script does not detect landmark positions automatically.
    It validates landmark positions that have already been provided (by
    FitMatch or by manual annotation). Automatic landmark detection is the
    responsibility of the Geometric Auditor surface normal module (Item 4).

Usage:
    python scripts/validators/landmark_validator.py --landmarks scripts/test_landmarks.json
    python scripts/validators/landmark_validator.py --demo

    The --demo flag runs the validator against a set of manually approximated
    landmark positions derived from the FitWomanHOH sample mesh.

GPU Notes:
    CPU-only. No GPU migration needed. This is a rule-based validation module.

Output:
    Prints a validation report to console.
    Saves report to scripts/landmark_validation_report.txt
"""

import argparse
import json
from pathlib import Path
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from datetime import datetime
from enum import Enum

import numpy as np


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

REPORT_PATH = Path(__file__).parent.parent / "outputs" / "reports" / "landmark_validation_report.txt"

# Unit conversion for display only - meshes and all input coords are in metres
MM_PER_METRE = 1000.0


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

class ValidationResult(Enum):
    PASS        = "PASS"
    SOFT_FLAG   = "SOFT_FLAG"
    HARD_REJECT = "HARD_REJECT"


@dataclass
class RangeRule:
    """
    Defines a single inter-landmark distance rule.

    All values in METRES.

    Visual guide to the four thresholds:

    |-- HARD_REJECT_BELOW --|-- SOFT_FLAG_BELOW --|-- PASS_MIN to PASS_MAX --|-- SOFT_FLAG_ABOVE --|-- HARD_REJECT_ABOVE --|
    """
    name: str
    landmark_a: str
    landmark_b: str
    axis: Optional[str]          # 'x', 'y', 'z', or None = Euclidean distance
    direction: str               # 'a_above_b', 'a_below_b', or 'distance'
    hard_reject_below: float
    soft_flag_below: float
    pass_min: float
    pass_max: float
    soft_flag_above: float
    hard_reject_above: float
    notes: str = ""


@dataclass
class LandmarkValidationReport:
    scan_id: str
    landmarks_provided: List[str]
    missing_landmarks: List[str]
    results: List[dict] = field(default_factory=list)
    overall: str = "UNKNOWN"


# ---------------------------------------------------------------------------
# Biological Feasibility Table
# ---------------------------------------------------------------------------
# Sources: ANSUR II (2012), SizeUSA (2004), Westreich (2007),
#          DeSouza et al. clinical bra-fit studies, and
#          standard professional fitting certification references.
# All values in METRES. Display labels in mm.
#
# Range logic explanation:
#   - PASS range covers the full distribution of healthy adult female bodies
#     in the size range Aura intends to serve.
#   - SOFT_FLAG thresholds capture the statistical tails (post-surgical,
#     outlier proportions, very large or very small breasts). These are
#     VALID bodies that need human review before manufacture.
#   - HARD_REJECT thresholds represent values that are biologically
#     impossible — these indicate a landmarking error, not an unusual body.
# ---------------------------------------------------------------------------

BIOLOGICAL_FEASIBILITY_TABLE: List[RangeRule] = [

    RangeRule(
        name="SN to IMF vertical distance",
        landmark_a="suprasternal_notch",
        landmark_b="imf_midpoint",
        axis="y",
        direction="a_above_b",
        hard_reject_below=0.080,   #  80mm - physically impossible
        soft_flag_below=0.150,     # 150mm - unusually short, flag for review
        pass_min=0.150,
        pass_max=0.380,            # 380mm - large breast / high ptosis
        soft_flag_above=0.380,
        hard_reject_above=0.450,   # 450mm - exceeds any recorded human measurement
        notes=(
            "Primary vertical integrity check. SN must be above the IMF. "
            "Values outside PASS range may indicate post-surgical anatomy, "
            "extreme ptosis (stage 3+), or a landmarking error."
        )
    ),

    RangeRule(
        name="SN to Nipple vertical distance",
        landmark_a="suprasternal_notch",
        landmark_b="nipple_midpoint",
        axis="y",
        direction="a_above_b",
        hard_reject_below=0.080,   #  80mm
        soft_flag_below=0.150,     # 150mm
        pass_min=0.150,
        pass_max=0.310,            # 310mm
        soft_flag_above=0.310,
        hard_reject_above=0.380,   # 380mm
        notes=(
            "Core strap-length reference. Suprasternal Notch must be above "
            "the nipple projection point. Used to validate SN position relative "
            "to breast tissue centre."
        )
    ),

    RangeRule(
        name="Nipple to IMF vertical distance (ptosis grade)",
        landmark_a="nipple_midpoint",
        landmark_b="imf_midpoint",
        axis="y",
        direction="distance",      # Can be negative (nipple above IMF) or positive
        hard_reject_below=-0.040,  # -40mm: nipple far above IMF - suspect landmark
        soft_flag_below=-0.020,    # -20mm: nipple above IMF (Grade 0, slight)
        pass_min=-0.020,
        pass_max=0.100,            # 100mm: Grade 3 ptosis upper bound
        soft_flag_above=0.100,
        hard_reject_above=0.150,   # 150mm: exceeds any clinical ptosis grade
        notes=(
            "Ptosis indicator. Negative = nipple above IMF (no ptosis). "
            "Positive = nipple below IMF (Grade 1-3 ptosis). "
            "This measurement is not used for rejection but shapes the cradle "
            "curvature and underwire depth in the manufacturing spec."
        )
    ),

    RangeRule(
        name="Nipple to Nipple horizontal distance",
        landmark_a="nipple_left",
        landmark_b="nipple_right",
        axis="x",
        direction="distance",
        hard_reject_below=0.080,   #  80mm
        soft_flag_below=0.130,     # 130mm
        pass_min=0.140,
        pass_max=0.280,            # 280mm - wide set breasts
        soft_flag_above=0.280,
        hard_reject_above=0.340,   # 340mm
        notes=(
            "Horizontal symmetry check and cup separation reference. "
            "Significant left-right asymmetry in nipple height "
            "(>15mm Y-axis delta) should also be flagged separately."
        )
    ),

    RangeRule(
        name="MAL to MAL horizontal width (torso at axilla)",
        landmark_a="mal_left",
        landmark_b="mal_right",
        axis="x",
        direction="distance",
        hard_reject_below=0.150,   # 150mm
        soft_flag_below=0.200,     # 200mm
        pass_min=0.220,
        pass_max=0.400,            # 400mm - very broad torso
        soft_flag_above=0.400,
        hard_reject_above=0.460,   # 460mm
        notes=(
            "Lateral boundary check. MAL defines where the side-wing of the "
            "bra starts. Too narrow or too wide suggests the landmark was "
            "placed on the arm rather than the mid-axillary line."
        )
    ),

    RangeRule(
        name="IMF left to IMF right horizontal span",
        landmark_a="imf_left",
        landmark_b="imf_right",
        axis="x",
        direction="distance",
        hard_reject_below=0.120,   # 120mm - endpoints collapsed toward the midline
        soft_flag_below=0.170,     # 170mm
        pass_min=0.200,
        pass_max=0.360,            # 360mm
        soft_flag_above=0.360,
        hard_reject_above=0.420,   # 420mm - wider than any plausible torso
        notes=(
            "Span between the lateral ends of the inframammary fold. These are "
            "the underwire anchor points, so the span tracks torso width rather "
            "than breast root width, and sits just inside the MAL-to-MAL span. "
            "Recalibrated 2026-08-31: the previous 100-230mm band was set for a "
            "breast-root definition and failed on 56/56 real scans, while the "
            "same endpoints reproduce measured underwire lengths to ~10%. "
            "Endpoint placement is checked separately by the IMF-to-MAL rules."
        )
    ),

    # These two rules carry the check the span rule used to attempt: whether the
    # IMF endpoint has slid outward onto the rib cage and merged with the MAL.
    RangeRule(
        name="IMF left endpoint clearance from MAL left",
        landmark_a="imf_left",
        landmark_b="mal_left",
        axis="x",
        direction="distance",
        hard_reject_below=0.001,   #   1mm - the two landmarks are the same point
        soft_flag_below=0.010,     #  10mm - suspiciously close
        pass_min=0.015,
        pass_max=0.090,            #  90mm
        soft_flag_above=0.090,
        hard_reject_above=0.140,   # 140mm - IMF far medial of the axilla
        notes=(
            "The IMF fold must end medial to the mid-axillary line. Near-zero "
            "clearance means the IMF endpoint was placed on the lateral rib and "
            "has merged with the MAL landmark."
        )
    ),

    RangeRule(
        name="IMF right endpoint clearance from MAL right",
        landmark_a="imf_right",
        landmark_b="mal_right",
        axis="x",
        direction="distance",
        hard_reject_below=0.001,   #   1mm
        soft_flag_below=0.010,     #  10mm
        pass_min=0.015,
        pass_max=0.090,
        soft_flag_above=0.090,
        hard_reject_above=0.140,
        notes=(
            "Mirror of the left-side clearance check."
        )
    ),

]

# Landmarks required for a complete validation
REQUIRED_LANDMARKS = [
    "suprasternal_notch",
    "imf_midpoint",
    "imf_left",
    "imf_right",
    "nipple_left",
    "nipple_right",
    "nipple_midpoint",
    "mal_left",
    "mal_right",
]


# ---------------------------------------------------------------------------
# Validator
# ---------------------------------------------------------------------------

def compute_check_value(
    pos_a: np.ndarray,
    pos_b: np.ndarray,
    axis: Optional[str],
    direction: str
) -> float:
    """
    Computes the scalar value to check against the range rule.

    axis=None  -> Euclidean distance (always positive)
    axis='x'/'y'/'z' + direction='distance' -> absolute delta on that axis
    axis='y' + direction='a_above_b' -> signed delta (pos_a[1] - pos_b[1])
                                         positive = a is above b (correct)
    """
    axis_map = {"x": 0, "y": 1, "z": 2}

    if axis is None:
        return float(np.linalg.norm(pos_a - pos_b))

    idx = axis_map[axis]

    if direction == "distance":
        return float(abs(pos_a[idx] - pos_b[idx]))
    elif direction == "a_above_b":
        return float(pos_a[idx] - pos_b[idx])   # positive = a is above b
    elif direction == "a_below_b":
        return float(pos_b[idx] - pos_a[idx])   # positive = a is below b
    else:
        return float(abs(pos_a[idx] - pos_b[idx]))


def classify(value: float, rule: RangeRule) -> ValidationResult:
    """
    Classifies a measured value against a RangeRule's four-threshold band.

    Priority: HARD_REJECT is checked first (includes both tails).
    If not rejected, check SOFT_FLAG tails.
    If neither, the value is within the PASS band.

    The outer hard-reject thresholds bound the entire range, so a value
    below hard_reject_below OR above hard_reject_above is a HARD_REJECT
    regardless of which side of the PASS range it sits on.
    """
    if value < rule.hard_reject_below or value > rule.hard_reject_above:
        return ValidationResult.HARD_REJECT
    if value < rule.soft_flag_below or value > rule.soft_flag_above:
        return ValidationResult.SOFT_FLAG
    return ValidationResult.PASS


def validate_landmarks(
    landmarks: Dict[str, List[float]],
    scan_id: str = "unknown"
) -> LandmarkValidationReport:
    """
    Main validation function.

    Parameters
    ----------
    landmarks : dict
        Keys are landmark names (see REQUIRED_LANDMARKS).
        Values are [x, y, z] coordinates in METRES.
    scan_id : str
        Identifier for this scan (filename, user ID, etc.)

    Returns
    -------
    LandmarkValidationReport
    """
    report = LandmarkValidationReport(
        scan_id=scan_id,
        landmarks_provided=list(landmarks.keys()),
        missing_landmarks=[
            name for name in REQUIRED_LANDMARKS if name not in landmarks
        ]
    )

    # Convert to numpy arrays
    lm = {k: np.array(v, dtype=float) for k, v in landmarks.items()}

    for rule in BIOLOGICAL_FEASIBILITY_TABLE:
        # Skip the entire rule if either of the two required landmarks is absent.
        # Missing landmarks are listed separately at the top of the report.
        if rule.landmark_a not in lm or rule.landmark_b not in lm:
            report.results.append({
                "rule": rule.name,
                "result": "SKIPPED",
                "reason": f"Missing landmark: "
                          f"{'landmark_a' if rule.landmark_a not in lm else 'landmark_b'}",
                "value_mm": None,
            })
            continue

        # Compute the check value (signed distance, absolute distance, or axis delta).
        # The meaning of this value is defined by the rule's axis and direction fields.
        value = compute_check_value(
            lm[rule.landmark_a],
            lm[rule.landmark_b],
            rule.axis,
            rule.direction
        )
        result = classify(value, rule)
        value_mm = value * MM_PER_METRE   # convert metres to mm for display

        entry = {
            "rule": rule.name,
            "result": result.value,
            "value_mm": round(value_mm, 2),
            "pass_range_mm": (
                round(rule.pass_min * MM_PER_METRE, 1),
                round(rule.pass_max * MM_PER_METRE, 1)
            ),
            "notes": rule.notes,
        }

        # Add diagnostic for signed direction rules
        if rule.direction == "a_above_b" and value < 0:
            entry["diagnostic"] = (
                f"WARNING: {rule.landmark_a} appears to be BELOW {rule.landmark_b}. "
                f"Landmark positions may be swapped."
            )

        report.results.append(entry)

    # Overall verdict: worst individual result determines the scan verdict.
    # HARD_REJECT > SOFT_FLAG > PASS > INCOMPLETE (some rules skipped).
    result_values = [r["result"] for r in report.results if r["result"] != "SKIPPED"]
    if "HARD_REJECT" in result_values:
        report.overall = "HARD_REJECT"
    elif "SOFT_FLAG" in result_values:
        report.overall = "SOFT_FLAG"
    elif all(r == "PASS" for r in result_values):
        report.overall = "PASS"
    else:
        report.overall = "INCOMPLETE"

    return report


# ---------------------------------------------------------------------------
# Report formatter
# ---------------------------------------------------------------------------

RESULT_SYMBOLS = {
    "PASS":        "  OK  ",
    "SOFT_FLAG":   " FLAG ",
    "HARD_REJECT": "REJECT",
    "SKIPPED":     "  --  ",
}

def format_report(report: LandmarkValidationReport) -> str:
    """
    Formats a LandmarkValidationReport into a human-readable text table.

    Columns printed:
        RESULT     - PASS / SOFT_FLAG / HARD_REJECT / SKIPPED (symbol)
        VALUE(mm)  - the measured inter-landmark distance in millimetres
        PASS RANGE - the acceptable range from the RangeRule
        RULE       - the name of the rule being reported

    Appends notes on what SOFT_FLAG and HARD_REJECT mean for the pipeline.

    Returns
    -------
    str : multi-line formatted string
    """
    lines = []
    lines.append("=" * 72)
    lines.append("AURA PROJECT - Landmark Biological Feasibility Report")
    lines.append(f"Generated : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"Scan ID   : {report.scan_id}")
    lines.append(f"Overall   : {report.overall}")
    lines.append("=" * 72)

    if report.missing_landmarks:
        lines.append("")
        lines.append("MISSING LANDMARKS (rules using these were skipped):")
        for name in report.missing_landmarks:
            lines.append(f"  - {name}")

    lines.append("")
    lines.append(f"  {'RESULT':8}  {'VALUE (mm)':>10}  {'PASS RANGE (mm)':>22}  RULE")
    lines.append(f"  {'-'*8}  {'-'*10}  {'-'*22}  {'-'*40}")

    for entry in report.results:
        sym = RESULT_SYMBOLS.get(entry["result"], "  ?   ")
        val_str = f"{entry['value_mm']:>10.1f}" if entry["value_mm"] is not None else f"{'N/A':>10}"
        if entry["result"] != "SKIPPED":
            lo, hi = entry["pass_range_mm"]
            range_str = f"{lo:>8.0f} – {hi:<8.0f}"
        else:
            range_str = f"{'N/A':>22}"
        lines.append(f"  [{sym}]  {val_str}  {range_str}  {entry['rule']}")

        if entry.get("diagnostic"):
            lines.append(f"           *** {entry['diagnostic']}")

    lines.append("")
    lines.append("-" * 72)
    lines.append("NOTES ON SOFT_FLAG:")
    lines.append("  SOFT_FLAG does not block the pipeline. It routes the scan to")
    lines.append("  the HITL Dashboard for Lead Data Scientist review before the")
    lines.append("  Comfort Spec is sent to the manufacturing partner.")
    lines.append("")
    lines.append("NOTES ON HARD_REJECT:")
    lines.append("  HARD_REJECT halts the pipeline immediately. The scan is returned")
    lines.append("  to the scanning partner (FitMatch) with an error code. No spec")
    lines.append("  is generated and no manufacturing data is written.")
    lines.append("=" * 72)

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Demo landmark set
# ---------------------------------------------------------------------------
# Manually approximated positions from the FitWomanHOH sample mesh.
# Estimated by visual inspection of the mesh renders.
# Units: METRES (Y-up coordinate system, centroid near origin).
#
# These are approximate only - not from FitMatch's landmarking system.
# Replace with actual FitMatch landmark output once available.
# ---------------------------------------------------------------------------

DEMO_LANDMARKS = {
    # FitWomanHOH mesh: centroid ~(0, 0, 0), Y range: -1.0 to +0.96
    # Standing figure, feet at bottom (~Y = -1.0), head at top (~Y = +0.96)

    "suprasternal_notch":  [ 0.00,  0.68, -0.01],  # base of neck, approx Y=0.68
    "imf_midpoint":        [ 0.00,  0.43,  0.07],  # IMF centre, approx Y=0.43
    "imf_left":            [-0.09,  0.43,  0.06],  # left end of IMF
    "imf_right":           [ 0.09,  0.43,  0.06],  # right end of IMF
    "nipple_left":         [-0.09,  0.48,  0.12],  # left nipple projection
    "nipple_right":        [ 0.09,  0.48,  0.12],  # right nipple projection
    "nipple_midpoint":     [ 0.00,  0.48,  0.12],  # midpoint between nipples
    "mal_left":            [-0.14,  0.50,  0.00],  # left mid-axillary line
    "mal_right":           [ 0.14,  0.50,  0.00],  # right mid-axillary line
}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    """
    CLI entry point. Accepts a JSON landmarks file or runs the built-in demo.
    Validates the landmarks, prints the report to console, and saves to
    scripts/landmark_validation_report.txt.

    Landmark JSON format::

        {
            "suprasternal_notch": [x, y, z],
            "imf_midpoint": [x, y, z],
            ...
        }

    All coordinates in METRES (Y-up, centroid near origin).
    """
    parser = argparse.ArgumentParser(
        description="Aura Landmark Biological Feasibility Validator"
    )
    parser.add_argument(
        "--landmarks", type=str, default=None,
        help=(
            "Path to a JSON file containing landmark positions. "
            "Format: {\"landmark_name\": [x, y, z], ...} in metres."
        )
    )
    parser.add_argument(
        "--demo", action="store_true",
        help="Run against the built-in demo landmark set (FitWomanHOH approximation)."
    )
    args = parser.parse_args()

    if args.demo:
        landmarks = DEMO_LANDMARKS
        scan_id = "FitWomanHOH_DEMO (manually approximated - not FitMatch data)"
    elif args.landmarks:
        with open(args.landmarks, "r") as f:
            landmarks = json.load(f)
        scan_id = Path(args.landmarks).stem
    else:
        print("Provide --landmarks <path> or use --demo to run the built-in test.")
        print("Example: python scripts/validators/landmark_validator.py --demo")
        return

    report = validate_landmarks(landmarks, scan_id=scan_id)
    output = format_report(report)

    print(output)

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        f.write(output)
    print(f"\nReport saved to: {REPORT_PATH}")


if __name__ == "__main__":
    main()
