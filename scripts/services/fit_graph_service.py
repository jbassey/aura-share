"""
Service: Fit Graph Service
==========================

Top-level orchestrator for the Aura Stage 2 Fit Graph extraction pipeline.
"""

from typing import Any, Dict, Optional, Tuple
import json
from pathlib import Path

import trimesh

from models import FitGraphPayload
from services.gate_executor import GateExecutor


class FitGraphService:
    """Main application service for extracting Stage 2 Fit Graph payloads."""

    # FitMatch fallback mapping table: external measurement keys -> Aura fields.
    # Scale converts source units to Aura units (mostly metres -> millimetres).
    FITMATCH_TO_AURA_MAP: Dict[str, Tuple[str, float]] = {
        "torso.chest_circumference": ("bust_circ_mm", 1000.0),
        "torso.waist_circumference": ("waist_circ_mm", 1000.0),
        "torso.narrowest_waist_circumference": ("waist_narrowest_circ_mm", 1000.0),
        "torso.hip_circumference": ("hip_circ_mm", 1000.0),
        "torso.shoulder_breadth": ("shoulder_breadth_mm", 1000.0),
        "torso.transverse_chest_breadth": ("transverse_chest_breadth_mm", 1000.0),
        "torso.anterior_posterior_chest_breadth": ("anterior_posterior_chest_breadth_mm", 1000.0),
        "height.body_height": ("body_height_mm", 1000.0),
        "height.shoulder_height": ("shoulder_height_mm", 1000.0),
        "ratios.waist_to_hip_ratio": ("waist_to_hip_ratio", 1.0),
        "ratios.waist_to_height_ratio": ("waist_to_height_ratio", 1.0),
        "ratios.shoulder_to_hip_ratio": ("shoulder_to_hip_ratio", 1.0),
        "physique_metrics.bmi": ("bmi", 1.0),
        "physique_metrics.bri": ("bri", 1.0),
        "physique_metrics.weight": ("weight_kg_est", 1.0),
        "user_inputs.weight": ("weight_lb_input", 1.0),
        # Underbust aliases are included so Aura-specific personalized outputs
        # can populate the canonical underbust field even without mesh landmarks.
        "torso.underbust_circumference": ("underbust_circ_mm", 1000.0),
        "torso.under_bust_circumference": ("underbust_circ_mm", 1000.0),
        "aura.underbust_circumference": ("underbust_circ_mm", 1000.0),
        "underbust_circumference": ("underbust_circ_mm", 1000.0),
        "underbust_circ_mm": ("underbust_circ_mm", 1.0),
    }

    def __init__(self, version: str = "0.3.3"):
        # Schema version string written into every JSON output.
        self.version = version
        # Executor starts empty; caller must register gates before calling extract().
        self.executor = GateExecutor()

    def _map_fitmatch_measurements(self, fitmatch_measurements: Dict[str, Any]) -> Dict[str, float]:
        """Map supported FitMatch keys into Aura fields used by this pipeline."""
        mapped: Dict[str, float] = {}
        for fitmatch_key, raw_value in fitmatch_measurements.items():
            target = self.FITMATCH_TO_AURA_MAP.get(fitmatch_key)
            if target is None or raw_value is None:
                continue
            aura_key, scale = target
            try:
                mapped[aura_key] = round(float(raw_value) * scale, 3)
            except (TypeError, ValueError):
                continue
        return mapped

    def _merge_measurements_with_provenance(
        self,
        mesh_measurements: Dict[str, Any],
        fitmatch_mapped: Dict[str, float],
    ) -> Tuple[Dict[str, Any], Dict[str, str]]:
        """Merge mesh and FitMatch measurements and tag per-field provenance."""
        merged = dict(mesh_measurements)
        provenance: Dict[str, str] = {}

        for key, value in merged.items():
            provenance[key] = "aura_mesh_derived" if value is not None else "deferred"

        for key, fitmatch_value in fitmatch_mapped.items():
            existing = merged.get(key)
            if existing is None:
                merged[key] = fitmatch_value
                provenance[key] = "fitmatch_measurement"
            else:
                provenance[key] = "hybrid"

        for key, value in merged.items():
            if key not in provenance:
                provenance[key] = "aura_mesh_derived" if value is not None else "deferred"

        return merged, provenance

    def extract(
        self,
        mesh_path: str,
        landmarks: Dict[str, Any],
        fitmatch_measurements: Optional[Dict[str, Any]] = None,
    ) -> FitGraphPayload:
        """Run the full Fit Graph extraction pipeline for one subject mesh."""
        # force="mesh" ensures trimesh does not return a Scene object.
        mesh = trimesh.load(mesh_path, force="mesh")

        # Preserve source mesh filename in payload for traceability.
        mesh_filename = Path(mesh_path).name

        # Run registered gates and collect merged measurements + diagnostics.
        measurements, quality = self.executor.execute_all(mesh, landmarks)

        fitmatch_mapped: Dict[str, float] = {}
        if fitmatch_measurements:
            fitmatch_mapped = self._map_fitmatch_measurements(fitmatch_measurements)

        merged_measurements, field_provenance = self._merge_measurements_with_provenance(
            measurements,
            fitmatch_mapped,
        )

        payload = FitGraphPayload(
            version=self.version,
            mesh_filename=mesh_filename,
            measurements=merged_measurements,
            quality=quality,
            field_provenance=field_provenance,
        )
        return payload

    def save_payload(self, payload: FitGraphPayload, output_path: Optional[str] = None) -> str:
        """Serialise a FitGraphPayload to a JSON file on disk."""
        if output_path is None:
            mesh_base = Path(payload.mesh_filename).stem
            output_path = f"scripts/outputs/fit_graph/{mesh_base}_fit_graph.json"

        Path(output_path).parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, "w") as f:
            json.dump(payload.to_dict(), f, indent=2)

        return output_path
