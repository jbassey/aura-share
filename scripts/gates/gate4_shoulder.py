"""
Gate 4: Shoulder Anchor Detection
=================================

Detects lateral shoulder anchors from mesh geometry and computes
``shoulder_slope_deg`` for strap-related downstream fields.

This gate now runs in a mesh-only heuristic mode:
  - Uses suprasternal notch + MAL landmarks to bound shoulder candidate regions
  - Selects top-Y / anterior-biased anchors on each side
  - Supports unilateral mirroring fallback when one side is missing

Important:
  This is still a provisional geometric heuristic. Outputs are computable
  without additional FitMatch data, but should be treated as advisory until
  calibration against production ground truth is completed.
"""

from typing import Any, Dict
import trimesh

from gates.base_gate import BaseGate
from models import MeasurementResult, DiagnosticContract
from extractors.gate4_shoulder_anchor import extract_gate4_measurements


class Gate4Shoulder(BaseGate):
    """Gate 4 shoulder extraction using mesh-only heuristic anchors."""

    @property
    def gate_name(self) -> str:
        # Used by GateExecutor to identify this gate's output.
        return "gate4_shoulder"

    def extract(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
    ) -> MeasurementResult:
      """Run shoulder-anchor extraction and return structured gate diagnostics."""
      result = extract_gate4_measurements(mesh, landmarks)

      measurements = {
        "shoulder_slope_deg": result.get("shoulder_slope_deg"),
      }

      status = result.get("gate4_status", "FAIL")
      failure_code = result.get("gate4_failure_code")
      method = result.get("gate4_method")
      confidence = float(result.get("gate4_confidence", 0.0))

      # In provisional mode, an unavailable slope should not hard-fail the
      # full run. Emit DEFERRED so downstream QA stays stable and exporters
      # can still mark strap_slope as deferred while keeping other outputs.
      if status == "FAIL" and result.get("shoulder_slope_deg") is None:
        status = "DEFERRED"
        failure_code = "GATE4_PROVISIONAL_UNAVAILABLE"
        confidence = 0.0

      details = {
        "left_anchor": result.get("left_anchor"),
        "right_anchor": result.get("right_anchor"),
        "mode": "mesh_only_provisional",
      }

      if status == "FALLBACK":
        details["provisional_note"] = "Unilateral shoulder anchor mirrored"
      if status == "DEFERRED":
        details["provisional_note"] = "Mesh-only shoulder heuristic could not produce a plausible slope"

      diagnostic = DiagnosticContract(
        status=status,
        failure_code=failure_code,
        method=method,
        confidence=confidence,
        details=details,
      )

      return self._create_result(measurements, diagnostic)
