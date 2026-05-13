# AURA â€” Scan-to-Manufacture Bra Blueprint Pipeline

**Status:** MVP Phase 1, Sprint 7 in progress  
**Last Updated:** May 13, 2026  
**Lead:** Data Science Team  
**Visibility:** Internal (Team + Manufacturing Partner)

---

## What This Is

Aura takes a raw 3D body scan (OBJ file) and produces a precision bra manufacturing blueprint with no manual measurements.  The pipeline runs fully automatically from a single command.

**Current coverage:** 55 / 100 fit system features computed from geometry alone.

---

## Quick Start â€” Generate an End-to-End Pack

**Prerequisites:** Conda environment, Python 3.9+, packages in `requirements.txt`.

```powershell
# From the project root:
cd "c:\Users\bassey\Documents\first genesis projects\aura"
$env:PYTHONIOENCODING = "utf-8"
python scripts/tooling/gen_end_to_end_packs.py 2>&1 | Tee-Object -FilePath "scripts/outputs/run.log"
```

This processes all 4 test meshes in `sample objs/` and writes output packs to `scripts/outputs/end_to_end_implementation_test/`.

To target a different output folder, edit `OUT_ROOT` at the top of `gen_end_to_end_packs.py`:
```python
OUT_ROOT = _SCRIPTS / "outputs" / "end_to_end_implementation_test_phase2"
```

**To detect landmarks only (single mesh):**
```powershell
python scripts/tooling/detect_landmarks.py --mesh "sample objs/T-pose.obj"
python scripts/tooling/detect_landmarks.py --all    # all meshes in sample objs/
```

---

## Repository Structure

```
aura/
â”œâ”€â”€ README.md                            â€” this file
â”œâ”€â”€ sample objs/                         â€” 4 test meshes (T-pose, A-pose, FitWomanHOH, AthleticWomanHOH)
â”‚
â”œâ”€â”€ scripts/
â”‚   â”œâ”€â”€ tooling/
â”‚   â”‚   â”œâ”€â”€ gen_end_to_end_packs.py      â€” MAIN ENTRY POINT: runs full pipeline for all meshes
â”‚   â”‚   â”œâ”€â”€ detect_landmarks.py          â€” landmark detector (standalone use)
â”‚   â”‚   â””â”€â”€ ...                          â€” export helpers, visualisation tools
â”‚   â”‚
â”‚   â”œâ”€â”€ gates/
â”‚   â”‚   â”œâ”€â”€ base_gate.py                 â€” BaseGate abstract class
â”‚   â”‚   â”œâ”€â”€ gate1_apex.py                â€” Gate 1: upper pole apex + breast projection
â”‚   â”‚   â”œâ”€â”€ gate2_imf_arc.py             â€” Gate 2: IMF arc length + curvature radius
â”‚   â”‚   â”œâ”€â”€ gate3_circumference.py       â€” Gate 3: circumference slicer + Shoelace area + waist
â”‚   â”‚   â””â”€â”€ gate4_shoulder.py            â€” Gate 4: shoulder/strap anchor geometry
â”‚   â”‚
â”‚   â”œâ”€â”€ extractors/                      â€” low-level geometry extractors (used by gates)
â”‚   â”œâ”€â”€ adapters/                        â€” comfort spec builder (cs_* fields)
â”‚   â”œâ”€â”€ services/
â”‚   â”‚   â””â”€â”€ fit_graph_service.py         â€” GateExecutor: runs all gates, aggregates output
â”‚   â”œâ”€â”€ validators/
â”‚   â”‚   â””â”€â”€ landmark_validator.py        â€” plausibility checks on detected landmarks
â”‚   â”œâ”€â”€ models/                          â€” MeasurementResult, DiagnosticContract dataclasses
â”‚   â””â”€â”€ outputs/                         â€” all generated output files (gitignored by default)
â”‚
â”œâ”€â”€ my docs/copilot/                     â€” project manifolds and session notes (canonical docs)
â””â”€â”€ aura drive documents/                â€” source xlsx and reference data
```

