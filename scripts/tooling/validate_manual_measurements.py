"""
validate_manual_measurements.py
===============================
Compare Aura-generated Comfort Spec values against manual on-body measurements
recorded in the "Measurement Tracking Spreadsheet" (VS tech-pack codes).

Flow:
  1. Parse the manual measurement workbook (one row per model, VS codes as columns).
  2. Resolve each model name to scan UUID(s) via the Go Aura master dataset CSV.
  3. Load the generated <scan>_comfort_spec.json for those scans.
  4. Compare manual vs generated per VS code, and write TXT + XLSX reports.

Usage (from project root):
    python scripts/tooling/validate_manual_measurements.py \
        --manual "sample objs/08-31-2026/Measurement Tracking Spreadsheet.xlsx" \
        --csv "sample objs/08-31-2026/drive-download-20260831T193520Z-1-001/Go Aura Results - Master Dataset.csv" \
        --e2e-dir "scripts/outputs/2026-08-31/end_to_end" \
        --out-dir "scripts/outputs/2026-08-31/validation"
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

_HERE = Path(__file__).resolve().parent
_SCRIPTS = _HERE.parent
_ROOT = _SCRIPTS.parent

for _p in (str(_SCRIPTS), str(_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

_IN_TO_MM = 25.4
_CM_TO_MM = 10.0

# VS tech-pack code -> comfort spec mapping.
#   kind: "single" (one value) or "lr" (left/right pair)
#   field: cs_* field compared against the manual value
#   left/right: per-side cs_* fields when the pipeline models sides separately
VS_CODE_MAP: dict[str, dict[str, Any]] = {
    "1271": {"name": "Band relaxed",         "kind": "single", "field": "cs_band_relax_mm"},
    "1266": {"name": "Band extended",        "kind": "single", "field": "cs_band_extend_mm"},
    # 1284/1290 are horizontal wing lengths (cup joint to hook). cs_band_height_mm
    # is a vertical band height, so scoring them against it measures nothing.
    "1284": {"name": "Wing bottom back",     "kind": "lr",     "field": None},
    "1290": {"name": "Wing top back",        "kind": "lr",     "field": None},
    "1252": {"name": "Cup neckline",         "kind": "lr",     "field": "cs_cup_neckline_mm"},
    "1257": {"name": "Cup underarm",         "kind": "lr",     "field": "cs_cup_underarm_mm"},
    "1258": {"name": "Cup/wing seam",        "kind": "lr",     "field": None},
    "1241": {"name": "Across cup",           "kind": "lr",     "field": "cs_across_cup_mm"},
    "1250": {"name": "Cup depth",            "kind": "lr",     "field": "cs_cup_depth_mm"},
    "1263": {"name": "Wire channel",         "kind": "lr",     "field": None,
             "left": "cs_wire_arc_left_mm", "right": "cs_wire_arc_right_mm"},
    "1225": {"name": "Gore top width",       "kind": "single", "field": "cs_gore_top_mm"},
    "1222": {"name": "Gore height",          "kind": "single", "field": "cs_gore_height_mm"},
    "1219": {"name": "Gore bottom width",    "kind": "single", "field": "cs_gore_base_mm"},
    "1239": {"name": "Total strap length",   "kind": "lr",     "field": "cs_strap_len_mm"},
    "1240": {"name": "Back strap placement", "kind": "lr",     "field": "cs_strap_place_mm"},
}

# Order used in the reports.
CODE_ORDER = ["1271", "1266", "1284", "1290", "1252", "1257", "1258",
              "1241", "1250", "1263", "1225", "1222", "1219", "1239", "1240"]


def _resolve(p: str) -> Path:
    path = Path(p)
    return path if path.is_absolute() else (_ROOT / path).resolve()


def _num(val: Any) -> float | None:
    """Return a float, or None for blanks / N/A."""
    if val is None:
        return None
    text = str(val).strip()
    if not text or text.upper() in {"N/A", "NA", "-", "—"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


# ──────────────────────────────────────────────────────────────────────────
# Manual workbook parsing
# ──────────────────────────────────────────────────────────────────────────

def parse_manual_workbook(xlsx_path: Path, sheet: str | None = None) -> dict[str, dict]:
    """Parse the tracking workbook into {model: {code: {"L":v,"R":v,"single":v}}}.

    The template stores VS codes on the row whose first cell is "Model",
    the L/R marker two rows below it, and one model per row after that.
    """
    wb = openpyxl.load_workbook(xlsx_path, data_only=True)
    ws = wb[sheet] if sheet else wb[wb.sheetnames[0]]

    grid = [["" if c is None else str(c).strip() for c in row]
            for row in ws.iter_rows(values_only=True)]

    code_row = next((i for i, row in enumerate(grid)
                     if row and row[0].lower() == "model"), None)
    if code_row is None:
        raise ValueError(f"Could not find a 'Model' header row in {xlsx_path.name}")

    codes = grid[code_row]
    side_row = grid[code_row + 2] if code_row + 2 < len(grid) else []

    # Codes are merged across their L/R pair, so carry each code forward.
    col_code: dict[int, str] = {}
    current = ""
    for idx, raw in enumerate(codes):
        if idx == 0:
            continue
        if raw:
            current = raw
        if current in VS_CODE_MAP:
            col_code[idx] = current

    models: dict[str, dict] = {}
    for row in grid[code_row + 3:]:
        if not row or not row[0]:
            continue
        model = row[0]
        # Guardrail: footnote rows are long sentences, not model names.
        if len(model) > 40:
            continue

        entry: dict[str, dict] = {}
        for idx, code in col_code.items():
            if idx >= len(row):
                continue
            value = _num(row[idx])
            if value is None:
                continue
            side = side_row[idx].upper() if idx < len(side_row) else ""
            slot = "L" if side == "L" else "R" if side == "R" else "single"
            entry.setdefault(code, {})[slot] = value

        if entry:
            models[model] = entry

    return models


# ──────────────────────────────────────────────────────────────────────────
# Scan resolution
# ──────────────────────────────────────────────────────────────────────────

def load_name_to_scans(csv_path: Path) -> dict[str, list[dict]]:
    """Map lowercase first name -> list of scan records from the master CSV."""
    mapping: dict[str, list[dict]] = {}
    with open(csv_path, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            scan_id = (row.get("Scan ID") or "").strip()
            first = (row.get("First Name") or "").strip()
            if not scan_id or not first:
                continue
            mapping.setdefault(first.lower(), []).append({
                "scan_id": scan_id,
                "first_name": first,
                "last_name": (row.get("Last Name") or "").strip(),
                "scan_date": (row.get("Scan Date") or "").strip(),
            })
    return mapping


def load_comfort_specs(e2e_dir: Path) -> dict[str, dict]:
    """Map scan UUID -> comfort spec dict for every generated pack."""
    specs: dict[str, dict] = {}
    if not e2e_dir.exists():
        return specs
    for scan_dir in sorted(d for d in e2e_dir.iterdir() if d.is_dir()):
        spec_path = scan_dir / f"{scan_dir.name}_comfort_spec.json"
        if not spec_path.exists():
            continue
        uuid = scan_dir.name.replace("processed_", "")
        specs[uuid] = json.loads(spec_path.read_text(encoding="utf-8"))
    return specs


# ──────────────────────────────────────────────────────────────────────────
# Unit handling
# ──────────────────────────────────────────────────────────────────────────

def infer_manual_units(models: dict[str, dict], specs_by_model: dict[str, dict]) -> tuple[str, dict]:
    """Infer whether manual values are cm, mm, or inches.

    Chooses the scale whose median generated/manual ratio is closest to 1.0.
    """
    candidates = {"cm": _CM_TO_MM, "in": _IN_TO_MM, "mm": 1.0}
    ratios: dict[str, list[float]] = {k: [] for k in candidates}

    for model, spec in specs_by_model.items():
        entry = models.get(model, {})
        for code, slots in entry.items():
            meta = VS_CODE_MAP.get(code)
            if not meta or not meta.get("field"):
                continue
            generated = spec.get(meta["field"])
            manual = _manual_value(slots)
            if generated is None or manual in (None, 0):
                continue
            for unit, factor in candidates.items():
                converted = manual * factor
                if converted:
                    ratios[unit].append(generated / converted)

    scores = {unit: abs(statistics.median(vals) - 1.0)
              for unit, vals in ratios.items() if vals}
    if not scores:
        return "cm", {}
    best = min(scores, key=scores.get)
    detail = {unit: round(statistics.median(vals), 3)
              for unit, vals in ratios.items() if vals}
    return best, detail


def _manual_value(slots: dict) -> float | None:
    """Collapse a manual L/R pair (or single value) into one number."""
    if "single" in slots:
        return slots["single"]
    sides = [slots[k] for k in ("L", "R") if k in slots]
    return sum(sides) / len(sides) if sides else None


# ──────────────────────────────────────────────────────────────────────────
# Comparison
# ──────────────────────────────────────────────────────────────────────────

def compare(model: str, scan: dict, manual_entry: dict, spec: dict, factor: float) -> list[dict]:
    """Build one comparison row per VS code for a single model/scan pair."""
    rows: list[dict] = []

    for code in CODE_ORDER:
        meta = VS_CODE_MAP.get(code)
        slots = manual_entry.get(code)
        if not meta or not slots:
            continue

        # Wire channel is the one code the pipeline models per side.
        if meta.get("left") and meta.get("right"):
            for slot, field in (("L", meta["left"]), ("R", meta["right"])):
                manual_mm = slots.get(slot)
                if manual_mm is None:
                    continue
                rows.append(_row(model, scan, code, f"{meta['name']} ({slot})",
                                 field, manual_mm * factor, spec.get(field)))
            continue

        field = meta.get("field")
        manual_mm = _manual_value(slots)
        if manual_mm is None:
            continue
        manual_mm *= factor

        if not field:
            rows.append(_row(model, scan, code, meta["name"], None, manual_mm, None,
                             note="No cs_* field mapped yet"))
            continue

        rows.append(_row(model, scan, code, meta["name"], field, manual_mm, spec.get(field)))

    return rows


def _row(model, scan, code, label, field, manual_mm, generated, note="") -> dict:
    delta = pct = None
    if generated is not None and manual_mm:
        delta = round(generated - manual_mm, 1)
        pct = round((generated - manual_mm) / manual_mm * 100.0, 1)
        if not note:
            note = "DEFERRED in spec" if generated is None else ""
    elif generated is None and not note:
        note = "Not produced by pipeline"

    return {
        "model": model,
        "scan_id": scan["scan_id"],
        "scan_date": scan.get("scan_date", ""),
        "vs_code": code,
        "measurement": label,
        "cs_field": field or "—",
        "manual_mm": round(manual_mm, 1) if manual_mm is not None else None,
        "generated_mm": round(generated, 1) if generated is not None else None,
        "delta_mm": delta,
        "pct_error": pct,
        "note": note,
    }


def calibration_table(rows: list[dict]) -> list[dict]:
    """Estimate how much of each field's error is systematic rather than random.

    Fits a single median scale factor per cs_* field and reports the residual
    error after applying it. A large drop means the field tracks the body
    correctly but is offset by a constant, which is a calibration fix rather
    than an algorithm rewrite.
    """
    grouped: dict[tuple, list[dict]] = {}
    for row in rows:
        if row["delta_mm"] is None or not row["manual_mm"]:
            continue
        grouped.setdefault((row["vs_code"], row["measurement"], row["cs_field"]), []).append(row)

    table: list[dict] = []
    for (code, label, field), items in grouped.items():
        ratios = [i["generated_mm"] / i["manual_mm"] for i in items]
        scale = statistics.median(ratios)
        raw = statistics.mean(abs(i["pct_error"]) for i in items)
        post = statistics.mean(
            abs((i["generated_mm"] / scale - i["manual_mm"]) / i["manual_mm"] * 100)
            for i in items
        ) if scale else raw
        table.append({
            "vs_code": code,
            "measurement": label,
            "cs_field": field,
            "n": len(items),
            "raw_mape": round(raw, 1),
            "scale": round(scale, 3),
            "post_cal_mape": round(post, 1),
            "bias_pct": round(statistics.mean(i["pct_error"] for i in items), 1),
        })

    return sorted(table, key=lambda t: t["post_cal_mape"])


def summarize(rows: list[dict]) -> dict:
    """Aggregate accuracy statistics over all comparable rows."""
    compared = [r for r in rows if r["delta_mm"] is not None]
    if not compared:
        return {"compared": 0}

    abs_err = [abs(r["delta_mm"]) for r in compared]
    abs_pct = [abs(r["pct_error"]) for r in compared]
    return {
        "compared": len(compared),
        "unmatched": len(rows) - len(compared),
        "mae_mm": round(statistics.mean(abs_err), 1),
        "median_abs_mm": round(statistics.median(abs_err), 1),
        "mape_pct": round(statistics.mean(abs_pct), 1),
        "median_abs_pct": round(statistics.median(abs_pct), 1),
        "within_10pct": sum(1 for v in abs_pct if v <= 10),
        "within_25pct": sum(1 for v in abs_pct if v <= 25),
        "worst": max(compared, key=lambda r: abs(r["pct_error"])),
        "best": min(compared, key=lambda r: abs(r["pct_error"])),
    }


# ──────────────────────────────────────────────────────────────────────────
# Reporting
# ──────────────────────────────────────────────────────────────────────────

_THIN = Border(*(Side(style="thin"),) * 4)
_HDR_FILL = PatternFill("solid", fgColor="1A5276")
_GRP_FILL = PatternFill("solid", fgColor="2E86C1")
_GOOD = PatternFill("solid", fgColor="C6EFCE")
_WARN = PatternFill("solid", fgColor="FFEB9C")
_BAD = PatternFill("solid", fgColor="FFC7CE")
_GREY = PatternFill("solid", fgColor="F2F3F4")


def _writable_path(out_path: Path) -> Path:
    """Return a path we can actually write, falling back if the file is open."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not out_path.exists():
        return out_path
    try:
        with open(out_path, "a"):
            return out_path
    except PermissionError:
        stamp = datetime.now().strftime("%H%M%S")
        fallback = out_path.with_name(f"{out_path.stem}_{stamp}{out_path.suffix}")
        print(f"  [warn] {out_path.name} is locked; writing {fallback.name}")
        return fallback


