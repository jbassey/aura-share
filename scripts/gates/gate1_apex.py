"""
Gate 1: Apex Detection
======================

Detects the breast apex (nipple projection point) via local curvature maximum
in the anterior breast region.  The "apex" here is the forward-most and most
curved point on the breast mound surface — anatomically it corresponds to the
nipple or the most projecting part of the areolar complex.

How it works (high level):
  1. Estimate per-vertex surface curvature across the whole mesh using a
     Laplacian-based approach (displacement of each vertex from the mean of
     its neighbours).
  2. Restrict the search to the anterior breast region (above IMF, in front
     of the chest wall, within torso lateral bounds).
  3. Pick the vertex with the highest curvature inside that region = apex.
  4. Derive anatomical measurements from the apex position.
  5. Run the same search independently per side (left / right) for bilateral
     measurements.
  6. Compute geodesic surface distances and local patch curvatures for
     additional 100-pt spec fields.

Unlocked Fields (100-pt spec):
  ID 15 / 16  — projection_depth_left/right_mm      (perpendicular depth from apex to chest wall)
  ID 19 / 20  — base_height_left/right_mm            (vertical distance from IMF to apex)
  ID 30 / 31  — sn_to_nipple_geodesic_left/right_mm  (surface path SN → nipple)
  ID 67 / 68  — upa_to_nipple_geodesic_left/right_mm (surface path UPA → nipple)
  ID 69 / 70  — upper_pole_patch_curvature_left/right_deg
  ID 75 / 76  — side_seam_curvature_left/right_deg
  Legacy:       base_height_mm, projection_depth_mm, cup_band_ratio
"""

from typing import Any, Dict, Optional
import numpy as np
import trimesh
from scipy.sparse import csr_matrix          # sparse matrix for mesh edge graph
from scipy.sparse.csgraph import dijkstra    # Dijkstra shortest-path algorithm

from gates.base_gate import BaseGate
from models import MeasurementResult, StatusType
from utils import MM_PER_METRE               # 1000.0 — converts metres to mm


