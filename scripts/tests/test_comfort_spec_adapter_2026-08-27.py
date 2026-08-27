"""
Tests: Comfort Spec Adapter Regression
======================================
Date: August 27, 2026
Target: scripts/adapters/adapter_base.py — build_comfort_spec()

Coverage:
  - Flat Fit Graph payloads without embedded landmarks still build cup fallback fields.
"""

from adapters.adapter_base import build_comfort_spec


def test_build_comfort_spec_without_landmarks_uses_cup_base_fallbacks():
    payload = {
        "version": "test",
        "mesh_filename": "scan-fixture-01.obj",
        "measurements": {
            "underbust_circ_mm": 1000.0,
            "bust_circ_mm": 1100.0,
            "projection_depth_mm": 90.0,
            "base_height_mm": 120.0,
            "imf_span_mm": 200.0,
            "nipple_span_mm": None,
            "imf_arc_left_mm": 210.0,
            "imf_arc_right_mm": 230.0,
            "rib_cage_width_mm": 300.0,
        },
        "quality": {"overall_verdict": "PASS"},
    }

    comfort_spec = build_comfort_spec(payload)

    assert comfort_spec["cs_cup_base_mm"] == 200.0
    assert comfort_spec["cs_cup_neckline_mm"] == 170.0
    assert comfort_spec["cs_cup_underarm_mm"] == 180.0
    assert comfort_spec["cs_across_cup_mm"] == 230.0
