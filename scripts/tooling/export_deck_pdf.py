"""
export_deck_pdf.py
Exports any Aura manifold4 slide deck text file to a formatted PDF.
One page per slide. Manifold 1 (content) on top, Manifold 2 (script) in
a light grey box below.

Usage:
    python scripts/tooling/export_deck_pdf.py                          # exports status update deck
    python scripts/tooling/export_deck_pdf.py --deck statusupdate
    python scripts/tooling/export_deck_pdf.py --deck engineering
    python scripts/tooling/export_deck_pdf.py --deck cto
    python scripts/tooling/export_deck_pdf.py --file "path/to/file.txt"
"""

import argparse
import os
import re
from fpdf import FPDF

# ---------------------------------------------------------------------------
# Deck registry
# ---------------------------------------------------------------------------
DECK_FILES = {
    "statusupdate": "my docs/copilot/manifold4_slidedeck_statusupdate.txt",
    "engineering":  "my docs/copilot/manifold4_slidedeck.txt",
    "cto":          "my docs/copilot/manifold4_slidedeck_cto.txt",
}

OUTPUT_DIR = "my docs/pdf exports"


# ---------------------------------------------------------------------------
# PDF class
# ---------------------------------------------------------------------------
class DeckPDF(FPDF):
    def __init__(self, deck_title):
        super().__init__(orientation="L", unit="mm", format="A4")
        self.deck_title = deck_title
        self.set_auto_page_break(auto=False)
        self.set_margins(18, 18, 18)

    def header(self):
        # Thin top bar
        self.set_fill_color(30, 30, 30)
        self.rect(0, 0, 297, 8, "F")
        self.set_xy(18, 1.5)
        self.set_font("Helvetica", "B", 7)
        self.set_text_color(200, 200, 200)
        self.cell(0, 5, "AURA PROJECT  |  " + self.deck_title.upper(), ln=0, align="L")
        self.set_text_color(0, 0, 0)

    def footer(self):
        self.set_y(-10)
        self.set_font("Helvetica", "", 7)
        self.set_text_color(160, 160, 160)
        self.cell(0, 5, f"Page {self.page_no()}  |  Confidential", align="C")
        self.set_text_color(0, 0, 0)


# ---------------------------------------------------------------------------
# Text rendering helpers
# ---------------------------------------------------------------------------
ACCENT = (15, 100, 180)      # blue for section labels
SCRIPT_BG = (245, 245, 245)  # light grey for script box


