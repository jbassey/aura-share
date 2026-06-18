"""
Tests: End-to-End Demo Mode Regression
========================================
Date: June 18, 2026
Target: scripts/app.py (via subprocess CLI), scripts/services/fit_graph_service.py

Purpose:
  Ensure the full pipeline still runs correctly after Block 1-5 changes.
  Uses --demo flag which bypasses FitMatch intake requirements, so these
  tests validate gate execution and payload output without needing real
  FitMatch scan data.

Coverage:
  - Demo mode runs end-to-end on supported-pose sample OBJs.
  - Output JSON contains required top-level keys.
  - Output includes "field_classification" section (Block 2 regression).
  - Gate diagnostics are present in output quality section.
  - Gate3Circumference is now registered (was missing pre-Block 1).
  - Unsupported poses are rejected with correct exit code and reason code.
  - Missing mesh path is rejected with correct exit code.
  - T-pose mesh name causes UNSUPPORTED_POSE rejection.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

# Resolve paths relative to workspace root.
_REPO_ROOT   = Path(__file__).parent.parent.parent
_SAMPLE_DIR  = _REPO_ROOT / "sample objs"
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
_PYTHON      = sys.executable


def _run_app(*args, cwd=None) -> subprocess.CompletedProcess:
    """Helper to run app.py with given args and return the CompletedProcess."""
    cmd = [_PYTHON, str(_SCRIPTS_DIR / "app.py"), *args]
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        cwd=cwd or str(_SCRIPTS_DIR),
    )


def _run_demo(mesh_path: str, output_path: str, extra_args=None) -> subprocess.CompletedProcess:
    """Run app.py in demo mode for a given mesh, writing output to output_path."""
    args = [
        "--mesh", mesh_path,
        "--demo",
        "--output", output_path,
    ]
    if extra_args:
        args.extend(extra_args)
    return _run_app(*args, cwd=str(_SCRIPTS_DIR))


# ── Demo mode regression: HOH mesh ───────────────────────────────────────────

class TestDemoModeHOH:
    """Full pipeline regression on FitWomanHOH (hands-on-hips)."""

    @pytest.fixture(scope="class")
    def hoh_output(self, tmp_path_factory):
        """Run demo pipeline on FitWomanHOH and return parsed output JSON."""
        tmp = tmp_path_factory.mktemp("hoh")
        out_path = str(tmp / "hoh_fit_graph.json")
        mesh_path = str(_SAMPLE_DIR / "FitWomanHOH.obj")
        result = _run_demo(mesh_path, out_path)
        assert result.returncode == 0, (
            f"Pipeline failed:\nSTDOUT:{result.stdout}\nSTDERR:{result.stderr}"
        )
        with open(out_path) as f:
            return json.load(f)

    def test_output_has_version(self, hoh_output):
        assert "version" in hoh_output

    def test_output_has_mesh_filename(self, hoh_output):
        assert "mesh_filename" in hoh_output
        assert "FitWomanHOH" in hoh_output["mesh_filename"]

    def test_output_has_measurements(self, hoh_output):
        assert "measurements" in hoh_output
        assert isinstance(hoh_output["measurements"], dict)

    def test_output_has_quality(self, hoh_output):
        assert "quality" in hoh_output
        assert "overall_verdict" in hoh_output["quality"]

    def test_output_has_field_classification(self, hoh_output):
        # Block 2 regression: field_classification must be present.
        assert "field_classification" in hoh_output

    def test_field_classification_has_expected_buckets(self, hoh_output):
        fc = hoh_output["field_classification"]
        assert "standard" in fc
        assert "personalized" in fc
        assert "unclassified" in fc

    def test_gate3_circumference_in_diagnostics(self, hoh_output):
        # Block 1 regression: Gate3 was not registered before; must be present now.
        diagnostics = hoh_output["quality"].get("gate_diagnostics", {})
        assert "gate3_circumference" in diagnostics, (
            "Gate3Circumference is missing from gate_diagnostics — "
            "check that it is registered in app.py"
        )

    def test_gate1_in_diagnostics(self, hoh_output):
        diagnostics = hoh_output["quality"].get("gate_diagnostics", {})
        assert "gate1_apex" in diagnostics

    def test_gate2_in_diagnostics(self, hoh_output):
        diagnostics = hoh_output["quality"].get("gate_diagnostics", {})
        assert "gate2_imf_arc" in diagnostics

    def test_overall_verdict_is_valid(self, hoh_output):
        verdict = hoh_output["quality"]["overall_verdict"]
        assert verdict in {"PASS", "WARN", "FAIL"}

    def test_field_provenance_present(self, hoh_output):
        assert "field_provenance" in hoh_output


# ── Demo mode regression: A-pose mesh ────────────────────────────────────────

class TestDemoModeApose:
    """Full pipeline regression on A-pose mesh."""

    @pytest.fixture(scope="class")
    def apose_output(self, tmp_path_factory):
        tmp = tmp_path_factory.mktemp("apose")
        out_path = str(tmp / "apose_fit_graph.json")
        mesh_path = str(_SAMPLE_DIR / "A-pose.obj")
        result = _run_demo(mesh_path, out_path)
        assert result.returncode == 0, (
            f"Pipeline failed:\nSTDOUT:{result.stdout}\nSTDERR:{result.stderr}"
        )
        with open(out_path) as f:
            return json.load(f)

    def test_pipeline_completes(self, apose_output):
        assert "version" in apose_output

    def test_gate3_registered(self, apose_output):
        diag = apose_output["quality"].get("gate_diagnostics", {})
        assert "gate3_circumference" in diag

    def test_field_classification_in_output(self, apose_output):
        assert "field_classification" in apose_output


# ── Intake rejection: unsupported pose ───────────────────────────────────────

class TestIntakeRejectionPose:
    """Verify unsupported poses are rejected with correct exit code and reason."""

    def test_t_pose_rejected_via_pose_arg(self):
        # Explicit unsupported pose must exit with code 2.
        mesh = str(_SAMPLE_DIR / "A-pose.obj")
        result = _run_app(
            "--mesh", mesh,
            "--demo",
            "--pose", "t-pose",
        )
        assert result.returncode == 2, (
            f"Expected exit 2, got {result.returncode}. STDERR: {result.stderr}"
        )

    def test_t_pose_filename_rejected(self):
        # T-pose mesh name causes UNSUPPORTED_POSE rejection even in demo mode.
        mesh = str(_SAMPLE_DIR / "T-pose.obj")
        result = _run_app("--mesh", mesh, "--demo")
        assert result.returncode == 2
        assert "UNSUPPORTED_POSE" in result.stderr

    def test_unsupported_pose_reason_code_in_stderr(self):
        mesh = str(_SAMPLE_DIR / "A-pose.obj")
        result = _run_app("--mesh", mesh, "--demo", "--pose", "yoga-pose")
        assert "UNSUPPORTED_POSE" in result.stderr

    def test_yoga_pose_rejected(self):
        mesh = str(_SAMPLE_DIR / "A-pose.obj")
        result = _run_app("--mesh", mesh, "--demo", "--pose", "yoga-pose")
        assert result.returncode == 2


# ── Intake rejection: missing mesh ────────────────────────────────────────────

class TestIntakeRejectionMesh:
    """Verify missing mesh file is rejected at intake."""

    def test_nonexistent_mesh_exits_with_code_2(self):
        result = _run_app(
            "--mesh", "nonexistent_scan.obj",
            "--demo",
            "--pose", "a-pose",
        )
        assert result.returncode == 2

    def test_missing_mesh_reason_code_in_stderr(self):
        result = _run_app(
            "--mesh", "nonexistent_scan.obj",
            "--demo",
            "--pose", "a-pose",
        )
        assert "MISSING_MESH" in result.stderr


# ── Non-demo without measurement payload ─────────────────────────────────────

class TestIntakeRejectionNoPayload:
    """Verify non-demo runs without --fitmatch-measurements are rejected."""

    def test_no_fitmatch_arg_exits_with_code_2(self):
        # Non-demo, no --fitmatch-measurements → MISSING_MEASUREMENT_PAYLOAD.
        mesh = str(_SAMPLE_DIR / "A-pose.obj")
        result = _run_app("--mesh", mesh, "--pose", "a-pose")
        assert result.returncode == 2

    def test_reason_code_in_stderr(self):
        mesh = str(_SAMPLE_DIR / "A-pose.obj")
        result = _run_app("--mesh", mesh, "--pose", "a-pose")
        assert "MISSING_MEASUREMENT_PAYLOAD" in result.stderr


# ── Gate3 underbust regression ────────────────────────────────────────────────

class TestGate3UnderbustRegression:
    """Verify underbust field is present in Gate3 output after Block 1 fix."""

    @pytest.fixture(scope="class")
    def hoh_measurements(self, tmp_path_factory):
        """Get the measurements section from a HOH demo run."""
        tmp = tmp_path_factory.mktemp("gate3")
        out_path = str(tmp / "gate3_test.json")
        mesh_path = str(_SAMPLE_DIR / "FitWomanHOH.obj")
        result = _run_demo(mesh_path, out_path)
        assert result.returncode == 0
        with open(out_path) as f:
            return json.load(f)["measurements"]

    def test_underbust_circ_mm_in_measurements(self, hoh_measurements):
        # Gate3 should compute underbust from mesh; field must be present.
        assert "underbust_circ_mm" in hoh_measurements

    def test_bust_circ_mm_in_measurements(self, hoh_measurements):
        assert "bust_circ_mm" in hoh_measurements

    def test_underbust_value_positive(self, hoh_measurements):
        value = hoh_measurements.get("underbust_circ_mm")
        if value is not None:
            # When mesh geometry is available, expect a plausible value in mm.
            assert value > 0
