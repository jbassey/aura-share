from pathlib import Path
import re
from textwrap import wrap

from fpdf import FPDF


INPUT_PATH = Path("my docs/copilot/manifold9_techpack_brief.txt")
OUTPUT_PATH = Path("my docs/pdf exports/manifold9_techpack_brief_apr22_2026_v9.pdf")


def _set_body_font(pdf: FPDF) -> None:
    """Set a readable built-in body font."""
    pdf.set_font("Helvetica", "", 10)


def _set_heading_font(pdf: FPDF) -> None:
    """Set a readable heading font."""
    pdf.set_font("Helvetica", "B", 11)


def _is_section_header(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("SECTION ") or stripped.startswith("PART ")


def _is_table_row(line: str) -> bool:
    s = line.strip()
    return s.startswith("|") and s.endswith("|") and s.count("|") >= 3


def _is_table_separator(line: str) -> bool:
    s = line.strip()
    if not _is_table_row(s):
        return False
    cells = [c.strip() for c in s[1:-1].split("|")]
    for c in cells:
        if not c:
            continue
        if any(ch not in "-:" for ch in c):
            return False
    return True


def _split_table_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip()[1:-1].split("|")]


def _normalize_line(line: str) -> str:
    """Normalize line content for clean PDF rendering."""
    replacements = {
        "✓": "[OK]",
        "✗": "[X]",
        "⚠": "[WARN]",
        "→": "->",
        "←": "<-",
        "↔": "<->",
        "±": "+/-",
        "≥": ">=",
        "≤": "<=",
        "—": "-",
        "–": "-",
        "“": '"',
        "”": '"',
        "’": "'",
        "•": "-",
        "═": "-",
        "─": "-",
        "│": "|",
        "┌": "+",
        "┐": "+",
        "└": "+",
        "┘": "+",
        "├": "+",
        "┤": "+",
        "┬": "+",
        "┴": "+",
        "┼": "+",
    }
    out = line
    for old, new in replacements.items():
        out = out.replace(old, new)
    # Final safety pass for core-font encoding limitations.
    return out.encode("latin-1", errors="replace").decode("latin-1")


def _strip_inline_markdown(text: str) -> str:
    """Remove common inline markdown markers for cleaner PDF text rendering."""
    out = text
    # [label](url) -> label
    out = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", out)
    # `code` -> code
    out = re.sub(r"`([^`]+)`", r"\1", out)
    # **bold** or __bold__ -> bold
    out = re.sub(r"\*\*([^*]+)\*\*", r"\1", out)
    out = re.sub(r"__([^_]+)__", r"\1", out)
    # *italic* or _italic_ -> italic
    out = re.sub(r"\*([^*]+)\*", r"\1", out)
    out = re.sub(r"_([^_]+)_", r"\1", out)
    return out


