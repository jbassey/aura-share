"""
Temporary utility: render a plain-text brief (.txt) to a clean PDF using fpdf2.
Handles wide table rows by wrapping text in the last column, preserves section
headers (═══ / ─── lines), indented blocks, and bullet characters.
Run from project root:
    python scripts/tooling/_export_txt_to_pdf.py
"""
from __future__ import annotations

import re
import sys
from datetime import datetime
from pathlib import Path

from fpdf import FPDF, XPos, YPos

# ── Font paths (DejaVu via matplotlib – bundled with Anaconda) ─────────────
import matplotlib
_MPLFONTS = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
_FONT_REG  = str(_MPLFONTS / "DejaVuSans.ttf")
_FONT_BOLD = str(_MPLFONTS / "DejaVuSans-Bold.ttf")
_FONT_MONO_REG  = str(_MPLFONTS / "DejaVuSansMono.ttf")
_FONT_MONO_BOLD = str(_MPLFONTS / "DejaVuSansMono-Bold.ttf")


# ── Configuration ─────────────────────────────────────────────────────────────

SRC = Path("my docs/copilot/manifold9_techpack_brief.txt")
TS  = datetime.now().strftime("%Y%m%d_%H%M%S")
OUT = Path(f"my docs/pdf exports/manifold9_techpack_brief_{TS}.pdf")

PAGE_W   = 297   # A4 landscape width  (mm)
PAGE_H   = 210   # A4 landscape height (mm)
MARGIN   = 12    # left/right/top/bottom margin (mm)
BODY_W   = PAGE_W - 2 * MARGIN

FONT_MONO    = "DVMono"
FONT_SANS    = "DVSans"
BODY_SIZE    = 7.5
HEADER_SIZE  = 9.5
SECTION_SIZE = 10.5
LINE_H       = 4.2   # normal line height (mm)
SECTION_H    = 6.0   # section title line height (mm)


# ── PDF class ─────────────────────────────────────────────────────────────────

class BriefPDF(FPDF):
    def header(self):
        pass  # no running header – section titles are in content

    def footer(self):
        self.set_y(-10)
        self.set_font(FONT_SANS, "I", 6)
        self.set_text_color(150, 150, 150)
        self.cell(0, 4, f"Manifold 9 \u2014 Tech Pack Brief  |  page {self.page_no()}  |  {TS[:8]}", align="C")
        self.set_text_color(0, 0, 0)


# ── Helpers ───────────────────────────────────────────────────────────────────

def is_rule_line(line: str) -> bool:
    """═══ or ─── separator lines."""
    s = line.strip()
    return bool(s) and all(c in "═─" for c in s)

def is_section_title(line: str) -> bool:
    """Lines that start a SECTION or PART block."""
    s = line.strip()
    return (s.startswith("SECTION ") or s.startswith("PART ")
            or s.startswith("TABLE ") or s.startswith("COMPONENT GROUP"))

def is_table_row(line: str) -> bool:
    return line.strip().startswith("|")

def is_table_sep(line: str) -> bool:
    s = line.strip()
    return s.startswith("|") and all(c in "|-: " for c in s)

def parse_table_row(line: str) -> list[str]:
    parts = line.strip().strip("|").split("|")
    return [p.strip() for p in parts]


def _table_col_widths(table_name: str, ncols: int) -> list[float]:
    """Return deterministic column widths in mm for known tables."""
    name = (table_name or "").upper()

    presets: dict[str, list[float]] = {
        "TABLE E1": [10, 54, 18, 44, 24],
        "TABLE E2": [18, BODY_W - 18],
        "TABLE F1": [38, 18, 24, 42, BODY_W - (38 + 18 + 24 + 42)],
        "TABLE F2": [37, 17, 24, 52, BODY_W - (37 + 17 + 24 + 52)],
        "TABLE F3": [37, 17, 40, 45, BODY_W - (37 + 17 + 40 + 45)],
        "TABLE F4": [18, 58, 52, BODY_W - (18 + 58 + 52)],
        # Section H: expand formula columns (2/3) and tighten right side columns.
        "TABLE H1": [31, 67, 39, 38, 47, 18, BODY_W - (31 + 67 + 39 + 38 + 47 + 18)],
        # Section I: widen symbols + affected-fields columns for long text.
        "TABLE I1": [42, 48, 78, 55, BODY_W - (42 + 48 + 78 + 55)],
    }

    for key, widths in presets.items():
        if name.startswith(key) and len(widths) == ncols:
            return widths

    if ncols == 2:
        return [26, BODY_W - 26]
    if ncols == 3:
        return [32, 78, BODY_W - 110]
    if ncols == 4:
        return [24, 56, 58, BODY_W - 138]

    fixed_col_widths_by_pos = {
        0: 38,
        1: 18,
        2: 22,
        3: 36,
    }
    fixed = [fixed_col_widths_by_pos.get(i, 28) for i in range(ncols - 1)]
    fixed.append(max(BODY_W - sum(fixed), 40))
    return fixed[:ncols]


