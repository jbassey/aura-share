"""
AURA PROJECT - Status Report PDF Exporter
export_status_pdf.py

Purpose:
    Converts my docs/status_report_apr20_2026.txt into a formatted PDF
    suitable for sharing with the project lead or CTO. Reads the plain-text
    file line by line and applies different formatting rules based on what
    each line represents (title, section header, task header, body text, etc.).

Text format conventions used in the source file (and how they are rendered):
    Line == TITLE_MARKER      -> Large centred bold title  (14pt)
    Line starts with 'Joshua' / 'Date:' / 'Sprint Window:'
                              -> Small centred grey meta text (author/date)
    Line starts with '==='    -> Small vertical spacer (ornamental divider)
    Line starts with '---'    -> Horizontal grey rule (separator line)
    Line matches SECTION_STARTS (e.g. 'SECTION 1 --', 'EXECUTIVE SUMMARY')
                              -> Dark filled banner with white bold text (10pt)
    Line is ALL CAPS, len>8, no pipe/dash/equals prefix
                              -> Task sub-heading in dark blue bold (9pt)
    Empty line                -> Small vertical space
    All other lines           -> Body paragraph text in dark grey (9pt)

Output:
    my docs/pdf exports/status_report_apr20_2026.pdf
    Portrait A4, 15mm margins on all sides, auto page break at 15mm from bottom.

Usage:
    python scripts/tooling/export_status_pdf.py

Dependencies:
    fpdf2 (pip install fpdf2 -q --index-url https://pypi.org/simple/)
"""

from fpdf import FPDF
import os
from datetime import datetime

# ---------------------------------------------------------------------------
# File paths
# ---------------------------------------------------------------------------

INPUT  = 'my docs/status_report_apr20_2026.txt'
OUTPUT = 'my docs/pdf exports/status_report_apr20_2026.pdf'

# Ensure the output directory exists before writing
os.makedirs('my docs/pdf exports', exist_ok=True)

# ---------------------------------------------------------------------------
# Read source file
# ---------------------------------------------------------------------------

# Read as UTF-8 and split into individual lines for line-by-line processing.
# splitlines() removes newline characters but preserves empty lines as '' entries.
with open(INPUT, 'r', encoding='utf-8') as f:
    lines = f.read().splitlines()

# ---------------------------------------------------------------------------
# PDF setup
# ---------------------------------------------------------------------------

# Portrait A4 (210 x 297mm), 15mm margins, automatic page breaks
pdf = FPDF(orientation='P', unit='mm', format='A4')
pdf.set_auto_page_break(auto=True, margin=15)
pdf.set_margins(15, 15, 15)
pdf.add_page()

# ---------------------------------------------------------------------------
# Line-type markers
# ---------------------------------------------------------------------------

# The exact string that identifies the document title line
TITLE_MARKER = 'AURA MVP -- ENGINEERING STATUS REPORT'

# Prefixes that trigger dark filled section header rendering
SECTION_STARTS = (
    'SECTION ',                        # e.g. 'SECTION 1 -- ALGORITHM DESIGN'
    'EXECUTIVE SUMMARY',
    'ACTIVE BLOCKERS REQUIRING ATTENTION',
    'SUMMARY TABLE',
)

# Prefixes that identify the author/date meta block (rendered as small grey text)
META_STARTS = ('Joshua', 'Date:', 'Sprint Window:')

# ---------------------------------------------------------------------------
# Main rendering loop
# ---------------------------------------------------------------------------

for line in lines:
    stripped = line.strip()

    # ── Document title ────────────────────────────────────────────────────
    if stripped == TITLE_MARKER:
        pdf.set_font('Helvetica', 'B', 14)
        pdf.set_text_color(20, 20, 20)
        pdf.cell(0, 8, stripped, new_x='LMARGIN', new_y='NEXT', align='C')
        pdf.ln(1)

    # ── Author / date / sprint window lines ───────────────────────────────
    elif any(stripped.startswith(m) for m in META_STARTS):
        pdf.set_font('Helvetica', '', 9)
        pdf.set_text_color(80, 80, 80)
        pdf.cell(0, 5, stripped, new_x='LMARGIN', new_y='NEXT', align='C')

    # ── Ornamental === dividers in source text -> small vertical gap ───────
    elif stripped.startswith('==='):
        pdf.ln(2)

    # ── Horizontal --- separator -> grey rule line ─────────────────────────
    elif stripped.startswith('---'):
        pdf.set_draw_color(180, 180, 180)
        # Draw a line at the current Y position spanning the printable width
        pdf.line(15, pdf.get_y(), 195, pdf.get_y())
        pdf.ln(3)

    # ── Section headers -> dark filled banner, white bold text ────────────
    elif any(stripped.startswith(s) for s in SECTION_STARTS) or stripped in SECTION_STARTS:
        pdf.ln(4)
        pdf.set_fill_color(30, 30, 30)     # near-black banner fill
        pdf.set_text_color(255, 255, 255)  # white text
        pdf.set_font('Helvetica', 'B', 10)
        # Two-space indent on text inside the banner for visual breathing room
        pdf.cell(0, 7, '  ' + stripped, new_x='LMARGIN', new_y='NEXT', fill=True)
        pdf.set_text_color(0, 0, 0)
        pdf.ln(1)

    # ── Task sub-headings: ALL CAPS lines that are neither dividers nor table rows
    #    Rendered in dark blue bold to visually separate tasks from their body text
    elif (stripped and stripped == stripped.upper() and len(stripped) > 8
          and not stripped.startswith('|')   # exclude summary table rows
          and not stripped.startswith('-')   # exclude --- dividers
          and not stripped.startswith('=')):  # exclude === dividers
        pdf.set_font('Helvetica', 'B', 9)
        pdf.set_text_color(30, 60, 120)   # dark blue
        # Always reset X to left margin before multi_cell to avoid width calculation error
        # when a previous cell() call leaves the cursor at an unexpected X position.
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(0, 5, stripped)
        pdf.set_text_color(0, 0, 0)

    # ── Empty lines -> small vertical spacing ─────────────────────────────
    elif stripped == '':
        pdf.ln(2)

    # ── All other lines -> body paragraph text ────────────────────────────
    else:
        pdf.set_font('Helvetica', '', 9)
        pdf.set_text_color(40, 40, 40)   # dark grey (softer than pure black)
        # Reset X before every multi_cell call.
        # Necessary because fpdf2's cell() leaves X at end of text, not at left margin.
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(0, 5, stripped)

# ---------------------------------------------------------------------------
# Write PDF to disk
# ---------------------------------------------------------------------------

try:
    pdf.output(OUTPUT)
    print('Exported:', OUTPUT)
except PermissionError:
    # If the target PDF is currently open (e.g., in Acrobat), write a timestamped
    # fallback file instead of failing the whole export operation.
    base, ext = os.path.splitext(OUTPUT)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    fallback = f"{base}_{timestamp}{ext}"
    pdf.output(fallback)
    print('Primary output is locked; exported fallback:', fallback)