def _band_fill(pct: float | None) -> PatternFill:
    if pct is None:
        return _GREY
    if abs(pct) <= 10:
        return _GOOD
    if abs(pct) <= 25:
        return _WARN
    return _BAD


def write_xlsx(rows: list[dict], summary: dict, meta: dict, out_path: Path) -> Path:
    wb = openpyxl.Workbook()

    ws = wb.active
    ws.title = "Summary"
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 52

    title = ws.cell(row=1, column=1, value="AURA — MANUAL MEASUREMENT VALIDATION")
    title.font = Font(bold=True, size=16, color="1A5276")
    ws.row_dimensions[1].height = 28

    lines = [
        ("Generated", meta["generated"]),
        ("Manual workbook", meta["manual"]),
        ("Master CSV", meta["csv"]),
        ("E2E output dir", meta["e2e_dir"]),
        ("Manual units detected", meta["units"]),
        ("Unit ratio check", meta["unit_detail"]),
        ("Models validated", meta["models"]),
        ("", ""),
        ("Rows compared", summary.get("compared", 0)),
        ("Rows without a generated value", summary.get("unmatched", 0)),
        ("Mean absolute error (mm)", summary.get("mae_mm", "—")),
        ("Median absolute error (mm)", summary.get("median_abs_mm", "—")),
        ("Mean absolute % error", summary.get("mape_pct", "—")),
        ("Median absolute % error", summary.get("median_abs_pct", "—")),
        ("Within +/-10%", summary.get("within_10pct", 0)),
        ("Within +/-25%", summary.get("within_25pct", 0)),
    ]
    for i, (label, value) in enumerate(lines, start=3):
        lc = ws.cell(row=i, column=1, value=label)
        lc.font = Font(bold=bool(label))
        if label:
            lc.fill = _GREY
            lc.border = _THIN
        vc = ws.cell(row=i, column=2, value=str(value))
        if label:
            vc.border = _THIN

    ws_d = wb.create_sheet("Comparison")
    headers = ["Model", "Scan ID", "Scan date", "VS code", "Measurement",
               "cs_* field", "Manual (mm)", "Aura (mm)", "Delta (mm)", "% error", "Note"]
    widths = [12, 40, 22, 9, 26, 24, 12, 12, 12, 10, 30]
    for col, (head, width) in enumerate(zip(headers, widths), start=1):
        c = ws_d.cell(row=1, column=col, value=head)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = _HDR_FILL
        c.border = _THIN
        c.alignment = Alignment(wrap_text=True, vertical="center")
        ws_d.column_dimensions[c.column_letter].width = width
    ws_d.freeze_panes = "A2"

    for r, row in enumerate(rows, start=2):
        values = [row["model"], row["scan_id"], row["scan_date"], row["vs_code"],
                  row["measurement"], row["cs_field"], row["manual_mm"],
                  row["generated_mm"], row["delta_mm"], row["pct_error"], row["note"]]
        for col, value in enumerate(values, start=1):
            c = ws_d.cell(row=r, column=col, value=value)
            c.border = _THIN
            if col in (9, 10):
                c.fill = _band_fill(row["pct_error"])

    ws_f = wb.create_sheet("By Field")
    for col, head in enumerate(["cs_* field", "VS code", "Measurement", "n",
                                "Mean |delta| mm", "Mean |%| error"], start=1):
        c = ws_f.cell(row=1, column=col, value=head)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = _GRP_FILL
        c.border = _THIN
        ws_f.column_dimensions[c.column_letter].width = [24, 10, 26, 6, 16, 16][col - 1]

    grouped: dict[tuple, list[dict]] = {}
    for row in rows:
        if row["delta_mm"] is None:
            continue
        grouped.setdefault((row["cs_field"], row["vs_code"], row["measurement"]), []).append(row)

    for r, (key, items) in enumerate(sorted(grouped.items()), start=2):
        mean_abs = statistics.mean(abs(i["delta_mm"]) for i in items)
        mean_pct = statistics.mean(abs(i["pct_error"]) for i in items)
        for col, value in enumerate([key[0], key[1], key[2], len(items),
                                     round(mean_abs, 1), round(mean_pct, 1)], start=1):
            c = ws_f.cell(row=r, column=col, value=value)
            c.border = _THIN
            if col == 6:
                c.fill = _band_fill(mean_pct)

    ws_c = wb.create_sheet("Calibration")
    headers_c = ["VS code", "Measurement", "cs_* field", "n",
                 "Raw |%| error", "Fitted scale", "Post-cal |%| error",
                 "Signed bias %", "Verdict"]
    widths_c = [10, 26, 24, 6, 15, 13, 18, 14, 12]
    for col, (head, width) in enumerate(zip(headers_c, widths_c), start=1):
        c = ws_c.cell(row=1, column=col, value=head)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = _GRP_FILL
        c.border = _THIN
        c.alignment = Alignment(wrap_text=True, vertical="center")
        ws_c.column_dimensions[c.column_letter].width = width

    for r, entry in enumerate(calibration_table(rows), start=2):
        verdict = ("SOLID" if entry["post_cal_mape"] <= 12
                   else "usable" if entry["post_cal_mape"] <= 20 else "noisy")
        values = [entry["vs_code"], entry["measurement"], entry["cs_field"], entry["n"],
                  entry["raw_mape"], entry["scale"], entry["post_cal_mape"],
                  entry["bias_pct"], verdict]
        for col, value in enumerate(values, start=1):
            c = ws_c.cell(row=r, column=col, value=value)
            c.border = _THIN
            if col in (7, 9):
                c.fill = _band_fill(entry["post_cal_mape"])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    target = _writable_path(out_path)
    wb.save(str(target))
    return target


