"""
Generate Slide 11 flowchart: Detected Landmarks → Fit Graph → Comfort Spec
Output: scripts/outputs/slide11_fitgraph_flow.png  (300 dpi, white background)
"""

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parents[2] / "scripts" / "outputs"
OUT_DIR.mkdir(parents=True, exist_ok=True)
OUT_PATH = OUT_DIR / "slide11_fitgraph_flow.png"

# ── Colour palette ──────────────────────────────────────────────────────────
C_DETECT   = "#1B3A6B"   # deep navy   — detector
C_VALID    = "#1B3A6B"   # deep navy   — validator
C_GATES    = "#0F6B5E"   # teal        — fit graph / gates
C_GATE_BG  = "#E6F4F1"   # light teal  — gate rows
C_SPEC     = "#4A235A"   # purple      — comfort spec
C_FACTORY  = "#7B2D00"   # dark orange — factory
C_TEXT_LT  = "#FFFFFF"
C_TEXT_DK  = "#1A1A1A"
C_ARROW    = "#555555"
C_BORDER   = "#CCCCCC"

FIG_W, FIG_H = 11.0, 13.5
FONT = "DejaVu Sans"

fig, ax = plt.subplots(figsize=(FIG_W, FIG_H))
ax.set_xlim(0, 1)
ax.set_ylim(0, 1)
ax.axis("off")
fig.patch.set_facecolor("white")

# ── Helper: rounded box with header + body lines ─────────────────────────────
def draw_box(ax, x, y, w, h, title, subtitle=None,
             bg="#1B3A6B", fg=C_TEXT_LT, radius=0.018, fontsize=11):
    box = FancyBboxPatch((x, y), w, h,
                         boxstyle=f"round,pad=0,rounding_size={radius}",
                         linewidth=1.4, edgecolor=bg,
                         facecolor=bg, zorder=3)
    ax.add_patch(box)
    cy = y + h / 2 + (0.012 if subtitle else 0)
    ax.text(x + w / 2, cy, title,
            ha="center", va="center", fontsize=fontsize, fontweight="bold",
            color=fg, fontfamily=FONT, zorder=4)
    if subtitle:
        ax.text(x + w / 2, y + h / 2 - 0.022, subtitle,
                ha="center", va="center", fontsize=8.5,
                color=fg, fontfamily=FONT, alpha=0.88, zorder=4)

def draw_arrow(ax, x, y_top, y_bot, label=""):
    mid_y = (y_top + y_bot) / 2
    ax.annotate("", xy=(x, y_bot + 0.004), xytext=(x, y_top - 0.004),
                arrowprops=dict(arrowstyle="-|>", color=C_ARROW,
                                lw=1.8, mutation_scale=16),
                zorder=2)
    if label:
        ax.text(x + 0.025, mid_y, label,
                ha="left", va="center", fontsize=8, color="#555555",
                fontfamily=FONT, style="italic", zorder=4)

# ── Layout constants ─────────────────────────────────────────────────────────
CX   = 0.14   # left edge of main boxes
BW   = 0.72   # box width
ARR  = 0.50   # arrow x

# Rows (y = bottom edge of each box, working top→bottom)
Y5   = 0.870   # detect_landmarks
H5   = 0.070

Y4   = 0.745   # landmark_validator
H4   = 0.062

Y3   = 0.470   # fit_graph outer box (contains gates)
H3   = 0.220

Y2   = 0.330   # comfort spec
H2   = 0.070

Y1   = 0.185   # JSON Tech Pack
H1   = 0.060

Y0   = 0.055   # Factory
H0   = 0.060

# ── Nodes ────────────────────────────────────────────────────────────────────

# 1 ── detect_landmarks.py
draw_box(ax, CX, Y5, BW, H5,
         "detect_landmarks.py",
         "11 landmark points  ·  33 coordinates  ·  metres",
         bg=C_DETECT, fontsize=12)

# arrow
draw_arrow(ax, ARR, Y5, Y4 + H4, "mesh geometry →\nlandmark coords")

# 2 ── landmark_validator.py
draw_box(ax, CX, Y4, BW, H4,
         "landmark_validator.py",
         "Biological Feasibility Check  →  PASS / SOFT_FLAG / HARD_REJECT",
         bg=C_VALID, fontsize=11)

# arrow
draw_arrow(ax, ARR, Y4, Y3 + H3, "validated\nlandmarks")

# 3 ── fit_graph.py outer container
outer = FancyBboxPatch((CX - 0.01, Y3 - 0.01), BW + 0.02, H3 + 0.025,
                       boxstyle="round,pad=0,rounding_size=0.018",
                       linewidth=1.8, edgecolor=C_GATES, facecolor="#F0FAF8",
                       zorder=2)
ax.add_patch(outer)
ax.text(CX + BW / 2, Y3 + H3 + 0.008,
        "fit_graph.py", ha="center", va="bottom",
        fontsize=12, fontweight="bold", color=C_GATES, fontfamily=FONT, zorder=4)