def export() -> None:
    text = INPUT_PATH.read_text(encoding="utf-8")
    lines = text.splitlines()

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.set_margins(12, 12, 12)
    pdf.add_page()
    _set_body_font(pdf)

    text_width = 186  # A4 width (210mm) - 12mm margins on both sides.
    wrap_chars = 92  # Conservative line width to guarantee on-page rendering.
    started_content = False

    def render_markdown_table(table_lines: list[str]) -> None:
        """Render markdown table as true grid with straight borders."""
        rows = [_split_table_row(line) for line in table_lines if _is_table_row(line)]
        if not rows:
            return

        # Drop markdown separator rows like |---|---|
        data_rows = [r for r, src in zip(rows, table_lines) if not _is_table_separator(src)]
        if not data_rows:
            return

        ncols = max(len(r) for r in data_rows)
        data_rows = [r + [""] * (ncols - len(r)) for r in data_rows]
        col_w = text_width / ncols

        for row_idx, row in enumerate(data_rows):
            wrapped_cells: list[list[str]] = []
            for cell in row:
                cell_text = _normalize_line(cell)
                # Conservative fit heuristic for Helvetica 10.
                max_chars = max(8, int((col_w - 2) / 2.1))
                chunks = wrap(cell_text, width=max_chars, break_long_words=True) or [""]
                wrapped_cells.append(chunks)

            row_lines = max(len(c) for c in wrapped_cells)
            row_h = row_lines * 5

            # Page break before row if needed.
            if pdf.get_y() + row_h > pdf.page_break_trigger:
                pdf.add_page()
                _set_body_font(pdf)

            x0 = pdf.l_margin
            y0 = pdf.get_y()

            for col_idx, cell_lines in enumerate(wrapped_cells):
                x = x0 + col_idx * col_w
                pdf.set_xy(x, y0)
                pdf.rect(x, y0, col_w, row_h)

                if row_idx == 0:
                    pdf.set_font("Helvetica", "B", 9)
                else:
                    pdf.set_font("Helvetica", "", 9)

                cell_text = "\n".join(cell_lines)
                pdf.multi_cell(col_w, 5, cell_text, border=0)

            pdf.set_xy(pdf.l_margin, y0 + row_h)

        _set_body_font(pdf)
        pdf.ln(1)

    def safe_write(line: str) -> None:
        """Write a line with fallbacks for rare fpdf wrapping errors."""
        line = _normalize_line(_strip_inline_markdown(line))

        # Always pre-wrap lines so nothing can run off the page horizontally.
        chunks = wrap(
            line,
            width=wrap_chars,
            break_long_words=True,
            drop_whitespace=False,
            replace_whitespace=False,
        ) or [""]

        for chunk in chunks:
            try:
                pdf.set_x(pdf.l_margin)
                pdf.multi_cell(text_width, 5, chunk)
            except Exception:
                # Extreme fallback for any remaining edge cases.
                for sub in wrap(chunk, width=70, break_long_words=True):
                    pdf.set_x(pdf.l_margin)
                    pdf.multi_cell(text_width, 5, sub)

    def write_markdown_line(raw_line: str) -> None:
        """Render one markdown line with basic semantic styling."""
        line = raw_line.rstrip()
        stripped = line.strip()

        # #, ##, ###... heading handling
        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            level = len(heading.group(1))
            text = _strip_inline_markdown(heading.group(2)).strip()
            size = {1: 16, 2: 14, 3: 12, 4: 11, 5: 10, 6: 10}.get(level, 11)
            if level <= 2 and started_content and pdf.get_y() > 24:
                pdf.ln(2)
            pdf.set_font("Helvetica", "B", size)
            safe_write(text)
            _set_body_font(pdf)
            pdf.ln(1)
            return

        # Horizontal rule markdown lines
        if re.match(r"^\s*[-*_]{3,}\s*$", stripped):
            y = pdf.get_y() + 1
            pdf.set_draw_color(170, 170, 170)
            pdf.set_line_width(0.3)
            pdf.line(pdf.l_margin, y, pdf.l_margin + text_width, y)
            pdf.ln(3)
            return

        # Unordered list
        bullet = re.match(r"^(\s*)[-*]\s+(.*)$", line)
        if bullet:
            indent_spaces = len(bullet.group(1))
            indent_mm = min(18, (indent_spaces // 2) * 4)
            text = "- " + _strip_inline_markdown(bullet.group(2)).strip()
            pdf.set_x(pdf.l_margin + indent_mm)
            safe_write(text)
            return

        # Ordered list
        ordered = re.match(r"^(\s*)(\d+\.)\s+(.*)$", line)
        if ordered:
            indent_spaces = len(ordered.group(1))
            indent_mm = min(18, (indent_spaces // 2) * 4)
            text = f"{ordered.group(2)} {_strip_inline_markdown(ordered.group(3)).strip()}"
            pdf.set_x(pdf.l_margin + indent_mm)
            safe_write(text)
            return

        # Plain paragraph
        safe_write(stripped)

    i = 0
    while i < len(lines):
        line = lines[i].rstrip("\n")

        # Start each SECTION/PART on a new page (except when already at top).
        if _is_section_header(line) and started_content and pdf.get_y() > 18:
            pdf.add_page()
            _set_body_font(pdf)

        line_stripped = line.strip()

        # Style obvious headings for readability.
        if line_stripped.startswith("SECTION ") or line_stripped.startswith("PART "):
            _set_heading_font(pdf)
            safe_write(line_stripped)
            _set_body_font(pdf)
            pdf.ln(1)
            started_content = True
            i += 1
            continue

        if line_stripped.startswith("END MANIFOLD"):
            _set_heading_font(pdf)
            safe_write(line_stripped)
            _set_body_font(pdf)
            started_content = True
            i += 1
            continue

        # Detect contiguous markdown table block and render as grid.
        if _is_table_row(line_stripped):
            table_lines: list[str] = []
            while i < len(lines) and _is_table_row(lines[i].strip()):
                table_lines.append(lines[i].strip())
                i += 1

            render_markdown_table(table_lines)
            started_content = True
            continue

        if line_stripped:
            write_markdown_line(line)
        else:
            pdf.ln(2)

        if line_stripped:
            started_content = True

        i += 1

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(OUTPUT_PATH))
    print(f"PDF exported: {OUTPUT_PATH}")


if __name__ == "__main__":
    export()
