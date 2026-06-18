"""
Tests: Phase 1 Payload Contract (field classification)
========================================================
Date: June 18, 2026
Target: scripts/models/payload.py — STANDARD_MEASUREMENT_KEYS,
        PERSONALIZED_FIELD_KEYS, FitGraphPayload.field_classification,
        FitGraphPayload.to_dict()

Coverage:
  - STANDARD_MEASUREMENT_KEYS contains exactly 59 entries.
  - PERSONALIZED_FIELD_KEYS contains at minimum underbust fields.
  - field_classification correctly splits standard, personalized, unclassified.
  - to_dict() output includes "field_classification" section.
  - No key appears in more than one classification bucket.
"""

import pytest

from models.payload import (
    STANDARD_MEASUREMENT_KEYS,
    PERSONALIZED_FIELD_KEYS,
    FitGraphPayload,
    QualityMetadata,
)


# ── Key set constants ─────────────────────────────────────────────────────────

class TestKeySetConstants:
    """Verify registered key sets match the confirmed contract."""

    def test_standard_keys_count_is_59(self):
        # Must exactly match GoAura_QuadraScan Measurement List_061726.xlsx.
        assert len(STANDARD_MEASUREMENT_KEYS) == 59

    def test_standard_keys_are_frozenset(self):
        assert isinstance(STANDARD_MEASUREMENT_KEYS, frozenset)

    def test_personalized_keys_contains_underbust(self):
        # underbust_circ_mm is Aura's primary personalized output.
        assert "underbust_circ_mm" in PERSONALIZED_FIELD_KEYS

    def test_personalized_keys_are_frozenset(self):
        assert isinstance(PERSONALIZED_FIELD_KEYS, frozenset)

    def test_no_overlap_between_standard_and_personalized(self):
        # A key must not appear in both sets — that would indicate a contract error.
        overlap = STANDARD_MEASUREMENT_KEYS & PERSONALIZED_FIELD_KEYS
        assert len(overlap) == 0, f"Overlapping keys: {overlap}"

    def test_underbust_not_in_standard_keys(self):
        # FitMatch confirmed underbust is a personalized output, not standard.
        assert "underbust_circ_mm" not in STANDARD_MEASUREMENT_KEYS

    def test_chest_circumference_in_standard(self):
        # Sanity check: torso.chest_circumference is in the standard 59.
        assert "torso.chest_circumference" in STANDARD_MEASUREMENT_KEYS

    def test_hip_circumference_in_standard(self):
        assert "torso.hip_circumference" in STANDARD_MEASUREMENT_KEYS


# ── Helpers to build minimal FitGraphPayload ──────────────────────────────────

def _make_quality(**kwargs) -> QualityMetadata:
    """Build a minimal QualityMetadata for payload construction."""
    return QualityMetadata(
        overall_verdict=kwargs.get("overall_verdict", "PASS"),
        gate_diagnostics=kwargs.get("gate_diagnostics", {}),
    )


def _make_payload(measurements: dict) -> FitGraphPayload:
    """Build a minimal FitGraphPayload with given measurements."""
    return FitGraphPayload(
        version="0.3.2",
        mesh_filename="test_scan.obj",
        measurements=measurements,
        field_provenance={k: "test" for k in measurements},
        quality=_make_quality(),
    )


# ── field_classification property ─────────────────────────────────────────────

class TestFieldClassification:
    """Tests for FitGraphPayload.field_classification property."""

    def test_standard_key_classified_as_standard(self):
        payload = _make_payload({"torso.chest_circumference": 920.0})
        cls = payload.field_classification
        assert "torso.chest_circumference" in cls["standard"]

    def test_underbust_classified_as_personalized(self):
        payload = _make_payload({"underbust_circ_mm": 780.0})
        cls = payload.field_classification
        assert "underbust_circ_mm" in cls["personalized"]
        assert "underbust_circ_mm" not in cls["standard"]

    def test_gate_derived_field_classified_as_unclassified(self):
        # Aura mesh-derived gate outputs are not in either registry.
        payload = _make_payload({"projection_depth_mm": 85.0, "bust_circ_mm": 920.0})
        cls = payload.field_classification
        assert "projection_depth_mm" in cls["unclassified"]
        assert "bust_circ_mm" in cls["unclassified"]

    def test_no_key_in_multiple_buckets(self):
        # Each key must appear in exactly one classification bucket.
        measurements = {
            "torso.chest_circumference": 0.92,   # standard
            "underbust_circ_mm": 780.0,           # personalized
            "projection_depth_mm": 85.0,          # unclassified
        }
        payload = _make_payload(measurements)
        cls = payload.field_classification
        all_classified = cls["standard"] + cls["personalized"] + cls["unclassified"]
        # No duplicates.
        assert len(all_classified) == len(set(all_classified))

    def test_all_measurement_keys_classified(self, full_standard_measurements):
        payload = _make_payload(full_standard_measurements)
        cls = payload.field_classification
        all_classified = set(cls["standard"] + cls["personalized"] + cls["unclassified"])
        assert all_classified == set(full_standard_measurements.keys())

    def test_empty_measurements_gives_empty_buckets(self):
        payload = _make_payload({})
        cls = payload.field_classification
        assert cls["standard"] == []
        assert cls["personalized"] == []
        assert cls["unclassified"] == []

    def test_classification_is_sorted(self):
        measurements = {
            "torso.waist_circumference": 0.73,
            "torso.chest_circumference": 0.92,
        }
        payload = _make_payload(measurements)
        cls = payload.field_classification
        # sorted() output must equal the actual list.
        assert cls["standard"] == sorted(cls["standard"])


# ── to_dict() output ──────────────────────────────────────────────────────────

class TestPayloadToDict:
    """Tests that to_dict() serializes field_classification into output JSON."""

    def test_field_classification_in_output(self):
        payload = _make_payload({"torso.chest_circumference": 0.92})
        d = payload.to_dict()
        assert "field_classification" in d

    def test_output_has_standard_key(self):
        payload = _make_payload({"torso.chest_circumference": 0.92})
        d = payload.to_dict()
        assert "standard" in d["field_classification"]

    def test_output_has_personalized_key(self):
        payload = _make_payload({"underbust_circ_mm": 780.0})
        d = payload.to_dict()
        assert "personalized" in d["field_classification"]

    def test_output_has_required_top_level_keys(self):
        payload = _make_payload({})
        d = payload.to_dict()
        for key in ("version", "mesh_filename", "measurements",
                    "field_provenance", "field_classification", "quality"):
            assert key in d, f"Missing key in to_dict() output: {key}"

    def test_field_provenance_in_output(self):
        payload = _make_payload({"torso.chest_circumference": 0.92})
        d = payload.to_dict()
        assert "field_provenance" in d
