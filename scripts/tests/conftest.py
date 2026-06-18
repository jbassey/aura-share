"""
Shared test fixtures for Aura Phase 1 test suite.
Date: June 18, 2026

Provides:
  - Minimal valid FitMatch measurement payloads (standard + underbust).
  - Payloads missing specific required fields (for negative tests).
  - Paths to sample OBJ meshes in the workspace.
  - Lightweight stub payloads for unit tests that don't need real mesh I/O.
"""

import pytest
from pathlib import Path

# ── Workspace roots ──────────────────────────────────────────────────────────
# Resolve paths relative to this file so tests run from any working directory.
_REPO_ROOT  = Path(__file__).parent.parent.parent
_SAMPLE_DIR = _REPO_ROOT / "sample objs"


# ── Mesh path fixtures ────────────────────────────────────────────────────────

@pytest.fixture
def mesh_apose():
    """Path to the A-pose sample OBJ (supported Phase 1 pose)."""
    return str(_SAMPLE_DIR / "A-pose.obj")


@pytest.fixture
def mesh_hoh():
    """Path to FitWomanHOH sample OBJ (hands-on-hips, supported Phase 1 pose)."""
    return str(_SAMPLE_DIR / "FitWomanHOH.obj")


@pytest.fixture
def mesh_tpose():
    """Path to T-pose sample OBJ — NOT a Phase 1 supported pose."""
    return str(_SAMPLE_DIR / "T-pose.obj")


# ── Measurement payload fixtures ──────────────────────────────────────────────

@pytest.fixture
def valid_measurements():
    """Minimal valid FitMatch measurement payload.

    Includes representative standard keys plus the Aura-specific underbust
    field that Phase 1 requires.  Values are in metres (FitMatch native units).
    """
    return {
        # A representative subset of standard QuadraScan keys (metres)
        "torso.chest_circumference":           0.920,
        "torso.waist_circumference":           0.730,
        "torso.narrowest_waist_circumference": 0.710,
        "torso.hip_circumference":             0.980,
        "torso.shoulder_breadth":              0.380,
        "height.body_height":                  1.680,
        "height.shoulder_height":              1.420,
        "ratios.waist_to_hip_ratio":           0.745,
        "physique_metrics.bmi":                22.1,
        "physique_metrics.weight":             65.0,
        # Aura-specific personalized underbust output (metres)
        "torso.underbust_circumference":       0.780,
    }


@pytest.fixture
def measurements_no_underbust(valid_measurements):
    """Valid payload with underbust key removed — should fail artifact check."""
    payload = dict(valid_measurements)
    payload.pop("torso.underbust_circumference", None)
    return payload


@pytest.fixture
def measurements_empty():
    """Empty measurement dict — should fail artifact check."""
    return {}


@pytest.fixture
def full_standard_measurements():
    """All 59 standard QuadraScan keys with placeholder values.

    Used for schema-split coverage tests.  Values are 0.5 (metres) for numeric
    fields — exact value is irrelevant for classification tests.
    """
    keys = [
        "torso.shoulder_breadth", "torso.anterior_posterior_chest_breadth",
        "torso.transverse_chest_breadth", "torso.waist_breadth",
        "torso.hip_breadth", "arm.elbow_breadth", "arm.elbow_breadth_left",
        "arm.elbow_breadth_right", "user_inputs.height_ft",
        "user_inputs.height_in", "height.body_height", "user_inputs.weight",
        "physique_metrics.weight", "physique_metrics.bmi", "physique_metrics.bri",
        "ratios.waist_to_height_ratio", "ratios.waist_to_hip_ratio",
        "physique_metrics.phv", "height.predicted_adult_height_parents",
        "height.seated_height", "ratios.seated_to_standing_ratio",
        "physique_metrics.lean_mass", "physique_metrics.total_fat",
        "physique_metrics.total_fat_percent", "physique_metrics.bone_mineral_content",
        "ratios.muscle_to_bone_ratio", "arm.wingspan", "height.shoulder_height",
        "ratios.shoulder_to_hip_ratio", "legs.leg_length", "legs.leg_length_left",
        "legs.leg_length_right", "arm.arm_length", "arm.arm_length_left",
        "arm.arm_length_right", "torso.hip_circumference",
        "legs.upper_thigh_circumference", "legs.upper_thigh_circumference_left",
        "legs.upper_thigh_circumference_right", "legs.mid_thigh_circumference",
        "legs.mid_thigh_circumference_left", "legs.mid_thigh_circumference_right",
        "legs.calf_circumference", "legs.calf_circumference_left",
        "legs.calf_circumference_right", "legs.ankle_circumference",
        "legs.ankle_circumference_left", "legs.ankle_circumference_right",
        "torso.chest_circumference", "torso.waist_circumference",
        "torso.narrowest_waist_circumference", "arm.upper_arm_circumference",
        "arm.upper_arm_circumference_left", "arm.upper_arm_circumference_right",
        "arm.forearm_circumference", "arm.forearm_circumference_left",
        "arm.forearm_circumference_right", "arm.wrist_circumference_left",
        "arm.wrist_circumference_right",
    ]
    return {k: 0.5 for k in keys}
