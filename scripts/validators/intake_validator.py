"""
AURA Phase 1 Intake Validator
==============================
Date: June 18, 2026

Purpose:
    Provides three reusable validator functions enforcing the Aura Phase 1
    intake contract derived from the FitMatch final scope response.

    These validators are called by app.py at ingest time and can be called
    independently by any service or test that needs contract enforcement.

    Validators:
        validate_pose()         — pose is in the supported set.
        validate_artifacts()    — required artifacts are present.
        validate_schema_split() — standard vs personalized field split.

Contract Reference:
    fitmatch_phase1_intake_contract_2026-06-18.txt
    FitMatch final scope: June 18, 2026

Exit contract:
    All validators raise IntakeContractError on failure.
    Callers that want non-raising behavior can use the check_* variants.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple


# ── Supported pose constants ───────────────────────────────────────────────
# Confirmed by FitMatch final response June 18, 2026.
SUPPORTED_POSES: frozenset = frozenset({"a-pose", "hands-on-hips"})

POSE_ALIAS_MAP: dict[str, str] = {
    "a":             "a-pose",
    "a-pose":        "a-pose",
    "apose":         "a-pose",
    "hands-on-hips": "hands-on-hips",
    "handsonhips":   "hands-on-hips",
    "hoh":           "hands-on-hips",
}

# Underbust key aliases: Aura-specific personalized output from FitMatch.
UNDERBUST_KEYS: Tuple[str, ...] = (
    "torso.underbust_circumference",
    "torso.under_bust_circumference",
    "aura.underbust_circumference",
    "underbust_circumference",
    "underbust_circ_mm",
    "underbust",
)

# Standard QuadraScan 59-key list (from GoAura_QuadraScan Measurement List_061726.xlsx).
QUADRASCAN_STANDARD_KEYS: frozenset = frozenset({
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

# Aura-specific personalized keys outside the standard 59-field list.
PERSONALIZED_KEYS: frozenset = frozenset({
    "torso.underbust_circumference",
    "torso.under_bust_circumference",
    "aura.underbust_circumference",
    "underbust_circumference",
    "underbust_circ_mm",
})


# ── Exception ─────────────────────────────────────────────────────────────

class IntakeContractError(ValueError):
    """Raised when an intake validation check fails.

    Attributes:
        reason_code: Machine-readable code matching the INTAKE_REJECT:: format
                     used in app.py (e.g. "UNSUPPORTED_POSE").
        message:     Human-readable explanation.
    """

    def __init__(self, reason_code: str, message: str) -> None:
        # Store separately so callers can match on reason_code programmatically.
        self.reason_code = reason_code
        self.message = message
        super().__init__(f"INTAKE_REJECT::{reason_code}::{message}")


# ── Pose validator ─────────────────────────────────────────────────────────

def normalize_pose(raw_pose: Optional[str]) -> Optional[str]:
    """Normalize a raw pose string to its canonical form.

    Handles common aliases (hoh, apose, etc.) and strips whitespace.

    Args:
        raw_pose: Raw pose string from CLI arg or metadata.

    Returns:
        Canonical pose string ("a-pose" or "hands-on-hips") or None
        if the input does not match any known alias.
    """
    if raw_pose is None:
        return None
    return POSE_ALIAS_MAP.get(raw_pose.strip().lower())


def infer_pose_from_mesh_path(mesh_path: str) -> Optional[str]:
    """Infer scan pose from mesh file path or name.

    Used when --pose is not explicitly provided. Checks for known pose tokens
    in the filename (case-insensitive).

    Args:
        mesh_path: File path to the OBJ mesh.

    Returns:
        Canonical pose string if detected, else None.
    """
    text = mesh_path.lower()
    if "a-pose" in text or "apose" in text:
        return "a-pose"
    if "hands-on-hips" in text or "handsonhips" in text or "hoh" in text:
        return "hands-on-hips"
    return None


def validate_pose(
    pose: Optional[str],
    mesh_path: Optional[str] = None,
) -> Tuple[str, str]:
    """Validate scan pose against Phase 1 supported pose list.

    Resolution order:
        1. Explicit pose arg (normalized via alias map).
        2. Mesh filename inference if no explicit pose.

    Args:
        pose:      Explicit pose string (from CLI --pose arg). May be None.
        mesh_path: OBJ file path for fallback inference. May be None.

    Returns:
        Tuple of (canonical_pose, source) where source is "explicit" or "inferred".

    Raises:
        IntakeContractError(reason_code="UNSUPPORTED_POSE") if pose cannot
        be resolved to a supported value.
    """
    # Try explicit pose normalization first.
    normalized = normalize_pose(pose)
    if normalized and normalized in SUPPORTED_POSES:
        return normalized, "explicit"

    # Fall back to filename inference.
    if mesh_path:
        inferred = infer_pose_from_mesh_path(mesh_path)
        if inferred and inferred in SUPPORTED_POSES:
            return inferred, "inferred"

    raise IntakeContractError(
        "UNSUPPORTED_POSE",
        f"Supported poses are: {', '.join(sorted(SUPPORTED_POSES))}. "
        "Pass --pose or use a recognizable mesh filename.",
    )


# ── Artifact validator ─────────────────────────────────────────────────────

def validate_artifacts(
    mesh_path: Optional[str],
    measurements: Optional[Dict[str, Any]],
    require_underbust: bool = True,
) -> Tuple[str, float]:
    """Validate that required Phase 1 artifacts are present.

    Checks:
        1. Mesh file path is not None/empty.
        2. Measurement payload dict is not None/empty.
        3. Underbust value is present in payload (if require_underbust=True).

    Args:
        mesh_path:         Path to OBJ mesh file. Must be non-None and non-empty.
        measurements:      Flat measurement dict from FitMatch payload.
        require_underbust: If True (default), underbust value must be present.

    Returns:
        Tuple of (underbust_key, underbust_value) for the resolved underbust
        field. Both are None if require_underbust=False and underbust is absent.

    Raises:
        IntakeContractError with appropriate reason codes for each failure.
    """
    # Check mesh path is present.
    if not mesh_path:
        raise IntakeContractError("MISSING_MESH", "Mesh file path is required.")

    # Check measurement payload is present.
    if measurements is None:
        raise IntakeContractError(
            "MISSING_MEASUREMENT_PAYLOAD",
            "FitMatch measurement payload is required for Phase 1.",
        )

    if not isinstance(measurements, dict) or len(measurements) == 0:
        raise IntakeContractError(
            "EMPTY_MEASUREMENT_PAYLOAD",
            "FitMatch measurement payload must be a non-empty dict.",
        )

    # Check underbust is present if required.
    underbust_key: Optional[str] = None
    underbust_value: Optional[float] = None

    for key in UNDERBUST_KEYS:
        raw = measurements.get(key)
        if raw is None:
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if value > 0:
            underbust_key = key
            underbust_value = value
            break

    if require_underbust and underbust_value is None:
        raise IntakeContractError(
            "MISSING_UNDERBUST",
            f"Underbust is required for Phase 1. Accepted keys: {', '.join(UNDERBUST_KEYS)}",
        )

    return underbust_key, underbust_value


# ── Schema split validator ─────────────────────────────────────────────────

def validate_schema_split(
    measurements: Dict[str, Any],
    warn_on_missing_standard: bool = True,
) -> Dict[str, Any]:
    """Validate and report the standard vs personalized vs extra field split.

    Classifies every key in measurements against the known standard (59-field)
    and personalized (underbust aliases) key sets.  Reports which standard
    fields are present, missing, and which keys are outside both sets.

    This is an audit function — it does not raise for missing standard fields
    (a scan may legitimately have partial fields in testing).  It only raises
    if the payload structure is invalid.

    Args:
        measurements:              Flat measurement dict.
        warn_on_missing_standard:  If True, includes missing standard keys in
                                   the returned report. Default True.

    Returns:
        Dict with keys:
            "standard_present":  list of 59-key standard fields found.
            "standard_missing":  list of 59-key standard fields absent.
            "personalized":      list of known Aura-personalized keys found.
            "unclassified":      list of keys outside both registered sets.
            "standard_coverage": float 0..1 ratio of standard fields present.

    Raises:
        IntakeContractError("INVALID_SCHEMA") if measurements is not a dict.
    """
    if not isinstance(measurements, dict):
        raise IntakeContractError(
            "INVALID_SCHEMA",
            "Measurements must be a flat dict for schema validation.",
        )

    incoming = set(measurements.keys())
    standard_present = sorted(QUADRASCAN_STANDARD_KEYS & incoming)
    standard_missing = sorted(QUADRASCAN_STANDARD_KEYS - incoming) if warn_on_missing_standard else []
    personalized     = sorted(PERSONALIZED_KEYS & incoming)
    unclassified     = sorted(incoming - QUADRASCAN_STANDARD_KEYS - PERSONALIZED_KEYS)

    total_standard = len(QUADRASCAN_STANDARD_KEYS)
    coverage = len(standard_present) / total_standard if total_standard > 0 else 0.0

    return {
        "standard_present":  standard_present,
        "standard_missing":  standard_missing,
        "personalized":      personalized,
        "unclassified":      unclassified,
        "standard_coverage": round(coverage, 4),
    }


# ── Check variants (non-raising) ───────────────────────────────────────────

def check_pose(
    pose: Optional[str],
    mesh_path: Optional[str] = None,
) -> Tuple[bool, Optional[str], str]:
    """Non-raising wrapper for validate_pose.

    Returns:
        (ok, canonical_pose, message)
        ok=True means pose resolved successfully.
    """
    try:
        canonical, source = validate_pose(pose, mesh_path)
        return True, canonical, source
    except IntakeContractError as exc:
        return False, None, str(exc)


def check_artifacts(
    mesh_path: Optional[str],
    measurements: Optional[Dict[str, Any]],
    require_underbust: bool = True,
) -> Tuple[bool, Optional[str], Optional[float], str]:
    """Non-raising wrapper for validate_artifacts.

    Returns:
        (ok, underbust_key, underbust_value, message)
        ok=True means all required artifacts are present.
    """
    try:
        key, value = validate_artifacts(mesh_path, measurements, require_underbust)
        return True, key, value, "ok"
    except IntakeContractError as exc:
        return False, None, None, str(exc)
