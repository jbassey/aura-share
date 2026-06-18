"""
Models: Fit Graph Payload Schema
=================================

Defines the top-level data containers for the complete output emitted by the
Fit Graph extraction pipeline.

Hierarchy of the output JSON:
  FitGraphPayload
    ├── version           (str)         schema version, e.g. "0.3.2"
    ├── mesh_filename     (str)         source OBJ filename for traceability
    ├── measurements      (dict)        flat dict of all extracted field values
    └── quality           (QualityMetadata)
          ├── overall_verdict   (str)     PASS | WARN | FAIL
          └── gate_diagnostics  (dict)    per-gate DiagnosticContract dicts

Why flat measurements?
  The 100-pt spec references field IDs by name (e.g., "bust_circumference_mm").
  Keeping measurements as a single flat dict makes it trivial for downstream
  consumers (FitMatch API, CSV exporter, QA dashboard) to look up any field
  without navigating nested structures.

Why QualityMetadata separate from measurements?
  Quality data is for engineering / QA, not for garment fitting.  Separating
  it means the fitting algorithm can safely ignore the quality section and just
  consume measurements, while the QA dashboard can focus only on quality.
"""

from typing import Any, Dict, List, Optional
from dataclasses import dataclass, asdict, field
from .diagnostic_contract import DiagnosticContract

# ── Phase 1 field classification ─────────────────────────────────────────────
#
# STANDARD_MEASUREMENT_KEYS: the 59 fields delivered by QuadraScan in the
# GoAura_QuadraScan Measurement List_061726.xlsx standard output.
# These are the fields Aura can always expect from the FitMatch standard payload.
STANDARD_MEASUREMENT_KEYS: frozenset = frozenset({
    # Breadth Measurements
    "torso.shoulder_breadth",
    "torso.anterior_posterior_chest_breadth",
    "torso.transverse_chest_breadth",
    "torso.waist_breadth",
    "torso.hip_breadth",
    "arm.elbow_breadth",
    "arm.elbow_breadth_left",
    "arm.elbow_breadth_right",
    # Full Body Measurements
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
    # Lower Body Circumferences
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
    # Upper Body Circumferences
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

# PERSONALIZED_FIELD_KEYS: outputs specific to Aura's personalized scope
# that are NOT part of the standard QuadraScan list.  These are delivered
# through a separate agreement and must be tracked distinctly.
PERSONALIZED_FIELD_KEYS: frozenset = frozenset({
    # Underbust is Aura's only confirmed personalized output from FitMatch.
    # All downstream Aura-derived circumference fields are also personalized.
    "underbust_circ_mm",
    "underbust_area_mm2",
    "underbust_area_left_mm2",
    "underbust_area_right_mm2",
    "band_size_inches",
})


@dataclass
class QualityMetadata:
    """
    Overall quality summary and per-gate diagnostics for one pipeline run.

    Fields:
        overall_verdict:  Aggregated verdict for the whole run.
                          PASS  — all gates succeeded (or are DEFERRED).
                          WARN  — at least one gate used a FALLBACK method.
                          FAIL  — at least one gate returned FAIL status.
                          Computed by GateExecutor._compute_verdict().
        gate_diagnostics: Dict mapping gate_name to the serialised
                          DiagnosticContract dict for that gate.
                          e.g. {
                            "gate1_apex":   {"status": "PASS", "confidence": 0.82, ...},
                            "gate2_imf_arc":{"status": "FALLBACK", "failure_code": ..., ...},
                            ...
                          }
    """


    overall_verdict: str  # "PASS" | "WARN" | "FAIL" (see GateExecutor._compute_verdict)
    gate_diagnostics: Dict[str, Any] = field(default_factory=dict)  # gate_name → diagnostic dict

    def to_dict(self) -> Dict[str, Any]:
        """
        Serialise to a JSON-compatible plain dict.
        Uses dataclasses.asdict() which recursively converts nested dataclasses.
        """
        return asdict(self)
@dataclass
class FitGraphPayload:
    """
    Complete Stage 2 Fit Graph JSON payload for one subject scan.

    This is the root object that FitGraphService.extract() returns and
    FitGraphService.save_payload() writes to disk as JSON.

    Fields:
        version:        Schema version string, e.g. "0.3.2".
                        Bump when the output field set changes in a breaking way.
        mesh_filename:  Source OBJ filename (basename only, not full path).
                        Embedded for traceability: allows the JSON to be
                        matched back to its source scan without external metadata.
        measurements:   Flat dict of all extracted measurement values.
                        Field names match the 100-pt spec IDs.
                        Values are floats (mm or degrees) or None if extraction
                        failed/was deferred for that field.
                        Currently 20-21 live fields in this MVP.
        quality:        QualityMetadata with overall verdict and per-gate
                        diagnostic contracts.
    """
    version: str
    mesh_filename: str
    measurements: Dict[str, Optional[float]]
    # quality must come before field_provenance so non-default follows
    # non-default in Python 3.9 dataclass ordering rules.
    quality: QualityMetadata
    field_provenance: Dict[str, str] = field(default_factory=dict)

    @property
    def field_classification(self) -> Dict[str, List[str]]:
        """Classify each measurement key as standard or personalized.

        Returns a dict with two lists:
          "standard":     keys present in measurements that match the 59-field
                          QuadraScan standard list.
          "personalized": keys present in measurements that are Aura-specific
                          personalized outputs (e.g. underbust_circ_mm).
          "unclassified": keys not in either registered set (Aura internal
                          derived fields from mesh geometry).
        """
        standard: List[str] = []
        personalized: List[str] = []
        unclassified: List[str] = []

        for key in self.measurements:
            if key in STANDARD_MEASUREMENT_KEYS:
                standard.append(key)
            elif key in PERSONALIZED_FIELD_KEYS:
                personalized.append(key)
            else:
                # Aura-internal mesh-derived fields (gate outputs not in the
                # FitMatch standard list and not a personalized field).
                unclassified.append(key)

        return {
            "standard": sorted(standard),
            "personalized": sorted(personalized),
            "unclassified": sorted(unclassified),
        }

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "mesh_filename": self.mesh_filename,
            "measurements": self.measurements,
            "field_provenance": self.field_provenance,
            # field_classification makes the standard/personalized split
            # visible in the output JSON for QA and downstream consumers.
            "field_classification": self.field_classification,
            "quality": self.quality.to_dict(),
        }
