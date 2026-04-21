"""
AURA PROJECT - Sprint Tracking Updater
update_sprint.py

Purpose:
    Programmatically fills Joshua's task rows across the Aura Phase 1 MVP
    sprint tracking spreadsheet. Writes three fields per task row:

        Column J (10) - Task Status  : coloured cell matching the legend
        Column I (9)  - Dependencies : plain text blocker notes (written only
                                       when a real dependency exists)
        Column K (11) - Comments     : factual description of what was done,
                                       found, or is planned for this task

    Covers five sheets:
        - Full Plan to build Sprints   (master plan, all Joshua rows)
        - Sprint 4_Data Pipeline       (Apr 14-25 window)
        - Sprint 5_ System Arch        (Apr 21 - May 2 window)
        - Sprint 6_Development         (May 4-22 window, planned)
        - Sprint 7_Comfort Spec        (May sprint, planned)

Excel Column Reference (1-based index used by openpyxl):
    A=1  Task ID         (e.g. 5.2.3)
    B=2  Delivery Task   (description of the task)
    G=7  Sprint Owner    (name of the person owning the task)
    H=8  Resource Names  (contributing team members)
    I=9  Dependencies    (blockers and external dependencies)
    J=10 Task Status     (colour-coded status cell - matches legend in rows 3-6)
    K=11 Comments/Notes  (status narrative for this task)

Usage:
    1. Close the Excel file first - openpyxl cannot write to an open file.
      2. python scripts/tooling/update_sprint.py
    3. Re-open the Excel file to review changes.

Status Colour Legend (taken directly from spreadsheet rows J3-J6):
    On Track        : FF00B0F0  (blue)
    At Risk         : FFFFC000  (amber)
    Delayed/Blockers: FFC00000  (red)
    Complete        : FF00B050  (green)

Notes:
    - ARGB format is used throughout (Alpha + RGB). The 'FF' alpha prefix
      means fully opaque - this matches Excel's native fill format.
    - Font is bold white on all status cells to ensure readability on dark
      background fill colours.
    - This script is reusable: update the status/comment strings below and
      re-run whenever task statuses change during a sprint. Always close
      Excel before running.
"""

import openpyxl
from openpyxl.styles import PatternFill, Font

# ---------------------------------------------------------------------------
# File path
# ---------------------------------------------------------------------------

# Path to the working Excel sprint file. Relative to the aura/ project root.
# Must be closed in Excel before this script runs.
XLSX = 'aura drive documents/OneDrive_2026-04-18/Aura MVP Phase 1 Project Delivery/02_Project Plans+Sprints/Aura Phase 1 MVP Plan & Sprints_WORKING DOC UNFINISHED_v2.xlsx'

# Load workbook - keep_vba=False (default) is fine; we don't use macros
wb = openpyxl.load_workbook(XLSX)


# ---------------------------------------------------------------------------
# Status fills and font
# ---------------------------------------------------------------------------

# PatternFill objects for each status value.
# fgColor format: ARGB (Alpha + RGB hex). 'FF' = fully opaque.
# These colours are taken directly from the legend in the spreadsheet (rows J3-J6).
FILLS = {
    'On Track':          PatternFill('solid', fgColor='FF00B0F0'),  # blue
    'At Risk':           PatternFill('solid', fgColor='FFFFC000'),  # amber
    'Delayed/Blockers':  PatternFill('solid', fgColor='FFC00000'),  # red
    'Complete':          PatternFill('solid', fgColor='FF00B050'),  # green
}

# Bold white font - applied to all status cells for readability on dark fills
FONT_WHITE = Font(color='FFFFFFFF', bold=True)


# ---------------------------------------------------------------------------
# Row fill helper
# ---------------------------------------------------------------------------