def _table_col_widths_by_header(header_cells: list[str], ncols: int) -> list[float] | None:
    """Width presets keyed by table header content for unnamed/generic tables."""
    hdr = [c.strip().lower() for c in header_cells]

    key = "|".join(hdr)
    header_presets: dict[str, list[float]] = {
        "pages|section|notes": [28, 72, BODY_W - 100],
        "code|name|base 34b|tol +/-": [18, 141, 56, BODY_W - 215],
        "vs code|vs name|aura canonical field(s)|source in aura pipeline": [18, 60, 90, BODY_W - 168],
        "landmark|detection method|sprint|status": [40, 150, 28, BODY_W - 218],
        "id range|count|inferred category|reason not mapped": [26, 18, 100, BODY_W - 144],
        "field|description": [58, BODY_W - 58],
        "aura_field|mfg_code|mfg_name|unit|tol+/-": [46, 20, 92, 20, BODY_W - 178],
    }

    widths = header_presets.get(key)
    if widths and len(widths) == ncols:
        return widths
    return None


def _wrap_text_to_width(pdf: BriefPDF, text: str, width: float) -> list[str]:
    """Wrap text by rendered width, preserving long tokens safely."""
    if not text:
        return [""]

    # Small margin avoids borderline glyph-width rounding issues.
    usable_width = max(width - 0.4, 8)

    words = text.split()
    lines: list[str] = []
    current = ""

    for word in words:
        candidate = f"{current} {word}".strip() if current else word
        if pdf.get_string_width(candidate) <= usable_width:
            current = candidate
            continue

        if current:
            lines.append(current)
            current = ""

        if pdf.get_string_width(word) <= usable_width:
            current = word
            continue

        chunk = ""
        for ch in word:
            if pdf.get_string_width(chunk + ch) <= usable_width:
                chunk += ch
            else:
                if chunk:
                    lines.append(chunk)
                chunk = ch
        current = chunk

    if current:
        lines.append(current)
    return lines or [""]


# ── Table renderer ────────────────────────────────────────────────────────────

def render_table(pdf: BriefPDF, rows: list[str], table_name: str = "") -> None:
    """Render a Markdown pipe-table with robust wrapping in every column."""
    if not rows:
        return

    data_rows = [parse_table_row(r) for r in rows if not is_table_sep(r)]
    if not data_rows:
        return

    ncols = max(len(r) for r in data_rows)
    if ncols == 0:
        return

    header_widths = _table_col_widths_by_header(data_rows[0], ncols)
    col_widths = header_widths or _table_col_widths(table_name, ncols)

    pdf.set_font(FONT_MONO, "", BODY_SIZE - 0.5)
    fill = False

    for ri, row in enumerate(data_rows):
        # Pad/trim to ncols
        while len(row) < ncols:
            row.append("")
        row = row[:ncols]

        pdf.set_font(FONT_MONO, "B" if ri == 0 else "", BODY_SIZE - 0.5)
        wrapped_cells = [
            _wrap_text_to_width(pdf, cell_text, max(cw - 1.2, 8))
            for cell_text, cw in zip(row, col_widths)
        ]
        max_lines = max((len(cell_lines) for cell_lines in wrapped_cells), default=1)
        row_h = max(LINE_H * max_lines + 1.2, LINE_H + 1.2)

        # Page break check
        if pdf.get_y() + row_h > PAGE_H - MARGIN - 10:
            pdf.add_page()

        x_start = pdf.get_x()
        y_start = pdf.get_y()

        # Alternating row fill
        if ri == 0:
            pdf.set_fill_color(210, 220, 240)
            fill_flag = True
        elif fill:
            pdf.set_fill_color(248, 248, 248)
            fill_flag = True
        else:
            fill_flag = False
        fill = not fill if ri > 0 else fill

        x_cursor = x_start
        for ci, cw in enumerate(col_widths):
            pdf.rect(x_cursor, y_start, cw, row_h, style="FD" if fill_flag else "D")
            pdf.set_xy(x_cursor + 0.6, y_start + 0.6)
            pdf.set_font(FONT_MONO, "B" if ri == 0 else "", BODY_SIZE - 0.5)
            # Draw pre-wrapped lines directly to prevent multi_cell from
            # re-wrapping and introducing unexpected extra lines.
            y_line = y_start + 0.6
            for line_text in wrapped_cells[ci]:
                pdf.set_xy(x_cursor + 0.6, y_line)
                pdf.cell(cw - 1.2, LINE_H, line_text, border=0)
                y_line += LINE_H
            x_cursor += cw

        pdf.set_xy(MARGIN, y_start + row_h)

    pdf.ln(1.5)


