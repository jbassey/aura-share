# scripts/tooling/export_comfort_spec.py
#
# ─────────────────────────────────────────────────────────────────────────────
# STAGE 5: MANUFACTURING OUTPUT — COMFORT SPEC EXPORTER
# Version: 1.0.0  |  Created: April 22, 2026
# ─────────────────────────────────────────────────────────────────────────────
#
# PURPOSE:
#   Generates the final Comfort Spec output as:
#     1. CSV  — machine-readable, suitable for factory IT systems / ERP import
#     2. PDF  — human-readable formatted spec sheet for design/QA/factory review
#
#   This script is the last stage of the Aura pipeline. It takes a Fit Graph
#   JSON payload (Stage 2 output, optionally Stage 4 Maddie-adjusted), applies
#   the selected adapter, and writes output files.
#
# PIPELINE POSITION:
#   Stage 1 (Audit) → Stage 2 (Fit Graph) → Stage 4 (Maddie) → Stage 5 (THIS)
#
# USAGE:
#   python scripts/tooling/export_comfort_spec.py \
#       --payload scripts/outputs/fit_graph/FitWomanHOH_fit_graph.json \
#       --adapter generic \
#       --out-dir "my docs/pdf exports" \
#       --formats csv pdf
#
#   Or import and call directly:
#     from scripts.tooling.export_comfort_spec import export_comfort_spec
#     export_comfort_spec(payload_path, adapter_id="generic", out_dir="my docs/pdf exports")
#
# OUTPUT FILE NAMING:
#   <scan_id>_comfort_spec_<adapter_id>_<YYYYMMDD_HHmmss>.csv
#   <scan_id>_comfort_spec_<adapter_id>_<YYYYMMDD_HHmmss>.pdf
#
# FALLBACK BEHAVIOUR:
#   If the primary output path is locked (e.g. PDF open in Acrobat), a
#   timestamped fallback path is used — same behaviour as export_status_pdf.py.
#
# DEPENDENCIES:
#   - fpdf2 (already installed in aura env: pip install fpdf2)
#   - scripts/adapters/adapter_base.py   (build_comfort_spec, AdapterBase)
#   - scripts/adapters/adapter_generic.py (GenericAdapter)
#
# ADDING A NEW PARTNER ADAPTER:
#   1. Create scripts/adapters/adapter_<partner_id>.py subclassing AdapterBase
#   2. Create scripts/adapters/mappings/<partner_id>_mapping.json
#   3. Register in ADAPTER_REGISTRY below
#   4. Run: python export_comfort_spec.py --adapter <partner_id> ...
#
# ─────────────────────────────────────────────────────────────────────────────

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

# Allow direct execution from project root without installing as a package
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.adapters.adapter_base import AdapterBase, build_comfort_spec
from scripts.adapters.adapter_generic import GenericAdapter

# ─────────────────────────────────────────────────────────────────────────────
# ADAPTER REGISTRY
# Maps adapter ID strings (used on CLI and in metadata) to adapter classes.
# Add new partner adapters here when they are created in Sprint 7+.
# ─────────────────────────────────────────────────────────────────────────────
ADAPTER_REGISTRY: dict[str, type[AdapterBase]] = {
    "generic": GenericAdapter,
    # Future entries:
    # "vs_hoplun": VSHopLunAdapter,  # Victoria's Secret / HOP LUN (Sprint 7)
    # "partner_x": PartnerXAdapter,  # Add when sewing firm confirmed
}

# Default output directory (relative to project root).
DEFAULT_OUT_DIR = Path("my docs") / "pdf exports"

# CSV column order — matches the translate() row dict keys.
CSV_COLUMNS = ["field", "code", "name", "value", "unit", "tol_plus", "tol_minus", "note"]


# ─────────────────────────────────────────────────────────────────────────────
# CSV EXPORT
# ─────────────────────────────────────────────────────────────────────────────

