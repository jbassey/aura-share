"""
Base Gate Class
===============

Abstract base class that ALL feature extraction gates must inherit from.

Role in the pipeline:
  GateExecutor holds a dict of BaseGate instances.  For each gate it calls
  gate.extract(mesh, landmarks) and expects back a MeasurementResult.
  Every gate MUST return this structured result — never raise silently or
  return a raw dict.  The base class provides two helpers (_create_diagnostic
  and _create_result) so concrete gates can assemble their results uniformly.

Why the abstract pattern?
  - Enforces a contract: every gate must declare gate_name and implement extract().
  - Makes GateExecutor type-safe: it can call gate.extract() on any gate without
    knowing which concrete class it is.
  - Centralises the DiagnosticContract + MeasurementResult construction logic
    in _create_diagnostic() and _create_result(), reducing boilerplate in each
    concrete gate.

Diagnostic Contract pattern:
  Every gate must emit a DiagnosticContract alongside its measurements.  This
  separates the WHAT (measurement values) from the HOW and HOW WELL (method,
  confidence, failure reason).  Downstream consumers can filter on status
  without parsing measurement values.
"""

from abc import ABC, abstractmethod
from typing import Dict, Optional, Any
import trimesh

from models import DiagnosticContract, MeasurementResult, StatusType


class BaseGate(ABC):
    """
    Abstract base for all feature extraction gates.

    Concrete gates (Gate1Apex, Gate2IMFArc, Gate3Circumference, Gate4Shoulder)
    must:
      1. Declare gate_name as a str property so GateExecutor can key them.
      2. Implement extract() returning a MeasurementResult.

    Concrete gates SHOULD:
      - Use _create_diagnostic() to build the DiagnosticContract.
      - Use _create_result() to wrap measurements + diagnostic into a result.
      - Never raise exceptions from extract(); catch errors internally and
        return status="FAIL" with a descriptive failure_code instead.
    """

    @property
    @abstractmethod
    def gate_name(self) -> str:
        """
        Unique string identifier for this gate, e.g. 'gate1_apex'.

        GateExecutor uses this as the key in its gates dict and in the
        gate_diagnostics output.  Must be stable across runs (used in JSON output).
        """
        pass

    @abstractmethod
    def extract(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
    ) -> MeasurementResult:
        """
        Extract measurements from a mesh using detected landmarks.

        This is the main entry point called by GateExecutor.  Concrete gates
        should perform all their geometry computation here and return a
        MeasurementResult regardless of success or failure.

        Contract:
          - Must NOT raise exceptions (catch internally, return FAIL diagnostic).
          - Measurement values may be None if extraction failed for that field.
          - DiagnosticContract.status must be one of: PASS, FALLBACK, FAIL, DEFERRED.

        Args:
            mesh:      trimesh.Trimesh in Y-up metre coordinates.
            landmarks: Dict produced by detect_landmarks.detect_all_landmarks().
                       Each gate reads only the subset of keys it needs.

        Returns:
            MeasurementResult with .measurements (dict) and .diagnostic (DiagnosticContract).
        """
        pass

    def _create_diagnostic(
        self,
        status: StatusType,
        failure_code: Optional[str] = None,
        method: Optional[str] = None,
        confidence: float = 0.0,
        details: Optional[Dict[str, Any]] = None,
    ) -> DiagnosticContract:
        """
        Convenience factory for building a DiagnosticContract.

        Concrete gates call this instead of constructing DiagnosticContract
        directly, which keeps the construction logic in one place.

        Args:
            status:       Required.  One of PASS | FALLBACK | FAIL | DEFERRED.
            failure_code: Machine-readable reason for non-PASS status.
                          e.g. "REGION_TOO_SMALL", "NO_IMF_SECTION_FOUND".
                          Should be None when status == "PASS".
            method:       Name of the algorithm used, e.g. "local_curvature_maximum".
                          Helps debug which code path was taken.
            confidence:   Float in [0.0, 1.0].  0.0 = no confidence (FAIL/DEFERRED);
                          1.0 = full confidence.  Used by _compute_verdict() in
                          GateExecutor to compute the overall verdict.
            details:      Gate-specific extra metadata dict (e.g., apex coordinates,
                          loop vertex count).  Serialised as-is into the JSON output.

        Returns:
            DiagnosticContract instance ready to embed in a MeasurementResult.
        """
        return DiagnosticContract(
            status=status,
            failure_code=failure_code,
            method=method,
            confidence=confidence,
            details=details or {},
        )

    def _create_result(
        self,
        measurements: Dict[str, Optional[float]],
        diagnostic: DiagnosticContract,
    ) -> MeasurementResult:
        """
        Convenience factory for wrapping measurements and diagnostic into a MeasurementResult.

        Concrete gates call this as the final return statement in extract():
          return self._create_result(measurements, diagnostic)

        This ensures gate_name is always set correctly and the caller (GateExecutor)
        can use result.gate_name for keying without a separate attribute lookup.

        Args:
            measurements: Dict mapping field names to float values or None.
                          Keys must be non-overlapping across gates (GateExecutor
                          merges all gates' dicts into one flat dict via update()).
            diagnostic:   DiagnosticContract for this gate (built via _create_diagnostic).

        Returns:
            MeasurementResult ready for GateExecutor to consume.
        """
        return MeasurementResult(
            gate_name=self.gate_name,
            measurements=measurements,
            diagnostic=diagnostic,
        )
