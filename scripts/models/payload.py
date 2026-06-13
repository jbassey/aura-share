"""
Models: Fit Graph Payload Schema
=================================

Defines the top-level data containers for the complete output emitted by the
Fit Graph extraction pipeline.

Hierarchy of the output JSON:
  FitGraphPayload
    ├── version           (str)         schema version, e.g. "0.3.2"
    ├── mesh_filename     (str)         source OBJ filename for traceability
    ├── measurements      (dict)        flat dict of all extracted field values
    └── quality           (QualityMetadata)
          ├── overall_verdict   (str)     PASS | WARN | FAIL
          └── gate_diagnostics  (dict)    per-gate DiagnosticContract dicts

Why flat measurements?
  The 100-pt spec references field IDs by name (e.g., "bust_circumference_mm").
  Keeping measurements as a single flat dict makes it trivial for downstream
  consumers (FitMatch API, CSV exporter, QA dashboard) to look up any field
  without navigating nested structures.

Why QualityMetadata separate from measurements?
  Quality data is for engineering / QA, not for garment fitting.  Separating
  it means the fitting algorithm can safely ignore the quality section and just
  consume measurements, while the QA dashboard can focus only on quality.
"""

from typing import Any, Dict, Optional
from dataclasses import dataclass, asdict, field
from .diagnostic_contract import DiagnosticContract


@dataclass
class QualityMetadata:
    """
    Overall quality summary and per-gate diagnostics for one pipeline run.

    Fields:
        overall_verdict:  Aggregated verdict for the whole run.
                          PASS  — all gates succeeded (or are DEFERRED).
                          WARN  — at least one gate used a FALLBACK method.
                          FAIL  — at least one gate returned FAIL status.
                          Computed by GateExecutor._compute_verdict().
        gate_diagnostics: Dict mapping gate_name to the serialised
                          DiagnosticContract dict for that gate.
                          e.g. {
                            "gate1_apex":   {"status": "PASS", "confidence": 0.82, ...},
                            "gate2_imf_arc":{"status": "FALLBACK", "failure_code": ..., ...},
                            ...
                          }
    """


    overall_verdict: str  # "PASS" | "WARN" | "FAIL" (see GateExecutor._compute_verdict)
    gate_diagnostics: Dict[str, Any] = field(default_factory=dict)  # gate_name → diagnostic dict

    def to_dict(self) -> Dict[str, Any]:
        """
        Serialise to a JSON-compatible plain dict.
        Uses dataclasses.asdict() which recursively converts nested dataclasses.
        """
        return asdict(self)
@dataclass
class FitGraphPayload:
    """
    Complete Stage 2 Fit Graph JSON payload for one subject scan.

    This is the root object that FitGraphService.extract() returns and
    FitGraphService.save_payload() writes to disk as JSON.

    Fields:
        version:        Schema version string, e.g. "0.3.2".
                        Bump when the output field set changes in a breaking way.
        mesh_filename:  Source OBJ filename (basename only, not full path).
                        Embedded for traceability: allows the JSON to be
                        matched back to its source scan without external metadata.
        measurements:   Flat dict of all extracted measurement values.
                        Field names match the 100-pt spec IDs.
                        Values are floats (mm or degrees) or None if extraction
                        failed/was deferred for that field.
                        Currently 20-21 live fields in this MVP.
        quality:        QualityMetadata with overall verdict and per-gate
                        diagnostic contracts.
    """
    version: str
    mesh_filename: str
    measurements: Dict[str, Optional[float]]
    field_provenance: Dict[str, str] = field(default_factory=dict)
    quality: QualityMetadata

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "mesh_filename": self.mesh_filename,
            "measurements": self.measurements,
          "field_provenance": self.field_provenance,
            "quality": self.quality.to_dict(),
        }