# ── Main renderer ─────────────────────────────────────────────────────────────

def render(src: Path, out: Path) -> None:
    text  = src.read_text(encoding="utf-8")
    lines = text.splitlines()

    pdf = BriefPDF(orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=MARGIN + 6)
    pdf.set_margins(MARGIN, MARGIN, MARGIN)
    # Register Unicode fonts
    pdf.add_font("DVSans", "",  _FONT_REG)
    pdf.add_font("DVSans", "B", _FONT_BOLD)
    pdf.add_font("DVSans", "I", _FONT_REG)
    pdf.add_font("DVMono", "",  _FONT_MONO_REG)
    pdf.add_font("DVMono", "B", _FONT_MONO_BOLD)

    pdf.add_page()

    # Title block
    pdf.set_font(FONT_SANS, "B", 14)
    pdf.set_text_color(20, 40, 100)
    pdf.cell(0, 8, "MANIFOLD 9 \u2014 TECH PACK TRANSLATION LAYER",
             new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")
    pdf.set_font(FONT_SANS, "", 8)
    pdf.set_text_color(100, 100, 100)
    pdf.cell(0, 5, f"Meeting Brief & Strategic Analysis  |  Generated {TS[:8]}",
             new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")
    pdf.set_text_color(0, 0, 0)
    pdf.ln(3)

    i = 0
    table_buf: list[str] = []
    active_table_name = ""

    def flush_table():
        nonlocal table_buf
        if table_buf:
            render_table(pdf, table_buf, active_table_name)
            table_buf = []

    while i < len(lines):
        line = lines[i]
        raw  = line  # keep original for display

        # ── Collect table block ────────────────────────────────────────────
        if is_table_row(line):
            table_buf.append(line)
            i += 1
            continue
        else:
            flush_table()

        stripped = line.strip()

        # ── Rule lines (═══ / ───) ────────────────────────────────────────
        if is_rule_line(line):
            pdf.set_draw_color(80, 100, 160)
            pdf.set_line_width(0.4 if "═" in line else 0.15)
            y = pdf.get_y() + 1
            pdf.line(MARGIN, y, MARGIN + BODY_W, y)
            pdf.set_line_width(0.2)
            pdf.set_draw_color(0, 0, 0)
            pdf.ln(1.5)
            i += 1
            continue

        # ── Blank lines ───────────────────────────────────────────────────
        if not stripped:
            pdf.ln(1.8)
            i += 1
            continue

        # ── SECTION / PART headings ───────────────────────────────────────
        if is_section_title(stripped):
            if stripped.startswith("SECTION ") or stripped.startswith("PART "):
                # Force each major section onto a new page.
                if pdf.get_y() > MARGIN + 2:
                    pdf.add_page()
            if stripped.startswith("TABLE "):
                active_table_name = stripped
            pdf.set_font(FONT_SANS, "B", SECTION_SIZE)
            pdf.set_text_color(20, 40, 100)
            pdf.set_fill_color(230, 235, 250)
            pdf.cell(0, SECTION_H, "  " + stripped,
                     new_x=XPos.LMARGIN, new_y=YPos.NEXT, fill=True)
            pdf.set_text_color(0, 0, 0)
            pdf.ln(1)
            i += 1
            continue

        # ── ALL-CAPS sub-headings (e.g. "WHAT FITMATACH PROVIDES:") ───────
        if stripped == stripped.upper() and len(stripped) > 6 and not stripped.startswith("✓") and not stripped.startswith("✗"):
            pdf.set_font(FONT_SANS, "B", HEADER_SIZE)
            pdf.set_text_color(40, 40, 40)
            indent = len(line) - len(line.lstrip())
            pdf.set_x(MARGIN + indent * 1.5)
            pdf.cell(0, LINE_H + 1, stripped,
                     new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            pdf.set_text_color(0, 0, 0)
            i += 1
            continue

        # ── Regular body lines ────────────────────────────────────────────
        indent = len(line) - len(line.lstrip())
        x_pos  = MARGIN + min(indent * 1.2, 30)
        w_avail = BODY_W - min(indent * 1.2, 30)

        pdf.set_font(FONT_MONO, "", BODY_SIZE)

        # Bullet / check marks — slightly bolder
        if stripped.startswith(("✓", "✗", "-", "→", "•", "*")):
            pdf.set_font(FONT_MONO, "", BODY_SIZE)

        pdf.set_x(x_pos)
        pdf.multi_cell(w_avail, LINE_H, stripped,
                   new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        i += 1

    flush_table()

    pdf.output(str(out))
    print(f"OK PDF={out}")


if __name__ == "__main__":
    render(SRC, OUT)
