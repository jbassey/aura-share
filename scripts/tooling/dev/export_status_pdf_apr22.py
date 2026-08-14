"""
AURA PROJECT - Status Report PDF Exporter (April 22, 2026)
export_status_pdf_apr22.py

Converts my docs/status_report_apr22_2026.txt into a formatted PDF.
Same rendering logic as export_status_pdf.py (Apr 20 version).

Usage:
    conda run -n aura python scripts/tooling/export_status_pdf_apr22.py
"""

from fpdf import FPDF
import os

INPUT  = 'my docs/status_report_apr22_2026.txt'
OUTPUT = 'my docs/pdf exports/status_report_apr22_2026.pdf'

os.makedirs('my docs/pdf exports', exist_ok=True)

with open(INPUT, 'r', encoding='utf-8') as f:
    raw = f.read()

# Sanitize to latin-1 safe text
raw = (raw
    .replace('\u2014', '-')
    .replace('\u2013', '-')
    .replace('\u2192', '->')
    .replace('\u2190', '<-')
)
raw = raw.encode('latin-1', errors='replace').decode('latin-1')
lines = raw.splitlines()

pdf = FPDF(orientation='P', unit='mm', format='A4')
pdf.set_auto_page_break(auto=True, margin=15)
pdf.set_margins(15, 15, 15)
pdf.add_page()

TITLE_MARKER = 'AURA MVP -- ENGINEERING STATUS REPORT'

SECTION_STARTS = (
    'SECTION ',
    'EXECUTIVE SUMMARY',
    'ACTIVE BLOCKERS REQUIRING ATTENTION',
    'SUMMARY TABLE',
)

META_STARTS = ('Joshua', 'Date:', 'Sprint Window:')

for line in lines:
    stripped = line.strip()

    # Document title
    if stripped == TITLE_MARKER:
        pdf.set_font('Helvetica', 'B', 14)
        pdf.set_text_color(20, 20, 20)
        pdf.cell(180, 8, stripped, ln=1, align='C')
        pdf.ln(1)

    # Author / date / sprint meta block
    elif any(stripped.startswith(m) for m in META_STARTS):
        pdf.set_font('Helvetica', '', 9)
        pdf.set_text_color(80, 80, 80)
        pdf.cell(180, 5, stripped, ln=1, align='C')

    # === dividers -> small vertical gap
    elif stripped.startswith('==='):
        pdf.ln(2)

    # --- separator -> grey rule
    elif stripped.startswith('---'):
        pdf.set_draw_color(180, 180, 180)
        pdf.line(15, pdf.get_y(), 195, pdf.get_y())
        pdf.ln(3)

    # Section headers -> dark banner
    elif any(stripped.startswith(s) for s in SECTION_STARTS) or stripped in SECTION_STARTS:
        pdf.ln(4)
        pdf.set_fill_color(30, 30, 30)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font('Helvetica', 'B', 10)
        pdf.cell(180, 7, stripped, ln=1, fill=True)
        pdf.ln(2)

    # ALL CAPS sub-headings (task headers)
    elif (stripped == stripped.upper() and len(stripped) > 8
          and not any(stripped.startswith(c) for c in ('|', '-', '=', '+', ' '))):
        pdf.set_font('Helvetica', 'B', 9)
        pdf.set_text_color(20, 40, 80)
        pdf.ln(2)
        pdf.cell(180, 6, stripped, ln=1)

    # Empty line
    elif stripped == '':
        pdf.ln(2)

    # Body text
    else:
        pdf.set_font('Helvetica', '', 9)
        pdf.set_text_color(40, 40, 40)
        pdf.multi_cell(180, 5, stripped)

pdf.output(OUTPUT)
print('PDF written:', OUTPUT)