---

## Pipeline Architecture

Each scan goes through 4 stages:

```
OBJ mesh
  â”‚
  â–¼
[1] detect_landmarks.py
      â†’ 13 named points (suprasternal notch, IMF L/R/mid, nipple L/R/mid,
         UPA L/R, MAL L/R, shoulder L/R)
      â†’ 16 derived measurements (sn_to_imf_mm, projection_depth, fullness_ratio, ...)
  â”‚
  â–¼
[2] landmark_validator.py
      â†’ plausibility checks (anatomical ratio bounds, symmetry guards)
      â†’ verdict: PASS / SOFT_FLAG / HARD_REJECT
  â”‚
  â–¼
[3] fit_graph_service.py  (GateExecutor)
      â†’ Gate 1  â€” apex + projection depth
      â†’ Gate 2  â€” IMF arc + curvature radius
      â†’ Gate 3  â€” underbust/bust circumference, Shoelace area, waist, AP depth
      â†’ Gate 4  â€” shoulder/strap angles
      â†’ aggregated fit_graph.json with all gate measurements + diagnostics
  â”‚
  â–¼
[4] adapter_base.py / adapter_generic.py
      â†’ builds comfort spec (cs_* canonical fields)
      â†’ writes 8 output files per scan (see below)
```

---

## Output Files Per Scan

Each scan folder under the output root contains:

| File | Contents |
|------|----------|
| `<scan>_landmarks.json` | 13 detected landmark points [X,Y,Z] in metres |
| `<scan>_landmark_measurements.json` | 16 derived inter-landmark measurements in mm |
| `<scan>_validation.json` | landmark plausibility verdict + rule details |
| `<scan>_fit_graph.json` | all gate outputs + diagnostics (PASS/FALLBACK/FAIL per gate) |
| `<scan>_comfort_spec.json` | canonical `cs_*` comfort spec dict |
| `<scan>_comfort_spec.xlsx` | Excel tech pack (GREEN = live, YELLOW = deferred) |
| `<scan>_comfort_spec.pdf` | PDF version of tech pack |
| `<scan>_100pt_fit_system.xlsx` | 100-pt fit system sheet with computed values in column H |

Root-level files in each output folder:
- `_pack_index.json` â€” summary index across all 4 scans
- `LANDMARK_REFERENCE.txt` â€” landmark algorithm reference (how each point was detected)
- `manifold_end_to_end_test.txt` â€” technical session manifold
- `manifold_end_to_end_slidedeck.txt` â€” presentation slide deck

---

## Gate Architecture

All gates inherit from `BaseGate` (`scripts/gates/base_gate.py`):
```python
class BaseGate:
    def extract(self, mesh: trimesh.Trimesh, landmarks: dict) -> MeasurementResult: ...
```

`MeasurementResult` wraps a `measurements` dict and a `DiagnosticContract`:
```python
DiagnosticContract(
    status      = "PASS" | "FALLBACK" | "FAIL" | "DEFERRED",
    failure_code = str | None,
    method       = str,
    confidence   = float,   # 0.0 â€“ 1.0
    details      = dict,
)
```

| Gate | Class | Key output fields |
|------|-------|-------------------|
| Gate 1 | `Gate1Apex` | `projection_depth_left/right_mm`, `base_height_left/right_mm` |
| Gate 2 | `Gate2IMFArc` | `imf_arc_left/right_mm`, `imf_curvature_radius_left/right_mm` |
| Gate 3 | `Gate3Circumference` | `underbust_circ_mm`, `bust_circ_mm`, `band_size_inches`, `rib_cage_width_mm`, `rib_cage_ap_depth_mm`, `underbust_area_mm2`, `waist_circ_mm`, `waist_y_mm` |
| Gate 4 | `Gate4Shoulder` | `strap_angle_left/right_deg` |

