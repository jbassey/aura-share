# AURA - Project Overview and Operator Runbook

Status: Active Sprint 0 development. Landmark detection algorithm improved (96.8% error reduction on SN detector). Full end-to-end pipeline validated on Sarah Tester mesh. Ready for Track B data pipeline generation.

## What This Project Does
Aura converts 3D body data into fit intelligence and manufacturing-ready bra specification artifacts.

Primary outputs:
1. **Landmark detection & validation artifacts** — 13-point anatomical landmarks with generalized detector (proportion-based, works across body types)
2. **Fit Graph JSON** — Gate-based geometry extraction (Gates 1-4: apex, IMF arc, circumference, shoulder)
3. **Comfort Spec outputs** — JSON, CSV, PDF, XLSX manufacturing-ready tech packs
4. **100-point coverage workbook** — QA analysis and planning tool
5. **Landmark visualization** — 2D orthogonal plots (frontal + side views for all 13 landmarks)

Data reality today:
1. FitMatch inputs expected: OBJ mesh plus 3D measurements
2. Landmark support from FitMatch may be partial/limited
3. FitMatch pose direction is A-pose (with or without hands on hips), not T-pose
4. Aura main CLI now auto-detects landmarks from mesh when no landmark payload is supplied

Implication:
1. Pipeline is fully viable
2. Precision burden is shared between upstream partner data and Aura mesh-derived logic
3. Hybrid fallback path is implemented for OBJ plus measurement-only scenarios

## Audience Guide
Use this README as both overview and runbook.

If you are a new executive/stakeholder, read in this order:
1. What This Project Does
2. System Architecture
3. Current Constraints and Decisions
4. Important Reference Docs

If you are an engineer/operator, read in this order:
1. Quick Start
2. Run Routes
3. Output Contracts
4. Troubleshooting

## Onboarding in 15 Minutes
1. Read `What This Project Does`, `System Architecture`, and `Current Constraints and Decisions`.
2. Run one full batch command to generate baseline artifacts:
   `python scripts/tooling/gen_end_to_end_packs.py`
3. Inspect the Sarah Tester example output (validation test case for generalized detector):
   `scripts/outputs/end_to_end_implementation_test/Sarah_Tester_Jun12/` (8 files including comfort spec XLSX, PDF, 100-point workbook)
4. Open one generated `*_fit_graph.json` and inspect `quality.gate_diagnostics`.
5. Review landmark detection quality:
   `my docs/copilot/2026-07-16/SARAH_TESTER_END_TO_END_SUMMARY_2026-07-16.md` (measurement breakdown + QA verdict)
6. Review the landmark detector improvements (2026-07-09):
   `my docs/copilot/2026-07-09/ITERATIVE_MODEL_REFINEMENT_STRATEGY_2026-07-09.md` (5-phase validation framework for 10+ ground truths)
7. If you are shipping/partner-facing, read:
   [my docs/copilot/fitmatch_measurements_vs_landmarks_executive_note_2026-06-12.txt](my%20docs/copilot/fitmatch_measurements_vs_landmarks_executive_note_2026-06-12.txt)

## System Architecture
Core flow:
1. Landmark detection from mesh
2. Landmark plausibility validation
3. Gate-based measurement extraction
4. Fit Graph payload assembly
5. Comfort Spec translation/export

Primary modules:
1. **Landmark detection** (generalized, 2026-07-09+): [scripts/tooling/detect_landmarks.py](scripts/tooling/detect_landmarks.py) — Proportion-based body frame with anatomical heuristics (highest-Y for SN, max-Z for nipples, angular-std for IMF)
2. Landmark validation: [scripts/validators/landmark_validator.py](scripts/validators/landmark_validator.py)
3. Orchestration: [scripts/services/fit_graph_service.py](scripts/services/fit_graph_service.py)
4. Gate registry/execution: [scripts/services/gate_executor.py](scripts/services/gate_executor.py)
5. Gates:
   - [scripts/gates/gate1_apex.py](scripts/gates/gate1_apex.py)
   - [scripts/gates/gate2_imf_arc.py](scripts/gates/gate2_imf_arc.py)
   - [scripts/gates/gate3_circumference.py](scripts/gates/gate3_circumference.py)
   - [scripts/gates/gate4_shoulder.py](scripts/gates/gate4_shoulder.py)
6. Payload schema: [scripts/models/payload.py](scripts/models/payload.py)
7. Comfort Spec conversion/export:
   - [scripts/adapters/adapter_base.py](scripts/adapters/adapter_base.py)
   - [scripts/adapters/adapter_generic.py](scripts/adapters/adapter_generic.py)
   - [scripts/tooling/export_comfort_spec.py](scripts/tooling/export_comfort_spec.py)

## Quick Start
From repo root:

```powershell
cd "c:\Users\bassey\Documents\first genesis projects\aura"
$env:PYTHONIOENCODING = "utf-8"
```

Recommended first run (full batch route):

```powershell
python scripts/tooling/gen_end_to_end_packs.py 2>&1 | Tee-Object -FilePath "scripts/outputs/run.log"
```

## Run Routes

