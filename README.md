# AURA Project - Scan-to-Manufacture Pipeline
## Modular Knowledge Architecture & Manifold System

**Project Status:** MVP Phase 1 (April 20, 2026)  
**Last Updated:** April 20, 2026  
**Lead:** Data Science Team  
**Visibility:** Internal (Team + Manufacturing Partner)

---

## What This Is

The Aura project takes a 3D body scan and produces a precision bra blueprint for manufacturing. This directory contains the:

1. **End-to-end pipeline code** (scripts/, tests/, outputs/)
2. **Project documentation** using the Three-Manifold System
3. **Manufacturing integration** (JSON Tech Packs for factory)
4. **Reference datasets** (geometry validation, measurement baselines)

The Three-Manifold System is our approach to keeping knowledge organized, discoverable, and actionable as the team scales.

---

## Canonical Location

The `my docs/copilot/` directory is the canonical home for all manifold files and project notes.

- Active manifold documents and related notes live in `my docs/copilot/`
- The root `README.md` is the entry point that points to that documentation set
- A full comparison is preserved in `my docs/copilot/MANIFOLD_SYNC_REPORT_2026-04-20.md`

---

## The Three Manifolds - A Quick Orientation

### **Manifold 1: Informal Dialogue Log** (`my docs/copilot/manifold1_informal.txt`)

***Who should read this?*** Project leads, stakeholders, anyone asking "Where are we really?"

**What it contains:**
- The project story in plain language (no jargon)
- What is settled and what is still open
- Gut-level assessment of risks and progress
- Major milestones and gate decisions (past and upcoming)
- Direct, first-person narrative (written as if pasted directly into a status email)

**How to use it:**
- When onboarding a new team member, start here
- When you need to understand project context without reading code
- When decisions need ratification from non-technical stakeholders
- When you're auditing the project and want the real story

**Example narrative:** *"I am the Lead Data Scientist. The job in plain terms is to take a 3D scan... hand the factory a blueprint precise enough to cut fabric from."*

---

### **Manifold 2: Technical Implementation Runbook** (`my docs/copilot/manifold2_technical.txt`)

***Who should read this?*** Engineers, QA, anyone implementing or debugging actual code

**What it contains:**
- Five-stage pipeline architecture
- Class definitions and their responsibilities
- Data flow through each stage
- Error handling patterns
- Operational procedures (how to process a scan, add a measurement, investigate discrepancies)
- Known edge cases and how we handle them
- Current sprint status

**How to use it:**
- Before writing code, check if there's a pattern here
- When debugging a measurement, follow the procedures
- When adding a new feature, understand the data contracts
- When onboarding a backend/ML engineer
- When integrating with the factory or external systems

**Example:** *"MeasurementObject holds all extracted measurements for one scan. All measurements must have ±5mm uncertainty. Landmarks must be finite (no NaN). All ratios must be positive and anatomically plausible."*

---

### **Manifold 3: Design Decisions and Rationale** (`my docs/copilot/manifold3_decisions.txt`)

***Who should read this?*** Technical leadership, architects, anyone asking "Why did we build it THIS way?"

**What it contains:**
- Major architectural decisions (why five-stage pipeline vs. alternatives)
- Trade-offs and what we chose to defer
- Fallibility analysis ("what could go wrong with this design?")
- Long-term implications
- Rejected ideas and why
- Assumptions we're betting on and how we'll validate them

**How to use it:**
- When re-evaluating whether a past decision still makes sense
- When a new requirement conflicts with the design, understand the original rationale
- When presenting to manufacturing partner or investors (understand the "why" behind choices)
- When proposing changes to Stage 3 or Stage 4 (those are the most open questions)
- When team members disagree on approach, use this as reference

**Example:** *"We are relying on FitMatch for scans but building our own Geometric Auditor. Why? Risk mitigation: if the bra doesn't fit, we can pinpoint whether FitMatch gave bad landmarks, our math is wrong, or Maddie's offset was wrong."*

---

## Why This System?

### The Problem It Solves

As teams scale, knowledge gets lost:
- **Why** decisions were made fades after 3 months
- **What's** open vs. closed becomes unclear
- **How** to add a feature requires asking veterans
- Onboarding takes weeks instead of days

### The Three Manifolds Solution