---

## 100-Point Fit System Coverage

The `100pt_fit_system.xlsx` maps all 100 fit features.  Column H shows the computed value (GREEN) or blocker reason (YELLOW/RED).

| Output Folder | GREEN | Notes |
|---------------|-------|-------|
| `end_to_end_implementation_test/` | 9 / 100 | Gates 1+2+4 baseline |
| `end_to_end_implementation_test_gate3/` | 30 / 100 | + Gate 3 + AP depth |
| `end_to_end_implementation_test_gate3_v2/` | 39 / 100 | + 9 IDs from audit |
| `end_to_end_implementation_test_phase2/` | 55 / 100 | + Shoelace, waist, IMF curvature |

**Next sprint targets (Sprint 7):**
- IDs 17/18 â€” breast root boundary detection (+6 cascade IDs)
- IDs 81â€“86 â€” Gate 4 strap angles (cup-top attachment point required)
- IDs 30/31 â€” geodesic SNâ†’nipple path
- IDs 73/74 â€” IMF surface mean curvature

**Phase 2 ceiling (~59 total):** features blocked on volumetric data, clinical context, or biomechanical models not recoverable from surface mesh geometry alone.

---

## Coordinate System

- **Y-up:** Y increases toward the head.  Y=0 is the mesh's lowest point (feet).
- **Z anterior:** Z positive points toward the viewer (anterior / front of body).
- **X lateral:** X negative = body's left side.  X=0 is the body midline by construction (mesh is centred during body frame normalisation).
- **Units:** metres in all JSON files.  Multiply Ã— 1000 for mm.

---

## Key Commands Reference

```powershell
# Full pipeline â€” all 4 meshes â†’ baseline folder
$env:PYTHONIOENCODING="utf-8"
python scripts/tooling/gen_end_to_end_packs.py 2>&1 | Tee-Object "scripts/outputs/run.log"

# Landmark detection only â€” single mesh
python scripts/tooling/detect_landmarks.py --mesh "sample objs/T-pose.obj"

# Landmark detection â€” all sample meshes
python scripts/tooling/detect_landmarks.py --all

# Clear Python cache before running (if you see stale import errors)
Get-ChildItem -Path "scripts" -Recurse -Filter "*.pyc" | Remove-Item -Force
Get-ChildItem -Path "scripts" -Recurse -Filter "__pycache__" -Directory | Remove-Item -Recurse -Force

# Count GREEN rows in a 100pt xlsx
python -c "import openpyxl; wb=openpyxl.load_workbook('scripts/outputs/end_to_end_implementation_test_phase2/T-pose/T-pose_100pt_fit_system.xlsx'); ws=wb.active; print(sum(1 for r in range(2,102) if ws.cell(r,8).fill.fgColor.rgb=='00C6EFCE'), '/ 100 GREEN')"
```

---

## Documentation

Project documentation uses the Three-Manifold System, stored in `my docs/copilot/`:

| File | Audience | Contents |
|------|----------|----------|
| `manifold1_informal.txt` | Project leads, stakeholders | Plain-language project story, status, risks |
| `manifold2_formal.txt` | Engineering, QA | Pipeline architecture, class contracts, data flow |
| `manifold2_technical.txt` | Engineers implementing/debugging | Runbook, procedures, known edge cases |
| `manifold3_decisions.txt` | All | Key design decisions and rationale |
| `manifold3_todo.txt` | Team | Active todo list and sprint backlog |
| `manifold5_code_index.txt` | Engineers | File-by-file code index |
| `manifold6_qa.txt` | QA | Known issues, test cases, validation status |
| `manifold7_fitgraph_spec.txt` | Engineers | FitGraph data contract specification |

Session-specific end-to-end test manifolds live in each output folder as `manifold_end_to_end_test.txt` and `manifold_end_to_end_slidedeck.txt`.
