"""
Gate 2: IMF Arc Extraction
==========================

This module is a thin gate wrapper that delegates all computation to the
extractor module at scripts/extractors/gate2_imf_arc.py.

Role of this wrapper:
  - Conforms to the BaseGate interface expected by GateExecutor.
  - Calls the legacy extractor function that contains the actual algorithm.
  - Maps the extractor's flat dict output into Aura's structured MeasurementResult
    (with DiagnosticContract status/confidence/failure_code).

Why is the logic in extractors/ rather than here?
  The extraction algorithm was originally written as a standalone module
  (gate2_imf_arc.py in extractors/).  This wrapper preserves backwards
  compatibility while integrating with the gate framework added in Sprint 5.

Unlocked Fields (100-pt spec):
  ID 5  — imf_arc_left_mm              (arc length from left IMF endpoint to midpoint)
  ID 6  — imf_arc_right_mm             (arc length from right IMF endpoint to midpoint)
  ID 7  — imf_span_mm                  (straight-line span between IMF endpoints)
  ID 35 — imf_curvature_radius_left_mm (best-fit wire channel radius, left side)
  ID 36 — imf_curvature_radius_right_mm(best-fit wire channel radius, right side)
  ID 37 — imf_patch_curvature_left_deg (fold sharpness, left side)
  ID 38 — imf_patch_curvature_right_deg(fold sharpness, right side)
"""

from typing import Any, Dict
import trimesh

from gates.base_gate import BaseGate
from models import MeasurementResult

# Import logic from extractor module (legacy compatibility wrapper)
from extractors.gate2_imf_arc import extract_gate2_measurements as legacy_extract


class Gate2IMFArc(BaseGate):
    """
    Gate 2: IMF (inframammary fold) arc extraction via horizontal mesh sectioning.

    This gate slices the mesh at the IMF Y level, identifies the dominant
    body-contour loop in the cross-section, and measures the arc length on
    each side of the fold.

    See extractors/gate2_imf_arc.py for the full algorithm documentation.
    """

    @property
    def gate_name(self) -> str:
        # Unique identifier used by GateExecutor to key this gate's output.
        return "gate2_imf_arc"

    def extract(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
    ) -> MeasurementResult:
        """
        Run Gate 2 extraction by calling the legacy extractor function.

        The extractor returns a flat dict with all measurements and gate-level
        diagnostics mixed together.  This method separates them into:
          - measurements dict: the output values (mm, degrees)
          - DiagnosticContract: status/confidence/failure_code/details

        Args:
            mesh:      trimesh.Trimesh (Y-up, metres)
            landmarks: dict with at minimum imf_left, imf_right, imf_midpoint

        Returns:
            MeasurementResult with 7 measurement fields + DiagnosticContract
        """
        from models import DiagnosticContract
        
        # Run the full extraction algorithm from the extractor module
        result = legacy_extract(mesh, landmarks)

        # Separate measurement values from diagnostic fields.
        # The extractor returns a flat dict; we split it here.
        measurements = {
            "imf_arc_left_mm":                result.get("imf_arc_left_mm"),
            "imf_arc_right_mm":               result.get("imf_arc_right_mm"),
            "imf_span_mm":                    result.get("imf_span_mm"),
            "imf_curvature_radius_left_mm":   result.get("imf_curvature_radius_left_mm"),
            "imf_curvature_radius_right_mm":  result.get("imf_curvature_radius_right_mm"),
            "imf_patch_curvature_left_deg":   result.get("imf_patch_curvature_left_deg"),
            "imf_patch_curvature_right_deg":  result.get("imf_patch_curvature_right_deg"),
        }

        # Build the structured diagnostic contract from the extractor's flat fields
        diagnostic = DiagnosticContract(
            status=result.get("gate2_status", "FAIL"),
            failure_code=result.get("gate2_failure_code"),
            method=result.get("gate2_method"),
            confidence=result.get("gate2_confidence", 0.0),
            details={
                "left_arc_vertices":  result.get("left_arc_vertices_count"),
                "right_arc_vertices": result.get("right_arc_vertices_count"),
            },
        )

        return self._create_result(measurements, diagnostic)