- **Manifold 1 (Informal)** = "*Where are we?*" — accessible, narrative, human
- **Manifold 2 (Technical)** = "*How do we build?*" — precise, operational, code-aligned
- **Manifold 3 (Decisions)** = "*Why did we choose this?*" — architectural rationale, fallibility analysis

Together, they are more maintainable than a single 200-page design doc, more complete than scattered Slack messages and JIRA tickets, and more discoverable than code comments alone.

---

## Directory Structure

```
aura/
├── README.md                       # This file
│
├── my docs/
│   └── copilot/
│       ├── MANIFOLD_SYNC_REPORT_2026-04-20.md  # Diff report from consolidation work
│       ├── manifold1_informal.txt              # Project story and current status
│       ├── manifold2_formal.txt                # Formal stage-2 synthesis
│       ├── manifold2_technical.txt             # Implementation patterns and procedures
│       ├── manifold3_decisions.txt             # Design rationale and trade-offs
│       ├── manifold3_todo.txt                  # Strategic roadmap and open action items
│       ├── manifold4_slidedeck.txt             # Team presentation deck content + speaking script
│       ├── manifold4_slidedeck_cto.txt         # CTO-focused slide deck variant
│       ├── manifold4_slidedeck_statusupdate.txt # Status update slide deck variant
│       ├── manifold5_code_index.txt            # Codebase index and implementation map
│       ├── manifold6_qa.txt                    # Running Q&A and conceptual clarifications
│       ├── manifold7_fitgraph_spec.txt         # Fit graph contract and payload spec
│       ├── manifold8_full_session_timeline.txt # Session timeline and chronology
│       ├── MODULAR_REFACTOR_NOTES.txt          # Modular refactor notes
│       └── SESSION_HANDOFF.txt                 # Session handoff notes
│
├── scripts/
│   ├── app.py                      # Canonical CLI entrypoint for fit graph extraction
│   ├── fit_graph.py                # Stage 2 payload builder (legacy integrator)
│   ├── auditors/                   # Stage 1 geometric audit modules
│   ├── validators/                 # Landmark and mesh validation modules
│   ├── gates/                      # Class-based gate implementations
│   ├── extractors/                 # Functional gate extractor modules
│   ├── services/                   # Orchestration and payload persistence
│   ├── tooling/                    # Sprint and PDF helper scripts
│   └── outputs/                    # Generated JSON payloads and reports
│
├── tests/
│   ├── test_stage1.py              # Geometric auditor tests
│   ├── test_stage2.py              # Fit graph extraction tests
│   └── fixtures/                   # Test data
│
├── input_scans/                    # Incoming OBJ files from FitMatch
├── measurements/                   # Extracted measurement JSONs
├── audit/                          # Gate validation reports
├── reference_scans/                # Baseline body scans
│
└── sample_objs/                    # Sample geometries for reference
```

---

## Canonical Command Quick Reference

Use these commands from the repository root (`aura/`).

```powershell
# (Optional) use the project environment
conda activate aura

# Stage 1 mesh audit
python scripts/validators/mesh_auditor.py --no-images

# Stage 1 geometric auditor (demo landmarks)
python scripts/auditors/geometric_auditor.py --mesh "sample objs/FitWomanHOH.obj" --demo --no-images

# Stage 2 fit graph extraction via canonical app entrypoint
python scripts/app.py --mesh "sample objs/FitWomanHOH.obj" --demo --verbose

# Sprint workbook status checks and updates
python scripts/tooling/check_sprint_fitgraph.py
python scripts/tooling/update_sprint.py

# Documentation exports
python scripts/tooling/export_deck_pdf.py --deck statusupdate
python scripts/tooling/export_status_pdf.py

# Local manifold backup
powershell -ExecutionPolicy Bypass -File scripts/tooling/backup_my_docs.ps1
```

---

## Quick Start for New Team Members

### I'm a Data Scientist
1. Read [my docs/copilot/manifold1_informal.txt](my%20docs/copilot/manifold1_informal.txt) (15 min) to understand the project story
2. Skim [my docs/copilot/manifold3_decisions.txt](my%20docs/copilot/manifold3_decisions.txt) section on "Squish Factor Problem" (10 min) — this is the ML piece
3. Then read [my docs/copilot/manifold2_technical.txt](my%20docs/copilot/manifold2_technical.txt) Stage 4 section (planning work for your sprint)

