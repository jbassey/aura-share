"""
Gate 1: Apex Detection
======================

Detects the breast apex (nipple projection point) via local curvature maximum
in the anterior breast region.

Unlocked Fields:
    - B4: base_height_mm
    - D1: projection_depth_mm  
    - E7: cup_band_ratio
"""

from typing import Any, Dict, Optional
import numpy as np
import trimesh
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

from gates.base_gate import BaseGate
from models import MeasurementResult, StatusType
from utils import MM_PER_METRE


class Gate1Apex(BaseGate):
    """Apex detection via curvature-based approach."""

    @property
    def gate_name(self) -> str:
        return "gate1_apex"

    def extract(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
    ) -> MeasurementResult:
        """Extract apex-based measurements."""
        measurements = {
            "base_height_mm": None,
            "projection_depth_mm": None,
            "cup_band_ratio": None,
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
            # Step 1: Detect apex via curvature
            apex_result = self._detect_apex(mesh, landmarks)
            
            if apex_result is None:
                # Fallback to landmark-based apex
                apex_position = self._fallback_apex(landmarks)
                if apex_position is None:
                    diagnostic = self._create_diagnostic(
                        status="FAIL",
                        failure_code="NO_APEX_DETECTED",
                        confidence=0.0,
                    )
                    return self._create_result(measurements, diagnostic)
                
                # Fallback succeeded
                used_fallback = True
                apex_curvature = None
                region_vertex_count = 0
                curvature_p95 = None
            else:
                apex_position, apex_curvature, region_vertex_count, curvature_p95 = apex_result
                used_fallback = False

            # Step 2: Compute derived measurements
            base_height = self._compute_base_height_mm(apex_position, landmarks)
            projection_depth = self._compute_projection_depth_mm(mesh, apex_position, landmarks)
            cup_band_ratio = self._compute_cup_band_ratio(base_height, projection_depth)

            measurements["base_height_mm"] = base_height
            measurements["projection_depth_mm"] = projection_depth
            measurements["cup_band_ratio"] = cup_band_ratio

            # Step 3: Apply plausibility guardrails
            self._enforce_plausibility(measurements)

            # Step 3b: Bilateral apex (100-pt spec IDs 15, 16, 19, 20)
            bilateral = self._compute_bilateral_apex_measurements(mesh, landmarks)
            measurements.update(bilateral)

            # Step 3c: Geodesic SN → nipple (100-pt spec IDs 30, 31)
            try:
                sn  = np.array(landmarks["suprasternal_notch"], dtype=float)
                nl  = np.array(landmarks["nipple_left"],         dtype=float)
                nr  = np.array(landmarks["nipple_right"],        dtype=float)
                measurements["sn_to_nipple_geodesic_left_mm"]  = self._geodesic_mm(mesh, sn, nl)
                measurements["sn_to_nipple_geodesic_right_mm"] = self._geodesic_mm(mesh, sn, nr)
            except Exception:
                pass  # geodesic is non-critical; leave as None

            # Step 3d: Geodesic UPA → nipple (100-pt spec IDs 67, 68)
            try:
                nl   = np.array(landmarks["nipple_left"],  dtype=float)
                nr   = np.array(landmarks["nipple_right"], dtype=float)
                upal = np.array(landmarks["uPA_left"],     dtype=float)
                upar = np.array(landmarks["uPA_right"],    dtype=float)
                measurements["upa_to_nipple_geodesic_left_mm"]  = self._geodesic_mm(mesh, upal, nl)
                measurements["upa_to_nipple_geodesic_right_mm"] = self._geodesic_mm(mesh, upar, nr)
            except Exception:
                pass

            # Step 3e: Upper pole patch curvature (100-pt spec IDs 69, 70)
            try:
                upal = np.array(landmarks["uPA_left"],  dtype=float)
                upar = np.array(landmarks["uPA_right"], dtype=float)
                measurements["upper_pole_patch_curvature_left_deg"]  = self._patch_curvature(mesh, upal)
                measurements["upper_pole_patch_curvature_right_deg"] = self._patch_curvature(mesh, upar)
            except Exception:
                pass

            # Step 3f: Side seam patch curvature (100-pt spec IDs 75, 76)
            # Side seam zone = MAL landmark snapped to nearest mesh vertex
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

            # Step 4: Compute confidence
            confidence = self._estimate_confidence(
                region_vertex_count,
                apex_curvature,
                curvature_p95,
                mesh.is_watertight,
                used_fallback,
            )

            # Determine status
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
        Detect apex via curvature maximum.
        
        Returns:
            (apex_position, apex_curvature, region_vertex_count, curvature_p95) or None
        """
        curvatures = self._compute_vertex_curvatures(mesh)
        breast_mask = self._find_breast_region_mask(mesh, landmarks)
        
        region_count = int(np.sum(breast_mask))
        if region_count < 10:
            return None

        breast_curvatures = curvatures.copy()
        breast_curvatures[~breast_mask] = -np.inf

        apex_idx = np.argmax(breast_curvatures)
        if breast_curvatures[apex_idx] == -np.inf:
            return None

        apex_pos = mesh.vertices[apex_idx].copy()
        apex_curv = curvatures[apex_idx]
        region_curv = curvatures[breast_mask]
        curv_p95 = float(np.percentile(region_curv, 95)) if len(region_curv) > 0 else 0.0

        return apex_pos, float(apex_curv), region_count, curv_p95

    def _fallback_apex(self, landmarks: Dict[str, Any]) -> Optional[np.ndarray]:
        """Fallback apex from landmarks."""
        lm = {k: np.array(v, dtype=float) for k, v in landmarks.items()}
        
        if "nipple_midpoint" in lm:
            return lm["nipple_midpoint"].copy()
        if "nipple_left" in lm and "nipple_right" in lm:
            return ((lm["nipple_left"] + lm["nipple_right"]) / 2.0).astype(float)
        return None

    @staticmethod
    def _patch_curvature(
        mesh: trimesh.Trimesh,
        pt: np.ndarray,
        patch_radius_m: float = 0.020,
    ) -> Optional[float]:
        """
        Mean angular deviation of face normals within patch_radius of pt.
        Returns degrees (0=flat, higher=more curved), or None if too few faces.
        """
        face_cents = mesh.vertices[mesh.faces].mean(axis=1)
        dists = np.linalg.norm(face_cents - pt, axis=1)
        in_patch = dists < patch_radius_m
        if in_patch.sum() < 5:
            return None
        patch_normals = mesh.face_normals[in_patch]
        mean_n = patch_normals.mean(axis=0)
        mn_len = float(np.linalg.norm(mean_n))
        if mn_len < 1e-6:
            return None
        mean_n /= mn_len
        dots = np.clip(patch_normals @ mean_n, -1.0, 1.0)
        return round(float(np.mean(np.degrees(np.arccos(dots)))), 2)

    @staticmethod
    def _geodesic_mm(
        mesh: trimesh.Trimesh,
        pt_a: np.ndarray,
        pt_b: np.ndarray,
    ) -> Optional[float]:
        """
        Approximate geodesic (surface shortest-path) distance between two 3D
        points via Dijkstra on the mesh edge graph with Euclidean edge weights.
        Returns distance in mm, or None on failure.
        """
        verts = mesh.vertices
        edges = mesh.edges_unique          # (E, 2) unique undirected edges
        lengths = np.linalg.norm(verts[edges[:, 0]] - verts[edges[:, 1]], axis=1)
        n = len(verts)
        graph = csr_matrix(
            (np.concatenate([lengths, lengths]),
             (np.concatenate([edges[:, 0], edges[:, 1]]),
              np.concatenate([edges[:, 1], edges[:, 0]]))),
            shape=(n, n),
        )
        idx_a = int(np.argmin(np.linalg.norm(verts - pt_a, axis=1)))
        idx_b = int(np.argmin(np.linalg.norm(verts - pt_b, axis=1)))
        dist_arr = dijkstra(graph, indices=idx_a, directed=False, limit=2.0)
        d = float(dist_arr[idx_b])
        if not np.isfinite(d):
            return None
        return round(d * MM_PER_METRE, 1)

    def _compute_vertex_curvatures(self, mesh: trimesh.Trimesh) -> np.ndarray:
        """Estimate curvature at each vertex."""
        try:
            # Laplacian-based approach
            laplacian_pos = np.zeros_like(mesh.vertices)
            for i, neighbors in enumerate(mesh.vertex_neighbors):
                if len(neighbors) > 0:
                    laplacian_pos[i] = np.mean(mesh.vertices[neighbors], axis=0) - mesh.vertices[i]
            return np.linalg.norm(laplacian_pos, axis=1)
        except Exception:
            # Fallback: normal deviation
            curvatures = np.zeros(len(mesh.vertices))
            for i, neighbors in enumerate(mesh.vertex_neighbors):
                if len(neighbors) > 0:
                    neighbor_normals = mesh.vertex_normals[neighbors]
                    my_normal = mesh.vertex_normals[i]
                    deviations = np.linalg.norm(neighbor_normals - my_normal, axis=1)
                    curvatures[i] = np.mean(deviations)
            return curvatures

    def _find_breast_region_mask(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
    ) -> np.ndarray:
        """Identify vertices in anterior breast region."""
        lm = {k: np.array(v, dtype=float) for k, v in landmarks.items()}

        # Get IMF Y-level
        if "imf_left" in lm and "imf_right" in lm:
            imf_y = (lm["imf_left"][1] + lm["imf_right"][1]) / 2.0
        elif "imf_midpoint" in lm:
            imf_y = lm["imf_midpoint"][1]
        else:
            return np.zeros(len(mesh.vertices), dtype=bool)

        # Get lateral bounds from nipple
        x_vals = []
        if "nipple_left" in lm:
            x_vals.append(lm["nipple_left"][0])
        if "nipple_right" in lm:
            x_vals.append(lm["nipple_right"][0])
        
        if len(x_vals) == 0:
            return np.zeros(len(mesh.vertices), dtype=bool)

        x_min, x_max = min(x_vals) - 0.1, max(x_vals) + 0.1

        # Breast region: Y > IMF, X in bounds, Z anterior
        v = mesh.vertices
        mask = (v[:, 1] > imf_y) & (v[:, 0] >= x_min) & (v[:, 0] <= x_max) & (v[:, 2] > 0.01)
        
        return mask

    def _compute_base_height_mm(
        self,
        apex_pos: np.ndarray,
        landmarks: Dict[str, Any],
    ) -> Optional[float]:
        """B4: vertical distance from IMF to apex."""
        lm = {k: np.array(v, dtype=float) for k, v in landmarks.items()}

        if "imf_left" in lm and "imf_right" in lm:
            imf_y = (lm["imf_left"][1] + lm["imf_right"][1]) / 2.0
        elif "imf_midpoint" in lm:
            imf_y = lm["imf_midpoint"][1]
        else:
            return None

        base_height_m = apex_pos[1] - imf_y
        return round(base_height_m * MM_PER_METRE, 1)

    def _compute_projection_depth_mm(
        self,
        mesh: trimesh.Trimesh,
        apex_pos: np.ndarray,
        landmarks: Optional[Dict[str, Any]] = None,
    ) -> Optional[float]:
        """D1: perpendicular distance from apex to chest wall plane.

        Primary method (100-pt spec IDs 15/16): least-squares plane fit to the
        anterior underbust/sternum surface (just below IMF), then measure the
        perpendicular distance from the apex to that plane.

        Fallback: original Z-column minimum method (kept as backup when the
        primary cannot fit a plane, e.g. too few vertices or degenerate mesh).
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
                    (v[:, 1] >= imf_y - 0.060) &
                    (v[:, 1] <  imf_y + 0.010) &
                    (np.abs(v[:, 0]) <= 0.150) &  # 150 mm lateral bound
                    (v[:, 2] > 0.005)              # anterior surface only
                )
                cw_pts = v[cw_mask]
                if len(cw_pts) >= 10:
                    try:
                        centroid = cw_pts.mean(axis=0)
                        centered = cw_pts - centroid
                        _, _, Vt = np.linalg.svd(centered, full_matrices=False)
                        normal = Vt[-1]  # smallest singular vector = plane normal
                        if normal[2] < 0:
                            normal = -normal  # ensure forward-facing
                        proj_m = float(np.dot(normal, apex_pos - centroid))
                        if 0.0 < proj_m < 0.500:  # sanity: 0–500 mm
                            return round(proj_m * MM_PER_METRE, 1)
                    except Exception:
                        pass

        # ── Fallback: Z-column minimum (original method) ──────────────────────
        apex_x, apex_y, apex_z = apex_pos
        BAND_RADIUS = 0.005

        v = mesh.vertices
        xy_dist = np.sqrt((v[:, 0] - apex_x) ** 2 + (v[:, 1] - apex_y) ** 2)
        band_mask = xy_dist <= BAND_RADIUS

        if np.sum(band_mask) == 0:
            BAND_RADIUS = 0.010
            band_mask = xy_dist <= BAND_RADIUS

        if np.sum(band_mask) == 0:
            return None

        z_min = np.min(v[band_mask, 2])
        projection_m = apex_z - z_min
        return round(projection_m * MM_PER_METRE, 1)

    def _compute_cup_band_ratio(
        self,
        base_height: Optional[float],
        projection: Optional[float],
    ) -> Optional[float]:
        """E7: cup-band ratio."""
        if base_height is None or projection is None or base_height <= 0:
            return None
        return round(projection / base_height, 3)

    def _enforce_plausibility(self, measurements: Dict[str, Any]) -> None:
        """Apply guardrails to block implausible values."""
        if measurements["base_height_mm"] is not None:
            if not (80.0 <= measurements["base_height_mm"] <= 450.0):
                measurements["base_height_mm"] = None

        if measurements["projection_depth_mm"] is not None:
            if not (30.0 <= measurements["projection_depth_mm"] <= 350.0):
                measurements["projection_depth_mm"] = None

        if measurements["cup_band_ratio"] is not None:
            if not (0.10 <= measurements["cup_band_ratio"] <= 1.50):
                measurements["cup_band_ratio"] = None

        # Bilateral plausibility guards (same bounds as merged fields)
        for key in ("base_height_left_mm", "base_height_right_mm"):
            if key in measurements and measurements[key] is not None:
                if not (80.0 <= measurements[key] <= 450.0):
                    measurements[key] = None

        for key in ("projection_depth_left_mm", "projection_depth_right_mm"):
            if key in measurements and measurements[key] is not None:
                if not (30.0 <= measurements[key] <= 350.0):
                    measurements[key] = None

        # Recompute E7 if sources changed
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
        """Compute confidence score."""
        if used_fallback:
            return 0.35 if is_watertight else 0.25

        if apex_curv is None or curv_p95 is None or curv_p95 <= 0:
            return 0.0

        density = min(region_count / 2500.0, 1.0) * 0.25
        peak_ratio = min(apex_curv / max(curv_p95, 1e-8), 2.0)
        shape = min(peak_ratio / 2.0, 1.0) * 0.45
        base = 0.30 + density + shape

        if not is_watertight:
            base -= 0.10

        return round(float(np.clip(base, 0.0, 0.99)), 3)

    # ── Bilateral apex methods (100-pt spec IDs 15, 16, 19, 20) ──────────────

    def _find_breast_region_mask_for_side(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
        side: str,
    ) -> np.ndarray:
        """Breast region mask restricted to one side of the midline."""
        base_mask = self._find_breast_region_mask(mesh, landmarks)
        v = mesh.vertices
        side_mask = (v[:, 0] < 0.0) if side == "left" else (v[:, 0] > 0.0)
        return base_mask & side_mask

    def _compute_bilateral_apex_measurements(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
    ) -> Dict[str, Optional[float]]:
        """Per-side apex search — base height and projection depth for left and
        right breast independently.

        Aligns with 100-pt spec:
          ID 15 — Left Apex Projection Depth  (proj_L = chest-wall-perpendicular)
          ID 16 — Right Apex Projection Depth
          ID 19 — Left Breast Base Height     (apex.y − IMF.y)
          ID 20 — Right Breast Base Height
        """
        result: Dict[str, Optional[float]] = {
            "base_height_left_mm": None,
            "base_height_right_mm": None,
            "projection_depth_left_mm": None,
            "projection_depth_right_mm": None,
        }

        curvatures = self._compute_vertex_curvatures(mesh)

        for side, key_bh, key_pd in [
            ("left",  "base_height_left_mm",  "projection_depth_left_mm"),
            ("right", "base_height_right_mm", "projection_depth_right_mm"),
        ]:
            mask = self._find_breast_region_mask_for_side(mesh, landmarks, side)
            if mask.sum() < 5:
                continue

            side_curv = curvatures.copy()
            side_curv[~mask] = -np.inf
            apex_idx = int(np.argmax(side_curv))
            if side_curv[apex_idx] == -np.inf:
                continue

            apex_pos = mesh.vertices[apex_idx].copy()
            bh = self._compute_base_height_mm(apex_pos, landmarks)
            pd = self._compute_projection_depth_mm(mesh, apex_pos, landmarks)

            if bh is not None and not (80.0 <= bh <= 450.0):
                bh = None
            if pd is not None and not (30.0 <= pd <= 350.0):
                pd = None

            result[key_bh] = bh
            result[key_pd] = pd

        return result