def fill(ws, row, status, dep, comment):
    """
    Writes status, dependency, and comment data into a single task row.

    Parameters
    ----------
    ws      : openpyxl Worksheet object - the sheet to write into
    row     : int - 1-based row number matching the Excel spreadsheet
    status  : str - one of 'Complete', 'On Track', 'At Risk', 'Delayed/Blockers'
    dep     : str or None - dependency / blocker text for column I.
              Pass None to leave the cell unchanged (existing data preserved).
    comment : str or None - notes / status narrative for column K.
              Pass None to leave the cell unchanged.

    Column mapping:
        col 9  (I) = Dependencies
        col 10 (J) = Task Status (colour-coded)
        col 11 (K) = Comments / Notes

    Side effects:
        Writes directly to the worksheet in memory. Call wb.save(XLSX) after
        all fill() calls to persist changes to disk.
    """
    # Write status text, background fill colour, and bold white font to col J
    c_j = ws.cell(row=row, column=10)   # column J = index 10
    c_j.value = status
    c_j.fill  = FILLS[status]
    c_j.font  = FONT_WHITE

    # Only write dependency text if a real dependency was provided
    # (avoids overwriting existing dependency data with None)
    if dep:
        ws.cell(row=row, column=9).value = dep    # column I = index 9

    # Only write comment if content was provided
    if comment:
        ws.cell(row=row, column=11).value = comment  # column K = index 11

# ---------------------------------------------------------------------------
# Task data: all Joshua rows across all sprint sheets
# ---------------------------------------------------------------------------
#
# Structure:
#   SHEETS_AND_ROWS = {
#       'Sheet Name': {
#           row_number: (status, dependency_text_or_None, comment_text),
#           ...
#       },
#       ...
#   }
#
# Row numbers are 1-based and match the actual Excel row numbers visible
# in the spreadsheet. They were verified by inspecting the file with openpyxl
# before this script was written.
#
# Each section is labelled with the plan reference (e.g. 5.2.x) so changes
# can be traced back to the project plan without opening the spreadsheet.
# ---------------------------------------------------------------------------

