"""
Tests: Phase 1 Intake Validator
=================================
Date: June 18, 2026
Target: scripts/validators/intake_validator.py

Coverage:
  - validate_pose(): supported poses, aliases, filename inference, rejection.
  - validate_artifacts(): mesh, payload, underbust present/absent.
  - validate_schema_split(): standard/personalized/unclassified split.
  - check_pose() / check_artifacts(): non-raising wrapper behavior.
  - IntakeContractError: reason_code and message attributes.
"""

import pytest

from validators.intake_validator import (
    IntakeContractError,
    SUPPORTED_POSES,
    validate_pose,
    validate_artifacts,
    validate_schema_split,
    check_pose,
    check_artifacts,
    normalize_pose,
    infer_pose_from_mesh_path,
)


# ── normalize_pose ────────────────────────────────────────────────────────────

class TestNormalizePose:
    """Unit tests for the alias normalization helper."""

    def test_canonical_a_pose(self):
        assert normalize_pose("a-pose") == "a-pose"

    def test_alias_apose(self):
        # Short alias without hyphen maps to canonical.
        assert normalize_pose("apose") == "a-pose"

    def test_alias_a_single(self):
        assert normalize_pose("a") == "a-pose"

    def test_canonical_hoh(self):
        assert normalize_pose("hands-on-hips") == "hands-on-hips"

    def test_alias_hoh_short(self):
        assert normalize_pose("hoh") == "hands-on-hips"

    def test_alias_handsonhips(self):
        assert normalize_pose("handsonhips") == "hands-on-hips"

    def test_whitespace_stripped(self):
        assert normalize_pose("  a-pose  ") == "a-pose"

    def test_case_insensitive(self):
        assert normalize_pose("A-POSE") == "a-pose"
        assert normalize_pose("HOH") == "hands-on-hips"

    def test_unknown_returns_none(self):
        assert normalize_pose("t-pose") is None

    def test_none_input_returns_none(self):
        assert normalize_pose(None) is None


# ── infer_pose_from_mesh_path ─────────────────────────────────────────────────

class TestInferPoseFromMeshPath:
    """Unit tests for filename-based pose inference."""

    def test_infers_a_pose_from_filename(self):
        assert infer_pose_from_mesh_path("sample objs/A-pose.obj") == "a-pose"

    def test_infers_a_pose_apose_variant(self):
        assert infer_pose_from_mesh_path("/scans/apose_scan.obj") == "a-pose"

    def test_infers_hoh_from_hoh_token(self):
        assert infer_pose_from_mesh_path("FitWomanHOH.obj") == "hands-on-hips"

    def test_infers_hoh_from_full_name(self):
        assert infer_pose_from_mesh_path("hands-on-hips_scan.obj") == "hands-on-hips"

    def test_returns_none_for_t_pose(self):
        # T-pose is NOT a supported pose; inference should return None.
        assert infer_pose_from_mesh_path("T-pose.obj") is None

    def test_returns_none_for_unknown(self):
        assert infer_pose_from_mesh_path("scan_001.obj") is None


# ── validate_pose ─────────────────────────────────────────────────────────────

class TestValidatePose:
    """Tests for the raising validate_pose function."""

    def test_explicit_a_pose_passes(self):
        pose, source = validate_pose("a-pose", None)
        assert pose == "a-pose"
        assert source == "explicit"

    def test_explicit_hoh_passes(self):
        pose, source = validate_pose("hoh", None)
        assert pose == "hands-on-hips"
        assert source == "explicit"

    def test_inferred_from_mesh_name(self):
        # No explicit pose — falls back to mesh filename.
        pose, source = validate_pose(None, "sample objs/A-pose.obj")
        assert pose == "a-pose"
        assert source == "inferred"

    def test_inferred_hoh_from_filename(self):
        pose, source = validate_pose(None, "FitWomanHOH.obj")
        assert pose == "hands-on-hips"
        assert source == "inferred"

    def test_explicit_overrides_filename(self):
        # Even if filename suggests a-pose, explicit arg wins.
        pose, source = validate_pose("hoh", "A-pose.obj")
        assert pose == "hands-on-hips"
        assert source == "explicit"

    def test_unsupported_explicit_pose_raises(self):
        with pytest.raises(IntakeContractError) as exc_info:
            validate_pose("t-pose", None)
        assert exc_info.value.reason_code == "UNSUPPORTED_POSE"

    def test_no_pose_no_inference_raises(self):
        # No explicit, no recognizable filename → must reject.
        with pytest.raises(IntakeContractError) as exc_info:
            validate_pose(None, "scan_001.obj")
        assert exc_info.value.reason_code == "UNSUPPORTED_POSE"

    def test_t_pose_filename_not_inferred(self):
        # T-pose is not a supported Phase 1 pose.
        with pytest.raises(IntakeContractError) as exc_info:
            validate_pose(None, "T-pose.obj")
        assert exc_info.value.reason_code == "UNSUPPORTED_POSE"

    def test_error_message_lists_supported_poses(self):
        # Error message must mention what is supported.
        with pytest.raises(IntakeContractError) as exc_info:
            validate_pose("yoga", None)
        assert "a-pose" in exc_info.value.message.lower() or \
               "hands-on-hips" in exc_info.value.message.lower()

    def test_all_pose_aliases_accepted(self):
        # Every alias in POSE_ALIAS_MAP must resolve without error.
        from validators.intake_validator import POSE_ALIAS_MAP
        for alias in POSE_ALIAS_MAP:
            pose, _ = validate_pose(alias, None)
            assert pose in SUPPORTED_POSES


