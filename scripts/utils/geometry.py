"""
Utilities: Geometry Helpers
===========================

Common geometry helper functions shared across landmark detection,
measurement extraction, and circumference computation.

Exports:
    - to_arrays():               Convert landmarks dict to numpy arrays
    - mean_y():                  Calculate mean Y coordinate
    - axis_abs_delta_mm():       Compute axis delta between two landmarks (in mm)
    - mirror_point_across_yz():  Mirror a 3D point across the YZ midplane
"""

from typing import Dict, Optional
import numpy as np


MM_PER_METRE = 1000.0  # Locked pipeline constant: metres → mm


def to_arrays(landmarks: Dict[str, list]) -> Dict[str, np.ndarray]:
    """Convert landmarks dictionary to numpy arrays."""
    return {name: np.array(coords, dtype=float) for name, coords in landmarks.items()}


def mean_y(lm: Dict[str, np.ndarray], left: str, right: str, fallback: str) -> Optional[float]:
    """
    Calculate mean Y coordinate from paired left/right landmarks.
    Falls back to single landmark if pair unavailable.
    """
    if left in lm and right in lm:
        return float((lm[left][1] + lm[right][1]) / 2.0)
    if fallback in lm:
        return float(lm[fallback][1])
    return None


def axis_abs_delta_mm(
    lm: Dict[str, np.ndarray],
    a: str,
    b: str,
    axis: int
) -> Optional[float]:
    """
    Compute absolute delta on single axis between two landmarks, in mm.
    
    Args:
        lm: landmarks dict
        a: first landmark name
        b: second landmark name
        axis: 0=X, 1=Y, 2=Z
    
    Returns:
        Absolute delta in mm (float), or None if landmark missing.
    """
    if a not in lm or b not in lm:
        return None
    return round(abs(lm[a][axis] - lm[b][axis]) * MM_PER_METRE, 1)


def mirror_point_across_yz(point: np.ndarray) -> np.ndarray:
    """Mirror 3D point across the YZ plane (X=0 midplane)."""
    return np.array([-point[0], point[1], point[2]], dtype=float)