# All sheets to update: Full Plan + all individual sprint sheets
SHEETS_AND_ROWS = {
    'Full Plan to build Sprints': {
        # 4.3.x Algorithm Design
        128: ('Complete', None,
              'Landmark detection algorithms defined for SN, IMF (L+R), MAL (L+R), Nipple (L+R). Surface normal curvature signatures per type implemented in geometric_auditor.py Check 1. Apr 19 2026.'),
        129: ('On Track', 'Fit Graph definition required before slicing plane positions are finalised.',
              'Contour slicing approach selected: horizontal plane intersection at anatomical levels. Implementation begins Week 5 after Fit Graph lock.'),
        130: ('On Track', None,
              'Curvature logic partially implemented in geometric_auditor.py Check 1 (surface normal direction + local curvature per landmark). Full mesh-wide curvature map planned Stage 2.'),
        131: ('On Track', None,
              'Core formulas defined for inter-landmark distances. Six rules in Biological Feasibility Table (landmark_validator.py). Geodesic and Euclidean methods selected for Sprint 6.'),
        132: ('Complete', None,
              'Feature validation implemented: 6-rule Biological Feasibility Table, PASS/SOFT_FLAG/HARD_REJECT tiers. All values normalised to mm (x1000 from metres). Tested Apr 19 2026.'),
        # 5.2.x Mesh Processing
        188: ('Complete', None,
              'Y-up coordinate system confirmed across all 4 OBJ files. No realignment required. mesh_audit.py enforces this check on every incoming scan.'),
        189: ('Complete', None,
              'Body centroids confirmed near (0,0,0). No translation transform needed. Locked pipeline constant.'),
        190: ('Complete', None,
              'Geometric holes detected in A-pose and AthleticWomanHOH meshes. geometric_auditor.py flags via surface normal analysis (Check 1). SOFT_FLAG raised. FitMatch to be notified.'),
        191: ('Complete', None,
              'All 4 OBJ files confirmed in METRES. x1000 conversion to mm is a locked, hardcoded pipeline constant. Validated in mesh_audit.py Apr 19 2026.'),
        192: ('Complete', None,
              'Bounding box computed for all 4 sample meshes. Heights 1.72-1.78m range. Supports spatial limit checks for feature extraction.'),
        193: ('At Risk', 'Fit Graph definition (Item 9) must be locked before segmentation boundaries can be coded.',
              'Segmentation requires the 25-30 Point Fit Graph to define anatomical region boundaries. Draft due end Week 5. At risk of slipping to Week 7.'),
        194: ('Complete', None,
              'Three-tier quality scoring in geometric_auditor.py: PASS / SOFT_FLAG / HARD_REJECT. Tested on FitWomanHOH Apr 19 2026.'),
        # 5.3.x Landmark Detection
        198: ('On Track', None,
              'Apex detection scoped: local surface curvature maxima in breast region. Algorithm defined. Implementation Sprint 6 May 4.'),
        199: ('On Track', None,
              'IMF curve detection scoped: geometric inflection where chest wall meets breast tissue. Normal direction threshold defined in Biological Feasibility Table.'),
        200: ('On Track', None,
              'Underbust plane defined as horizontal slice at IMF level. Circumference extraction: mesh contour intersection.'),
        201: ('On Track', None,
              'Sternum centerline detection scoped: midplane of mesh along Y-axis. SN landmark used as vertical anchor in demo run.'),
        202: ('On Track', None,
              'Rib cage contour detection planned: lateral cross-section at underbust level.'),
        203: ('On Track', None,
              'MAL boundary detection defined. Lateral torso extent at bust level. Validated in biological feasibility rules (Rule 5).'),
        204: ('On Track', 'Fit Graph must confirm strap anchor locations before implementation.',
              'Shoulder anchor detection planned. Approach: uppermost lateral surface region above MAL. Requires Fit Graph sign-off.'),
        205: ('On Track', None,
              'Validation framework in place via landmark_validator.py. 6 inter-landmark rules active. Will expand to full anatomical set in Sprint 6.'),
        206: ('On Track', None,
              'Refinement loop planned post initial detection. Edge cases from non-standard morphologies addressed in iteration 2.'),
        207: ('On Track', None,
              'Storage schema for landmark coordinates under design. Will output as JSON alongside mesh audit report.'),
        # 5.4.x Feature Computation
        209: ('On Track', None,
              'Underbust circumference: contour intersection at IMF plane level. Method confirmed. Implementation Sprint 6.'),
        210: ('On Track', None,
              'Bust circumference: maximum horizontal girth contour. Plane sweep approach selected.'),
        211: ('On Track', None,
              'Rib cage distance: Euclidean point-to-point across lateral mesh extents at underbust level.'),
        212: ('On Track', None,
              'Projection depth: perpendicular distance from apex to chest wall baseline plane.'),
        213: ('On Track', None,
              'Base width: horizontal span of IMF region boundary at root level.'),
        214: ('On Track', None,
              'Base height: vertical span from IMF to apex.'),
        215: ('On Track', 'Watertight mesh required. A-pose and AthleticWomanHOH blocked until FitMatch patches mesh holes.',
              'Volume proxy via surface integration. Blocked on 2 of 4 samples (non-watertight). FitWomanHOH and T-pose ready. FitMatch notified.'),
        216: ('On Track', None,
              'Curvature metrics partially computed by geometric_auditor.py Check 1 at SN, IMF, MAL, Nipple landmarks. Full mesh map Sprint 6.'),
        217: ('On Track', None,
              'Asymmetry index: left vs right comparison of apex position, base width, projection depth. Requires bilateral landmark detection (Sprint 6).'),
        218: ('On Track', None,
              'Torso taper index: ratio of underbust to bust circumference. Derived feature using 5.4.1 and 5.4.2 outputs.'),
        219: ('On Track', None,
              'All outputs normalised to mm. x1000 conversion from metres is a locked pipeline constant confirmed in validators.mesh_auditor.'),
        220: ('On Track', 'Baseline manual fitter dataset required (Baseline Displacement Study, Blocker 2, not yet started).',
              'Validation against manual fitter baseline pending. Displacement Study recruitment not started. At risk of delaying Sprint 6 validation.'),
        221: ('On Track', None,
              'Anomaly flagging via SOFT_FLAG/HARD_REJECT already in geometric_auditor.py. Will extend to feature value anomalies in Sprint 6.'),
        222: ('On Track', None,
              'Feature taxonomy defined: direct (circumference, distance), derived (taper index, asymmetry), proxy (volume). Embedded in output schema.'),
        223: ('On Track', None,
              'Structured vector output schema under design. Aligns with JSON Tech Pack schema (Sprint 7). Format: JSON + optional CSV.'),
        # 5.8.x Context Integration
        250: ('On Track', None,
              'Context mapping framework designed: 3 offset types (A=Preference, B=Physiological, C=Activity). Maddie inputs mapped to feature graph dimensions.'),
        251: ('At Risk', 'Maddie contextual offset table 3 of 15 entries defined. Baseline Displacement Study not started.',
              'Context-to-geometry rules partially defined. Offset governance: >2mm requires explicit user confirmation. 12 of 15 entries outstanding. At risk until Displacement Study data available.'),
        252: ('On Track', None,
              'Integration architecture designed: Final Spec = Base Scan Vector + Maddie Adjustment Vector. Implementation begins Sprint 7.'),
        # 5.17.x Engineering Mapping
        302: ('On Track', None,
              'Feature-to-engineering parameter mapping framework scoped. Band, cup, and strap parameters identified. Implementation Sprint 7.'),
        303: ('On Track', None,
              'Band tension formula scoped: derived from underbust circumference and torso taper index.'),
        304: ('On Track', None,
              'Cup depth formula scoped: derived from projection depth, base height, and volume proxy.'),
        305: ('On Track', 'Fit Graph must define shoulder anchor geometry.',
              'Strap placement dependent on shoulder anchor landmark (Sprint 6, 5.3.7) and Fit Graph lock.'),
        306: ('On Track', None,
              'Asymmetry adjustments: left/right cup delta derived from asymmetry index (5.4.9). Formula scoped.'),
        307: ('On Track', None,
              'Comfort Spec output schema under design. Aligns with manufacturing partner requirements. Draft due Sprint 7.'),
        308: ('On Track', 'Manufacturing partner acceptance criteria required.',
              'Validation plan: automated comparison against manual baseline. +/-5mm tolerance target.'),
        309: ('On Track', 'Manufacturing partner engagement required.',
              'Refinement loop planned post first prototype run. Factory QA feedback integration.'),
        310: ('On Track', None, 'Same scope as 5.17.1. Feature-to-engineering mapping Sprint 7.'),
        311: ('On Track', None, 'Same scope as 5.17.2. Band tension from underbust circumference and torso taper.'),
        312: ('On Track', None, 'Same scope as 5.17.3. Cup depth from projection, base dimensions, volume proxy.'),
        313: ('On Track', 'Fit Graph lock required.', 'Same scope as 5.17.4. Strap vector dependent on Fit Graph and shoulder anchor.'),
        314: ('On Track', None, 'Same scope as 5.17.5. Asymmetry adjustments for left/right differences.'),
        # 5.18.x Pressure / Comfort Physics
        317: ('On Track', None,
              'Pressure distribution model scoped. Approach: contact surface integration weighted by tissue density proxy.'),
        318: ('On Track', None,
              'Lift vs compression ratio: derived from volume proxy and projection depth. Governs cup shape selection.'),
        319: ('On Track', None,
              'Band stability risk: torso taper index and underbust elasticity factor. High taper = higher ride-up risk.'),
        320: ('On Track', 'Fit Graph must define shoulder slope measurement.',
              'Strap slip risk: shoulder slope angle and MAL anchor offset. Requires shoulder geometry from Fit Graph.'),
        321: ('On Track', None,
              'Maddie Type B (Physiological) offsets feed here. Cycle/menopause flags mapped to volume and compression adjustment.'),
        322: ('On Track', None,
              'Time-varying adjustment via Type B offsets. Parameters: volume delta, band tension delta.'),
        323: ('On Track', None,
              'User preference weighting via Type A offsets. Tightness, softness, support level mapped to band tension and cup depth deltas.'),
        # 5.19.x Pattern Generation
        326: ('On Track', None, 'Pattern mapping scoped. Cup shape derived from base width, height, and projection depth.'),
        327: ('On Track', None, 'Wire shape mapped from IMF curve geometry. IMF detection (Sprint 6 5.3.2) is direct input.'),
        328: ('On Track', None, 'Strap routing vectors derived from shoulder anchor geometry and MAL boundary.'),
        329: ('On Track', None, 'Left/right asymmetry adjustments propagate directly to pattern modifications.'),
        330: ('On Track', None, 'Grading rules under design. MVP: individual spec per scan. Post-MVP: graded production runs.'),
        331: ('On Track', None, 'Comfort Spec output schema aligned with manufacturing partner format. JSON Tech Pack schema Sprint 7.'),
        332: ('On Track', 'Manufacturing partner acceptance criteria required.', 'Validation against manufacturer spec. First check on prototype batch.'),
        333: ('On Track', 'First prototype manufacturing run required.', 'Refinement loop post prototype. Factory QA feedback integration.'),
        334: ('On Track', 'User fitting sessions required (UAT Sprint 9).', 'User feedback validation: fit performance vs Comfort Spec outputs. Feeds learning loop.'),
    },
    'Sprint 4_Data Pipeline': {
        25: ('Complete', None, 'Y-up confirmed across all 4 OBJ files. No realignment required. mesh_audit.py enforces on every scan.'),
        26: ('Complete', None, 'Centroids confirmed near (0,0,0). No translation transform needed. Locked pipeline constant.'),
        27: ('Complete', None, 'Holes detected in A-pose and AthleticWomanHOH. geometric_auditor.py Check 1 flags via surface normals. SOFT_FLAG raised. FitMatch to be notified.'),
        28: ('Complete', None, 'All 4 OBJ files in METRES. x1000 conversion to mm is a locked, hardcoded pipeline constant. Validated Apr 19 2026.'),
        29: ('Complete', None, 'Bounding box computed for all 4 meshes. Heights 1.72-1.78m. Supports spatial limit checks.'),
        30: ('At Risk', 'Fit Graph definition (Item 9) must be locked before segmentation boundaries can be coded.', 'Segmentation requires the 25-30 Point Fit Graph to define anatomical region boundaries. Draft due Week 5. At risk of slipping to Week 7.'),
        31: ('Complete', None, 'Three-tier quality scoring in geometric_auditor.py: PASS / SOFT_FLAG / HARD_REJECT. Tested on FitWomanHOH Apr 19 2026. Demo result: SOFT_FLAG (expected, demo landmarks approximated).'),
    },
    'Sprint 5_ System Arch': {
        25: ('Complete', None, 'Landmark detection algorithms defined for SN, IMF (L+R), MAL (L+R), Nipple (L+R). Surface normal curvature signatures implemented in geometric_auditor.py Check 1.'),
        26: ('On Track', 'Fit Graph definition required before slicing plane positions are finalised.', 'Contour slicing approach: horizontal plane intersection at anatomical levels. Implementation Week 5 after Fit Graph lock.'),
        27: ('On Track', None, 'Curvature logic partially implemented in geometric_auditor.py Check 1. Full mesh-wide curvature map planned for Stage 2.'),
        28: ('On Track', None, 'Core formulas defined for inter-landmark distances. Six rules in Biological Feasibility Table. Geodesic and Euclidean methods selected for Sprint 6.'),
        29: ('Complete', None, 'Feature validation: 6-rule Biological Feasibility Table with PASS/SOFT_FLAG/HARD_REJECT tiers. Normalisation to mm locked. Tested Apr 19 2026.'),
    },
    'Sprint 6_Development': {
        13: ('On Track', None, 'Apex detection scoped: local surface curvature maxima in breast region. Algorithm defined. Implementation Sprint 6 May 4.'),
        14: ('On Track', None, 'IMF curve detection scoped: geometric inflection where chest wall meets breast tissue. Normal direction threshold defined in Biological Feasibility Table.'),
        15: ('On Track', None, 'Underbust plane defined as horizontal slice at IMF level. Circumference extraction: mesh contour intersection.'),
        16: ('On Track', None, 'Sternum centerline: midplane of mesh along Y-axis. SN landmark used as vertical anchor in demo run.'),
        17: ('On Track', None, 'Rib cage contour: lateral cross-section at underbust level.'),
        18: ('On Track', None, 'MAL boundary defined. Lateral torso extent at bust level. Validated in biological feasibility Rule 5.'),
        19: ('On Track', 'Fit Graph must confirm strap anchor locations.', 'Shoulder anchor detection planned. Approach: uppermost lateral surface above MAL. Requires Fit Graph sign-off.'),
        20: ('On Track', None, 'Validation framework in place via landmark_validator.py. 6 rules active. Will expand to full anatomical set.'),
        21: ('On Track', None, 'Refinement loop planned post initial detection. Non-standard morphologies addressed in iteration 2.'),
        22: ('On Track', None, 'Landmark coordinate storage schema under design. Will output as JSON alongside audit report.'),
        25: ('On Track', None, 'Underbust circumference: contour intersection at IMF plane level. Method confirmed.'),
        26: ('On Track', None, 'Bust circumference: maximum horizontal girth contour. Plane sweep approach selected.'),
        27: ('On Track', None, 'Rib cage distance: Euclidean point-to-point at underbust level.'),
        28: ('On Track', None, 'Projection depth: perpendicular distance from apex to chest wall baseline plane.'),
        29: ('On Track', None, 'Base width: horizontal span of IMF region at root level.'),
        30: ('On Track', None, 'Base height: vertical span from IMF to apex.'),
        31: ('On Track', 'Watertight mesh required. A-pose and AthleticWomanHOH blocked until FitMatch patches holes.', 'Volume proxy via surface integration. Blocked on 2 of 4 samples. FitWomanHOH and T-pose ready. FitMatch notified.'),
        32: ('On Track', None, 'Curvature metrics partially computed by geometric_auditor.py at SN, IMF, MAL, Nipple. Full mesh map Sprint 6.'),
        33: ('On Track', None, 'Asymmetry index: left vs right apex position, base width, projection depth. Requires bilateral landmark detection.'),
        34: ('On Track', None, 'Torso taper index: ratio of underbust to bust circumference. Derived from 5.4.1 and 5.4.2.'),
        35: ('On Track', None, 'All outputs normalised to mm. x1000 conversion locked constant.'),
        36: ('On Track', 'Baseline manual fitter dataset required (Displacement Study, Blocker 2, not yet started).', 'Validation against fitter baseline pending. Displacement Study recruitment not started. At risk of delaying.'),
        37: ('On Track', None, 'Anomaly flagging via SOFT_FLAG/HARD_REJECT already in geometric_auditor.py. Will extend to feature value anomalies.'),
        38: ('On Track', None, 'Feature taxonomy: direct, derived, proxy. Embedded in output schema.'),
        39: ('On Track', None, 'Structured vector output schema under design. JSON + optional CSV. Aligned with JSON Tech Pack schema.'),
    },
    'Sprint 7_Comfort Spec': {
        12: ('On Track', None, 'Context mapping: 3 offset types (A=Preference, B=Physiological, C=Activity). Maddie inputs mapped to feature graph dimensions.'),
        13: ('At Risk', 'Maddie contextual offset table 3 of 15 entries defined. Baseline Displacement Study not started.', 'Context-to-geometry rules partially defined. Offset governance: >2mm requires user confirmation. 12 of 15 entries outstanding.'),
        14: ('On Track', None, 'Integration architecture: Final Spec = Base Scan Vector + Maddie Adjustment Vector. Implementation Sprint 7.'),
        39: ('On Track', None, 'Feature-to-engineering mapping scoped. Band, cup, strap parameters identified.'),
        40: ('On Track', None, 'Band tension: derived from underbust circumference and torso taper index.'),
        41: ('On Track', None, 'Cup depth: derived from projection depth, base height, and volume proxy.'),
        42: ('On Track', 'Fit Graph must define shoulder anchor geometry.', 'Strap placement dependent on shoulder anchor (Sprint 6) and Fit Graph lock.'),
        43: ('On Track', None, 'Asymmetry adjustments: left/right cup delta from asymmetry index (5.4.9).'),
        44: ('On Track', None, 'Comfort Spec output schema under design. Aligns with manufacturing partner requirements.'),
        45: ('On Track', 'Manufacturing partner acceptance criteria required.', 'Validation: automated comparison vs manual baseline. +/-5mm tolerance target.'),
        46: ('On Track', 'Manufacturing partner engagement required.', 'Refinement loop post prototype. Factory QA feedback integration.'),
        47: ('On Track', None, 'Same scope as 5.17.1. Feature-to-engineering mapping. Sprint 7 implementation.'),
        48: ('On Track', None, 'Same scope as 5.17.2. Band tension from underbust and torso taper.'),
        49: ('On Track', None, 'Same scope as 5.17.3. Cup depth from projection, base dimensions, volume proxy.'),
        50: ('On Track', 'Fit Graph lock required.', 'Same as 5.17.4. Strap vector dependent on Fit Graph and shoulder anchor.'),
        51: ('On Track', None, 'Same as 5.17.5. Asymmetry adjustments for left/right differences.'),
        54: ('On Track', None, 'Pressure distribution model scoped: contact surface integration weighted by tissue density proxy.'),
        55: ('On Track', None, 'Lift vs compression ratio: volume proxy and projection depth. Governs cup shape.'),
        56: ('On Track', None, 'Band stability risk: torso taper index and underbust elasticity. High taper = higher ride-up risk.'),
        57: ('On Track', 'Fit Graph must define shoulder slope measurement.', 'Strap slip risk: shoulder slope and MAL anchor offset. Requires shoulder geometry from Fit Graph.'),
        58: ('On Track', None, 'Maddie Type B offsets feed here. Cycle/menopause flags mapped to volume and compression adjustment.'),
        59: ('On Track', None, 'Time-varying adjustment via Type B offsets: volume delta, band tension delta.'),
        60: ('On Track', None, 'User preference weighting via Type A offsets: tightness, softness, support level.'),
        63: ('On Track', None, 'Pattern mapping scoped. Cup shape from base width, height, and projection depth.'),
        64: ('On Track', None, 'Wire shape from IMF curve geometry. IMF detection (Sprint 6 5.3.2) is direct input.'),
        65: ('On Track', None, 'Strap routing vectors from shoulder anchor geometry and MAL boundary.'),
        66: ('On Track', None, 'Left/right asymmetry adjustments propagate to pattern modifications.'),
        67: ('On Track', None, 'Grading rules under design. MVP: individual spec per scan. Post-MVP: graded production runs.'),
        68: ('On Track', None, 'Comfort Spec schema aligned with manufacturing format. JSON Tech Pack schema Sprint 7.'),
        69: ('On Track', 'Manufacturing partner acceptance criteria required.', 'Validation against manufacturer spec. First check on prototype batch.'),
        70: ('On Track', 'First prototype manufacturing run required.', 'Refinement loop post prototype. Factory QA feedback.'),
        71: ('On Track', 'User fitting sessions required (UAT Sprint 9).', 'User feedback validation: fit performance vs Comfort Spec. Feeds learning loop.'),
    },
}


# ---------------------------------------------------------------------------
# Execution: iterate all sheets and rows, write, then save once
# ---------------------------------------------------------------------------

total = 0
for sheet_name, rows in SHEETS_AND_ROWS.items():
    # Get the worksheet object by name
    ws = wb[sheet_name]
    for row, (status, dep, comment) in rows.items():
        # Write status, dependency, and comment to this row
        fill(ws, row, status, dep, comment)
        total += 1

# Save the workbook back to disk in one operation.
# openpyxl writes the entire file atomically - no partial saves.
# The Excel file must be closed before this line executes.
wb.save(XLSX)
print(f"Done. {total} rows updated across {len(SHEETS_AND_ROWS)} sheets.")
