"""Update sprint workbook rows with latest Fit Graph implementation status.

This script writes status, dependencies, and comments for selected roadmap rows
in both the full plan sheet and Sprint 6 sheet.
"""

import openpyxl
from openpyxl.styles import PatternFill, Font

XLSX = ('aura drive documents/OneDrive_2026-04-18/Aura MVP Phase 1 Project Delivery/'
        '02_Project Plans+Sprints/Aura Phase 1 MVP Plan & Sprints_WORKING DOC UNFINISHED_v2.xlsx')
wb = openpyxl.load_workbook(XLSX)

FILLS = {
    'On Track':         PatternFill('solid', fgColor='FF00B0F0'),
    'At Risk':          PatternFill('solid', fgColor='FFFFC000'),
    'Delayed/Blockers': PatternFill('solid', fgColor='FFC00000'),
    'Complete':         PatternFill('solid', fgColor='FF00B050'),
    'In Progress':      PatternFill('solid', fgColor='FF7030A0'),
}
FONT_WHITE = Font(color='FFFFFFFF', bold=True)

def fill(ws, row, status, dep, comment):
    """Apply status color + dependency/comment fields for a target spreadsheet row."""
    c_j = ws.cell(row=row, column=10)
    c_j.value = status
    c_j.fill = FILLS[status]
    c_j.font = FONT_WHITE
    if dep is not None:     ws.cell(row=row, column=9).value  = dep
    if comment is not None: ws.cell(row=row, column=11).value = comment

ws = wb['Full Plan to build Sprints']

# The row updates below are intentionally explicit so each changed roadmap item
# remains auditable against implementation milestones.

# R193: Was "At Risk" blocked on Fit Graph not being defined.
# Fit Graph Draft v1 is now complete (Apr 20 2026). De-risked -> On Track.
fill(ws, 193, 'On Track',
     'Fit Graph v1 defined (manifold7_fitgraph_spec.txt, Apr 20 2026). Sprint 6 implementation begins May 4.',
     'Fit Graph Draft v1 complete Apr 20 2026. 28 measurement points defined across 5 groups. '
     'Segmentation boundaries now confirmed. Sprint 6 Gates: Apex detection, IMF arc, circumferential extraction.')

# R129: Was "On Track" but dep said "Fit Graph definition required". Now resolved.
fill(ws, 129, 'On Track',
     'Fit Graph v1 locked Apr 20 2026. Slicing planes confirmed at landmark Y-levels (IMF, Nipple, +25mm high bust).',
     'Contour slicing approach confirmed: horizontal plane-mesh intersection at IMF-Y (A1), Nipple-Y (A2), '
     'Nipple-Y+25mm (A3). fit_graph.py v0.2 now operational with expanded standalone JSON payload.')

# R200: Underbust plane / circumference extraction has moved from scoped to live bootstrap.
fill(ws, 200, 'On Track',
     'Gate 3 bootstrap complete. fit_graph.py v0.2 operational Apr 20 2026.',
     'Underbust plane implementation now live: horizontal slice at IMF level using trimesh.section(). '
     'Circumference extraction confirmed on FitWomanHOH demo. Refactor path clear for Sprint 6 expansion.')

# R209: Underbust circumference is now running in the standalone extractor.
fill(ws, 209, 'On Track',
     'fit_graph.py v0.2 operational. Awaiting real FitMatch landmarks for production validation.',
     'Underbust circumference implemented in fit_graph.py and geometric_auditor.py preview. '
     'Demo result on FitWomanHOH: A1 = 1564.4mm at IMF plane.')

# R210: Bust circumference bootstrap now live.
fill(ws, 210, 'On Track',
     'fit_graph.py v0.2 operational. Awaiting real FitMatch landmarks for production validation.',
     'Bust circumference implemented in fit_graph.py and geometric_auditor.py preview. '
     'Demo result on FitWomanHOH: A2 = 1479.5mm at nipple plane. High bust A3 = 1375.6mm also live.')

# R218: Taper ratio is now computed from the live A1/A2 fields.
fill(ws, 218, 'On Track',
     'Depends on production-grade A1/A2 inputs from real landmarks; demo path live now.',
     'Torso taper index implemented in fit_graph.py as E1 = underbust_circ_mm / bust_circ_mm. '
     'Demo FitWomanHOH result: 1.057. Formula live; validation awaits real landmark set.')

