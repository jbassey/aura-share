"""
Service: Fit Graph Service
==========================

Top-level orchestrator for the Aura Stage 2 Fit Graph extraction pipeline.

Role in the pipeline:
  Caller (tooling or app.py)
    └── FitGraphService.extract(mesh_path, landmarks)
          └── trimesh.load() ← loads .obj into memory
          └── GateExecutor.execute_all(mesh, landmarks)
                └── Gate1Apex.extract()   → apex + depth + geodesic fields
                └── Gate2IMFArc.extract() → IMF arc length + radius fields
                └── Gate3Circum.extract() → bust/band circumference fields
                └── Gate4Shoulder.extract() → DEFERRED
          └── FitGraphPayload assembled from merged measurements + quality metadata

This class:
  - Owns the version string for the output schema.
  - Loads the mesh once and passes it to every gate (gates are read-only).
  - Assembles the final FitGraphPayload from the gate outputs.
  - Provides a save_payload() helper for writing JSON to disk.

Why separate from GateExecutor?
  FitGraphService knows about I/O (file paths, JSON serialisation).
  GateExecutor is purely in-memory (mesh + landmarks → dicts).
  Separating them makes GateExecutor unit-testable without needing real files.
"""

from typing import Dict, Any, Optional, Tuple
import json
from pathlib import Path
import trimesh

from models import FitGraphPayload, QualityMetadata
from services.gate_executor import GateExecutor


class FitGraphService:
    """
    Main application service for extracting the Stage 2 Fit Graph.

    Intended usage:
      service = FitGraphService()
      service.executor.register(Gate1Apex())
      service.executor.register(Gate2IMFArc())
      service.executor.register(Gate3Circumference())
      service.executor.register(Gate4Shoulder())
      payload = service.extract(mesh_path, landmarks)
      service.save_payload(payload)

    The version string (default "0.3.2") is embedded in every output JSON
    so downstream consumers can detect schema changes.
    """

    def __init__(self, version: str = "0.3.2"):
        # Schema version string written into every JSON output.
        # Bump this when the output field set changes in a breaking way.
        self.version = version

        # Executor starts empty; caller must register gates before calling extract().
        self.executor = GateExecutor()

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
        """Merge mesh and FitMatch measurements and tag per-field provenance.

        Provenance values:
          aura_mesh_derived    - computed by Aura gates from mesh/landmarks
          fitmatch_measurement - filled directly from FitMatch payload
          hybrid               - both sources available (Aura value retained)
          deferred             - no value available from either source
        """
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
        """
        Run the full Fit Graph extraction pipeline for one subject mesh.

        Steps:
          1. Load the .obj file into a trimesh.Trimesh (force="mesh" ensures
             we always get a single watertight or non-watertight mesh object,
             not a Scene, regardless of how the file was exported).
          2. Pass the mesh and landmarks dict to GateExecutor.execute_all().
          3. Wrap the returned (measurements, quality) into a FitGraphPayload
             with the schema version and mesh filename embedded.

        Args:
            mesh_path:  Absolute or relative path to the .obj file.
            landmarks:  Dict with landmark coordinates (output of detect_landmarks.py).
                        Must include at minimum: imf_left, imf_right, imf_midpoint,
                        nipple_left, nipple_right, mal_left, mal_right.

        Returns:
            FitGraphPayload containing:
              - measurements: flat dict of all extracted field values (mm/degrees)
              - quality:      QualityMetadata with per-gate diagnostics and verdict
        """
        # force="mesh" ensures trimesh doesn't return a Scene object
        # even if the OBJ has multiple material groups.
        mesh = trimesh.load(mesh_path, force="mesh")

        # Preserve the original filename for embedding in the output JSON.
        # This allows the JSON to be traced back to its source file.
        mesh_filename = Path(mesh_path).name

        # Run all registered gates and collect merged measurements + diagnostics.
        measurements, quality = self.executor.execute_all(mesh, landmarks)

        fitmatch_mapped: Dict[str, float] = {}
        if fitmatch_measurements:
          fitmatch_mapped = self._map_fitmatch_measurements(fitmatch_measurements)

        merged_measurements, field_provenance = self._merge_measurements_with_provenance(
          measurements,
          fitmatch_mapped,
        )

        # Assemble the final structured output payload.
        payload = FitGraphPayload(
            version=self.version,
            mesh_filename=mesh_filename,
          measurements=merged_measurements,
          field_provenance=field_provenance,
            quality=quality,
        )

        return payload

    def save_payload(self, payload: FitGraphPayload, output_path: Optional[str] = None) -> str:
        """
        Serialise a FitGraphPayload to a JSON file on disk.

        The default output path is derived from the mesh filename:
          scripts/outputs/fit_graph/<meshname_stem>_fit_graph.json

        The output directory is created automatically if it does not exist.

        Args:
            payload:      FitGraphPayload to serialise.
            output_path:  Override the default path (optional).

        Returns:
            The path of the file that was written.
        """
        if output_path is None:
            # Build default path from mesh stem so each subject gets a unique file.
            mesh_base = Path(payload.mesh_filename).stem
            output_path = f"scripts/outputs/fit_graph/{mesh_base}_fit_graph.json"

        # Create parent directories if they do not already exist.
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)

        # Write the payload as pretty-printed JSON (indent=2 is readable but compact).
        with open(output_path, "w") as f:
            json.dump(payload.to_dict(), f, indent=2)

        return output_path
