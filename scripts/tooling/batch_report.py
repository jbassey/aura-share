"""
batch_report.py
===============
Reusable batch client report generator.  Reads per-scan JSON artifacts from
an end-to-end output root and writes:

  <out_dir>/OBJ_Batch_Client_Report_<date>.xlsx   — 5-sheet Excel workbook
  <out_dir>/OBJ_Batch_Client_Report_<date>.txt    — plain-text version

Public API:
    generate_batch_report(e2e_out_root, out_dir, date_str) -> (xlsx_path, txt_path)
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from textwrap import wrap as _wrap

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

# ── Colour palette ─────────────────────────────────────────────────────────
_C_PASS       = "C6EFCE"
_C_SOFT       = "FFEB9C"
_C_REJECT     = "FFC7CE"
_C_HEADER     = "1F4E79"
_C_SUBHEADER  = "2E75B6"
_C_WHITE      = "FFFFFF"
_C_LGREY      = "F2F2F2"
_C_BLACK      = "000000"

_THIN = Border(
    left=Side(style="thin"), right=Side(style="thin"),
    top=Side(style="thin"),  bottom=Side(style="thin"),
)


# ──────────────────────────────────────────────────────────────────────────
# Internal helpers
# ──────────────────────────────────────────────────────────────────────────

def _fill(colour: str) -> PatternFill:
    return PatternFill("solid", fgColor=colour)


def _verdict_fill(verdict: str) -> PatternFill:
    colour = {"PASS": _C_PASS, "SOFT_FLAG": _C_SOFT,
               "HARD_REJECT": _C_REJECT, "FAIL": _C_REJECT}.get(verdict, _C_LGREY)
    return _fill(colour)


def _cell(ws, row, col, value, bold=False, fill=None, align="left",
          font_colour=_C_BLACK, size=10, wrap_text=False):
    c = ws.cell(row=row, column=col, value=value)
    c.font = Font(bold=bold, color=font_colour, size=size)
    c.alignment = Alignment(horizontal=align, vertical="center", wrap_text=wrap_text)
    c.border = _THIN
    if fill:
        c.fill = fill
    return c


def _num(v, decimals=1) -> str:
    if v is None:
        return "—"
    try:
        return f"{float(v):.{decimals}f}"
    except (TypeError, ValueError):
        return str(v)


def _short(scan_id: str) -> str:
    return "…" + scan_id[-12:]


def _failed_rules(validation: dict) -> list[dict]:
    return [r for r in validation.get("results", []) if r.get("result") != "PASS"]


# ──────────────────────────────────────────────────────────────────────────
# Data loading
# ──────────────────────────────────────────────────────────────────────────

def _load_scan(scan_dir: Path) -> dict:
    sid = scan_dir.name
    def _j(suffix):
        p = scan_dir / f"{sid}{suffix}"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    return {
        "scan_id":      sid,
        "validation":   _j("_validation.json"),
        "fit_graph":    _j("_fit_graph.json"),
        "comfort_spec": _j("_comfort_spec.json"),
        "landmarks":    _j("_landmarks.json"),
    }


def _load_all(e2e_root: Path) -> list[dict]:
    dirs = sorted(d for d in e2e_root.iterdir()
                  if d.is_dir() and d.name.startswith("processed_"))
    return [_load_scan(d) for d in dirs]


# ──────────────────────────────────────────────────────────────────────────
# Excel sheets
# ──────────────────────────────────────────────────────────────────────────

def _cover(wb, scans, date_str):
    ws = wb.create_sheet("Cover")
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 60

    c = ws.cell(row=1, column=1, value="AURA PROJECT — OBJ BATCH SCAN REPORT")
    c.font = Font(bold=True, size=18, color=_C_HEADER)
    c.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 40

    hard = sum(1 for s in scans if s["validation"].get("verdict") == "HARD_REJECT")
    soft = sum(1 for s in scans if s["validation"].get("verdict") == "SOFT_FLAG")
    fg_pass = sum(1 for s in scans
                  if s["fit_graph"].get("quality", {}).get("overall_verdict") == "PASS")
    fg_fail = len(scans) - fg_pass

    for row, (label, value) in enumerate([
        ("Report Date",    date_str),
        ("Pipeline",       "Aura v0.3.2"),
        ("OBJ Source",     e2e_root_label := "see batch index"),
        ("Total Scans",    str(len(scans))),
        ("Hard Rejects",   str(hard)),
        ("Soft Flags",     str(soft)),
        ("Fit Graph PASS", str(fg_pass)),
        ("Fit Graph FAIL", str(fg_fail)),
        ("Generated at",   datetime.now().strftime("%Y-%m-%d %H:%M")),
    ], start=2):
        ws.row_dimensions[row].height = 20
        ws.cell(row=row, column=1, value=f"{label}:  {value}").font = Font(size=11)


def _summary(wb, scans):
    ws = wb.create_sheet("Summary")
    ws.freeze_panes = "A3"

    headers = [
        "Scan ID (short)", "Full Scan ID",
        "Body Height (mm)", "Vertices",
        "LM Verdict", "Hard Rules", "Soft Rules",
        "FG Verdict", "Gate1", "Gate2", "Gate3", "Gate4",
        "Meas Fields", "CS Fields",
        "Band (in)", "Underbust (mm)", "Bust (mm)", "Cup Depth (mm)",
        "Asym Index", "Recommendation",
    ]

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
    t = ws.cell(row=1, column=1, value=f"OBJ BATCH SCAN SUMMARY — {datetime.now().strftime('%Y-%m-%d')}")
    t.font = Font(bold=True, size=13, color=_C_WHITE)
    t.fill = _fill(_C_HEADER)
    t.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    for col, h in enumerate(headers, 1):
        c = _cell(ws, 2, col, h, bold=True, fill=_fill(_C_SUBHEADER), font_colour=_C_WHITE, align="center")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[2].height = 32

    for ri, scan in enumerate(scans, start=3):
        sid     = scan["scan_id"]
        val     = scan["validation"]
        fg      = scan["fit_graph"]
        cs      = scan["comfort_spec"]
        lm      = scan["landmarks"]
        meas    = fg.get("measurements", {})
        quality = fg.get("quality", {})
        diag    = quality.get("gate_diagnostics", {})
        vl      = val.get("verdict", "?")
        vf      = quality.get("overall_verdict", "?")
        failed  = _failed_rules(val)
        hard_n  = sum(1 for r in failed if r.get("result") == "HARD_REJECT")
        soft_n  = sum(1 for r in failed if r.get("result") == "SOFT_FLAG")
        meas_live = sum(1 for v in meas.values() if v is not None)
        cs_live   = sum(1 for k, v in cs.items()
                        if k.startswith("cs_") and v not in (None, {}, ""))

        meta      = lm.get("_meta", {})
        height_mm = round(meta.get("height_mm", 0), 0)
        vertices  = meta.get("n_vertices", 0)

        def gstat(k): return diag.get(k, {}).get("status", "?")

        rec = ("QUARANTINE — rescan" if vl == "HARD_REJECT"
               else ("REVIEW — threshold tune" if vl == "SOFT_FLAG" and vf == "PASS"
               else ("INVESTIGATE — FG FAIL" if vf == "FAIL" else "OK")))

        bg = _hdr_fill_lg = (_fill(_C_LGREY) if ri % 2 == 0 else None)
        row_data = [
            _short(sid), sid,
            _num(height_mm, 0), vertices,
            vl, hard_n, soft_n,
            vf,
            gstat("gate1_apex"), gstat("gate2_imf_arc"),
            gstat("gate3_circumference"), gstat("gate4_shoulder"),
            f"{meas_live}/33", f"{cs_live}/22",
            _num(meas.get("band_size_inches"), 1),
            _num(meas.get("underbust_circ_mm"), 1),
            _num(meas.get("bust_circ_mm"), 1),
            _num(meas.get("projection_depth_mm"), 1),
            _num(cs.get("cs_asym_index"), 3),
            rec,
        ]
        for col, val_data in enumerate(row_data, 1):
            f = (_verdict_fill(vl) if col == 5
                 else _verdict_fill(vf) if col == 8
                 else bg)
            _cell(ws, ri, col, val_data, fill=f, align="center")

    col_widths = [16, 46, 14, 10, 14, 11, 11, 14, 10, 10, 10, 12, 12, 10, 10, 15, 12, 14, 11, 28]
    for i, w in enumerate(col_widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _validation_detail(wb, scans):
    ws = wb.create_sheet("Validation Detail")
    ws.freeze_panes = "A3"
    headers = ["Scan ID", "LM Verdict", "Rule", "Result", "Value (mm)", "Pass Range (mm)", "Notes"]

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
    t = ws.cell(row=1, column=1, value="LANDMARK VALIDATION — RULE-BY-RULE DETAIL")
    t.font = Font(bold=True, size=12, color=_C_WHITE)
    t.fill = _fill(_C_HEADER)
    t.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 26

    for col, h in enumerate(headers, 1):
        _cell(ws, 2, col, h, bold=True, fill=_fill(_C_SUBHEADER), font_colour=_C_WHITE, align="center")
    ws.row_dimensions[2].height = 30

    row = 3
    for scan in scans:
        sid     = scan["scan_id"]
        val     = scan["validation"]
        verdict = val.get("verdict", "?")
        for rule in val.get("results", []):
            result   = rule.get("result", "?")
            pr       = rule.get("pass_range_mm", [None, None])
            rng_str  = f"{_num(pr[0], 0)} – {_num(pr[1], 0)}" if pr else "—"
            _cell(ws, row, 1, _short(sid),           fill=_verdict_fill(verdict), align="center")
            _cell(ws, row, 2, verdict,                fill=_verdict_fill(verdict), align="center", bold=True)
            _cell(ws, row, 3, rule.get("rule", ""),  fill=_verdict_fill(result))
            _cell(ws, row, 4, result,                 fill=_verdict_fill(result), align="center", bold=True)
            _cell(ws, row, 5, _num(rule.get("value_mm"), 1), fill=_verdict_fill(result), align="center")
            _cell(ws, row, 6, rng_str,               fill=_verdict_fill(result), align="center")
            _cell(ws, row, 7, rule.get("notes", "")[:160], wrap_text=True)
            ws.row_dimensions[row].height = 32
            row += 1

    for i, w in enumerate([16, 14, 38, 12, 12, 18, 80], 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _measurements(wb, scans):
    ws = wb.create_sheet("Body Measurements")
    ws.freeze_panes = "B3"

    keys = [
        "underbust_circ_mm", "bust_circ_mm", "waist_circ_mm", "band_size_inches",
        "rib_cage_width_mm", "rib_cage_ap_depth_mm", "underbust_area_mm2",
        "base_height_mm", "base_height_left_mm", "base_height_right_mm",
        "projection_depth_mm", "projection_depth_left_mm", "projection_depth_right_mm",
        "sn_to_nipple_geodesic_left_mm", "sn_to_nipple_geodesic_right_mm",
        "imf_arc_left_mm", "imf_arc_right_mm", "imf_span_mm",
        "imf_curvature_radius_left_mm", "imf_curvature_radius_right_mm",
        "upper_pole_patch_curvature_left_deg", "upper_pole_patch_curvature_right_deg",
        "side_seam_curvature_left_deg", "side_seam_curvature_right_deg",
        "cup_band_ratio", "upa_to_nipple_geodesic_left_mm", "upa_to_nipple_geodesic_right_mm",
        "shoulder_slope_deg",
    ]

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(keys) + 3)
    t = ws.cell(row=1, column=1, value="FIT GRAPH BODY MEASUREMENTS")
    t.font = Font(bold=True, size=12, color=_C_WHITE)
    t.fill = _fill(_C_HEADER)
    t.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 26

    for col, h in enumerate(["Scan ID", "LM Verdict", "FG Verdict"] + keys, 1):
        c = _cell(ws, 2, col, h, bold=True, fill=_fill(_C_SUBHEADER), font_colour=_C_WHITE, align="center")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[2].height = 50

    for ri, scan in enumerate(scans, start=3):
        val = scan["validation"]
        fg  = scan["fit_graph"]
        vl  = val.get("verdict", "?")
        vf  = fg.get("quality", {}).get("overall_verdict", "?")
        meas = fg.get("measurements", {})
        bg   = _fill(_C_LGREY) if ri % 2 == 0 else None
        _cell(ws, ri, 1, _short(scan["scan_id"]), fill=_verdict_fill(vl), align="center")
        _cell(ws, ri, 2, vl, fill=_verdict_fill(vl), align="center", bold=True)
        _cell(ws, ri, 3, vf, fill=_verdict_fill(vf), align="center", bold=True)
        for col, k in enumerate(keys, start=4):
            v = meas.get(k)
            _cell(ws, ri, col, _num(v, 2) if v is not None else "—", fill=bg, align="center")

    ws.column_dimensions["A"].width = 16
    ws.column_dimensions["B"].width = 14
    ws.column_dimensions["C"].width = 13
    for col in range(4, len(keys) + 4):
        ws.column_dimensions[get_column_letter(col)].width = 14


def _comfort_spec_sheet(wb, scans):
    ws = wb.create_sheet("Comfort Spec")
    ws.freeze_panes = "B3"

    cs_keys = [
        "cs_band_relax_mm", "cs_band_extend_mm", "cs_band_height_mm", "cs_band_taper",
        "cs_cup_depth_mm", "cs_cup_neckline_mm", "cs_cup_underarm_mm", "cs_cup_base_mm",
        "cs_cup_height_mm", "cs_across_cup_mm",
        "cs_wire_arc_left_mm", "cs_wire_arc_right_mm", "cs_wire_play_mm",
        "cs_gore_top_mm", "cs_gore_height_mm", "cs_gore_base_mm",
        "cs_strap_place_mm", "cs_strap_slope_deg", "cs_strap_len_mm",
        "cs_asym_index", "cs_cup_delta_l_mm", "cs_cup_delta_r_mm",
    ]

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(cs_keys) + 2)
    t = ws.cell(row=1, column=1, value="COMFORT SPEC OUTPUTS")
    t.font = Font(bold=True, size=12, color=_C_WHITE)
    t.fill = _fill(_C_HEADER)
    t.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 26

    for col, h in enumerate(["Scan ID", "LM Verdict"] + cs_keys, 1):
        c = _cell(ws, 2, col, h, bold=True, fill=_fill(_C_SUBHEADER), font_colour=_C_WHITE, align="center")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[2].height = 50

    for ri, scan in enumerate(scans, start=3):
        val     = scan["validation"]
        cs      = scan["comfort_spec"]
        verdict = val.get("verdict", "?")
        bg      = _fill(_C_LGREY) if ri % 2 == 0 else None
        _cell(ws, ri, 1, _short(scan["scan_id"]), fill=_verdict_fill(verdict), align="center")
        _cell(ws, ri, 2, verdict, fill=_verdict_fill(verdict), align="center", bold=True)
        for col, k in enumerate(cs_keys, start=3):
            v = cs.get(k)
            disp = (_num(v, 3) if isinstance(v, (int, float))
                    else ("—" if v in (None, {}, "") else str(v)))
            _cell(ws, ri, col, disp, fill=bg, align="center")

    ws.column_dimensions["A"].width = 16
    ws.column_dimensions["B"].width = 14
    for col in range(3, len(cs_keys) + 3):
        ws.column_dimensions[get_column_letter(col)].width = 14


# ──────────────────────────────────────────────────────────────────────────
# Plain-text report
# ──────────────────────────────────────────────────────────────────────────

def _build_txt(scans: list[dict], date_str: str) -> str:
    lines = []
    def h1(t): lines.extend(["=" * 80, t, "=" * 80])
    def h2(t): lines.extend(["-" * 72, t, "-" * 72])
    def ln(t=""): lines.append(t)

    h1(f"AURA PROJECT — OBJ BATCH CLIENT REPORT   {date_str}")
    ln()

    hard_rejects = [s for s in scans if s["validation"].get("verdict") == "HARD_REJECT"]
    soft_flags   = [s for s in scans if s["validation"].get("verdict") == "SOFT_FLAG"]
    fg_fails     = [s for s in scans
                    if s["fit_graph"].get("quality", {}).get("overall_verdict") == "FAIL"]

    h2("EXECUTIVE SUMMARY")
    ln(f"  Total scans processed   : {len(scans)}")
    ln(f"  Landmark HARD_REJECT    : {len(hard_rejects)}")
    ln(f"  Landmark SOFT_FLAG      : {len(soft_flags)}")
    ln(f"  Fit Graph PASS          : {len(scans) - len(fg_fails)}")
    ln(f"  Fit Graph FAIL          : {len(fg_fails)}")
    ln()

    # Rule frequency
    rule_counts: dict[str, dict[str, int]] = {}
    for scan in scans:
        for r in scan["validation"].get("results", []):
            rule = r.get("rule", "")
            res  = r.get("result", "")
            if res != "PASS":
                rule_counts.setdefault(rule, {})
                rule_counts[rule][res] = rule_counts[rule].get(res, 0) + 1

    h2("DOMINANT FAILING VALIDATION RULES")
    for rule, counts in sorted(rule_counts.items(), key=lambda x: sum(x[1].values()), reverse=True):
        total = sum(counts.values())
        breakdown = "  ".join(f"{k}: {v}" for k, v in counts.items() if v)
        ln(f"  [{total:2d}/{len(scans)}]  {rule}")
        ln(f"          {breakdown}")
    ln()

    h2("HARD REJECT SCANS")
    for scan in hard_rejects:
        sid   = scan["scan_id"]
        val   = scan["validation"]
        fg    = scan["fit_graph"]
        meas  = fg.get("measurements", {})
        ln()
        ln(f"  ► {sid}")
        for r in _failed_rules(val):
            res  = r.get("result", "")
            pr   = r.get("pass_range_mm", [None, None])
            rng  = f"{_num(pr[0], 0)}–{_num(pr[1], 0)}" if pr else "?"
            ln(f"      [{res:12s}]  {r.get('rule', '')}")
            ln(f"                    value: {_num(r.get('value_mm'), 1)} mm   range: {rng} mm")
            for nt in _wrap(r.get("notes", ""), width=66):
                ln(f"                    Note: {nt}")
        ln(f"      FG: {fg.get('quality',{}).get('overall_verdict','?')}  "
           f"Underbust: {_num(meas.get('underbust_circ_mm'), 0)} mm  "
           f"Bust: {_num(meas.get('bust_circ_mm'), 0)} mm  "
           f"Band: {_num(meas.get('band_size_inches'), 0)} in")
    ln()

    h2("SOFT FLAG SCANS — Failed Rules")
    for scan in soft_flags:
        sid   = scan["scan_id"]
        failed = _failed_rules(scan["validation"])
        ln()
        ln(f"  ► {sid}")
        for r in failed:
            pr  = r.get("pass_range_mm", [None, None])
            rng = f"{_num(pr[0], 0)}–{_num(pr[1], 0)}" if pr else "?"
            ln(f"      [{r.get('result',''):12s}]  {r.get('rule','')}  "
               f"(value: {_num(r.get('value_mm'), 1)} mm  range: {rng} mm)")
    ln()

    h2("FIT GRAPH VERDICTS — Gate-by-Gate")
    for scan in scans:
        fg      = scan["fit_graph"]
        quality = fg.get("quality", {})
        diag    = quality.get("gate_diagnostics", {})
        gates   = "  ".join(
            f"{k.split('_')[0].upper()}{k[4:6].upper()}: {v.get('status', '?')}"
            for k, v in diag.items()
        )
        ln(f"  {_short(scan['scan_id'])}  LM={scan['validation'].get('verdict','?'):12s}  "
           f"FG={quality.get('overall_verdict','?')}  |  {gates}")
    ln()

    h2("RECOMMENDATIONS")
    ln()
    ln(f"  QUARANTINE ({len(hard_rejects)} scans — HARD_REJECT): exclude from downstream deliverables.")
    for s in hard_rejects:
        ln(f"    • {s['scan_id']}")
    ln()
    ln(f"  SOFT FLAG ({len(soft_flags)} scans): review IMF-span threshold — fires on all scans.")
    ln("    Suggested fix: relax IMF horizontal span upper bound from 230 mm to ~310 mm.")
    ln()
    if fg_fails:
        ln(f"  PIPELINE FAIL ({len(fg_fails)} scans): inspect fit_graph.json gate diagnostics.")
        for s in fg_fails:
            ln(f"    • {s['scan_id']}")
        ln()
    ln("  ARTIFACTS: scripts/outputs/<date>/end_to_end/<scan_id>/  (8 files per scan)")
    ln()
    ln("=" * 80)
    ln(f"END OF REPORT — generated {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    ln("=" * 80)
    return "\n".join(lines)


# ──────────────────────────────────────────────────────────────────────────
# Public entry point
# ──────────────────────────────────────────────────────────────────────────

def generate_batch_report(
    e2e_out_root: Path,
    out_dir: Path,
    date_str: str | None = None,
) -> tuple[Path, Path]:
    """
    Read all scan artifacts under *e2e_out_root* and write the client report
    to *out_dir*.  Returns (xlsx_path, txt_path).
    """
    if date_str is None:
        date_str = datetime.now().strftime("%Y-%m-%d")

    out_dir.mkdir(parents=True, exist_ok=True)
    scans = _load_all(e2e_out_root)
    if not scans:
        raise FileNotFoundError(f"No processed_* scan directories found in {e2e_out_root}")

    # Excel workbook
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    _cover(wb, scans, date_str)
    _summary(wb, scans)
    _validation_detail(wb, scans)
    _measurements(wb, scans)
    _comfort_spec_sheet(wb, scans)
    xlsx_path = out_dir / f"OBJ_Batch_Client_Report_{date_str}.xlsx"
    wb.save(xlsx_path)

    # Plain-text
    txt_path = out_dir / f"OBJ_Batch_Client_Report_{date_str}.txt"
    txt_path.write_text(_build_txt(scans, date_str), encoding="utf-8")

    print(f"[Report] Excel → {xlsx_path}")
    print(f"[Report] Text  → {txt_path}")
    return xlsx_path, txt_path
