"""
Service: Gate Executor
======================

Orchestrates execution of all registered gates and merges their outputs into
a single flat measurement dict plus a structured QualityMetadata object.

Role in the pipeline:
  LandmarkDetector → [GateExecutor] → FitGraphService → JSON payload

  GateExecutor is the hub of Stage 2.  It holds a registry of all gate objects
  (Gate1Apex, Gate2IMFArc, Gate3Circumference, Gate4Shoulder) and calls each
  one in turn, accumulating their measurements via dict.update().

Gate execution order:
  Gates are stored in a plain dict (insertion order preserved in Python 3.7+).
  They are executed in the order they were registered via register().  Gate
  output measurement dicts are merged in that same order, so later gates can
  potentially override earlier ones if they share key names — by design, gate
  output keys are non-overlapping.

Error isolation:
  If a gate raises an uncaught exception, GateExecutor catches it, records a
  FAIL diagnostic with the exception message, and continues to the next gate.
  This ensures that a single bad gate never crashes the whole pipeline.

Output:
  Returns (all_measurements, quality) where:
    all_measurements — flat dict of {field_name: value_or_None} for all gates
    quality          — QualityMetadata with overall_verdict and per-gate diagnostics
"""

from typing import Dict, Any, List
import trimesh

from models import MeasurementResult, QualityMetadata
from gates.base_gate import BaseGate


class GateExecutor:
    """
    Manages gate execution pipeline.

    Gates are registered via register() and executed in insertion order by
    execute_all().  Each gate must implement the BaseGate interface, which
    means it must return a MeasurementResult containing a measurements dict
    and a DiagnosticContract.

    Design choice — dict-of-gates rather than list:
      Using gate_name as the key allows O(1) lookup and prevents accidentally
      registering the same gate twice (second registration silently replaces
      the first, which is intentional for testing/hot-reload scenarios).
    """

    def __init__(self):
        # Ordered dict of gate_name → gate object.
        # Insertion order determines execution order.
        self.gates: Dict[str, BaseGate] = {}

    def register(self, gate: BaseGate) -> None:
        """
        Register a gate for execution.

        The gate is stored under its own gate_name property.  If a gate with
        the same name is already registered, it will be overwritten.  This is
        intentional so tests can swap in mock gates without needing a reset.

        Args:
            gate: Any class that inherits from BaseGate.
        """
        self.gates[gate.gate_name] = gate

    def execute_all(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
    ) -> tuple[Dict[str, Any], QualityMetadata]:
        """
        Execute all registered gates in registration order.

        For each gate:
          1. Calls gate.extract(mesh, landmarks).
          2. Merges the gate's measurements into all_measurements via update().
             Later gates can therefore override earlier ones — by convention,
             gate output keys are non-overlapping so this never happens.
          3. Stores the gate's diagnostic (serialised to dict) in gate_diagnostics.

        If a gate raises an uncaught exception, the exception is caught here,
        a FAIL diagnostic is synthesised with the error message as the
        failure_code, and execution continues to the next gate.  This prevents
        a single bad gate from crashing the entire pipeline run.

        After all gates complete, compute an overall_verdict from the collected
        statuses and assemble a QualityMetadata object.

        Args:
            mesh:      trimesh.Trimesh loaded from the subject's OBJ file (Y-up, metres).
            landmarks: Dict produced by detect_landmarks.py.  Each gate reads
                       only the subset of landmarks it needs.

        Returns:
            Tuple of:
              all_measurements  — flat dict of {field_name: value_or_None} for
                                  all fields across all gates
              quality           — QualityMetadata with per-gate diagnostics and
                                  an overall PASS/WARN/FAIL verdict
        """
        # Accumulator for all measurement values from all gates.
        # Fields from later gates will overwrite earlier ones if there are
        # naming collisions — by design, gate field names are disjoint.
        all_measurements: Dict[str, Any] = {}

        # Per-gate diagnostic dicts, keyed by gate_name.
        # These are serialised to plain dicts so the QualityMetadata can be
        # JSON-serialised without further processing.
        gate_diagnostics: Dict[str, Any] = {}

        for gate_name, gate in self.gates.items():
            try:
                # Each gate returns a MeasurementResult with .measurements and .diagnostic.
                result: MeasurementResult = gate.extract(mesh, landmarks)

                # Merge this gate's field values into the running accumulator.
                all_measurements.update(result.measurements)

                # Record the structured diagnostic for this gate.
                gate_diagnostics[gate_name] = result.diagnostic.to_dict()

            except Exception as e:
                # Graceful degradation: a gate-level exception is caught here
                # so the rest of the pipeline can still run.  The gate's
                # measurements will be absent from all_measurements (treated as
                # None by downstream consumers).
                gate_diagnostics[gate_name] = {
                    "status": "FAIL",
                    "failure_code": f"GATE_EXCEPTION: {str(e)}",
                    "method": None,
                    "confidence": 0.0,
                    "details": {},
                }

        # Collect the status string from each gate's diagnostic to derive
        # the overall pipeline verdict.
        statuses = [diag["status"] for diag in gate_diagnostics.values()]
        overall_verdict = self._compute_verdict(statuses)

        # Bundle per-gate diagnostics and overall verdict into a single object.
        quality = QualityMetadata(
            overall_verdict=overall_verdict,
            gate_diagnostics=gate_diagnostics,
        )

        return all_measurements, quality

    def _compute_verdict(self, statuses: List[str]) -> str:
        """
        Derive a single overall verdict from the list of per-gate status strings.

        Priority order (worst-case wins):
          1. If ANY gate returned FAIL (including gate exceptions that were
             caught and synthesised as FAIL), the overall verdict is FAIL.
          2. If any gate returned FALLBACK (measurement was obtained but via
             a degraded / less accurate method), the overall verdict is WARN.
             Note: DEFERRED gates are not counted as FAILs or WARNs because
             their absence is intentional and expected.
          3. If all gates returned PASS or DEFERRED, the overall verdict is PASS.

        Future improvement: incorporate per-gate confidence scores so that a
        high-confidence FALLBACK returns PASS instead of WARN.

        Args:
            statuses: List of status strings, one per registered gate.

        Returns:
            "PASS", "WARN", or "FAIL"
        """
        # Any hard failure means the overall run cannot be trusted.
        if "FAIL" in statuses:
            return "FAIL"

        # A fallback means results are present but less reliable than primary.
        # Conservative choice: surface this as a WARN so the caller can decide.
        fallbacks = [s for s in statuses if s == "FALLBACK"]
        if fallbacks:
            return "WARN"

        # All gates either PASSed or are DEFERRED (intentionally not computed).
        return "PASS"