def export_csv(rows: list[dict], metadata: dict, out_path: Path) -> Path:
    """Write Comfort Spec rows to a CSV file.

    The CSV includes:
      - A header block with scan metadata (scan_id, version, verdict, adapter)
      - A blank separator row
      - Column headers
      - One row per measurement field
      - Deferred fields included with value=DEFERRED and a note

    Args:
        rows     : List of row dicts from adapter.translate().
        metadata : Dict from adapter.get_metadata().
        out_path : Target CSV file path.

    Returns:
        The path that was actually written (may be a fallback path if locked).
    """
    # Attempt primary path; fall back to timestamped if locked
    actual_path = _resolve_output_path(out_path)

    with open(actual_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)

        # ── Metadata header block ──────────────────────────────────────────
        # Written as key,value pairs so the file is both human-readable at the
        # top and machine-parseable below the blank separator row.
        writer.writerow(["# AURA COMFORT SPEC — CANONICAL OUTPUT"])
        writer.writerow(["# Generated", datetime.now().strftime("%Y-%m-%d %H:%M:%S")])
        writer.writerow(["# Scan ID",        metadata.get("scan_id",         "unknown")])
        writer.writerow(["# Fit Graph Ver",  metadata.get("fit_graph_ver",   "unknown")])
        writer.writerow(["# QA Verdict",     metadata.get("overall_verdict", "UNKNOWN")])
        writer.writerow(["# Adapter",        metadata.get("adapter",         "unknown")])
        writer.writerow(["# Partner ID",     metadata.get("partner_id",      "generic")])

        # Maddie offsets — serialise dict as compact JSON string in one cell
        maddie = metadata.get("maddie_offsets", {})
        writer.writerow(["# Maddie Offsets", json.dumps(maddie) if maddie else "none"])
        writer.writerow([])  # blank separator

        # ── Column headers ─────────────────────────────────────────────────
        writer.writerow(CSV_COLUMNS)

        # ── Measurement rows ───────────────────────────────────────────────
        for row in rows:
            # Format value: None → "DEFERRED" for readability
            val = row["value"]
            val_str = f"{val:.2f}" if isinstance(val, (int, float)) else ("DEFERRED" if val is None else str(val))

            writer.writerow([
                row["field"],
                row["code"],
                row["name"],
                val_str,
                row["unit"],
                f"{row['tol_plus']:.2f}" if row["tol_plus"] else "0.00",
                f"{row['tol_minus']:.2f}" if row["tol_minus"] else "0.00",
                row["note"],
            ])

    if actual_path != out_path:
        print(f"  [CSV] Primary path locked; wrote fallback: {actual_path}")
    else:
        print(f"  [CSV] Written: {actual_path}")

    return actual_path


# ─────────────────────────────────────────────────────────────────────────────
# PDF EXPORT
# ─────────────────────────────────────────────────────────────────────────────