def render_slide(pdf: DeckPDF, slide_title: str, content_lines: list[str], script_text: str, image_note: str):
    """
    Renders a single slide onto the current PDF page.

    Layout (landscape A4, 297 x 210mm):
        - Dark header bar (8mm, rendered by DeckPDF.header())
        - Slide title (bold, 16pt) with accent-coloured divider line
        - 'SLIDE CONTENT' label in accent colour
        - Bullet content block (left column if images present, full width otherwise)
        - Optional image pane (right column, stacked vertically if multiple images)
        - Speaking script box (light grey, italic, bottom portion of page)
        - Footer with page number (rendered by DeckPDF.footer())

    If image filenames are listed in image_note but the files do not exist on
    disk, a placeholder box is drawn instead (blue-tinted with '[ image not found ]').

    Parameters
    ----------
    pdf           : DeckPDF instance
    slide_title   : str  - display title (without 'Slide N:' prefix)
    content_lines : list of str  - raw lines from the Manifold 1 section
    script_text   : str  - speaking script from the Manifold 2 section
    image_note    : str  - IMAGE INSERT line from the source file, containing
                          one or more 'scripts/viz/*.png' paths
    """
    pdf.add_page()

    page_w = 261   # 297 - 18 - 18
    page_h = 190   # usable height (210 - 8 header - 12 footer margins)
    y_start = 12

    # ---- Slide title ----
    pdf.set_xy(18, y_start)
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(30, 30, 30)
    pdf.cell(page_w, 9, slide_title, ln=1)

    # Divider line under title
    y = pdf.get_y()
    pdf.set_draw_color(*ACCENT)
    pdf.set_line_width(0.5)
    pdf.line(18, y, 279, y)
    pdf.ln(3)

    # ---- Manifold 1 label ----
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(*ACCENT)
    pdf.cell(page_w, 5, "SLIDE CONTENT", ln=1)
    pdf.set_text_color(30, 30, 30)

    # ---- Content bullets ----
    content_top = pdf.get_y()

    # If there's an image note, split page vertically: bullets left, image placeholder right
    if image_note:
        content_width = page_w * 0.55
        img_width     = page_w * 0.40
        img_x         = 18 + content_width + page_w * 0.05
    else:
        content_width = page_w
        img_width     = 0
        img_x         = 0

    pdf.set_xy(18, content_top)
    for line in content_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("IMAGE INSERT"):
            continue
        # Indent detection
        raw_indent = len(line) - len(line.lstrip())
        if raw_indent >= 6:
            x_off = 30
            symbol = "-"
            font_style = ""
            font_size = 9
        elif raw_indent >= 2:
            x_off = 24
            symbol = "-"
            font_style = ""
            font_size = 10
        else:
            x_off = 18
            symbol = "-"
            font_style = "B" if not stripped.startswith("-") else ""
            font_size = 10

        # Remove leading dash/bullet from line if present
        text = stripped.lstrip("-").strip()
        if not text:
            continue

        pdf.set_x(x_off)
        pdf.set_font("Helvetica", font_style, font_size)
        bullet_char = "-  " if raw_indent >= 2 else "   "
        pdf.multi_cell(content_width - (x_off - 18), 5.5, f"{bullet_char}{text}", ln=1)
        if pdf.get_y() > 165:
            break

    # ---- Embedded images ----
    if image_note:
        filenames = re.findall(r"scripts/viz/\S+\.png", image_note)
        existing = [fn for fn in filenames if os.path.exists(fn)]

        box_y = content_top
        box_h = 72

        if existing:
            # Stack images vertically inside the right column; one image or a grid
            img_count = len(existing)
            each_h = box_h / img_count
            for idx, fn in enumerate(existing):
                img_y = box_y + idx * each_h
                # Maintain aspect ratio within the allocated cell
                try:
                    pdf.image(fn, x=img_x, y=img_y, w=img_width, h=each_h - 1)
                except Exception:
                    pass  # skip silently if image unreadable
        else:
            # Fallback plain box if images not found
            pdf.set_fill_color(230, 235, 245)
            pdf.set_draw_color(*ACCENT)
            pdf.set_line_width(0.4)
            pdf.rect(img_x, box_y, img_width, box_h, "DF")
            pdf.set_xy(img_x + 2, box_y + box_h / 2 - 3)
            pdf.set_font("Helvetica", "I", 8)
            pdf.set_text_color(120, 120, 160)
            pdf.cell(img_width - 4, 5, "[ image not found ]", align="C")
        pdf.set_text_color(30, 30, 30)

    # ---- Script box ----
    script_y = max(pdf.get_y() + 4, content_top + 75)
    script_y = min(script_y, 148)   # keep it above footer

    script_box_h = 190 - script_y + 10
    pdf.set_fill_color(*SCRIPT_BG)
    pdf.set_draw_color(200, 200, 200)
    pdf.set_line_width(0.3)
    pdf.rect(18, script_y, page_w, script_box_h, "DF")

    pdf.set_xy(20, script_y + 2)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_text_color(*ACCENT)
    pdf.cell(page_w - 4, 5, "SPEAKING SCRIPT", ln=1)

    pdf.set_x(20)
    pdf.set_font("Helvetica", "I", 9)
    pdf.set_text_color(50, 50, 50)
    clean_script = script_text.strip().strip('"')
    pdf.multi_cell(page_w - 4, 5, clean_script, ln=1)
    pdf.set_text_color(30, 30, 30)


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------
def parse_deck(text: str) -> list[dict]:
    """
    Parses the Aura slide deck text format into a list of slide dicts.

    Expected source file format::

        Slide 1: Title Here
        Manifold 1 (Slide Content):
          - bullet point
            - sub-bullet
        IMAGE INSERT scripts/viz/myimage.png
        Manifold 2 (Speaking Script): "Spoken words here..."

        Slide 2: Next Title
        ...

    Returns
    -------
    list of dicts, each with keys:
        title         : str  - slide display title (Slide N: prefix stripped)
        content_lines : list of str  - lines from Manifold 1 block
        script        : str  - text from Manifold 2 block
        image_note    : str  - raw IMAGE INSERT line (may contain PNG paths)
    """
    slides = []
    # Split the full text on lines that begin a new slide heading.
    # re.split with a lookahead keeps the 'Slide N:' prefix on each block.
    blocks = re.split(r"\n(?=Slide \d+:)", text)
    for block in blocks:
        if not block.strip().startswith("Slide"):
            continue
        lines = block.splitlines()
        title_line = lines[0].strip()
        # Remove "Slide N: " prefix for the display title
        title = re.sub(r"^Slide \d+:\s*", "", title_line)

        content_lines = []
        script_text   = ""
        image_note    = ""
        mode          = "content"

        for line in lines[1:]:
            if line.strip().startswith("Manifold 1 (Slide Content):"):
                mode = "content"
                continue
            if line.strip().startswith("Manifold 2 (Speaking Script):"):
                mode = "script"
                # Script may start on same line
                after = line.split(":", 1)[1].strip()
                if after:
                    script_text = after
                continue
            if line.strip().startswith("IMAGE INSERT"):
                mode = "image"
                image_note = line
                continue

            if mode == "content":
                content_lines.append(line)
            elif mode == "script":
                script_text += " " + line.strip()
            elif mode == "image":
                image_note += " " + line.strip()

        slides.append({
            "title":         title,
            "content_lines": content_lines,
            "script":        script_text.strip(),
            "image_note":    image_note.strip(),
        })

    return slides