### Route A: Full End-to-End Batch Packs
Entry: [scripts/tooling/gen_end_to_end_packs.py](scripts/tooling/gen_end_to_end_packs.py)

When to use:
1. You need complete packs for all sample meshes.
2. You need landmark, fit-graph, comfort-spec, and 100-point artifacts in one run.

Command:
```powershell
python scripts/tooling/gen_end_to_end_packs.py 2>&1 | Tee-Object -FilePath "scripts/outputs/run.log"
```

Notes:
1. Most complete route for project-level validation.
2. Uses sample meshes in `sample objs` plus Sarah Tester test case.
3. Output root is controlled by `OUT_ROOT` in script.
4. Example output (Sarah Tester): `scripts/outputs/end_to_end_implementation_test/Sarah_Tester_Jun12/` (QA Verdict: PASS, 31/33 fit graph fields live, 18/22 comfort spec fields).
5. The 100-point workbook artifact requires `aura drive documents/OneDrive_2026-04-18/Aura MVP Phase 1 Project Delivery/Aura 100 Point Fit System_Work In Progress_v6 colored.xlsx`.
6. Route A is an exploratory pack generator: it writes diagnostic artifacts even when landmark validation flags a scan. Route B is the stricter production-style intake path and blocks auto-detected `HARD_REJECT` landmark sets before fit graph generation.

### Route B: Single Mesh Fit Graph CLI
Entry: [scripts/app.py](scripts/app.py)

When to use:
1. Fast per-mesh iteration.
2. Targeted debugging.
3. Hybrid merge with FitMatch measurements.
4. Production-style landmark auto-detection when no landmarks JSON is passed.

Commands:

Demo landmarks:
```powershell
python scripts/app.py --mesh "sample objs/FitWomanHOH.obj" --demo --verbose
```

Automatic landmark detection from mesh:
```powershell
python scripts/app.py --mesh "sample objs/tester/Sarah Tester Jun12 (1).obj" --fitmatch-measurements "scripts/outputs/runtime_auto_landmark_smoke_2026-07-06.json" --pose hands-on-hips --verbose
```

External landmarks JSON:
```powershell
python scripts/app.py --mesh "sample objs/FitWomanHOH.obj" --landmarks "scripts/outputs/landmarks/FitWomanHOH_landmarks.json" --verbose
```

Hybrid fallback (OBJ plus FitMatch measurements):
```powershell
python scripts/app.py --mesh "sample objs/tester/Sarah Tester Jun12 (1).obj" --fitmatch-measurements "scripts/outputs/runtime_auto_landmark_smoke_2026-07-06.json" --pose hands-on-hips --output "scripts/outputs/fit_graph/Sarah Tester Jun12 (1)_fit_graph.json" --verbose
```

Current route behavior:
1. Registers Gate 1, Gate 2, Gate 3, and Gate 4.
2. If `--landmarks` is omitted and `--demo` is not used, the CLI auto-detects landmarks from the mesh.
3. Auto-detected landmarks are validated and saved to `scripts/outputs/landmarks/<scan>_landmarks.json` before gate execution.
4. `HARD_REJECT` auto-detected landmark sets are blocked at intake.

### Route C: Landmark Detection Only
Entry: [scripts/tooling/detect_landmarks.py](scripts/tooling/detect_landmarks.py)

When to use:
1. Isolate landmark quality from downstream gates.
2. Compare pose behavior.

Commands:
```powershell
python scripts/tooling/detect_landmarks.py --mesh "sample objs/A-pose.obj"
python scripts/tooling/detect_landmarks.py --all
```

Output default:
1. `scripts/outputs/landmarks`

### Route D: Comfort Spec Export from Existing Fit Graph
Entry: [scripts/tooling/export_comfort_spec.py](scripts/tooling/export_comfort_spec.py)

When to use:
1. Fit Graph already generated.
2. Need CSV/PDF output for sharing/review.

Command:
```powershell
python scripts/tooling/export_comfort_spec.py --payload "scripts/outputs/fit_graph/FitWomanHOH_fit_graph.json" --adapter generic --out-dir "my docs/pdf exports" --formats csv pdf
```

### Route E: Legacy Fit Graph Entry
Entry: [scripts/fit_graph.py](scripts/fit_graph.py)

Note:
1. Kept for compatibility.
2. Prefer [scripts/app.py](scripts/app.py) for new CLI usage.

## Hybrid Fallback Mode (Implemented 2026-06-13)
Use when FitMatch can provide OBJ plus measurements but landmarks are incomplete.

Current behavior:
1. The preferred runtime path is now OBJ plus FitMatch measurements with Aura landmark auto-detection.
2. External landmark JSON remains supported when a reviewed landmark payload already exists.

Implementation files:
1. [scripts/models/payload.py](scripts/models/payload.py)
2. [scripts/services/fit_graph_service.py](scripts/services/fit_graph_service.py)
3. [scripts/app.py](scripts/app.py)

Output additions:
1. `measurements` merged from Aura and FitMatch sources
2. `field_provenance` with values:
   - `aura_mesh_derived`
   - `fitmatch_measurement`
   - `hybrid`
   - `deferred`
