"""
Gate 4: Shoulder Anchor Detection
==================================

Detects lateral shoulder / strap-anchor points from the mesh for shoulder
slope measurement.  This is used to compute the strap placement and shoulder
slope angle (100-pt spec ID E5).

Current status: DEFERRED to future sprint.

Why is this deferred?
  Accurate shoulder landmark detection requires either:
    a) Pre-labelled FitMatch shoulder landmarks from the scan provider, or
    b) A robust algorithm that distinguishes the acromion (shoulder tip) from
       the clavicle, neck, and raised-arm geometry in T-/A-pose scans.
  Option (a) is gated on the FitMatch integration API (not yet confirmed).
  Option (b) is technically complex and was de-scoped from MVP.

  The detect_landmarks.py module DOES produce rough shoulder_left / shoulder_right
  estimates, but they are not accurate enough for the slope measurement without
  further validation against ground-truth scan data.

Target Fields:
  ID E5 — shoulder_slope_deg: angle of the shoulder line relative to horizontal.
             Used to determine strap length adjustment and back panel rake angle.

When this gate is activated, it should:
  1. Read shoulder_left and shoulder_right from the landmarks dict.
  2. Compute the signed Y difference between left and right shoulder.
  3. Compute the X distance between them.
  4. Return atan2(dY, dX) in degrees as the slope.
  5. Validate that the distance between shoulders is anatomically plausible
     (typically 350–480 mm for an adult female).
"""

from typing import Any, Dict
import trimesh

from gates.base_gate import BaseGate
from models import MeasurementResult, DiagnosticContract


class Gate4Shoulder(BaseGate):
    """
    Gate 4: Shoulder anchor detection — currently deferred.

    This gate is registered with GateExecutor and always returns DEFERRED
    status with shoulder_slope_deg = None.  When the gate is eventually
    activated (future sprint), this class will be updated with the actual
    detection algorithm.

    The gate must still be present and return a valid MeasurementResult
    so that the 100-pt output template shows the field as DEFERRED rather
    than crashing on a missing key.
    """

    @property
    def gate_name(self) -> str:
        # Used by GateExecutor to identify this gate's output.
        return "gate4_shoulder"

    def extract(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
    ) -> MeasurementResult:
        """
        Return a DEFERRED result for the shoulder slope measurement.

        No computation is performed.  The gate simply signals to the 100-pt
        output system that this field is known to be not-yet-implemented,
        rather than being a runtime failure.

        When activated in a future sprint, this method will:
          1. Extract shoulder_left and shoulder_right from landmarks.
          2. Compute the slope angle from the Y/X difference.
          3. Return PASS/FAIL based on anatomical plausibility checks.
        """
        measurements = {
            "shoulder_slope_deg": None,  # deferred — will be computed in a future sprint
        }

        diagnostic = DiagnosticContract(
            status="DEFERRED",
            failure_code="GATE_IV_DEFERRED_TO_SPRINT_7",
            method=None,   # no method yet — gate not implemented
            confidence=0.0,
            details={
                "left_anchor":  None,
                "right_anchor": None,
                "reason":       "Requires real FitMatch landmark calibration",
            },
        )

        return self._create_result(measurements, diagnostic)