# ---------------------------------------------------------------------------
# Cover page
# ---------------------------------------------------------------------------
def add_cover(pdf: DeckPDF, deck_title: str, subtitle: str):
    """
    Adds a full-bleed dark cover page to the PDF.

    Layout: Near-black (#0F1932) background, centred AURA PROJECT title,
    deck display name in blue-tinted colour, subtitle in light grey italic,
    and a confidential date line at the bottom.

    Parameters
    ----------
    pdf        : DeckPDF instance
    deck_title : str  - e.g. 'Status Update Deck'
    subtitle   : str  - e.g. 'Sprint Review / Blocker Identification'
    """
    pdf.add_page()
    pdf.set_fill_color(15, 25, 50)
    pdf.rect(0, 0, 297, 210, "F")

    pdf.set_y(70)
    pdf.set_font("Helvetica", "B", 28)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(0, 14, "AURA PROJECT", align="C", ln=1)

    pdf.set_font("Helvetica", "", 16)
    pdf.set_text_color(130, 170, 230)
    pdf.cell(0, 10, deck_title, align="C", ln=1)

    pdf.ln(4)
    pdf.set_font("Helvetica", "I", 11)
    pdf.set_text_color(180, 180, 180)
    pdf.cell(0, 8, subtitle, align="C", ln=1)

    pdf.ln(10)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(120, 120, 120)
    pdf.cell(0, 6, "April 19, 2026  |  Confidential", align="C", ln=1)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    """
    CLI entry point. Selects, parses, and exports an Aura slide deck to PDF.

    Usage::

        python scripts/tooling/export_deck_pdf.py                   # default: statusupdate
        python scripts/tooling/export_deck_pdf.py --deck engineering
        python scripts/tooling/export_deck_pdf.py --deck cto
        python scripts/tooling/export_deck_pdf.py --file path/to/deck.txt

    Output is saved to my docs/pdf exports/aura_<deck_key>.pdf.
    Images referenced in IMAGE INSERT lines must exist at their paths for
    them to render; otherwise a placeholder box is drawn.
    """
    parser = argparse.ArgumentParser(description="Export Aura slide deck to PDF")
    parser.add_argument("--deck", choices=list(DECK_FILES.keys()), default="statusupdate",
                        help="Which deck to export (default: statusupdate)")
    parser.add_argument("--file", default=None,
                        help="Path to a specific deck text file (overrides --deck)")
    args = parser.parse_args()

    if args.file:
        src_path = args.file
        deck_key = os.path.splitext(os.path.basename(src_path))[0]
    else:
        deck_key = args.deck
        src_path = DECK_FILES[deck_key]

    if not os.path.exists(src_path):
        print(f"ERROR: File not found: {src_path}")
        return

    with open(src_path, "r", encoding="utf-8") as f:
        text = f.read()

    slides = parse_deck(text)
    if not slides:
        print("No slides found. Check the file format.")
        return

    # Deck display names
    deck_labels = {
        "statusupdate": ("Status Update Deck", "Sprint Review / Blocker Identification"),
        "engineering":  ("Engineering Team Deck", "Full Technical Presentation"),
        "cto":          ("CTO Briefing Deck", "Executive Status and Decision Review"),
    }
    display_name, subtitle = deck_labels.get(deck_key, (deck_key, ""))

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    out_path = os.path.join(OUTPUT_DIR, f"aura_{deck_key}.pdf")

    pdf = DeckPDF(deck_title=display_name)
    add_cover(pdf, display_name, subtitle)

    for slide in slides:
        render_slide(
            pdf,
            slide_title=slide["title"],
            content_lines=slide["content_lines"],
            script_text=slide["script"],
            image_note=slide["image_note"],
        )

    pdf.output(out_path)
    print(f"Exported: {out_path}  ({len(slides)} slides)")


if __name__ == "__main__":
    main()