### I'm a Backend Engineer  
1. Read [my docs/copilot/manifold1_informal.txt](my%20docs/copilot/manifold1_informal.txt) (15 min) for context
2. Go straight to [my docs/copilot/manifold2_technical.txt](my%20docs/copilot/manifold2_technical.txt) — this is your reference manual
3. Understand the five-stage data flow and the class definitions for MeasurementObject
4. Look at the operational procedures (Procedure 1: "Processing a New Scan") to understand the end-to-end workflow

### I'm a Manufacturing Partner
1. Read [my docs/copilot/manifold1_informal.txt](my%20docs/copilot/manifold1_informal.txt) (15 min) — understand our constraints
2. Read [my docs/copilot/manifold2_technical.txt](my%20docs/copilot/manifold2_technical.txt) "Stage 5: Manufacturing Interface" section only
3. Read [my docs/copilot/manifold3_decisions.txt](my%20docs/copilot/manifold3_decisions.txt) "Decision on Privacy Layer" and "Tolerance and Acceptance Criteria" sections
4. We will hand you a JSON Tech Pack. That document describes the format.

### I'm Reviewing/Auditing the Project
1. Read [my docs/copilot/manifold1_informal.txt](my%20docs/copilot/manifold1_informal.txt) (15 min) — get the narrative
2. Read [my docs/copilot/manifold3_decisions.txt](my%20docs/copilot/manifold3_decisions.txt) "Assumptions We Are Betting On" (10 min)
3. Read the same document's "Roadmap Alignment" section (5 min)
4. Spot-check: pick a stage, read its tests in `tests/`, and validate it works as described in Manifold 2

---

## Current Status (April 20, 2026)

### Completed ✅
- **Stage 1 Ingestion & Validation**: Geometric auditor fully built and tested
- **Stage 2 Feature Extraction**: Gates 1-3 complete (anatomical, occlusion, geometric)
- **Modular Architecture**: Refactored for team scalability and maintainability

### In Progress 🔄
- Expanding Contextual Offset Table (currently 3 entries, targeting 10+ by end of Sprint 2)
- Privacy layer decision (Option A: independent pipelines vs. Option B: registration)
- Initial FitMatch integration (receiving first batch of scans)

### Deferred / Planned ⏳
- **Stage 2 Gate 4**: Contextual Fit Reality Check → Sprint 7 (needs real fit feedback first)
- **Stage 3**: Privacy Layer → Early May (after architecture decision)
- **Stage 4**: Contextual Refinement (Maddie integration) → Sprint 3-4
- **Stage 5**: Manufacturing Tech Pack generation → Sprint 4

### Known Gaps 🚧
- Reference database not yet built (required for Gate 3 validation)
- Contextual Offset Table too small for confident deployment
- Manufacturing partner integration not yet live

---

## Key Metrics & Gates

### MVP Tolerance Standard
- Measurements must be within **±5mm** of ground truth
- This is 2x tighter than typical commercial bra manufacturing (±10mm)
- Band tension is sensitive to ±3-5mm circumference error

### Finish Line: 50-Bra Run
- **Target:** 90% of bras fit within intended comfort range
- **Validation:** Return rate + customer survey
- **Timeline:** Sprints 5-6
- **Failure criteria:** Fit failures due to AI measurements being off >10mm

### Gate Decisions (Past)
- ✅ Meshes are valid OBJ format with proper connectivity
- ✅ Landmarks exist and are anatomically plausible
- ✅ No significant occlusions detected
- ✅ Body proportions are within expected distribution

---

## Architecture: Five-Stage Pipeline

