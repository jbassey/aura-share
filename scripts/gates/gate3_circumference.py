"""
Gate 3: Circumference Slicer
=============================

Computes body circumferences by slicing the mesh with horizontal planes
at key Y levels (underbust / bust) and summing the resulting cross-section
perimeters.

Unlocked Fields (100-pt spec):
    ID 1  — underbust_circ_mm   : full torso circumference at IMF Y level
    ID 2  — bust_circ_mm        : full torso circumference at nipple Y level
    ID 3  — band_size_inches    : bra band size derived from underbust circ
    ID 4  — rib_cage_width_mm   : lateral X span of underbust cross-section
                                  (surface proxy for bony rib cage width;
                                   closer than MAL span which sits at bust level)

Algorithm
---------
  1. Extract Y heights from landmarks (imf_midpoint, nipple_midpoint).
  2. Compute torso half-width bound from mal_left / mal_right to exclude arms.
  3. trimesh.intersections.mesh_plane() → (N, 2, 3) line segments.
  4. Filter segments to |X| ≤ torso_hw * 1.15 (removes arms / legs).
  5. Circumference = Σ |seg_length| (metres → mm).
  6. Rib cage width proxy = max(X) − min(X) of underbust contour vertices.
  7. Band size = round(underbust_circ_inches + 4) to nearest even integer.

Confidence
----------
  PASS     if both contours have ≥ 60 segments
  FALLBACK if one contour has 10–59 segments
  FAIL     if either contour has < 10 segments
"""

from typing import Any, Dict, Optional, Tuple
import numpy as np
import trimesh

from gates.base_gate import BaseGate
from models import MeasurementResult

MM = 1000.0  # metres → mm


