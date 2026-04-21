"""
Gate 4: Shoulder Anchor Detection
==================================

Detects lateral shoulder points for shoulder slope measurement.

Target Fields:
    - E5: shoulder_slope_deg (DEFERRED TO SPRINT 7)

Status: DEFERRED
    Requires real FitMatch landmark calibration for production robustness.
"""

from typing import Any, Dict
import trimesh

from gates.base_gate import BaseGate
from models import MeasurementResult, DiagnosticContract


class Gate4Shoulder(BaseGate):
    """Shoulder anchor detection (deferred to Sprint 7)."""

    @property
    def gate_name(self) -> str:
        return "gate4_shoulder"

    def extract(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
    ) -> MeasurementResult:
        """Extract shoulder measurements (currently deferred)."""
        measurements = {
            "shoulder_slope_deg": None,
        }

        diagnostic = DiagnosticContract(
            status="DEFERRED",
            failure_code="GATE_IV_DEFERRED_TO_SPRINT_7",
            method=None,
            confidence=0.0,
            details={
                "left_anchor": None,
                "right_anchor": None,
                "reason": "Requires real FitMatch landmark calibration",
            },
        )

        return self._create_result(measurements, diagnostic)