# ── validate_artifacts ────────────────────────────────────────────────────────

class TestValidateArtifacts:
    """Tests for artifact presence enforcement."""

    def test_all_present_passes(self, valid_measurements, mesh_apose):
        key, value = validate_artifacts(mesh_apose, valid_measurements)
        assert key is not None
        assert value > 0

    def test_underbust_key_returned(self, valid_measurements, mesh_apose):
        key, value = validate_artifacts(mesh_apose, valid_measurements)
        # Key must be one of the accepted underbust key aliases.
        from validators.intake_validator import UNDERBUST_KEYS
        assert key in UNDERBUST_KEYS

    def test_missing_mesh_raises(self, valid_measurements):
        with pytest.raises(IntakeContractError) as exc_info:
            validate_artifacts(None, valid_measurements)
        assert exc_info.value.reason_code == "MISSING_MESH"

    def test_empty_mesh_string_raises(self, valid_measurements):
        with pytest.raises(IntakeContractError) as exc_info:
            validate_artifacts("", valid_measurements)
        assert exc_info.value.reason_code == "MISSING_MESH"

    def test_none_measurements_raises(self, mesh_apose):
        with pytest.raises(IntakeContractError) as exc_info:
            validate_artifacts(mesh_apose, None)
        assert exc_info.value.reason_code == "MISSING_MEASUREMENT_PAYLOAD"

    def test_empty_measurements_raises(self, mesh_apose, measurements_empty):
        with pytest.raises(IntakeContractError) as exc_info:
            validate_artifacts(mesh_apose, measurements_empty)
        assert exc_info.value.reason_code == "EMPTY_MEASUREMENT_PAYLOAD"

    def test_missing_underbust_raises(self, mesh_apose, measurements_no_underbust):
        with pytest.raises(IntakeContractError) as exc_info:
            validate_artifacts(mesh_apose, measurements_no_underbust)
        assert exc_info.value.reason_code == "MISSING_UNDERBUST"

    def test_missing_underbust_no_require_passes(self, mesh_apose, measurements_no_underbust):
        # When require_underbust=False, absent underbust should not reject.
        key, value = validate_artifacts(
            mesh_apose, measurements_no_underbust, require_underbust=False
        )
        assert key is None
        assert value is None

    def test_underbust_zero_value_rejected(self, mesh_apose):
        # A zero underbust value is not a valid measurement.
        payload = {"torso.underbust_circumference": 0.0}
        with pytest.raises(IntakeContractError) as exc_info:
            validate_artifacts(mesh_apose, payload)
        assert exc_info.value.reason_code == "MISSING_UNDERBUST"

    def test_underbust_string_non_numeric_rejected(self, mesh_apose):
        # Non-numeric underbust value must not pass.
        payload = {"torso.underbust_circumference": "not-a-number"}
        with pytest.raises(IntakeContractError) as exc_info:
            validate_artifacts(mesh_apose, payload)
        assert exc_info.value.reason_code == "MISSING_UNDERBUST"

    def test_underbust_alias_aura_key_accepted(self, mesh_apose):
        # Verify the aura-prefixed key alias resolves correctly.
        payload = {"aura.underbust_circumference": 0.785}
        key, value = validate_artifacts(mesh_apose, payload)
        assert key == "aura.underbust_circumference"
        assert abs(value - 0.785) < 1e-9

    def test_underbust_bare_key_accepted(self, mesh_apose):
        # Verify the bare alias resolves correctly.
        payload = {"underbust_circ_mm": 780.0, "other.measurement": 0.5}
        key, value = validate_artifacts(mesh_apose, payload)
        assert key == "underbust_circ_mm"