class Gate1Apex(BaseGate):
    """
    Gate 1: Apex (nipple / curvature maximum) detection.

    Inherits from BaseGate which enforces the DiagnosticContract pattern —
    every gate must return a MeasurementResult containing both the measured
    values and a structured diagnostic (status, confidence, failure code).
    """

    @property
    def gate_name(self) -> str:
        # Unique string identifier used by GateExecutor to label this gate's
        # output in the quality metadata dict.
        return "gate1_apex"

    def extract(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
    ) -> MeasurementResult:
        """
        Main entry point.  Runs the full Gate 1 extraction pipeline for one mesh.

        The pipeline proceeds through numbered steps so that failures at any
        step degrade gracefully (fallback to landmarks) rather than crashing.

        Args:
            mesh:      trimesh.Trimesh — the loaded body scan mesh (Y-up, metres)
            landmarks: dict mapping landmark name → [x, y, z] in metres.
                       At minimum requires: imf_left, imf_right, imf_midpoint,
                       nipple_left, nipple_right, and nipple_midpoint.

        Returns:
            MeasurementResult with:
              .measurements — dict of 16 fields (None if not computable)
              .diagnostic   — DiagnosticContract with status/confidence/details
        """
        # Initialise all output fields to None.  Fields that successfully
        # compute will be filled in; the rest stay None and are reported as
        # "not computed" in the 100-pt output.
        measurements = {
            "base_height_mm": None,           # legacy scalar (bilateral average)
            "projection_depth_mm": None,       # legacy scalar (bilateral average)
            "cup_band_ratio": None,            # legacy E7: depth / height ratio
            # Per-side outputs — 100-pt spec IDs 15, 16, 19, 20
            "base_height_left_mm": None,
            "base_height_right_mm": None,
            "projection_depth_left_mm": None,
            "projection_depth_right_mm": None,
            # Geodesic distances — 100-pt spec IDs 30, 31
            "sn_to_nipple_geodesic_left_mm":  None,
            "sn_to_nipple_geodesic_right_mm": None,
            # Geodesic UPA → nipple — 100-pt spec IDs 67, 68
            "upa_to_nipple_geodesic_left_mm":  None,
            "upa_to_nipple_geodesic_right_mm": None,
            # Upper pole patch curvature — 100-pt spec IDs 69, 70
            "upper_pole_patch_curvature_left_deg":  None,
            "upper_pole_patch_curvature_right_deg": None,
            # Side seam patch curvature — 100-pt spec IDs 75, 76
            "side_seam_curvature_left_deg":  None,
            "side_seam_curvature_right_deg": None,
        }

        try:
            # ── Step 1: Detect apex via curvature maximum ────────────────────
            # _detect_apex() estimates per-vertex Laplacian curvature across the
            # whole mesh, masks it to the anterior breast region, and returns
            # the vertex with the highest curvature (= the nipple / apex point).
            apex_result = self._detect_apex(mesh, landmarks)
            
            if apex_result is None:
                # Primary detection failed (e.g. breast region too sparse or
                # no anterior curvature peak found). Fall back to using the
                # detected nipple landmark coordinates directly.
                apex_position = self._fallback_apex(landmarks)
                if apex_position is None:
                    # Even the fallback failed — no usable apex at all.
                    diagnostic = self._create_diagnostic(
                        status="FAIL",
                        failure_code="NO_APEX_DETECTED",
                        confidence=0.0,
                    )
                    return self._create_result(measurements, diagnostic)
                
                # Fallback succeeded: we have a position but no curvature data.
                used_fallback = True
                apex_curvature = None
                region_vertex_count = 0
                curvature_p95 = None
            else:
                # Unpack the successful detection result.
                apex_position, apex_curvature, region_vertex_count, curvature_p95 = apex_result
                used_fallback = False

            # ── Step 2: Compute legacy scalar measurements ───────────────────
            # These single-apex (midline) values are retained for backwards
            # compatibility.  The per-side bilateral values (Step 3b) are the
            # primary values used by the 100-pt spec.
            base_height = self._compute_base_height_mm(apex_position, landmarks)
            projection_depth = self._compute_projection_depth_mm(mesh, apex_position, landmarks)
            cup_band_ratio = self._compute_cup_band_ratio(base_height, projection_depth)

            measurements["base_height_mm"] = base_height
            measurements["projection_depth_mm"] = projection_depth
            measurements["cup_band_ratio"] = cup_band_ratio

            # ── Step 3: Apply plausibility guardrails ────────────────────────
            # Clamp values to anatomically realistic ranges.  Values outside
            # these bounds indicate a detection error and are set to None rather
            # than propagated as incorrect measurements.
            self._enforce_plausibility(measurements)

            # ── Step 3b: Bilateral apex (100-pt spec IDs 15, 16, 19, 20) ─────
            # Run a separate per-side apex search so that left and right breast
            # measurements are independent.  This handles asymmetric cases.
            bilateral = self._compute_bilateral_apex_measurements(mesh, landmarks)
            measurements.update(bilateral)

            # ── Step 3c: Geodesic SN → nipple (100-pt spec IDs 30, 31) ───────
            # The suprasternal notch (SN) to nipple surface distance follows the
            # body contour rather than going through air.  This is the distance
            # a tape measure would show on the skin surface.
            # We use Dijkstra's shortest-path algorithm on the mesh edge graph.
            # Each edge weight = its Euclidean length in metres.
            try:
                sn  = np.array(landmarks["suprasternal_notch"], dtype=float)
                nl  = np.array(landmarks["nipple_left"],         dtype=float)
                nr  = np.array(landmarks["nipple_right"],        dtype=float)
                measurements["sn_to_nipple_geodesic_left_mm"]  = self._geodesic_mm(mesh, sn, nl)
                measurements["sn_to_nipple_geodesic_right_mm"] = self._geodesic_mm(mesh, sn, nr)
            except Exception:
                pass  # geodesic is non-critical; leave as None

            # ── Step 3d: Geodesic UPA → nipple (100-pt spec IDs 67, 68) ──────
            # Upper Pole Apex (UPA) to nipple traces only the upper breast mound
            # surface — a shorter arc than SN→nipple.  Useful for upper seam
            # length estimation in pattern engineering.
            try:
                nl   = np.array(landmarks["nipple_left"],  dtype=float)
                nr   = np.array(landmarks["nipple_right"], dtype=float)
                upal = np.array(landmarks["uPA_left"],     dtype=float)
                upar = np.array(landmarks["uPA_right"],    dtype=float)
                measurements["upa_to_nipple_geodesic_left_mm"]  = self._geodesic_mm(mesh, upal, nl)
                measurements["upa_to_nipple_geodesic_right_mm"] = self._geodesic_mm(mesh, upar, nr)
            except Exception:
                pass

            # ── Step 3e: Upper pole patch curvature (100-pt spec IDs 69, 70) ──
            # Measure how domed the upper breast mound is by computing the mean
            # angular deviation of face normals within a 20 mm patch around the
            # UPA.  Higher degrees = more curved = deeper upper cup required.
            try:
                upal = np.array(landmarks["uPA_left"],  dtype=float)
                upar = np.array(landmarks["uPA_right"], dtype=float)
                measurements["upper_pole_patch_curvature_left_deg"]  = self._patch_curvature(mesh, upal)
                measurements["upper_pole_patch_curvature_right_deg"] = self._patch_curvature(mesh, upar)
            except Exception:
                pass

            # ── Step 3f: Side seam patch curvature (100-pt spec IDs 75, 76) ───
            # The MAL (mid-axillary line) landmark marks the lateral chest wall.
            # Curvature there determines how the side panel elastic must wrap.
            # IMPORTANT: We snap the query point to the NEAREST MESH VERTEX
            # rather than using the raw MAL coordinate.  The MAL is detected as
            # the most lateral vertex in a Y band, but when the gate reads it
            # back the coordinates may be slightly off-surface.  Snapping
            # guarantees at least one face centroid is within patch_radius.
            try:
                mall  = np.array(landmarks["mal_left"],  dtype=float)
                malr  = np.array(landmarks["mal_right"], dtype=float)
                # Snap to nearest mesh vertex so the query point is on the surface
                verts = mesh.vertices
                ss_left  = verts[np.argmin(np.linalg.norm(verts - mall,  axis=1))]
                ss_right = verts[np.argmin(np.linalg.norm(verts - malr, axis=1))]
                measurements["side_seam_curvature_left_deg"]  = self._patch_curvature(mesh, ss_left,  patch_radius_m=0.030)
                measurements["side_seam_curvature_right_deg"] = self._patch_curvature(mesh, ss_right, patch_radius_m=0.030)
            except Exception:
                pass

            # ── Step 4: Compute confidence score ────────────────────────────
            # Confidence is a 0–1 score reflecting how reliable the detected
            # apex is.  Factors: region vertex density, ratio of apex curvature
            # to p95 regional curvature, mesh watertightness, fallback usage.
            confidence = self._estimate_confidence(
                region_vertex_count,
                apex_curvature,
                curvature_p95,
                mesh.is_watertight,
                used_fallback,
            )

            # ── Step 5: Assemble diagnostic status ──────────────────────────
            # The overall gate status depends on whether we used the primary
            # curvature detection or fell back to landmarks.
            if measurements["base_height_mm"] is None:
                status = "FALLBACK" if used_fallback else "FAIL"
                failure_code = "PLAUSIBILITY_RANGE_FAIL" if not used_fallback else "REGION_TOO_SMALL"
            else:
                status = "PASS" if not used_fallback else "FALLBACK"
                failure_code = None if status == "PASS" else "LANDMARK_FALLBACK"

            diagnostic = self._create_diagnostic(
                status=status,
                failure_code=failure_code,
                method="local_curvature_maximum",
                confidence=confidence,
                details={
                    "apex_coords_mm": (apex_position * MM_PER_METRE).tolist() if apex_position is not None else None,
                    "apex_curvature": float(apex_curvature) if apex_curvature is not None else None,
                    "fallback_used": used_fallback,
                },
            )

            return self._create_result(measurements, diagnostic)

        except Exception as e:
            diagnostic = self._create_diagnostic(
                status="FAIL",
                failure_code=f"EXCEPTION: {str(e)[:50]}",
                confidence=0.0,
            )
            return self._create_result(measurements, diagnostic)

    # ── Helper Methods ────────────────────────────────────────────────────

    def _detect_apex(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
    ) -> Optional[tuple]:
        """
        Primary apex detection via local curvature maximum in the breast region.

        Algorithm:
          1. Compute Laplacian curvature at every mesh vertex (see
             _compute_vertex_curvatures for the specific estimator used).
          2. Build a boolean mask for the anterior breast region.
          3. Set curvature to -inf for all vertices outside the region.
          4. argmax over the masked array = the apex (most curved point in
             the breast zone).

        Returns:
            (apex_position, apex_curvature, region_vertex_count, curvature_p95)
            or None if the breast region is too sparse (< 10 vertices) or the
            curvature peak is undefined.
        """
        curvatures = self._compute_vertex_curvatures(mesh)
        breast_mask = self._find_breast_region_mask(mesh, landmarks)
        
        region_count = int(np.sum(breast_mask))
        if region_count < 10:
            # Too few vertices in the breast zone — mesh is too coarse or the
            # landmark estimates are too inaccurate.  Signal fallback.
            return None

        # Suppress all non-breast vertices so argmax stays inside the region.
        breast_curvatures = curvatures.copy()
        breast_curvatures[~breast_mask] = -np.inf

        apex_idx = np.argmax(breast_curvatures)
        if breast_curvatures[apex_idx] == -np.inf:
            # No valid vertex in the masked region.
            return None

        apex_pos  = mesh.vertices[apex_idx].copy()  # 3D coords of detected apex
        apex_curv = curvatures[apex_idx]             # raw Laplacian curvature value

        # p95 of regional curvature — used later to compute the confidence
        # score: how dominant is the apex curvature relative to the region?
        region_curv = curvatures[breast_mask]
        curv_p95    = float(np.percentile(region_curv, 95)) if len(region_curv) > 0 else 0.0

        return apex_pos, float(apex_curv), region_count, curv_p95

    def _fallback_apex(self, landmarks: Dict[str, Any]) -> Optional[np.ndarray]:
        """
        Fallback apex position when primary curvature detection fails.

        Uses the detected nipple landmarks from Stage 1 detection as a
        proxy for the apex.  In most cases the nipple IS at or very close
        to the curvature maximum anyway, so this gives a reasonable result
        at the cost of lower confidence.

        Priority:
          1. nipple_midpoint (average of L and R, already computed)
          2. Average of nipple_left and nipple_right (compute ad-hoc)
          3. None (gives up — caller will FAIL the gate)
        """
        lm = {k: np.array(v, dtype=float) for k, v in landmarks.items()}
        
        if "nipple_midpoint" in lm:
            return lm["nipple_midpoint"].copy()
        if "nipple_left" in lm and "nipple_right" in lm:
            # Midpoint between left and right nipple — good enough for the
            # legacy scalar measurements (IDs 15/16/19/20 use per-side anyway).
            return ((lm["nipple_left"] + lm["nipple_right"]) / 2.0).astype(float)
        return None

    @staticmethod
    def _patch_curvature(
        mesh: trimesh.Trimesh,
        pt: np.ndarray,
        patch_radius_m: float = 0.020,
    ) -> Optional[float]:
        """
        Compute mean surface curvature at a point by measuring angular deviation
        of face normals within a spherical neighbourhood.

        Algorithm:
          1. Find all mesh faces whose centroid lies within patch_radius of pt.
          2. Compute the mean normal of those faces.
          3. For each face, measure the angle between its normal and the mean
             normal using arccos(dot product).
          4. Return the mean of those angles in degrees.

        Interpretation:
          0°   = perfectly flat local surface (all normals parallel)
          4-8°  = gently curved (typical B cup upper pole)
          8-15° = moderately curved (typical C/D cup)
          >15°  = strongly curved (deep fold or large projection)

        Why face normals rather than vertex curvatures?
          Face normals are more stable on triangular meshes — each face has a
          single well-defined normal, whereas vertex curvature estimation can
          be noisy on irregular triangulations.

        Args:
            mesh:            trimesh.Trimesh
            pt:              query point in metres (should be on or near the surface)
            patch_radius_m:  radius of the spherical neighbourhood in metres
                             (20 mm for upper pole, 30 mm for side seam)

        Returns:
            Mean angular deviation in degrees, or None if < 5 faces in patch.
        """
        # Compute the centroid of every face (average of the 3 vertex positions)
        face_cents = mesh.vertices[mesh.faces].mean(axis=1)   # shape: (F, 3)
        # Distance from each face centroid to the query point
        dists = np.linalg.norm(face_cents - pt, axis=1)       # shape: (F,)
        # Boolean mask: True for faces within the patch radius
        in_patch = dists < patch_radius_m
        if in_patch.sum() < 5:
            # Too few faces — the query point may be off-surface or the mesh
            # is too coarse in this region.  Return None (caller leaves as None).
            return None
        patch_normals = mesh.face_normals[in_patch]            # shape: (N, 3)
        # Mean normal direction of the patch
        mean_n = patch_normals.mean(axis=0)
        mn_len = float(np.linalg.norm(mean_n))
        if mn_len < 1e-6:
            # Degenerate case: normals cancel out (nearly opposite faces).
            return None
        mean_n /= mn_len   # normalise to unit vector
        # Dot product of each face normal with the mean normal.
        # Clipped to [-1, 1] to prevent arccos domain errors from floating-point.
        dots = np.clip(patch_normals @ mean_n, -1.0, 1.0)
        # Convert dot products to angles (0 = aligned, 90 = perpendicular)
        return round(float(np.mean(np.degrees(np.arccos(dots)))), 2)

    @staticmethod
    def _geodesic_mm(
        mesh: trimesh.Trimesh,
        pt_a: np.ndarray,
        pt_b: np.ndarray,
    ) -> Optional[float]:
        """
        Approximate geodesic (surface shortest-path) distance between two 3D
        points via Dijkstra's algorithm on the mesh edge graph.

        Why Dijkstra rather than a true geodesic solver?
          A true geodesic (e.g. heat method or fast marching) requires more
          complex surface differential geometry.  For bra measurement purposes,
          the edge-graph Dijkstra distance is a very good approximation —
          typically within 1-3% of the true geodesic for smooth meshes with
          reasonably uniform triangulation.

        Algorithm:
          1. Build a sparse adjacency matrix (CSR format) where the weight
             of each edge is its Euclidean length in metres.
          2. Snap pt_a and pt_b to their nearest mesh vertices.
          3. Run scipy's single-source Dijkstra from vertex idx_a.
          4. Read the shortest distance to vertex idx_b.
          5. Return distance in mm, or None if no finite path exists
             (disconnected mesh or pt_b beyond the 2 m search limit).

        Args:
            mesh:  trimesh.Trimesh (Y-up, metres)
            pt_a:  start point [x, y, z] in metres
            pt_b:  end point   [x, y, z] in metres

        Returns:
            Distance in mm (float), or None on failure.
        """
        verts  = mesh.vertices            # (V, 3) all vertex positions
        edges  = mesh.edges_unique        # (E, 2) unique undirected edge pairs
        # Euclidean length of each edge in metres
        lengths = np.linalg.norm(verts[edges[:, 0]] - verts[edges[:, 1]], axis=1)
        n = len(verts)
        # Build symmetric sparse matrix: edges run in both directions (A→B, B→A)
        graph = csr_matrix(
            (np.concatenate([lengths, lengths]),
             (np.concatenate([edges[:, 0], edges[:, 1]]),
              np.concatenate([edges[:, 1], edges[:, 0]]))),
            shape=(n, n),
        )
        # Snap query points to nearest mesh vertices
        idx_a = int(np.argmin(np.linalg.norm(verts - pt_a, axis=1)))
        idx_b = int(np.argmin(np.linalg.norm(verts - pt_b, axis=1)))
        # Run Dijkstra from idx_a.  limit=2.0 stops early if path exceeds 2 m
        # (prevents searching the whole mesh when source and target are close).
        dist_arr = dijkstra(graph, indices=idx_a, directed=False, limit=2.0)
        d = float(dist_arr[idx_b])
        if not np.isfinite(d):
            # No path found within the 2 m limit (disconnected or too far apart)
            return None
        return round(d * MM_PER_METRE, 1)  # metres → mm

    def _compute_vertex_curvatures(self, mesh: trimesh.Trimesh) -> np.ndarray:
        """
        Estimate Laplacian curvature at each mesh vertex.

        The discrete Laplace-Beltrami operator at vertex i is approximated as:
            L(i) = mean(neighbours of i) - i
        The magnitude ||L(i)|| is the curvature estimate.

        This is sometimes called the "umbrella operator" curvature.  It is a
        rough but fast estimator that works well for finding the most curved
        point on a smooth breast mound surface.

        Why not principal curvatures (k1, k2)?
          Principal curvature computation requires cotangent weights and is
          slower.  For apex detection (finding the maximum), the rank-order of
          the Laplacian estimate matches well, and the extra accuracy is not
          needed at this stage.

        Returns:
            np.ndarray of shape (V,) — one curvature value per vertex, in
            metres (same units as the vertex positions).  Higher = more curved.
        """
        try:
            # Primary: Laplacian displacement = vertex_to_mean_neighbour distance
            laplacian_pos = np.zeros_like(mesh.vertices)
            for i, neighbors in enumerate(mesh.vertex_neighbors):
                if len(neighbors) > 0:
                    # Mean position of all adjacent vertices (the "umbrella" centre)
                    laplacian_pos[i] = np.mean(mesh.vertices[neighbors], axis=0) - mesh.vertices[i]
            # Magnitude of the displacement vector = curvature estimate
            return np.linalg.norm(laplacian_pos, axis=1)
        except Exception:
            # Fallback: use normal deviation from neighbours instead.
            # This is less accurate but more robust on degenerate meshes.
            curvatures = np.zeros(len(mesh.vertices))
            for i, neighbors in enumerate(mesh.vertex_neighbors):
                if len(neighbors) > 0:
                    neighbor_normals = mesh.vertex_normals[neighbors]
                    my_normal = mesh.vertex_normals[i]
                    # Angular deviation of neighbour normals from this vertex's normal
                    deviations = np.linalg.norm(neighbor_normals - my_normal, axis=1)
                    curvatures[i] = np.mean(deviations)
            return curvatures

    def _find_breast_region_mask(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
    ) -> np.ndarray:
        """
        Build a boolean mask over mesh vertices identifying the anterior breast
        region.  The apex search is restricted to this region to avoid picking
        up high-curvature points elsewhere (e.g. armpits, belly button, ears).

        Region definition (all conditions must be True):
          - Y > IMF Y level    — above the inframammary fold
          - X within ±100mm of the nipple X coordinates — excludes arms/sides
          - Z > 0.01 m         — anterior surface only (positive Z = forward)

        Returns:
            np.ndarray of shape (V,) with dtype=bool.  True = in breast region.
        """
        lm = {k: np.array(v, dtype=float) for k, v in landmarks.items()}

        # Get IMF Y-level (try bilateral average first, then midpoint)
        if "imf_left" in lm and "imf_right" in lm:
            imf_y = (lm["imf_left"][1] + lm["imf_right"][1]) / 2.0
        elif "imf_midpoint" in lm:
            imf_y = lm["imf_midpoint"][1]
        else:
            # Cannot define breast region without IMF reference.
            return np.zeros(len(mesh.vertices), dtype=bool)

        # Get lateral bounds from nipple X coordinates.
        # Add ±100 mm margin so the search region is not too tight.
        x_vals = []
        if "nipple_left" in lm:
            x_vals.append(lm["nipple_left"][0])
        if "nipple_right" in lm:
            x_vals.append(lm["nipple_right"][0])
        
        if len(x_vals) == 0:
            return np.zeros(len(mesh.vertices), dtype=bool)

        x_min, x_max = min(x_vals) - 0.1, max(x_vals) + 0.1  # ±100 mm margin

        # Apply all conditions simultaneously using numpy boolean masking
        v = mesh.vertices
        mask = (v[:, 1] > imf_y) & (v[:, 0] >= x_min) & (v[:, 0] <= x_max) & (v[:, 2] > 0.01)
        
        return mask

    def _compute_base_height_mm(
        self,
        apex_pos: np.ndarray,
        landmarks: Dict[str, Any],
    ) -> Optional[float]:
        """
        Compute the vertical breast base height: the Y distance from the
        inframammary fold to the apex.

        This is 100-pt spec field B4 (IDs 19 / 20 for per-side values).
        Clinically it represents the cup height — how tall the cup needs to
        be to cover the breast from IMF to nipple projection tip.

        Returns:
            Height in mm (positive = apex above fold), or None if IMF is unknown.
        """
        lm = {k: np.array(v, dtype=float) for k, v in landmarks.items()}

        # Use bilateral average IMF Y, or midpoint IMF Y if bilateral unavailable
        if "imf_left" in lm and "imf_right" in lm:
            imf_y = (lm["imf_left"][1] + lm["imf_right"][1]) / 2.0
        elif "imf_midpoint" in lm:
            imf_y = lm["imf_midpoint"][1]
        else:
            return None

        base_height_m = apex_pos[1] - imf_y  # Y coordinate difference in metres
        return round(base_height_m * MM_PER_METRE, 1)  # convert to mm

    def _compute_projection_depth_mm(
        self,
        mesh: trimesh.Trimesh,
        apex_pos: np.ndarray,
        landmarks: Optional[Dict[str, Any]] = None,
    ) -> Optional[float]:
        """
        Compute how far the breast apex projects forward from the chest wall.

        This is 100-pt spec field D1 (IDs 15 / 16 for per-side values).
        Clinically it represents the cup depth — how far forward the cup must
        project to accommodate the breast.

        Two methods are tried in order:

        PRIMARY — Chest-wall plane fitting (PCA method):
          1. Isolate vertices in the flat underbust/sternum zone just below
             the IMF (60 mm below to 10 mm above, within 150 mm of midline,
             on the anterior surface).
          2. Fit a plane to these vertices using PCA (singular value
             decomposition).  The plane normal is the smallest singular
             vector — i.e., the direction with least variance, which is
             perpendicular to the flat chest wall.
          3. Project the apex position onto this plane normal.  The signed
             distance from the plane centroid to the apex = projection depth.
          This method gives the perpendicular (true) distance from the chest
          wall plane, not just the Z coordinate.

        FALLBACK — Z-column minimum:
          Find the minimum Z vertex directly below the apex (±5 mm XY band)
          and compute apex_Z − min_Z.  This was the original method and is
          less accurate (assumes chest wall is at Z=0) but works on any mesh.

        Returns:
            Projection depth in mm, or None if both methods fail.
        """
        # ── Primary: chest wall plane fit ─────────────────────────────────────
        if landmarks is not None:
            lm = {k: np.array(v, dtype=float) for k, v in landmarks.items()}
            imf_y = None
            if "imf_left" in lm and "imf_right" in lm:
                imf_y = (lm["imf_left"][1] + lm["imf_right"][1]) / 2.0
            elif "imf_midpoint" in lm:
                imf_y = lm["imf_midpoint"][1]

            if imf_y is not None:
                v = mesh.vertices
                # Underbust/sternum zone: 60 mm below IMF to 10 mm above it
                cw_mask = (
                    (v[:, 1] >= imf_y - 0.060) &  # 60 mm below IMF
                    (v[:, 1] <  imf_y + 0.010) &  # 10 mm above IMF
                    (np.abs(v[:, 0]) <= 0.150) &  # within 150 mm of midline (sternum area)
                    (v[:, 2] > 0.005)              # anterior surface only
                )
                cw_pts = v[cw_mask]
                if len(cw_pts) >= 10:
                    try:
                        centroid = cw_pts.mean(axis=0)  # centre of the chest wall patch
                        centered = cw_pts - centroid     # zero-mean the points
                        # SVD of the centred points.
                        # The right singular vectors (Vt rows) are the principal
                        # directions.  The last row (smallest singular value) is
                        # perpendicular to the best-fit plane = the plane normal.
                        _, _, Vt = np.linalg.svd(centered, full_matrices=False)
                        normal = Vt[-1]  # chest wall plane normal vector
                        if normal[2] < 0:
                            normal = -normal  # ensure it points forward (positive Z)
                        # Signed distance from the chest wall plane to the apex
                        proj_m = float(np.dot(normal, apex_pos - centroid))
                        if 0.0 < proj_m < 0.500:  # sanity: 0–500 mm is valid range
                            return round(proj_m * MM_PER_METRE, 1)
                    except Exception:
                        pass  # SVD failed — fall through to fallback

        # ── Fallback: Z-column minimum (original method) ──────────────────────
        # Find all vertices directly "beneath" the apex in XY (small band).
        # The minimum Z in that column approximates the chest wall depth.
        apex_x, apex_y, apex_z = apex_pos
        BAND_RADIUS = 0.005  # 5 mm XY radius around the apex's X,Y position

        v = mesh.vertices
        xy_dist = np.sqrt((v[:, 0] - apex_x) ** 2 + (v[:, 1] - apex_y) ** 2)
        band_mask = xy_dist <= BAND_RADIUS

        if np.sum(band_mask) == 0:
            # Widen the search if no vertices found in the 5 mm band
            BAND_RADIUS = 0.010
            band_mask = xy_dist <= BAND_RADIUS

        if np.sum(band_mask) == 0:
            return None  # Still nothing — cannot compute depth

        z_min = np.min(v[band_mask, 2])   # lowest Z in the column = back of chest
        projection_m = apex_z - z_min     # forward protrusion from back to apex
        return round(projection_m * MM_PER_METRE, 1)

    def _compute_cup_band_ratio(
        self,
        base_height: Optional[float],
        projection: Optional[float],
    ) -> Optional[float]:
        """
        Compute the E7 cup-band ratio: projection_depth / base_height.

        This dimensionless ratio describes the breast shape:
          - Ratio < 0.5  = flat/shallow projection relative to height (pancake)
          - Ratio ~0.5-0.8 = typical proportions
          - Ratio > 1.0  = deep/conical projection (needs fuller cup)

        Returns None if either input is missing or base_height is zero
        (avoids division by zero).
        """
        if base_height is None or projection is None or base_height <= 0:
            return None
        return round(projection / base_height, 3)

    def _enforce_plausibility(
        self, measurements: Dict[str, Any]
    ) -> None:
        """
        Clamp all measurements to anatomically realistic ranges.

        Any value outside these ranges is almost certainly a detection error
        (e.g. the apex was found on a mesh artefact rather than the breast).
        Setting the value to None rather than keeping the wrong number prevents
        the downstream 100-pt system from showing a wildly incorrect value.

        Ranges used (based on clinical bra-fit literature and ANSUR II body
        size database):
          base_height:       80–450 mm  (IMF to apex; typical B cup ~90 mm, DD ~150 mm)
          projection_depth:  30–350 mm  (forward protrusion; typical 50–130 mm)
          cup_band_ratio:    0.10–1.50  (ratio of above two values)
        """
        if measurements["base_height_mm"] is not None:
            if not (80.0 <= measurements["base_height_mm"] <= 450.0):
                measurements["base_height_mm"] = None

        if measurements["projection_depth_mm"] is not None:
            if not (30.0 <= measurements["projection_depth_mm"] <= 350.0):
                measurements["projection_depth_mm"] = None

        if measurements["cup_band_ratio"] is not None:
            if not (0.10 <= measurements["cup_band_ratio"] <= 1.50):
                measurements["cup_band_ratio"] = None

        # Apply the same bounds to the per-side bilateral values
        for key in ("base_height_left_mm", "base_height_right_mm"):
            if key in measurements and measurements[key] is not None:
                if not (80.0 <= measurements[key] <= 450.0):
                    measurements[key] = None

        for key in ("projection_depth_left_mm", "projection_depth_right_mm"):
            if key in measurements and measurements[key] is not None:
                if not (30.0 <= measurements[key] <= 350.0):
                    measurements[key] = None

        # Recompute E7 using the (possibly now-None) clamped values
        measurements["cup_band_ratio"] = self._compute_cup_band_ratio(
            measurements["base_height_mm"],
            measurements["projection_depth_mm"],
        )

    def _estimate_confidence(
        self,
        region_count: int,
        apex_curv: Optional[float],
        curv_p95: Optional[float],
        is_watertight: bool,
        used_fallback: bool,
    ) -> float:
        """
        Compute a 0–1 confidence score for this gate's output.

        The score rewards:
          - Dense vertex coverage of the breast region
          - A prominent, clearly dominant curvature peak (apex much more curved
            than the surrounding region)
          - A watertight mesh (no holes)

        It penalises:
          - Fallback to landmark-based apex (no curvature confirmation)
          - Non-watertight mesh (holes can cause curvature artefacts)

        Score breakdown:
          base      = 0.30  (minimum score for any successful detection)
          density   = up to 0.25  (vertex_count / 2500, capped at 1.0)
          shape     = up to 0.45  (apex_curv / p95_curv ratio, capped at ratio=2)
          watertight penalty = -0.10 if mesh has holes
          Final: clipped to [0.0, 0.99]
        """
        if used_fallback:
            # No curvature evidence — confidence is limited regardless of mesh quality
            return 0.35 if is_watertight else 0.25

        if apex_curv is None or curv_p95 is None or curv_p95 <= 0:
            return 0.0

        # Density component: more breast-region vertices → more reliable peak
        density = min(region_count / 2500.0, 1.0) * 0.25

        # Shape component: how dominant is the apex vs. the regional 95th %ile?
        # A ratio of 2× means the apex is twice as curved as the top 5% of the
        # region — a strong, well-localised peak.
        peak_ratio = min(apex_curv / max(curv_p95, 1e-8), 2.0)
        shape = min(peak_ratio / 2.0, 1.0) * 0.45

        base = 0.30 + density + shape

        if not is_watertight:
            base -= 0.10  # small penalty for mesh with holes

        return round(float(np.clip(base, 0.0, 0.99)), 3)

    # ── Bilateral apex methods (100-pt spec IDs 15, 16, 19, 20) ──────────────

    def _find_breast_region_mask_for_side(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
        side: str,
    ) -> np.ndarray:
        """
        Breast region mask restricted to one side of the body midline.

        Takes the full bilateral breast mask from _find_breast_region_mask()
        and further restricts it to X < 0 (left side) or X > 0 (right side).

        Args:
            side: "left" or "right"
        """
        base_mask = self._find_breast_region_mask(mesh, landmarks)
        v = mesh.vertices
        # X < 0 = left of midline, X > 0 = right of midline
        side_mask = (v[:, 0] < 0.0) if side == "left" else (v[:, 0] > 0.0)
        return base_mask & side_mask

    def _compute_bilateral_apex_measurements(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
    ) -> Dict[str, Optional[float]]:
        """
        Run an independent apex search for each breast side and compute the
        per-side base height and projection depth.

        Why per-side?
          A single midline apex (legacy behaviour) averages out asymmetries.
          Many women have different left and right breast projections and heights.
          Separate per-side values allow the bra to be designed with an asymmetric
          cup depth when clinically warranted.

        Aligns with 100-pt spec:
          ID 15 — Left Apex Projection Depth  (perpendicular from chest wall plane)
          ID 16 — Right Apex Projection Depth
          ID 19 — Left Breast Base Height      (apex.Y − IMF.Y)
          ID 20 — Right Breast Base Height
        """
        result: Dict[str, Optional[float]] = {
            "base_height_left_mm": None,
            "base_height_right_mm": None,
            "projection_depth_left_mm": None,
            "projection_depth_right_mm": None,
        }

        # Compute Laplacian curvature once and reuse for both sides
        curvatures = self._compute_vertex_curvatures(mesh)

        for side, key_bh, key_pd in [
            ("left",  "base_height_left_mm",  "projection_depth_left_mm"),
            ("right", "base_height_right_mm", "projection_depth_right_mm"),
        ]:
            # Get the side-specific breast region
            mask = self._find_breast_region_mask_for_side(mesh, landmarks, side)
            if mask.sum() < 5:
                # Too few vertices on this side — skip
                continue

            # Find the curvature maximum within this side's mask
            side_curv = curvatures.copy()
            side_curv[~mask] = -np.inf
            apex_idx = int(np.argmax(side_curv))
            if side_curv[apex_idx] == -np.inf:
                continue  # No valid vertex found

            apex_pos = mesh.vertices[apex_idx].copy()
            bh = self._compute_base_height_mm(apex_pos, landmarks)
            pd = self._compute_projection_depth_mm(mesh, apex_pos, landmarks)

            # Apply the same plausibility bounds as the scalar case
            if bh is not None and not (80.0 <= bh <= 450.0):
                bh = None
            if pd is not None and not (30.0 <= pd <= 350.0):
                pd = None

            result[key_bh] = bh
            result[key_pd] = pd

        return result
