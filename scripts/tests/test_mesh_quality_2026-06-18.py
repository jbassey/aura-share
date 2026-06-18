"""
Tests: Mesh Quality Flags (Phase 1 OBJ Auditing)
==================================================
Date: June 18, 2026
Target: scripts/auditors/geometric_auditor.py — audit_mesh_quality()

Coverage:
  - Returns expected keys in result dict.
  - Runs without raising on all four sample OBJs.
  - Non-watertight flag behavior.
  - Disconnected components flag behavior.
  - overall_mesh_quality is "PASS" or "WARN" only.
  - audit_mesh_quality() invoked via subprocess helper to avoid
    relative-import issues within the auditors package.

NOTE:
  FitMatch confirmed OBJ files are not guaranteed watertight.  These tests
  verify that the pipeline surfaces quality issues as flags, not hard failures.
  The sample OBJ meshes may or may not be watertight — both outcomes are valid.
"""

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

# Resolve sample mesh paths relative to workspace root.
_REPO_ROOT   = Path(__file__).parent.parent.parent
_SAMPLE_DIR  = _REPO_ROOT / "sample objs"
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
_PYTHON      = sys.executable

# Inline script run via subprocess to dodge relative-import limits.
_AUDIT_SCRIPT = textwrap.dedent("""
import sys, json, trimesh
sys.path.insert(0, r'{repo_root}')
from scripts.auditors.geometric_auditor import audit_mesh_quality
mesh = trimesh.load(sys.argv[1], force="mesh")
result = audit_mesh_quality(mesh)
# Convert booleans to int for clean JSON serialisation on Python 3.9
result["non_watertight"]          = bool(result["non_watertight"])
result["disconnected_components"] = bool(result["disconnected_components"])
result["abnormal_face_normals"]   = bool(result["abnormal_face_normals"])
print(json.dumps(result))
""").strip()


def _run_audit(mesh_name: str) -> dict:
    """Run audit_mesh_quality on a named sample OBJ and return result dict."""
    mesh_path = str(_SAMPLE_DIR / mesh_name)
    script = _AUDIT_SCRIPT.format(repo_root=str(_REPO_ROOT))
    result = subprocess.run(
        [_PYTHON, "-c", script, mesh_path],
        capture_output=True, text=True,
        cwd=str(_SCRIPTS_DIR),
    )
    assert result.returncode == 0, (
        f"audit subprocess failed for {mesh_name}:\n{result.stderr}"
    )
    return json.loads(result.stdout.strip())


# ── Output schema tests ───────────────────────────────────────────────────────

class TestAuditMeshQualitySchema:
    """Verify the return dict always has the required keys and types."""

    @pytest.fixture(scope="class")
    def result(self):
        return _run_audit("A-pose.obj")

    def test_returns_all_required_keys(self, result):
        expected = {
            "non_watertight", "disconnected_components", "component_count",
            "abnormal_face_normals", "abnormal_normal_ratio",
            "open_edge_count", "overall_mesh_quality", "flags",
        }
        assert expected.issubset(result.keys())

    def test_non_watertight_is_bool(self, result):
        assert isinstance(result["non_watertight"], bool)

    def test_disconnected_components_is_bool(self, result):
        assert isinstance(result["disconnected_components"], bool)

    def test_component_count_at_least_one(self, result):
        assert result["component_count"] >= 1

    def test_abnormal_normal_ratio_in_range(self, result):
        assert 0.0 <= result["abnormal_normal_ratio"] <= 1.0

    def test_overall_verdict_is_valid(self, result):
        assert result["overall_mesh_quality"] in {"PASS", "WARN"}

    def test_flags_is_list(self, result):
        assert isinstance(result["flags"], list)

    def test_flags_only_known_values(self, result):
        known = {"non_watertight", "disconnected_components", "abnormal_face_normals"}
        for f in result["flags"]:
            assert f in known


# ── Consistency tests ─────────────────────────────────────────────────────────

class TestAuditMeshQualityConsistency:
    """Verify flag/verdict consistency rules."""

    @pytest.fixture(scope="class")
    def result(self):
        return _run_audit("A-pose.obj")

    def test_warn_iff_flags_present(self, result):
        if result["flags"]:
            assert result["overall_mesh_quality"] == "WARN"
        else:
            assert result["overall_mesh_quality"] == "PASS"

    def test_non_watertight_flag_in_list_if_true(self, result):
        if result["non_watertight"]:
            assert "non_watertight" in result["flags"]
        else:
            assert "non_watertight" not in result["flags"]

    def test_disconnected_count_matches_flag(self, result):
        if result["disconnected_components"]:
            assert result["component_count"] > 1

    def test_abnormal_normals_flag_matches_ratio(self, result):
        if result["abnormal_face_normals"]:
            assert result["abnormal_normal_ratio"] > 0.10
        else:
            assert result["abnormal_normal_ratio"] <= 0.10


# ── Sample mesh runs (does not raise) ────────────────────────────────────────

class TestAuditMeshQualityDoesNotRaise:
    """Confirm audit runs cleanly on all provided sample OBJs."""

    @pytest.mark.parametrize("mesh_name", [
        "A-pose.obj",
        "FitWomanHOH.obj",
        "AthleticWomanHOH.obj",
        "T-pose.obj",
    ])
    def test_audit_runs_on_sample_obj(self, mesh_name):
        # Even T-pose (unsupported for intake) must not raise during mesh audit.
        result = _run_audit(mesh_name)
        assert result["overall_mesh_quality"] in {"PASS", "WARN"}

