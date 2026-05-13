"""
Gate 2: IMF Arc Extraction
==========================

Extracts inframammary fold arc lengths via horizontal mesh section.

Unlocked Fields:
    - D2: imf_arc_left_mm
    - D3: imf_arc_right_mm
    - D4: imf_span_mm
"""

from typing import Any, Dict
import trimesh

from gates.base_gate import BaseGate
from models import MeasurementResult

# Import logic from extractor module (legacy compatibility wrapper)
from extractors.gate2_imf_arc import extract_gate2_measurements as legacy_extract


class Gate2IMFArc(BaseGate):
    """IMF arc extraction via mesh sectioning."""

    @property
    def gate_name(self) -> str:
        return "gate2_imf_arc"

    def extract(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
    ) -> MeasurementResult:
        """Extract IMF arc measurements using legacy implementation."""
        from models import DiagnosticContract
        
        # Use legacy implementation
        result = legacy_extract(mesh, landmarks)

        measurements = {
            "imf_arc_left_mm":                result.get("imf_arc_left_mm"),
            "imf_arc_right_mm":               result.get("imf_arc_right_mm"),
            "imf_span_mm":                    result.get("imf_span_mm"),
            "imf_curvature_radius_left_mm":   result.get("imf_curvature_radius_left_mm"),
            "imf_curvature_radius_right_mm":  result.get("imf_curvature_radius_right_mm"),
            "imf_patch_curvature_left_deg":   result.get("imf_patch_curvature_left_deg"),
            "imf_patch_curvature_right_deg":  result.get("imf_patch_curvature_right_deg"),
        }

        diagnostic = DiagnosticContract(
            status=result.get("gate2_status", "FAIL"),
            failure_code=result.get("gate2_failure_code"),
            method=result.get("gate2_method"),
            confidence=result.get("gate2_confidence", 0.0),
            details={
                "left_arc_vertices": result.get("left_arc_vertices_count"),
                "right_arc_vertices": result.get("right_arc_vertices_count"),
            },
        )

        return self._create_result(measurements, diagnostic)