# R217: positional asymmetry index now has first implementation.
fill(ws, 217, 'On Track',
     'fit_graph.py v0.2 now computes positional asymmetry (E3). Awaiting real landmarks for production baselining.',
     'Positional asymmetry index implemented as Euclidean distance between left nipple and mirrored right nipple. '
     'Demo FitWomanHOH E3 result: 0.0mm. Volume asymmetry (E2) remains blocked on D7 volume proxy.')

# R223: Initial structured JSON vector now exists.
fill(ws, 223, 'On Track',
     'Item 10 factory schema confirmation still required for final Tech Pack alignment.',
     'First schema-shaped Stage 2 JSON payload now operational in fit_graph.py v0.2. '
     'Unlocked fields: A1-A3, B1-B3, C1-C4, E1, E3, E4. Remaining blocked fields emitted as null placeholders.')

# R204: Was "On Track" with dep "Fit Graph must confirm strap anchor locations".
# Fit Graph now defines shoulder anchor (E5) and approach. Dependency partially resolved.
fill(ws, 204, 'On Track',
     'Fit Graph v1 defines shoulder anchor: E5 shoulder_slope_deg. Detection algorithm scoped (Sprint 6 5.3.7).',
     'Shoulder anchor detection: uppermost lateral surface Y > SN_Y*0.95, |X| > MAL_X*0.7. '
     'Fit Graph sign-off complete. Implementation Sprint 6. Can defer to Sprint 7 with minimal consequence.')

# R305: Was "On Track" dep "Fit Graph must define shoulder anchor geometry".
fill(ws, 305, 'On Track',
     'Fit Graph v1 defines E5 (shoulder_slope_deg) and shoulder anchor geometry. Sprint 6 detection required.',
     'Strap placement: shoulder anchor (E5) + MAL geometry now defined in Fit Graph v1. '
     'Implementation after shoulder detection Sprint 6 / Sprint 7.')

# R320: Was "On Track" dep "Fit Graph must define shoulder slope measurement".
fill(ws, 320, 'On Track',
     'Fit Graph v1 defines E5 (shoulder_slope_deg). JSON key: shoulder_slope_deg. Sprint 6/7.',
     'Strap slip risk: shoulder slope angle (E5) and MAL anchor offset. Both now defined in Fit Graph v1. '
     'Implementation Sprint 6 after shoulder anchor detection.')


# Sprint 6 sheet updates for rows directly affected by the new extractor.
ws6 = wb['Sprint 6_Development']

fill(ws6, 15, 'On Track',
     'Gate 3 bootstrap complete. fit_graph.py v0.2 operational Apr 20 2026.',
     'Underbust plane implementation now live via horizontal IMF slice. Demo extraction confirmed on FitWomanHOH.')

fill(ws6, 25, 'On Track',
     'fit_graph.py v0.2 operational. Awaiting real FitMatch landmarks for production validation.',
     'Underbust circumference implemented. Demo A1 = 1564.4mm on FitWomanHOH.')

fill(ws6, 26, 'On Track',
     'fit_graph.py v0.2 operational. Awaiting real FitMatch landmarks for production validation.',
     'Bust circumference implemented. Demo A2 = 1479.5mm and A3 high bust = 1375.6mm on FitWomanHOH.')

fill(ws6, 33, 'On Track',
     'fit_graph.py v0.2 computes positional asymmetry (E3). Volume asymmetry still blocked on D7.',
     'E3 demo result on FitWomanHOH: 0.0mm. This is positional asymmetry only; volume asymmetry awaits volume proxy unlock.')

fill(ws6, 34, 'On Track',
     'Depends on production-grade A1/A2 inputs from real landmarks; demo path live now.',
     'Torso taper index implemented in fit_graph.py as E1. Demo FitWomanHOH result: 1.057.')

fill(ws6, 39, 'On Track',
     'Item 10 factory schema confirmation still required for final Tech Pack alignment.',
     'First schema-shaped JSON vector now live in fit_graph.py v0.2 with null placeholders for blocked fields. '
     'Includes C4L/C4R and E3 in live output set.')

wb.save(XLSX)
print('Done. Updated Full Plan rows 129, 193, 200, 204, 209, 210, 217, 218, 223, 305, 320 and Sprint 6 rows 15, 25, 26, 33, 34, 39')