def write_txt(rows: list[dict], summary: dict, meta: dict, out_path: Path) -> Path:
    lines: list[str] = []
    add = lines.append

    add("AURA — MANUAL MEASUREMENT VALIDATION REPORT")
    add("=" * 78)
    add(f"Generated        : {meta['generated']}")
    add(f"Manual workbook  : {meta['manual']}")
    add(f"Master CSV       : {meta['csv']}")
    add(f"E2E output dir   : {meta['e2e_dir']}")
    add(f"Manual units     : {meta['units']}  (ratio check: {meta['unit_detail']})")
    add(f"Models validated : {meta['models']}")
    if meta.get("skipped"):
        add(f"Models skipped   : {meta['skipped']}")
    add("")

    add("OVERALL ACCURACY")
    add("-" * 78)
    if summary.get("compared"):
        add(f"  Rows compared              : {summary['compared']}")
        add(f"  Rows without Aura value    : {summary['unmatched']}")
        add(f"  Mean absolute error        : {summary['mae_mm']} mm")
        add(f"  Median absolute error      : {summary['median_abs_mm']} mm")
        add(f"  Mean absolute % error      : {summary['mape_pct']} %")
        add(f"  Median absolute % error    : {summary['median_abs_pct']} %")
        add(f"  Within +/-10%              : {summary['within_10pct']}/{summary['compared']}")
        add(f"  Within +/-25%              : {summary['within_25pct']}/{summary['compared']}")
        best, worst = summary["best"], summary["worst"]
        add(f"  Closest field              : {best['measurement']} "
            f"({best['cs_field']}) {best['pct_error']}%")
        add(f"  Largest deviation          : {worst['measurement']} "
            f"({worst['cs_field']}) {worst['pct_error']}%")
    else:
        add("  No comparable rows found.")
    add("")

    add("PER-FIELD ACCURACY (averaged across models)")
    add("-" * 78)
    add(f"  {'VS':<6}{'Measurement':<26}{'cs_* field':<24}{'n':>3}{'|Δ|mm':>9}{'|%|':>8}")
    grouped: dict[tuple, list[dict]] = {}
    for row in rows:
        if row["delta_mm"] is None:
            continue
        grouped.setdefault((row["vs_code"], row["measurement"], row["cs_field"]), []).append(row)
    for key, items in sorted(grouped.items(), key=lambda kv: statistics.mean(
            abs(i["pct_error"]) for i in kv[1])):
        mean_abs = statistics.mean(abs(i["delta_mm"]) for i in items)
        mean_pct = statistics.mean(abs(i["pct_error"]) for i in items)
        add(f"  {key[0]:<6}{key[1][:25]:<26}{key[2][:23]:<24}{len(items):>3}"
            f"{mean_abs:>9.1f}{mean_pct:>8.1f}")
    add("")

    add("CALIBRATION POTENTIAL (is the error systematic or random?)")
    add("-" * 78)
    add("  A single scale factor is fitted per field. A large drop from raw to")
    add("  post-calibration error means the field tracks anatomy correctly but is")
    add("  offset by a constant -- a tuning fix rather than an algorithm rewrite.")
    add("")
    add(f"  {'VS':<6}{'cs_* field':<24}{'n':>3}{'raw':>9}{'scale':>8}{'post-cal':>10}{'verdict':>10}")
    cal_rows = calibration_table(rows)
    for entry in cal_rows:
        verdict = ("SOLID" if entry["post_cal_mape"] <= 12
               else "usable" if entry["post_cal_mape"] <= 20 else "noisy")
        add(f"  {entry['vs_code']:<6}{entry['cs_field'][:23]:<24}{entry['n']:>3}"
            f"{entry['raw_mape']:>8.1f}%{entry['scale']:>8.3f}{entry['post_cal_mape']:>9.1f}%{verdict:>10}")
    if cal_rows:
        add("")
        add(f"  Mean raw error            : {statistics.mean(e['raw_mape'] for e in cal_rows):.1f} %")
        add(f"  Mean post-calibration err : {statistics.mean(e['post_cal_mape'] for e in cal_rows):.1f} %")
    add("")

    add("PER-MODEL DETAIL")
    add("-" * 78)
    by_model: dict[tuple, list[dict]] = {}
    for row in rows:
        by_model.setdefault((row["model"], row["scan_id"]), []).append(row)

    for (model, scan_id), items in by_model.items():
        comparable = [i for i in items if i["delta_mm"] is not None]
        add("")
        add(f"  {model}  [{scan_id}]")
        if comparable:
            mape = statistics.mean(abs(i["pct_error"]) for i in comparable)
            add(f"    rows compared: {len(comparable)}   mean |%| error: {mape:.1f}%")
        add(f"    {'VS':<6}{'Measurement':<26}{'Manual':>10}{'Aura':>10}{'Δmm':>9}{'%':>8}")
        for i in items:
            manual = "—" if i["manual_mm"] is None else f"{i['manual_mm']:.1f}"
            aura = "—" if i["generated_mm"] is None else f"{i['generated_mm']:.1f}"
            delta = "—" if i["delta_mm"] is None else f"{i['delta_mm']:.1f}"
            pct = "—" if i["pct_error"] is None else f"{i['pct_error']:.1f}"
            add(f"    {i['vs_code']:<6}{i['measurement'][:25]:<26}{manual:>10}{aura:>10}"
                f"{delta:>9}{pct:>8}   {i['note']}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    target = _writable_path(out_path)
    target.write_text("\n".join(lines), encoding="utf-8")
    return target


# ──────────────────────────────────────────────────────────────────────────
# Entry point
# ──────────────────────────────────────────────────────────────────────────

def main() -> None:
    today = datetime.now().strftime("%Y-%m-%d")

    parser = argparse.ArgumentParser(description="Validate Comfort Spec against manual measurements")
    parser.add_argument("--manual", required=True, help="Measurement Tracking Spreadsheet (.xlsx)")
    parser.add_argument("--csv", required=True, help="Go Aura master dataset CSV")
    parser.add_argument("--e2e-dir", required=True, help="end_to_end output dir with generated packs")
    parser.add_argument("--out-dir", default=f"scripts/outputs/{today}/validation")
    parser.add_argument("--sheet", default=None, help="Worksheet name (default: first sheet)")
    parser.add_argument("--units", choices=["auto", "cm", "mm", "in"], default="auto",
                        help="Units used in the manual workbook (default: auto-detect)")
    parser.add_argument("--extra-e2e-dir", action="append", default=[],
                        help="Additional end_to_end dirs to search for scans (repeatable)")
    parser.add_argument("--exclude-model", action="append", default=[],
                        help="Model name to skip, e.g. one with no same-day scan (repeatable)")
    args = parser.parse_args()

    manual_path = _resolve(args.manual)
    csv_path = _resolve(args.csv)
    e2e_dir = _resolve(args.e2e_dir)
    out_dir = _resolve(args.out_dir)

    for path in (manual_path, csv_path):
        if not path.exists():
            raise FileNotFoundError(f"Not found: {path}")

    models = parse_manual_workbook(manual_path, args.sheet)
    excluded = {m.strip().lower() for m in args.exclude_model}
    if excluded:
        models = {k: v for k, v in models.items() if k.lower() not in excluded}
    name_to_scans = load_name_to_scans(csv_path)

    specs = load_comfort_specs(e2e_dir)
    for extra in args.extra_e2e_dir:
        specs.update(load_comfort_specs(_resolve(extra)))

    print(f"[Manual] {len(models)} models parsed: {', '.join(models)}")
    print(f"[Specs ] {len(specs)} comfort specs loaded")

    # Resolve each manual model to the scans we actually generated output for.
    resolved: list[tuple[str, dict]] = []
    skipped: list[str] = []
    for model in models:
        scans = name_to_scans.get(model.lower(), [])
        usable = [s for s in scans if s["scan_id"] in specs]
        if not usable:
            skipped.append(f"{model} (scans in CSV: {len(scans)}, with generated spec: 0)")
            continue
        for scan in usable:
            resolved.append((model, scan))

    if not resolved:
        print("[Validate] No models could be matched to generated comfort specs.")
        if skipped:
            print("  Skipped: " + "; ".join(skipped))
        return

    first_spec_by_model = {m: specs[s["scan_id"]] for m, s in resolved}
    if args.units == "auto":
        units, unit_detail = infer_manual_units(models, first_spec_by_model)
    else:
        units, unit_detail = args.units, {}

    factor = {"cm": _CM_TO_MM, "in": _IN_TO_MM, "mm": 1.0}[units]
    print(f"[Units ] manual workbook treated as {units} (x{factor} -> mm)")

    rows: list[dict] = []
    for model, scan in resolved:
        rows.extend(compare(model, scan, models[model], specs[scan["scan_id"]], factor))

    summary = summarize(rows)

    meta = {
        "generated": datetime.now().isoformat(timespec="seconds"),
        "manual": manual_path.name,
        "csv": csv_path.name,
        "e2e_dir": e2e_dir.as_posix(),
        "units": units,
        "unit_detail": unit_detail,
        "models": ", ".join(f"{m} [{s['scan_id'][:8]}]" for m, s in resolved),
        "skipped": "; ".join(skipped),
    }

    stamp = datetime.now().strftime("%Y-%m-%d")
    xlsx_path = write_xlsx(rows, summary, meta, out_dir / f"Manual_Validation_Report_{stamp}.xlsx")
    txt_path = write_txt(rows, summary, meta, out_dir / f"Manual_Validation_Report_{stamp}.txt")
    json_path = out_dir / f"Manual_Validation_Data_{stamp}.json"
    json_path.write_text(json.dumps({"meta": meta, "summary": {
        k: v for k, v in summary.items() if k not in ("best", "worst")
    }, "calibration": calibration_table(rows), "rows": rows}, indent=2), encoding="utf-8")

    print("\n[Validation Complete]")
    if summary.get("compared"):
        print(f"  Compared        : {summary['compared']} measurements")
        print(f"  Mean abs error  : {summary['mae_mm']} mm ({summary['mape_pct']}%)")
        print(f"  Within +/-25%   : {summary['within_25pct']}/{summary['compared']}")
    if skipped:
        print(f"  Skipped         : {'; '.join(skipped)}")
    print(f"  XLSX            : {xlsx_path.as_posix()}")
    print(f"  TXT             : {txt_path.as_posix()}")
    print(f"  JSON            : {json_path.as_posix()}")


if __name__ == "__main__":
    main()