3. Auto-detected landmark artifact saved to `scripts/outputs/landmarks`

Merge rules:
1. Keep Aura value when both Aura and FitMatch provide non-null values.
2. Fill null Aura values from FitMatch mapping.
3. Ignore unknown FitMatch keys.

Process document:
1. [my docs/copilot/fitmatch_fallback_process_2026-06-13.txt](my%20docs/copilot/fitmatch_fallback_process_2026-06-13.txt)

Sample measurement payload:
1. [my docs/copilot/fitmatch_measurements_sample_2026-06-13.json](my%20docs/copilot/fitmatch_measurements_sample_2026-06-13.json)

## Output Artifacts
Depending on route, outputs include:
1. `<scan>_landmarks.json`
2. `<scan>_landmark_measurements.json`
3. `<scan>_validation.json`
4. `<scan>_fit_graph.json`
5. `<scan>_comfort_spec.json`
6. `<scan>_comfort_spec.xlsx`
7. `<scan>_comfort_spec.pdf`
8. `<scan>_100pt_fit_system.xlsx`
9. `_pack_index.json`

## Coordinate System and Units
1. Y-up
2. X lateral
3. Z anterior
4. Mesh coordinates in metres
5. Most pipeline outputs in millimetres

## Current Constraints and Decisions
1. FitMatch posture direction is A-pose or hands-on-hips, not T-pose.
2. Full bra-specific landmark availability from FitMatch remains uncertain.
3. Aura must continue to support mesh-derived landmark and geometry extraction.
4. Hybrid mode allows incremental value even without complete upstream landmark data.

## Troubleshooting and Ops

Clear Python cache (if stale import behavior appears):
```powershell
Get-ChildItem -Path "scripts" -Recurse -Filter "*.pyc" | Remove-Item -Force
Get-ChildItem -Path "scripts" -Recurse -Filter "__pycache__" -Directory | Remove-Item -Recurse -Force
```

Count GREEN rows in a generated 100-point workbook:
```powershell
python -c "import openpyxl; wb=openpyxl.load_workbook(r'scripts\outputs\end_to_end_implementation_test_phase2_sprint8\T-pose\T-pose_100pt_fit_system.xlsx'); ws=wb.active; print(sum(1 for r in range(2,102) if ws.cell(r,8).fill.fgColor.rgb=='00C6EFCE'), '/ 100 GREEN')"
```

If Route B does not show expected circumference fields:
1. Confirm whether Gate 3 is registered in [scripts/app.py](scripts/app.py).
2. Use Route A for complete pack generation including Gate 3 path.

## Repository Core Layout
```text
aura/
  README.md
  sample objs/
  scripts/
    app.py
    fit_graph.py
    adapters/
    auditors/
    extractors/
    gates/
    models/
    services/
    tooling/
    utils/
    validators/
    outputs/
  my docs/
    copilot/
```

## Important Reference Docs

### Recent Work (2026-07-09 to 2026-07-16)
1. **Landmark Detector Improvements (2026-07-09)**:
   - [my docs/copilot/2026-07-09/SN_CALIBRATION_RESULTS.md](my%20docs/copilot/2026-07-09/SN_CALIBRATION_RESULTS.md) — SN detection: 115mm error → 3.7mm (96.8% improvement)
   - [my docs/copilot/2026-07-09/ITERATIVE_MODEL_REFINEMENT_STRATEGY_2026-07-09.md](my%20docs/copilot/2026-07-09/ITERATIVE_MODEL_REFINEMENT_STRATEGY_2026-07-09.md) — 5-phase framework for validation with 10+ ground truths
   - [my docs/copilot/2026-07-09/SESSION_HANDOFF_2026-07-09.txt](my%20docs/copilot/2026-07-09/SESSION_HANDOFF_2026-07-09.txt) — Detailed calibration and generalization work

2. **Sarah Tester End-to-End Validation (2026-07-16)**:
   - [my docs/copilot/2026-07-16/SARAH_TESTER_END_TO_END_SUMMARY_2026-07-16.md](my%20docs/copilot/2026-07-16/SARAH_TESTER_END_TO_END_SUMMARY_2026-07-16.md) — Complete measurement breakdown, QA verdict PASS
   - [my docs/copilot/2026-07-16/SESSION_HANDOFF_2026-07-16.txt](my%20docs/copilot/2026-07-16/SESSION_HANDOFF_2026-07-16.txt) — Session notes and next steps

### Prior Documentation (FitMatch Integration)
1. Executive posture update:
   - [my docs/copilot/fitmatch_measurements_vs_landmarks_executive_note_2026-06-12.txt](my%20docs/copilot/fitmatch_measurements_vs_landmarks_executive_note_2026-06-12.txt)
2. Landmark request list for FitMatch:
   - [my docs/copilot/fitmatch_requested_landmarks_2026-06-12.txt](my%20docs/copilot/fitmatch_requested_landmarks_2026-06-12.txt)
3. Dated fallback process doc:
   - [my docs/copilot/fitmatch_fallback_process_2026-06-13.txt](my%20docs/copilot/fitmatch_fallback_process_2026-06-13.txt)

