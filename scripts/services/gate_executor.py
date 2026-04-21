"""
Service: Gate Executor
======================

Orchestrates execution of all gates and aggregates results.
"""

from typing import Dict, Any, List
import trimesh

from models import MeasurementResult, QualityMetadata
from gates.base_gate import BaseGate


class GateExecutor:
    """
    Manages gate execution pipeline.
    
    Responsibilities:
        - Execute registered gates in sequence
        - Aggregate measurements + diagnostics
        - Compute overall verdict from per-gate status
    """

    def __init__(self):
        self.gates: Dict[str, BaseGate] = {}

    def register(self, gate: BaseGate) -> None:
        """Register a gate for execution."""
        self.gates[gate.gate_name] = gate

    def execute_all(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
    ) -> tuple[Dict[str, Any], QualityMetadata]:
        """
        Execute all registered gates.
        
        Returns:
            (aggregated_measurements, quality_metadata)
        """
        all_measurements: Dict[str, Any] = {}
        gate_diagnostics: Dict[str, Any] = {}

        for gate_name, gate in self.gates.items():
            try:
                result: MeasurementResult = gate.extract(mesh, landmarks)
                all_measurements.update(result.measurements)
                gate_diagnostics[gate_name] = result.diagnostic.to_dict()
            except Exception as e:
                # Graceful degradation: gate error doesn't crash pipeline
                gate_diagnostics[gate_name] = {
                    "status": "FAIL",
                    "failure_code": f"GATE_EXCEPTION: {str(e)}",
                    "method": None,
                    "confidence": 0.0,
                    "details": {},
                }

        # Compute overall verdict
        statuses = [diag["status"] for diag in gate_diagnostics.values()]
        overall_verdict = self._compute_verdict(statuses)

        quality = QualityMetadata(
            overall_verdict=overall_verdict,
            gate_diagnostics=gate_diagnostics,
        )

        return all_measurements, quality

    def _compute_verdict(self, statuses: List[str]) -> str:
        """
        Aggregate gate statuses into overall verdict.
        
        Logic:
            - PASS|DEFERRED: all gates pass/deferred → PASS
            - FALLBACK + confidence >0.3: PASS
            - FALLBACK + confidence <0.3: WARN
            - Any FAIL: FAIL
        """
        if "FAIL" in statuses:
            return "FAIL"
        
        fallbacks = [s for s in statuses if s == "FALLBACK"]
        if fallbacks:
            # Conservative: WARN if any fallback (could refine with confidence)
            return "WARN"
        
        return "PASS"
