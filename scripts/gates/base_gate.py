"""
Base Gate Class
===============

Abstract base class enforcing diagnostic contract pattern across all gates.
"""

from abc import ABC, abstractmethod
from typing import Dict, Optional, Any
import trimesh

from models import DiagnosticContract, MeasurementResult, StatusType


class BaseGate(ABC):
    """
    Abstract base for all feature extraction gates.
    
    Enforces:
        - Diagnostic contract emission (status/failure_code/confidence)
        - Structured measurement output
        - Common parameter validation
    """

    @property
    @abstractmethod
    def gate_name(self) -> str:
        """Gate identifier (e.g., 'gate1_apex', 'gate2_imf_arc')."""
        pass

    @abstractmethod
    def extract(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
    ) -> MeasurementResult:
        """
        Extract measurements from mesh using landmarks.
        
        Args:
            mesh: trimesh.Trimesh object
            landmarks: dict with landmark coordinates
        
        Returns:
            MeasurementResult with measurements + diagnostic contract
        """
        pass

    def _create_diagnostic(
        self,
        status: StatusType,
        failure_code: Optional[str] = None,
        method: Optional[str] = None,
        confidence: float = 0.0,
        details: Optional[Dict[str, Any]] = None,
    ) -> DiagnosticContract:
        """Helper: Create diagnostic contract with consistent structure."""
        return DiagnosticContract(
            status=status,
            failure_code=failure_code,
            method=method,
            confidence=confidence,
            details=details or {},
        )

    def _create_result(
        self,
        measurements: Dict[str, Optional[float]],
        diagnostic: DiagnosticContract,
    ) -> MeasurementResult:
        """Helper: Create measurement result with diagnostic."""
        return MeasurementResult(
            gate_name=self.gate_name,
            measurements=measurements,
            diagnostic=diagnostic,
        )