# Gate rows inside fit_graph
gates = [
    ("Gate 1  — Apex Detector",
     "nipple L/R · IMF midpoint · MAL L/R",
     "→  B4  D1  C1  C4L  C4R  E7"),
    ("Gate 2  — IMF Arc",
     "IMF left · IMF right · IMF midpoint",
     "→  D2  D3  D4"),
    ("Gate 3  — Circumference Slices",
     "IMF midpoint Y  (underbust)  ·  nipple midpoint Y  (bust)",
     "→  A1  A2  A3"),
    ("Gate 4  — Shoulder Anchor",
     "shoulder L/R",
     "→  E5     (Sprint 7)"),
]

gate_h   = 0.045
gate_gap = 0.007
gx = CX + 0.01
gw = BW - 0.02
gy = Y3 + H3 - gate_h  # start from top

for i, (gtitle, ginput, gout) in enumerate(gates):
    bg_col = C_GATE_BG if i % 2 == 0 else "#FFFFFF"
    grect = FancyBboxPatch((gx, gy), gw, gate_h,
                           boxstyle="round,pad=0,rounding_size=0.010",
                           linewidth=0.8, edgecolor=C_GATES, facecolor=bg_col,
                           zorder=3)
    ax.add_patch(grect)
    # Gate title (left)
    ax.text(gx + 0.012, gy + gate_h / 2 + 0.008, gtitle,
            ha="left", va="center", fontsize=8.8, fontweight="bold",
            color=C_GATES, fontfamily=FONT, zorder=4)
    # Input label
    ax.text(gx + 0.012, gy + gate_h / 2 - 0.008, f"IN: {ginput}",
            ha="left", va="center", fontsize=7.2, color="#444444",
            fontfamily=FONT, zorder=4)
    # Output badge (right)
    ax.text(gx + gw - 0.012, gy + gate_h / 2, gout,
            ha="right", va="center", fontsize=8,
            color=C_GATES, fontfamily=FONT, fontweight="bold", zorder=4)
    gy -= (gate_h + gate_gap)

# arrow
ax.annotate("", xy=(ARR, Y2 + H2 + 0.003), xytext=(ARR, Y3 - 0.01),
            arrowprops=dict(arrowstyle="-|>", color=C_ARROW,
                            lw=1.8, mutation_scale=16), zorder=2)
ax.text(ARR + 0.025, (Y2 + H2 + Y3) / 2,
        "20 / 21\nmeasurement fields",
        ha="left", va="center", fontsize=8, color="#555555",
        fontfamily=FONT, style="italic", zorder=4)

# 4 ── Comfort Spec
draw_box(ax, CX, Y2, BW, H2,
         "Comfort Spec",
         "27  cs_*  fields  (manufacturer-ready specification)",
         bg=C_SPEC, fontsize=12)

# arrow
draw_arrow(ax, ARR, Y2, Y1 + H1, "serialised\nJSON")

# 5 ── JSON Tech Pack
draw_box(ax, CX, Y1, BW, H1,
         "JSON Tech Pack",
         "Schema-validated · audit trail · Aura metadata",
         bg=C_FACTORY, fontsize=11)

# arrow
draw_arrow(ax, ARR, Y1, Y0 + H0)

# 6 ── Factory
draw_box(ax, CX, Y0, BW, H0,
         "Factory",
         "Pattern grading  ·  cut & sew  ·  size production",
         bg=C_FACTORY, fontsize=11)

# ── Title ────────────────────────────────────────────────────────────────────
ax.text(0.50, 0.965,
        "Detected Landmarks  →  Fit Graph  →  Comfort Spec",
        ha="center", va="center", fontsize=14, fontweight="bold",
        color="#1A1A1A", fontfamily=FONT)
ax.text(0.50, 0.942,
        "Aura Scan-to-Manufacture Pipeline  ·  Stage 2 Data Flow",
        ha="center", va="center", fontsize=9.5,
        color="#666666", fontfamily=FONT)

# ── Legend ───────────────────────────────────────────────────────────────────
legend_items = [
    (C_DETECT,  "Geometry / Detection"),
    (C_GATES,   "Measurement Extraction"),
    (C_SPEC,    "Specification Assembly"),
    (C_FACTORY, "Manufacturing Output"),
]
lx = CX
for col, lbl in legend_items:
    patch = mpatches.Patch(facecolor=col, edgecolor=col, linewidth=0)
    ax.text(lx + 0.018, 0.018, lbl, ha="left", va="center",
            fontsize=7.5, color=col, fontfamily=FONT)
    rect = FancyBboxPatch((lx, 0.008), 0.012, 0.018,
                          boxstyle="round,pad=0,rounding_size=0.004",
                          facecolor=col, edgecolor="none")
    ax.add_patch(rect)
    lx += 0.185

plt.tight_layout(pad=0.2)
fig.savefig(OUT_PATH, dpi=300, bbox_inches="tight",
            facecolor="white", edgecolor="none")
plt.close(fig)
print(f"Saved: {OUT_PATH}")
