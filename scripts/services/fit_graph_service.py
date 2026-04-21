"""
Service: Fit Graph Service
==========================

Main orchestrator for Stage 2 Fit Graph extraction.
"""

from typing import Dict, Any, Optional
import json
from pathlib import Path
import trimesh

from models import FitGraphPayload, QualityMetadata
from services.gate_executor import GateExecutor


class FitGraphService:
    """
    Main application service for extracting Stage 2 Fit Graph.
    
    Responsibilities:
        - Load mesh and landmarks
        - Delegate to gate executor
        - Assemble final payload
        - Output to JSON
    """

    def __init__(self, version: str = "0.3.2"):
        self.version = version
        self.executor = GateExecutor()

    def extract(
        self,
        mesh_path: str,
        landmarks: Dict[str, Any],
    ) -> FitGraphPayload:
        """
        Extract complete Fit Graph payload.
        
        Args:
            mesh_path: Path to OBJ file
            landmarks: dict with landmark coordinates
        
        Returns:
            FitGraphPayload with all measurements + diagnostics
        """
        mesh = trimesh.load(mesh_path, force="mesh")
        mesh_filename = Path(mesh_path).name

        measurements, quality = self.executor.execute_all(mesh, landmarks)

        payload = FitGraphPayload(
            version=self.version,
            mesh_filename=mesh_filename,
            measurements=measurements,
            quality=quality,
        )

        return payload

    def save_payload(self, payload: FitGraphPayload, output_path: Optional[str] = None) -> str:
        """
        Save payload to JSON file.
        
        Args:
            payload: FitGraphPayload object
            output_path: Output file path (default: scripts/outputs/fit_graph/<meshname>_fit_graph.json)
        
        Returns:
            Path to saved file
        """
        if output_path is None:
            mesh_base = Path(payload.mesh_filename).stem
            output_path = f"scripts/outputs/fit_graph/{mesh_base}_fit_graph.json"

        Path(output_path).parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, "w") as f:
            json.dump(payload.to_dict(), f, indent=2)

        return output_path