```
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 1: INGESTION & VALIDATION                                │
│ Input: OBJ file + metadata | Output: Validated mesh + audit   │
│ Status: ✅ COMPLETE                                             │
└──────────────────────┬──────────────────────────────────────────┘
                       ↓
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 2: FEATURE EXTRACTION (Fit Graph)                        │
│ Input: Mesh + landmarks | Output: Measurements ± 5mm           │
│ Status: ✅ Gates 1-3 COMPLETE | ⏳ Gate 4 deferred to Sprint 7 │
└──────────────────────┬──────────────────────────────────────────┘
                       ↓
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 3: PRIVACY LAYER (Unresolved)                            │
│ Input: Measurements | Output: Silhouette + secure production   │
│ Decision: Option A (independent) vs. Option B (registration)   │
│ Status: ⏳ DECISION PENDING (End of Sprint 2)                   │
└──────────────────────┬──────────────────────────────────────────┘
                       ↓
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 4: CONTEXTUAL REFINEMENT (Maddie)                        │
│ Input: Measurements + user comfort data | Output: Offsets      │
│ Status: 🚧 SKELETON ONLY (3 offset entries, targeting 15+)     │
└──────────────────────┬──────────────────────────────────────────┘
                       ↓
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 5: MANUFACTURING INTERFACE                               │
│ Input: Comfort Spec | Output: JSON Tech Pack (25-30            │
│        measurements, tolerances, BOM)                          │
│ Status: 🚧 NOT STARTED                                          │
└─────────────────────────────────────────────────────────────────┘
```

Each stage has clear input/output contracts. Failures in one stage don't corrupt downstream. This is intentional.

---

## The Three Critical Questions

Every design choice in this system stems from three questions:

1. **"What could go wrong?"** — Manifold 2 (Fallibility)
2. **"Why this approach and not another?"** — Manifold 3 (Design Rationale)
3. **"Where are we NOW?"** — Manifold 1 (Current Status)

When you're uncertain, go to the relevant manifold.

---

## How to Contribute

### Adding a New Measurement
1. Read [my docs/copilot/manifold2_technical.txt](my%20docs/copilot/manifold2_technical.txt) under "Procedure 2: Adding a New Measurement"
2. Update MeasurementObject class definition
3. Implement calculation in stage2_fit_graph.py
4. Add tests (tests/test_stage2.py)
5. Validate on 5 reference scans

### Investigating a Fit Discrepancy
1. Read [my docs/copilot/manifold2_technical.txt](my%20docs/copilot/manifold2_technical.txt) under "Procedure 4: Investigating a Measurement Discrepancy"
2. Pull both meshes, visualize in Meshlab
3. Compare FitMatch landmarks manually
4. Document findings in measurements/discrepancy_log.csv

### Proposing an Architecture Change
1. Read [my docs/copilot/manifold3_decisions.txt](my%20docs/copilot/manifold3_decisions.txt) to understand the current rationale
2. Document your proposed change and why
3. Present to tech lead + manufacturing partner
4. Update the manifolds post-decision

---

## The Team

- **Lead Data Scientist**: Designing stages 1-2 (extraction), planning stage 4 (contextual logic)
- **Backend Engineer**: Integration with FitMatch, Stage 5 (Tech Pack generation)
- **Manufacturing Partner**: Validating Stage 5 output, providing design feedback
- **Maddie (Contextual Logic)**: Building Stage 4 offset tables

---

## Links to Key Documentation

| Document | Purpose | Audience |
|----------|---------|----------|
| [my docs/copilot/manifold1_informal.txt](my%20docs/copilot/manifold1_informal.txt) | Project story, current status | Everyone |
| [my docs/copilot/manifold2_technical.txt](my%20docs/copilot/manifold2_technical.txt) | Implementation patterns, procedures | Engineers, QA |
| [my docs/copilot/manifold3_decisions.txt](my%20docs/copilot/manifold3_decisions.txt) | Design rationale, trade-offs | Leadership, architects |
| `scripts/auditors/geometric_auditor.py` | Stage 1 validation code | ML engineers |
| `scripts/app.py` | Stage 2 measurement extraction entrypoint | ML engineers |
| `tests/test_stage1.py` | Geometric auditor tests | QA, developers |
| `tests/test_stage2.py` | Measurement extraction tests | QA, developers |

---

## Contact & Questions

- **Project Lead**: [Name] (project overview, roadmap decisions)
- **Tech Lead**: [Name] (technical deep dives, architecture questions)
- **Manufacturing**: [Name] (Tech Pack format, factory integration)

---

## License & Confidentiality

This project and all documentation is confidential. Intended for Aura team and authorized manufacturing partners only.

---

**Next Review:** May 15, 2026 (End of Sprint 2 — Privacy layer decision + Contextual Offset Table expansion)

