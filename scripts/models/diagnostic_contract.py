"""
Models: Diagnostic Contract Types
==================================

Standardized diagnostic output for each gate and measurement.
"""

from typing import Any, Dict, List, Optional, Literal
from dataclasses import dataclass, asdict


StatusType = Literal["PASS", "FALLBACK", "FAIL", "DEFERRED"]


@dataclass
class DiagnosticContract:
    """
    Per-gate diagnostic metadata emitted alongside measurements.
    
    Fields:
        status: PASS | FALLBACK | FAIL | DEFERRED
        failure_code: Null (if PASS) or explicit reason (e.g., "REGION_TOO_SMALL")
        method: Algorithm name (e.g., "local_curvature_maximum")
        confidence: 0.0-1.0 scoring
        details: Gate-specific metadata (apex coords, loop vertices, etc.)
    """
    status: StatusType
    failure_code: Optional[str] = None
    method: Optional[str] = None
    confidence: float = 0.0
    details: Dict[str, Any] = None

    def __post_init__(self):
        if self.details is None:
            self.details = {}

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        d = asdict(self)
        d["details"] = self.details or {}
        return d


@dataclass
class MeasurementResult:
    """
    Output from a single gate extraction.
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
