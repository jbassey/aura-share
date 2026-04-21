"""
AURA PROJECT - Geometry Utilities Shared Module
geometry_utils.py

Purpose:
    Common geometry helper functions shared across landmark detection,
    measurement extraction, and circumference computation.

    This module centralizes frequently-used operations to eliminate duplication
    and ensure consistency across Stage 1 and Stage 2 pipelines.

Exports:
    - to_arrays():           Convert landmarks dict to numpy arrays
    - mean_y():              Calculate mean Y coordinate from paired/fallback landmarks
    - axis_abs_delta_mm():   Compute axis delta between two landmarks (in mm)
    - mirror_point_across_yz(): Mirror a 3D point across the YZ midplane (X=0)

Coordinate System:
    All inputs are assumed in metres (native FitMatch format).
    All distance outputs are converted to millimetres.
"""

from typing import Dict, Optional
import numpy as np


# ── Export from landmark_validator ───────────────────────────────────────
# This constant is imported across multiple modules; centralizing reference here.
MM_PER_METRE = 1000.0


# ── Landmark Array Conversion ────────────────────────────────────────────

def to_arrays(landmarks: Dict[str, list]) -> Dict[str, np.ndarray]:
    """
    Convert landmarks dictionary (landmark_name: [x, y, z] lists) to numpy arrays.

    Args:
        landmarks: dict with structure {"landmark_name": [x, y, z], ...}

    Returns:
        dict with structure {"landmark_name": np.ndarray([x, y, z]), ...}
    """
    return {name: np.array(coords, dtype=float) for name, coords in landmarks.items()}


# ── Y-Axis Coordinate Queries ────────────────────────────────────────────

def mean_y(lm: Dict[str, np.ndarray], left: str, right: str, fallback: str) -> Optional[float]:
    """
    Calculate the mean Y coordinate from paired left/right landmarks.
    Falls back to a single landmark if pair is unavailable.

    Args:
        lm:       landmarks dict (keys: landmark names, values: np.ndarray)
        left:     name of left landmark (e.g., "nipple_left")
        right:    name of right landmark (e.g., "nipple_right")
        fallback: name of single landmark if pair unavailable (e.g., "nipple_midpoint")

    Returns:
        Y coordinate (float) if found, None if all three lookups fail.
        No unit conversion; coordinate returned as-is from landmarks.
    """
    if left in lm and right in lm:
        return float((lm[left][1] + lm[right][1]) / 2.0)
    if fallback in lm:
        return float(lm[fallback][1])
    return None


# ── Inter-Landmark Measurements ──────────────────────────────────────────

def axis_abs_delta_mm(
    lm: Dict[str, np.ndarray],
    a: str,
    b: str,
    axis: int
) -> Optional[float]:
    """
    Compute the absolute delta on a single axis between two landmarks, in mm.

    Typical use cases:
    - axis=0 (X): lateral span (nipple_left to nipple_right)
    - axis=1 (Y): vertical distance (suprasternal_notch to imf)
    - axis=2 (Z): anterior-posterior distance

    Args:
        lm:   landmarks dict
        a:    first landmark name
        b:    second landmark name
        axis: 0=X, 1=Y, 2=Z

    Returns:
        Absolute delta in millimetres (float, rounded to 1 decimal place).
        Returns None if either landmark is missing.
    """
    if a not in lm or b not in lm:
        return None
    return round(abs(lm[a][axis] - lm[b][axis]) * MM_PER_METRE, 1)


# ── Bilateral Symmetry Utility ───────────────────────────────────────────

def mirror_point_across_yz(point: np.ndarray) -> np.ndarray:
    """
    Mirror a 3D point across the YZ plane (X=0 midplane).

    Used for bilateral asymmetry calculations, e.g., comparing left nipple
    position vs. mirrored right nipple position.

    Args:
        point: np.ndarray of shape (3,) representing [x, y, z]

    Returns:
        Mirrored np.ndarray with X coordinate negated.
    """
    return np.array([-point[0], point[1], point[2]], dtype=float)