class Gate3Circumference(BaseGate):
    """
    Horizontal-plane circumference slicer.

    Uses trimesh.intersections.mesh_plane at the underbust (IMF) and bust
    (nipple) Y levels to extract full cross-section perimeters.
    """

    # Minimum number of segments for a contour to be considered reliable
    MIN_SEGMENTS_PASS     = 60
    MIN_SEGMENTS_FALLBACK = 10

    @property
    def gate_name(self) -> str:
        return "gate3_circumference"

    def extract(
        self,
        mesh: trimesh.Trimesh,
        landmarks: Dict[str, Any],
    ) -> MeasurementResult:

        measurements: Dict[str, Optional[float]] = {
            "underbust_circ_mm":        None,
            "bust_circ_mm":             None,
            "band_size_inches":         None,
            "rib_cage_width_mm":        None,
            "rib_cage_ap_depth_mm":     None,
            "underbust_area_mm2":       None,
            "underbust_area_left_mm2":  None,
            "underbust_area_right_mm2": None,
            "waist_circ_mm":            None,
            "waist_y_mm":               None,
        }

        try:
            # ── Y levels from landmarks ────────────────────────────────────
            y_underbust = float(landmarks["imf_midpoint"][1])
            y_bust      = float(landmarks["nipple_midpoint"][1])

            # ── Torso X bound from MAL landmarks (exclude arms / legs) ─────
            mal_l = np.array(landmarks["mal_left"],  dtype=float)
            mal_r = np.array(landmarks["mal_right"], dtype=float)
            torso_hw = max(abs(mal_l[0]), abs(mal_r[0])) * 1.15

            # ── Slice both levels ──────────────────────────────────────────
            ub_circ, ub_width, ub_depth, n_ub = self._slice_level(mesh, y_underbust, torso_hw)
            bt_circ, _,        _,        n_bt = self._slice_level(mesh, y_bust,      torso_hw)

            # ── Assign measurements ────────────────────────────────────────
            if ub_circ is not None:
                measurements["underbust_circ_mm"]    = round(ub_circ, 1)
                measurements["rib_cage_width_mm"]    = round(ub_width, 1)
                measurements["rib_cage_ap_depth_mm"] = round(ub_depth, 1)
                # Band size: underbust in inches + 4, rounded to nearest even
                ub_inches = ub_circ / 25.4
                raw_band  = ub_inches + 4.0
                # Round to nearest even integer in [28, 50]
                band_even = int(round(raw_band / 2.0) * 2)
                band_even = max(28, min(50, band_even))
                measurements["band_size_inches"] = float(band_even)

            if bt_circ is not None:
                measurements["bust_circ_mm"] = round(bt_circ, 1)

            # ── Shoelace cross-section area (underbust) ────────────────────
            ub_lines = self._slice_segments(mesh, y_underbust, torso_hw)
            if ub_lines is not None and len(ub_lines) >= self.MIN_SEGMENTS_FALLBACK:
                total_area = self._shoelace_area(ub_lines)
                if total_area is not None:
                    measurements["underbust_area_mm2"] = round(total_area, 1)
                left_area, right_area = self._shoelace_bilateral(ub_lines)
                if left_area is not None:
                    measurements["underbust_area_left_mm2"]  = round(left_area,  1)
                    measurements["underbust_area_right_mm2"] = round(right_area, 1)

            # ── Waist locator (scan downward from underbust) ───────────────
            waist_circ, waist_y = self._waist_locator(mesh, y_underbust, torso_hw)
            if waist_circ is not None:
                measurements["waist_circ_mm"] = round(waist_circ, 1)
                measurements["waist_y_mm"]    = round(waist_y * MM, 1)

            # ── Confidence & status ────────────────────────────────────────
            status, failure_code, confidence = self._assess(n_ub, n_bt)

            diagnostic = self._create_diagnostic(
                status=status,
                failure_code=failure_code,
                method="horizontal_plane_slice",
                confidence=confidence,
                details={
                    "y_underbust_mm":      round(y_underbust * MM, 1),
                    "y_bust_mm":           round(y_bust * MM, 1),
                    "torso_hw_mm":         round(torso_hw * MM, 1),
                    "underbust_segments":   n_ub,
                    "bust_segments":        n_bt,
                    "rib_cage_ap_depth_mm": measurements.get("rib_cage_ap_depth_mm"),
                },
            )

        except Exception as exc:
            diagnostic = self._create_diagnostic(
                status="FAIL",
                failure_code=f"GATE3_EXCEPTION: {exc}",
                method=None,
                confidence=0.0,
            )

        return self._create_result(measurements, diagnostic)

    # ── helpers ───────────────────────────────────────────────────────────────

    def _slice_level(
        self,
        mesh: trimesh.Trimesh,
        y_level: float,
        torso_hw: float,
    ) -> Tuple[Optional[float], Optional[float], Optional[float], int]:
        """
        Slice the mesh with a horizontal plane at y_level and compute
        the cross-section circumference and dimensions.

        Uses trimesh.intersections.mesh_plane() which returns a set of line
        segments representing the mesh/plane intersection.  Each segment is
        one triangle edge cut by the plane.  The sum of segment lengths gives
        the total cross-section perimeter (circumference).

        Why filter by |X| <= torso_hw?
          In T-pose scans the arms produce additional closed loops at every
          Y level within the arm height range.  Without the X filter, the
          arm circumferences would be included in the torso measurement.
          The MAL-derived torso_hw cap ensures only the body torso is measured.

        Args:
            y_level:   Y coordinate of the horizontal slice plane (metres)
            torso_hw:  X half-width bound (metres); segments outside are discarded

        Returns:
            (circumference_mm, x_span_mm, z_span_mm, n_segments)
            Returns (None, None, None, 0) if slice fails or too few segments.
        """
        plane_origin = np.array([0.0, y_level, 0.0])  # any point on the Y plane
        plane_normal = np.array([0.0, 1.0,    0.0])   # normal points in Y direction

        # trimesh.intersections.mesh_plane returns (N, 2, 3): N segments, each
        # with start [0] and end [1] points in 3D space.
        lines = trimesh.intersections.mesh_plane(mesh, plane_normal, plane_origin)

        if lines is None or len(lines) == 0:
            return None, None, None, 0

        # Filter to torso X range (removes arm, leg, and stray mesh segments)
        mask = (
            (np.abs(lines[:, 0, 0]) <= torso_hw) &  # start point X within bounds
            (np.abs(lines[:, 1, 0]) <= torso_hw)    # end point X within bounds
        )
        lines = lines[mask]

        n = len(lines)
        if n < self.MIN_SEGMENTS_FALLBACK:
            return None, None, None, n  # too sparse to be reliable

        # Circumference = sum of all segment lengths
        seg_vecs   = lines[:, 1, :] - lines[:, 0, :]   # (N, 3) segment direction vectors
        seg_lens   = np.linalg.norm(seg_vecs, axis=1)  # (N,) segment lengths in metres
        circ_mm    = float(seg_lens.sum()) * MM         # total perimeter in mm

        # X span = lateral width of the cross-section (rib cage width proxy)
        all_x     = np.concatenate([lines[:, 0, 0], lines[:, 1, 0]])
        x_span_mm = float(all_x.max() - all_x.min()) * MM

        # Z span = anterior-posterior depth of the cross-section
        all_z     = np.concatenate([lines[:, 0, 2], lines[:, 1, 2]])
        z_span_mm = float(all_z.max() - all_z.min()) * MM

        return circ_mm, x_span_mm, z_span_mm, n

    def _assess(
        self,
        n_ub: int,
        n_bt: int,
    ) -> Tuple[str, Optional[str], float]:
        """
        Determine gate status, failure code, and confidence from segment counts.

        Segment count thresholds:
          >= 60 (MIN_SEGMENTS_PASS):     PASS    — dense, reliable contour
          10-59 (MIN_SEGMENTS_FALLBACK): FALLBACK — usable but sparse
          < 10:                          FAIL    — too few to compute a reliable circumference

        Confidence formula:
          For PASS: min(n_segments / 200, 1.0)
          For FALLBACK: proportional to how far above MIN_SEGMENTS_FALLBACK
          For FAIL: 0.0

        Returns:
            (status_str, failure_code_str_or_None, confidence_0_to_1)
        """
        min_n = min(n_ub, n_bt)  # worst-performing level determines status

        if min_n >= self.MIN_SEGMENTS_PASS:
            return "PASS", None, round(min(n_ub, n_bt) / 200.0, 3)

        if min_n >= self.MIN_SEGMENTS_FALLBACK:
            return (
                "FALLBACK",
                "SPARSE_CONTOUR",
                round(min_n / self.MIN_SEGMENTS_PASS, 3),
            )

        if n_ub == 0 and n_bt == 0:
            return "FAIL", "BOTH_SLICES_EMPTY", 0.0

        if n_ub < self.MIN_SEGMENTS_FALLBACK:
            return "FAIL", "UNDERBUST_SLICE_EMPTY", 0.0

        return "FAIL", "BUST_SLICE_EMPTY", 0.0

    # ── Shoelace / area helpers ───────────────────────────────────────────────

    def _slice_segments(
        self,
        mesh: trimesh.Trimesh,
        y_level: float,
        torso_hw: float,
    ) -> Optional[np.ndarray]:
        """Return filtered (N,2,3) segments at y_level, or None."""
        plane_origin = np.array([0.0, y_level, 0.0])
        plane_normal = np.array([0.0, 1.0,    0.0])
        lines = trimesh.intersections.mesh_plane(mesh, plane_normal, plane_origin)
        if lines is None or len(lines) == 0:
            return None
        mask = (
            (np.abs(lines[:, 0, 0]) <= torso_hw) &
            (np.abs(lines[:, 1, 0]) <= torso_hw)
        )
        lines = lines[mask]
        return lines if len(lines) >= self.MIN_SEGMENTS_FALLBACK else None

    @staticmethod
    def _assemble_polygon(lines: np.ndarray) -> Optional[np.ndarray]:
        """
        Chain (N, 2, 3) unordered segments into an ordered (M, 2) polygon
        by greedy nearest-endpoint traversal in the XZ plane.

        Why is this necessary?
          trimesh.intersections.mesh_plane() returns a set of unordered line
          segments — each segment is one edge of a triangle cut by the plane.
          They are not connected in order.  To compute the Shoelace area, we
          need an ordered polygon (a sequence of vertices around the contour).

        Algorithm (greedy nearest-endpoint traversal):
          1. Start with the first segment's start endpoint.
          2. Set `cur` = that segment's end endpoint.
          3. Among all remaining (unused) segments, find the endpoint (start or
             end) that is nearest to `cur`.
          4. Append the near endpoint to the ordered list.
             Set `cur` = the other endpoint of the chosen segment.
          5. Mark the chosen segment as used.
          6. Repeat until all segments are consumed.

        Why greedy and not a graph search?
          Greedy is O(N²) but simple and fast enough for typical mesh sections
          (< 1000 segments).  For bra measurement accuracy, the slight
          imprecision of greedy assembly (vs. optimal ordering) is negligible.

        Args:
            lines: (N, 2, 3) segment array from trimesh.intersections.mesh_plane

        Returns:
            (M, 2) ordered polygon in the XZ plane, or None if < 10 vertices.
        """
        if lines is None or len(lines) == 0:
            return None
        # Use only XZ coordinates (Y is constant at the slice plane level)
        segs = lines[:, :, [0, 2]].copy()   # (N, 2, 2) — only X and Z
        used = np.zeros(len(segs), dtype=bool)  # track which segments are used
        ordered = [segs[0, 0].copy()]           # start with first segment's start pt
        cur = segs[0, 1].copy()                 # current endpoint to extend from
        used[0] = True
        for _ in range(len(segs) - 1):
            remaining = np.where(~used)[0]  # indices of unused segments
            if len(remaining) == 0:
                break
            pts_a = segs[remaining, 0]   # (R, 2) start endpoints of remaining segs
            pts_b = segs[remaining, 1]   # (R, 2) end endpoints of remaining segs
            dists_a = np.linalg.norm(pts_a - cur, axis=1)  # distances to start pts
            dists_b = np.linalg.norm(pts_b - cur, axis=1)  # distances to end pts
            best_a  = dists_a.min()
            best_b  = dists_b.min()
            if best_a <= best_b:
                # Nearest endpoint is a "start" point
                # → enter the segment from its start, exit from its end
                idx = remaining[dists_a.argmin()]
                ordered.append(segs[idx, 0].copy())
                cur = segs[idx, 1].copy()
            else:
                # Nearest endpoint is an "end" point
                # → enter the segment from its end, exit from its start
                idx = remaining[dists_b.argmin()]
                ordered.append(segs[idx, 1].copy())
                cur = segs[idx, 0].copy()
            used[idx] = True
        polygon = np.array(ordered)  # (M, 2) ordered polygon in XZ
        return polygon if len(polygon) >= 10 else None

    def _shoelace_area(self, lines: np.ndarray) -> Optional[float]:
        """
        Compute the cross-sectional area of the torso in mm² using the
        Shoelace theorem (also called the surveyor's formula).

        The Shoelace theorem states that for a polygon with vertices
        (x1,z1), (x2,z2), ..., (xN,zN), the enclosed area is:

          Area = ½ | Σ(x_i * z_{i+1} - z_i * x_{i+1}) |  for i = 1..N

        In NumPy this becomes:
          Area = ½ | dot(x, roll(z, -1)) - dot(z, roll(x, -1)) |
        where roll(z, -1) shifts the z array by 1 position to the left
        (implementing the "next vertex" z_{i+1} sum).

        Why XZ plane?
          The cross-section is at constant Y (horizontal slice), so the
          2D cross-section lives in the XZ plane.

        Returns:
            Area in mm², or None if the polygon cannot be assembled.
        """
        polygon = self._assemble_polygon(lines)
        if polygon is None:
            return None
        x, z = polygon[:, 0], polygon[:, 1]  # X and Z coordinates of polygon vertices
        # Apply the Shoelace formula in numpy
        area_m2 = 0.5 * abs(float(np.dot(x, np.roll(z, -1)) - np.dot(z, np.roll(x, -1))))
        return area_m2 * MM * MM  # m² → mm²

    def _shoelace_bilateral(
        self, lines: np.ndarray
    ) -> "Tuple[Optional[float], Optional[float]]":
        """
        Compute Shoelace cross-section area separately for the left (X < 0)
        and right (X > 0) halves of the underbust contour.

        Bilateral area difference = asymmetry in underbust frame shape.
        This is an early indicator of spinal curvature or torso asymmetry that
        would affect band fitting — if left area != right area, the bra band
        may need asymmetric side seam placement.

        The split at X = 0 is the body midline.  Segments that straddle the
        midline (one endpoint on each side) are excluded from both halves
        to avoid including partial segments.

        Returns:
            (left_area_mm2, right_area_mm2) or (None, None) if either half
            is too sparse (< MIN_SEGMENTS_FALLBACK).
        """
        if lines is None or len(lines) == 0:
            return None, None
        # Left half: segments where BOTH endpoints have X ≤ 0 (left of midline)
        mask_l = (lines[:, 0, 0] <= 0) & (lines[:, 1, 0] <= 0)
        # Right half: segments where BOTH endpoints have X ≥ 0 (right of midline)
        mask_r = (lines[:, 0, 0] >= 0) & (lines[:, 1, 0] >= 0)
        left_lines  = lines[mask_l]
        right_lines = lines[mask_r]
        if len(left_lines) < self.MIN_SEGMENTS_FALLBACK or len(right_lines) < self.MIN_SEGMENTS_FALLBACK:
            return None, None  # too few segments to compute reliable bilateral areas
        area_l = self._shoelace_area(left_lines)
        area_r = self._shoelace_area(right_lines)
        if area_l is None or area_r is None:
            return None, None
        return area_l, area_r

    def _waist_locator(
        self,
        mesh: trimesh.Trimesh,
        y_start: float,
        torso_hw: float,
        step_m: float = 0.005,   # 5 mm steps downward
        max_drop_m: float = 0.25, # scan at most 250 mm below underbust
    ) -> "Tuple[Optional[float], Optional[float]]":
        """
        Locate the natural waist by scanning downward from the underbust level
        and finding the Y level with the smallest lateral X span.

        The waist is anatomically defined as the narrowest point of the torso
        between the rib cage and the hips.  By scanning downward from the IMF
        (underbust) and tracking the X span of each cross-section, we can find
        where the torso is narrowest.

        Algorithm:
          1. Start at y_start - 5 mm (just below the underbust).
          2. At each Y level, compute the cross-section circumference and X span.
          3. The level with the minimum X span is the waist.
          4. Return that level's circumference and Y coordinate.
          5. Stop after scanning 250 mm below the underbust (below the hips).

        Note: We track X span (width), not circumference, because the waist
        X span is a more direct indicator of the narrowing than the total
        perimeter (which can increase due to posterior curves).

        Args:
            y_start:   Y level to start scanning from (underbust Y)
            torso_hw:  lateral X bound (excludes arms)
            step_m:    downward step size in metres (default 5 mm)
            max_drop_m: maximum distance to scan below y_start (default 250 mm)

        Returns:
            (waist_circ_mm, waist_y_m) or (None, None) if not found.
        """
        best_circ  = None
        best_y     = None
        best_width = float("inf")  # track minimum X span seen
        y = y_start - step_m  # start just below the underbust level
        y_floor = y_start - max_drop_m  # lower bound of the scan range
        while y >= y_floor:
            circ, width, _, n = self._slice_level(mesh, y, torso_hw)
            if circ is not None and width < best_width:
                # This Y level is narrower than any seen before — update best
                best_width = width
                best_circ  = circ
                best_y     = y
            y -= step_m  # step down 5 mm
        return best_circ, best_y
