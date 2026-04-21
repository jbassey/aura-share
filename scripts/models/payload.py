"""
Models: Fit Graph Payload Schema
=================================

Complete output structure emitted by fit_graph pipeline.
"""

from typing import Any, Dict, Optional
from dataclasses import dataclass, asdict, field
from .diagnostic_contract import DiagnosticContract


@dataclass
class QualityMetadata:
    """Quality and diagnostic information."""
    overall_verdict: str  # PASS | WARN | FAIL
    gate_diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class FitGraphPayload:
    """
    Complete Stage 2 Fit Graph JSON payload.
    
    Contains:
        - version: Payload schema version
        - mesh_filename: Input filename
        - measurements: 20-21 live fields in mm
        - quality: Diagnostic metadata + per-gate status
    """
    version: str
    mesh_filename: str
    measurements: Dict[str, Optional[float]]
    quality: QualityMetadata

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "mesh_filename": self.mesh_filename,
            "measurements": self.measurements,
            "quality": self.quality.to_dict(),
        }