def export_pdf(rows: list[dict], metadata: dict, out_path: Path) -> Path:
    """Write Comfort Spec rows to a formatted PDF spec sheet.

    Layout:
      - Page header: title + scan metadata
      - One section per component group (Band, Cup, Wire, Gore, Strap, Asymmetry)
      - Each row: display name | code | value + unit | ± tolerance | note
      - Footer: QA verdict + generation timestamp

    Uses fpdf2, consistent with existing export_status_pdf.py tooling.

    Args:
        rows     : List of row dicts from adapter.translate().
        metadata : Dict from adapter.get_metadata().
        out_path : Target PDF file path.

    Returns:
        The path that was actually written (may be a fallback if locked).
    """
    try:
        from fpdf import FPDF
    except ImportError:
        print("  [PDF] fpdf2 not installed. Run: pip install fpdf2")
        return out_path

    actual_path = _resolve_output_path(out_path)

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_margins(15, 15, 15)

    # ── Page title ────────────────────────────────────────────────────────
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "AURA COMFORT SPEC", ln=True, align="C")

    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(100, 100, 100)
    pdf.cell(0, 5, "Canonical Manufacturing Output - Pre-Partner Confirmation", ln=True, align="C")
    pdf.ln(3)

    # ── Metadata block ────────────────────────────────────────────────────
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(0, 0, 0)
    pdf.set_fill_color(240, 240, 240)
    pdf.cell(0, 6, "SCAN METADATA", ln=True, fill=True)

    pdf.set_font("Helvetica", "", 8)
    meta_lines = [
        ("Scan ID",        metadata.get("scan_id",         "unknown")),
        ("Fit Graph Ver",  metadata.get("fit_graph_ver",   "unknown")),
        ("QA Verdict",     metadata.get("overall_verdict", "UNKNOWN")),
        ("Adapter",        metadata.get("adapter",         "unknown")),
        ("Partner",        metadata.get("partner_id",      "generic")),
        ("Generated",      datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    ]
    for label, value in meta_lines:
        pdf.cell(45, 5, f"  {label}:", border=0)
        pdf.cell(0,  5, str(value), ln=True)
    pdf.ln(4)

    # ── Measurement sections — grouped by component ───────────────────────
    # Group rows by their field prefix to create visual sections.
    # Order matches the canonical group order defined in adapter_base.py.
    group_labels = {
        "band":      "A - BAND",
        "cup":       "B - CUP",
        "wire":      "C - WIRE CHANNEL",
        "gore":      "D - GORE",
        "strap":     "E - STRAP",
        "asymmetry": "F - ASYMMETRY",
    }

    # Determine group for each row by matching cs_field prefix to group members
    from scripts.adapters.adapter_base import CANONICAL_FIELD_GROUPS
    field_to_group = {
        f: g
        for g, fields in CANONICAL_FIELD_GROUPS.items()
        for f in fields
    }

    # Sort rows into groups
    grouped: dict[str, list[dict]] = {g: [] for g in group_labels}
    for row in rows:
        g = field_to_group.get(row["field"], "asymmetry")
        if g in grouped:
            grouped[g].append(row)

    # Column widths are sized to the printable page width so rows never clip.
    # Effective page width on A4 with 15mm margins is ~180mm.
    epw = pdf.w - pdf.l_margin - pdf.r_margin
    col_w = [
        epw * 0.31,  # Measurement
        epw * 0.10,  # Code
        epw * 0.16,  # Value
        epw * 0.16,  # Tolerance
        epw * 0.27,  # Note (wraps)
    ]

    for group_key, group_label in group_labels.items():
        group_rows = grouped.get(group_key, [])
        if not group_rows:
            continue

        # Section header
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_fill_color(220, 230, 245)
        pdf.set_text_color(0, 0, 0)
        pdf.cell(0, 6, f"  {group_label}", ln=True, fill=True)

        # Column sub-headers
        pdf.set_font("Helvetica", "B", 7)
        pdf.set_fill_color(245, 245, 245)
        pdf.set_text_color(80, 80, 80)
        for i, header in enumerate(["Measurement", "Code", "Value", "Tolerance", "Note"]):
            pdf.cell(col_w[i], 5, header, border="B", fill=True)
        pdf.ln()

        # Data rows
        pdf.set_font("Helvetica", "", 7.5)
        pdf.set_text_color(0, 0, 0)
        for row in group_rows:
            line_h = 4.5

            val = row["value"]
            # Format value string
            if isinstance(val, float):
                val_str = f"{val:.1f} {row['unit']}"
            elif val is None:
                val_str = "-"
            else:
                val_str = f"{val} {row['unit']}"

            # Format tolerance string
            tp = row["tol_plus"]
            tm = row["tol_minus"]
            if tp or tm:
                tol_str = f"+{tp:.1f} / -{tm:.1f} mm"
            else:
                tol_str = "-"

            # Colour-code deferred rows in light grey
            is_deferred = row["note"].startswith("DEFERRED")
            if is_deferred:
                pdf.set_text_color(160, 160, 160)
            else:
                pdf.set_text_color(0, 0, 0)

            # Keep row content inside page width; let note wrap to extra lines.
            row_y = pdf.get_y()
            row_x = pdf.l_margin
            note_display = row["note"] or ""

            # Add a page before row if near bottom, so wrapped notes don't split badly.
            if row_y > (pdf.page_break_trigger - 12):
                pdf.add_page()
                row_y = pdf.get_y()

            pdf.set_xy(row_x, row_y)
            pdf.cell(col_w[0], line_h, f"  {row['name'][:46]}", border=0)

            pdf.set_xy(row_x + col_w[0], row_y)
            pdf.cell(col_w[1], line_h, row["code"] or "-", border=0, align="C")

            pdf.set_xy(row_x + col_w[0] + col_w[1], row_y)
            pdf.cell(col_w[2], line_h, val_str, border=0, align="R")

            pdf.set_xy(row_x + col_w[0] + col_w[1] + col_w[2], row_y)
            pdf.cell(col_w[3], line_h, tol_str, border=0, align="C")

            note_x = row_x + col_w[0] + col_w[1] + col_w[2] + col_w[3]
            pdf.set_xy(note_x, row_y)
            pdf.multi_cell(col_w[4], line_h, note_display, border=0)

            # Advance to the tallest cell height for the next row.
            row_h = max(line_h, pdf.get_y() - row_y)
            pdf.set_y(row_y + row_h)

        pdf.ln(2)

    # ── Footer ────────────────────────────────────────────────────────────
    pdf.set_font("Helvetica", "I", 7)
    pdf.set_text_color(120, 120, 120)
    verdict = metadata.get("overall_verdict", "UNKNOWN")
    # Colour-code verdict
    if verdict == "PASS":
        pdf.set_text_color(0, 120, 0)
    elif verdict == "WARN":
        pdf.set_text_color(180, 100, 0)
    elif verdict == "FAIL":
        pdf.set_text_color(180, 0, 0)
    pdf.cell(0, 5,
             f"QA Verdict: {verdict}  |  Aura Comfort Spec v1.0  |  "
             f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M')}  |  "
             "CONFIDENTIAL - NOT FOR DISTRIBUTION",
             ln=True, align="C")

    # Save PDF — with locked-file fallback (same pattern as export_status_pdf.py)
    try:
        pdf.output(str(actual_path))
    except PermissionError:
        # Primary path locked (e.g. open in Acrobat).
        # Write to a timestamped fallback so work is never lost.
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        fallback = actual_path.parent / (actual_path.stem + f"_{ts}.pdf")
        pdf.output(str(fallback))
        print(f"  [PDF] Primary locked; wrote fallback: {fallback}")
        return fallback

    if actual_path != out_path:
        print(f"  [PDF] Primary path locked; wrote fallback: {actual_path}")
    else:
        print(f"  [PDF] Written: {actual_path}")

    return actual_path


# ─────────────────────────────────────────────────────────────────────────────
# MAIN EXPORT FUNCTION
# ─────────────────────────────────────────────────────────────────────────────

def export_comfort_spec(
    payload_path: str | Path,
    adapter_id: str = "generic",
    out_dir: str | Path = DEFAULT_OUT_DIR,
    formats: list[str] | None = None,
) -> dict[str, Path]:
    """Run the full Stage 5 export: Fit Graph JSON → Comfort Spec CSV + PDF.

    Loads the Fit Graph JSON payload, builds the canonical Comfort Spec,
    runs the selected adapter's translate(), then exports CSV and/or PDF.

    Args:
        payload_path : Path to Fit Graph JSON output file (from fit_graph.py).
        adapter_id   : Adapter identifier (key in ADAPTER_REGISTRY).
                       Defaults to "generic" (canonical mm, no partner codes).
        out_dir      : Output directory. Defaults to "my docs/pdf exports".
        formats      : List of output formats: ["csv"], ["pdf"], or ["csv","pdf"].
                       Defaults to both.

    Returns:
        Dict of format -> actual output path written.
        e.g. {"csv": Path(...), "pdf": Path(...)}

    Raises:
        FileNotFoundError : If payload_path does not exist.
        KeyError          : If adapter_id is not in ADAPTER_REGISTRY.
    """
    if formats is None:
        formats = ["csv", "pdf"]

    payload_path = Path(payload_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # ── Load Fit Graph JSON payload ────────────────────────────────────────
    if not payload_path.exists():
        raise FileNotFoundError(f"Fit Graph payload not found: {payload_path}")

    with open(payload_path, encoding="utf-8") as f:
        fit_graph_payload = json.load(f)

    print(f"\n[Comfort Spec Export]")
    print(f"  Payload  : {payload_path.name}")
    print(f"  Adapter  : {adapter_id}")
    print(f"  Formats  : {', '.join(formats)}")

    # ── Instantiate adapter ────────────────────────────────────────────────
    if adapter_id not in ADAPTER_REGISTRY:
        raise KeyError(
            f"Adapter '{adapter_id}' not found. "
            f"Available: {list(ADAPTER_REGISTRY.keys())}"
        )
    adapter = ADAPTER_REGISTRY[adapter_id]()

    # ── Build canonical Comfort Spec ───────────────────────────────────────
    comfort_spec = adapter.build_comfort_spec(fit_graph_payload)

    # ── Validate: warn on missing required fields ──────────────────────────
    missing = adapter.validate(comfort_spec)
    if missing:
        print(f"  [WARN] Missing required fields: {missing}")
    else:
        print(f"  [OK] All required fields present")

    # ── Translate to output rows ───────────────────────────────────────────
    rows     = adapter.translate(comfort_spec)
    metadata = adapter.get_metadata(comfort_spec)

    # ── Build output file stem ─────────────────────────────────────────────
    scan_id = comfort_spec.get("cs_scan_id", "unknown")
    # Sanitise scan_id for use in filenames (remove extension, replace spaces)
    scan_stem = Path(scan_id).stem.replace(" ", "_")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_name = f"{scan_stem}_comfort_spec_{adapter_id}_{ts}"

    outputs: dict[str, Path] = {}

    # ── Write CSV ──────────────────────────────────────────────────────────
    if "csv" in formats:
        csv_path = out_dir / f"{base_name}.csv"
        outputs["csv"] = export_csv(rows, metadata, csv_path)

    # ── Write PDF ──────────────────────────────────────────────────────────
    if "pdf" in formats:
        pdf_path = out_dir / f"{base_name}.pdf"
        outputs["pdf"] = export_pdf(rows, metadata, pdf_path)

    print(f"  Done.\n")
    return outputs


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def _resolve_output_path(desired_path: Path) -> Path:
    """Return desired_path if writable, or a timestamped fallback.

    Handles the case where a file is open in Acrobat or another process has
    a lock on it.  Mirrors the fallback pattern used in export_status_pdf.py.

    Args:
        desired_path: The intended output path.

    Returns:
        desired_path if it can be created, otherwise a timestamped variant.
    """
    if not desired_path.exists():
        return desired_path  # Does not exist → safe to create

    # Try opening for append to test for lock (works on Windows and Unix)
    try:
        with open(desired_path, "a"):
            pass
        return desired_path
    except PermissionError:
        # File is locked — generate a timestamped fallback
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        return desired_path.parent / f"{desired_path.stem}_{ts}{desired_path.suffix}"


# ─────────────────────────────────────────────────────────────────────────────
# CLI ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Aura Stage 5 - Export Comfort Spec from Fit Graph JSON payload"
    )
    parser.add_argument(
        "--payload", required=True,
        help="Path to Fit Graph JSON file (e.g. scripts/outputs/fit_graph/FitWomanHOH_fit_graph.json)"
    )
    parser.add_argument(
        "--adapter", default="generic",
        choices=list(ADAPTER_REGISTRY.keys()),
        help="Adapter ID (default: generic)"
    )
    parser.add_argument(
        "--out-dir", default=str(DEFAULT_OUT_DIR),
        help="Output directory (default: my docs/pdf exports)"
    )
    parser.add_argument(
        "--formats", nargs="+", default=["csv", "pdf"],
        choices=["csv", "pdf"],
        help="Output formats to generate (default: csv pdf)"
    )

    args = parser.parse_args()

    results = export_comfort_spec(
        payload_path=args.payload,
        adapter_id=args.adapter,
        out_dir=args.out_dir,
        formats=args.formats,
    )

    for fmt, path in results.items():
        print(f"  {fmt.upper()} => {path}")