# ── validate_schema_split ─────────────────────────────────────────────────────

class TestValidateSchemaSplit:
    """Tests for standard vs personalized field classification."""

    def test_standard_keys_classified(self, full_standard_measurements):
        result = validate_schema_split(full_standard_measurements)
        # All 59 standard keys should be in present list.
        assert len(result["standard_present"]) == 59
        assert len(result["standard_missing"]) == 0

    def test_coverage_full_is_one(self, full_standard_measurements):
        result = validate_schema_split(full_standard_measurements)
        assert result["standard_coverage"] == 1.0

    def test_personalized_key_classified(self):
        payload = {"underbust_circ_mm": 780.0}
        result = validate_schema_split(payload)
        assert "underbust_circ_mm" in result["personalized"]
        assert "underbust_circ_mm" not in result["standard_present"]

    def test_aura_derived_key_unclassified(self):
        # Aura mesh-derived keys (gate outputs) are not in either registry.
        payload = {"bust_circ_mm": 920.0, "projection_depth_mm": 85.0}
        result = validate_schema_split(payload)
        assert "bust_circ_mm" in result["unclassified"]
        assert "projection_depth_mm" in result["unclassified"]

    def test_partial_standard_reports_missing(self):
        # 1 standard key present → 58 missing.
        payload = {"torso.chest_circumference": 0.92}
        result = validate_schema_split(payload)
        assert len(result["standard_present"]) == 1
        assert len(result["standard_missing"]) == 58

    def test_partial_coverage_ratio(self):
        # 1 of 59 → ~0.0169
        payload = {"torso.chest_circumference": 0.92}
        result = validate_schema_split(payload)
        assert 0.016 < result["standard_coverage"] < 0.018

    def test_non_dict_raises(self):
        with pytest.raises(IntakeContractError) as exc_info:
            validate_schema_split("not-a-dict")
        assert exc_info.value.reason_code == "INVALID_SCHEMA"


# ── check_pose (non-raising wrapper) ─────────────────────────────────────────

class TestCheckPose:
    """Tests for the non-raising check_pose wrapper."""

    def test_valid_returns_true(self):
        ok, pose, _ = check_pose("a-pose")
        assert ok is True
        assert pose == "a-pose"

    def test_invalid_returns_false(self):
        ok, pose, msg = check_pose("t-pose", "scan.obj")
        assert ok is False
        assert pose is None
        assert "INTAKE_REJECT" in msg

    def test_inferred_returns_true(self):
        ok, pose, _ = check_pose(None, "FitWomanHOH.obj")
        assert ok is True
        assert pose == "hands-on-hips"


# ── check_artifacts (non-raising wrapper) ────────────────────────────────────

class TestCheckArtifacts:
    """Tests for the non-raising check_artifacts wrapper."""

    def test_valid_returns_true(self, valid_measurements, mesh_apose):
        ok, key, value, msg = check_artifacts(mesh_apose, valid_measurements)
        assert ok is True
        assert value > 0

    def test_missing_underbust_returns_false(self, mesh_apose, measurements_no_underbust):
        ok, key, value, msg = check_artifacts(mesh_apose, measurements_no_underbust)
        assert ok is False
        assert "INTAKE_REJECT" in msg

    def test_none_mesh_returns_false(self, valid_measurements):
        ok, key, value, msg = check_artifacts(None, valid_measurements)
        assert ok is False


# ── IntakeContractError attributes ────────────────────────────────────────────

class TestIntakeContractError:
    """Tests that the exception carries structured fields."""

    def test_reason_code_attribute(self):
        exc = IntakeContractError("TEST_CODE", "test message")
        assert exc.reason_code == "TEST_CODE"

    def test_message_attribute(self):
        exc = IntakeContractError("TEST_CODE", "test message")
        assert exc.message == "test message"

    def test_str_includes_prefix(self):
        exc = IntakeContractError("MISSING_MESH", "no mesh")
        assert "INTAKE_REJECT" in str(exc)
        assert "MISSING_MESH" in str(exc)

    def test_is_value_error_subclass(self):
        # Must be catchable as ValueError for backward compatibility.
        exc = IntakeContractError("X", "y")
        assert isinstance(exc, ValueError)
