"""
Models: Diagnostic Contract Types
==================================

Defines the structured diagnostic output that every gate MUST emit alongside
its measurement values.

Diagnostic Contract pattern:
  Rather than returning raw measurements and hoping callers detect failures by
  checking for None values, every gate emits a DiagnosticContract that explicitly
  describes:
    - WHETHER the extraction succeeded (status)
    - WHY it failed if it did (failure_code)
    - WHICH algorithm was used (method)
    - HOW confident the result is (confidence)
    - EXTRA evidence for debugging (details)

  This pattern makes QA, monitoring, and debugging much easier: you can filter
  the JSON output for any gate where status != "PASS" without parsing measurement
  values.

Status taxonomy:
  PASS      — Primary algorithm succeeded; measurements are reliable.
  FALLBACK  — Primary algorithm failed; a degraded secondary method was used.
              Measurements are present but less accurate.
              Example: apex detection fell back from curvature to geometric median.
  FAIL      — All methods failed; measurements for this gate are None.
              Downstream should not use these fields for garment fitting.
  DEFERRED  — Gate is intentionally not implemented in this sprint.
              Measurements are None by design, not because of a runtime error.
              Example: Gate4Shoulder.

Relationship to MeasurementResult:
  Each gate.extract() returns a MeasurementResult, which holds BOTH the
  measurement dict and the DiagnosticContract.  GateExecutor stores the
  DiagnosticContract (serialised to a dict) in QualityMetadata.gate_diagnostics.
"""

from typing import Any, Dict, List, Optional, Literal
from dataclasses import dataclass, asdict


# StatusType constrains the set of valid status strings.
# Using Literal[] instead of a plain str means type checkers (mypy/pyright)
# will flag incorrect status values at development time.
StatusType = Literal["PASS", "FALLBACK", "FAIL", "DEFERRED"]


@dataclass
class DiagnosticContract:
    """
    Per-gate diagnostic metadata emitted alongside measurements.

    Every gate must produce one of these and attach it to its MeasurementResult.
    GateExecutor then serialises it and stores it in QualityMetadata.gate_diagnostics
    under the gate's name, so the final JSON output has a diagnostics section.

    Fields:
        status:       One of PASS / FALLBACK / FAIL / DEFERRED (see module docstring).
        failure_code: Machine-readable reason for non-PASS status.
                      Convention: ALL_CAPS_WITH_UNDERSCORES.
                      Examples: "REGION_TOO_SMALL", "NO_IMF_SECTION_FOUND",
                                "GATE_IV_DEFERRED_TO_SPRINT_7".
                      Should be None when status == "PASS".
        method:       Name of the algorithm path taken.
                      Examples: "local_curvature_maximum", "geodesic_fallback",
                                "imf_mesh_section_kasa_circle".
                      Useful for diagnosing which code branch was exercised.
        confidence:   Float in [0.0, 1.0].
                      0.0 = no confidence (FAIL / DEFERRED).
                      1.0 = maximum confidence (ideal PASS).
                      Gates compute this from density, shape, and watertight scores;
                      see each gate's _estimate_confidence() method.
        details:      Gate-specific metadata dict for debugging.
                      Not used by downstream fitting algorithms; purely for
                      engineering inspection of the JSON output.
                      Examples: apex coordinates, loop vertex count,
                                number of circumference segments found.
    """
    status: StatusType
    failure_code: Optional[str] = None
    method: Optional[str] = None
    confidence: float = 0.0
    # details defaults to None in the dataclass declaration;
    # __post_init__ replaces None with an empty dict so callers can always
    # safely do .details["key"] without an AttributeError.
    details: Dict[str, Any] = None

    def __post_init__(self):
        # Ensure details is always a dict, never None, so downstream code
        # can safely do contract.details.get("key") without None-checking.
        if self.details is None:
            self.details = {}

    def to_dict(self) -> Dict[str, Any]:
        """
        Serialise the diagnostic contract to a JSON-compatible plain dict.

        Called by MeasurementResult.to_dict() and GateExecutor before storing
        the diagnostic in QualityMetadata.gate_diagnostics.

        Returns:
            Dict with all fields as JSON-safe types (str, float, dict, None).
        """
        d = asdict(self)
        d["details"] = self.details or {}
        return d


@dataclass
class MeasurementResult:
    """
    The structured output returned by every gate's extract() method.

    Holds two things:
      measurements: flat dict of {field_name: float_or_None} for the fields
                    this gate owns.  Keys must match the 100-pt spec IDs.
      diagnostic:   DiagnosticContract describing how well the extraction went.

    GateExecutor uses this object to:
      1. Merge measurements into the running all_measurements accumulator.
      2. Store the diagnostic under gate_name in gate_diagnostics.
    """
    gate_name: str
    measurements: Dict[str, Optional[float]]
    diagnostic: DiagnosticContract

    def to_dict(self) -> Dict[str, Any]:
        return {
            "gate_name": self.gate_name,
            "measurements": self.measurements,
            "diagnostic": self.diagnostic.to_dict(),
        }
