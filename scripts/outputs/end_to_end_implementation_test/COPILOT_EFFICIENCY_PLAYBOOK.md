# GitHub Copilot Efficiency Playbook (Aura)

Date: 2026-06-01
Scope: day-to-day Aura engineering with cost-aware Copilot usage under new pricing

## 1) Default Aura Workflow (highest efficiency)

Use this sequence for most tasks:

1. Define one objective only (bug, feature, refactor, or docs).
2. Pin exact scope (file list or one folder only).
3. Ask for minimal patch first (no long explanation).
4. Run one validation command.
5. Do one fix pass only if validation fails.
6. Stop when acceptance criteria are met.

Why this works:
- Fewer prompt rounds
- Lower token spend from tighter context
- Less rework from broad/unbounded requests

## 2) Model Routing Policy

Use default/lower-cost model for:
- Single-file fixes in `scripts/gates/`, `scripts/extractors/`, `scripts/adapters/`
- Output/report markdown edits
- Small JSON/dataclass contract adjustments
- Straightforward bug fixes with known repro

Use premium model for:
- Cross-gate architecture updates
- Landmark detection or validator logic with unclear root cause
- Data contract migrations touching multiple pipeline stages
- Hard numerical/geometry debugging

Rule of thumb:
- 80 percent: default model
- 20 percent: premium model

Escalation trigger:
- If the default model misses root cause after 2 targeted correction rounds, escalate.

## 3) Prompt Design Checklist (copy/paste)

- Objective:
- In-scope paths (exact):
- Out-of-scope paths:
- Constraints (API stability, no new deps, minimal edits):
- Acceptance criteria:
- Validation command:
- Output format: minimal diff + changed files + 5-line summary

Short prompt frame:

"Implement <objective> in <exact paths>. Out of scope: <paths>. Keep public APIs unchanged unless explicitly requested. Minimal edits only. Run <validation command>. Return only changed files, command result summary, and risk notes."

## 4) Cost-Control Rules (Aura-specific)

1. Never ask for full-repo analysis unless the task truly crosses modules.
2. Keep each thread to one target area: gates, extractors, adapters, tooling, or docs.
3. For docs tasks, scope to one file and one section anchor.
4. Ask for patch-first, explanation-second.
5. Batch related edits into one prompt when they touch the same module.
6. Reuse templates below instead of rewriting instructions.
7. For reviews, cap scope to one PR or one module.
8. For repeated work, request a deterministic script instead of repeated manual edits.

## 5) Aura Prompt Templates

### A) Feature implementation (pipeline)

"Implement <feature> in <paths>.
Constraints: no new dependencies; preserve existing output schema unless stated.
Acceptance criteria:
1) <criterion>
2) <criterion>
3) run: `python scripts/tooling/gen_end_to_end_packs.py` completes.
Return: minimal diff, files changed, and risk notes."

### B) Bug fix (geometry/landmarks)

"Fix <bug> in <paths>.
Repro: <steps/log snippet>.
Constraints: no API changes, minimal edits.
Validate with:
1) `python scripts/tooling/detect_landmarks.py --mesh "sample objs/T-pose.obj"`
2) `python scripts/tooling/gen_end_to_end_packs.py`
Return root cause in 3 bullets and patch summary."

### C) Refactor (behavior-preserving)

"Refactor <component> in <paths> for <goal>.
Keep runtime behavior and output keys identical.
No dependency changes.
Run: `python scripts/tooling/gen_end_to_end_packs.py`.
Return touched files and behavior-preservation checks only."

### D) Output/report update

"Edit only <doc path> section <anchor/header>.
Constraints: minimal markdown diff; keep tone/style consistent.
Return exact sections changed and a short rationale."

### E) Code review (cost-aware)

"Review only <files/PR scope>.
Focus on correctness, regression risk, contract breaks, and missing validation.
Output order:
1) findings by severity
2) open questions
3) minimal fixes
Avoid broad style commentary."

## 6) Validation Commands (copy-ready)

Use one command by default, not a long command list.

```powershell
# Full pipeline smoke test
$env:PYTHONIOENCODING="utf-8"
python scripts/tooling/gen_end_to_end_packs.py 2>&1 | Tee-Object -FilePath "scripts/outputs/run.log"

# Landmark-only quick check
python scripts/tooling/detect_landmarks.py --mesh "sample objs/T-pose.obj"

# Optional cache clean if stale import behavior appears
Get-ChildItem -Path "scripts" -Recurse -Filter "*.pyc" | Remove-Item -Force
Get-ChildItem -Path "scripts" -Recurse -Filter "__pycache__" -Directory | Remove-Item -Recurse -Force
```

## 7) Repo-Specific Usage Notes for Aura

### Prompt scoping by folder

- Gates work: scope to `scripts/gates/` plus one consumer if needed (`scripts/services/fit_graph_service.py`).
- Landmark logic: scope to `scripts/tooling/detect_landmarks.py`, `scripts/validators/landmark_validator.py`, and nearest extractor only.
- Comfort spec/export work: scope to `scripts/adapters/` and `scripts/tooling/` exporter path only.
- Documentation work: scope to one file under `my docs/copilot/`.

### Canonical documentation rule

- Treat `my docs/copilot/` as canonical home for manifold and session-note files.
- Do not recreate duplicate manifold/note files in root-level or output folders unless explicitly required by run artifacts.

### XLSX sync safety rule

- New sprint rows are local-only first in `my docs/..._v2.xlsx` and must remain `[LOCAL ONLY]` until promotion is requested.
- Edits to existing rows (status/dependencies/comments) must be synchronized to both local and OneDrive workbook copies.

### Output-folder discipline

- For implementation runs, target one output root at a time (for example `scripts/outputs/end_to_end_implementation_test/`).
- Ask Copilot to avoid touching historical output folders unless explicitly requested.

## 8) Lightweight Weekly ROI Tracking

Track weekly in a compact table:
- Task type
- Model used
- Prompt count
- Time saved estimate
- Rework rounds

Decision rule:
- If a task type regularly needs 3 or more fix rounds, either escalate model tier earlier or tighten the prompt template.

## 9) Fast Start (today)

1. Keep this file open while prompting.
2. Start with template A, B, C, D, or E.
3. Scope to exact folders/files before sending.
4. Run one validation command.
5. Do one targeted fix pass.
6. End task and move to a new thread for unrelated work.
