"""Phase 4: CSV / XLSX / PDF exports of the real schedule entries (already filtered by the caller).

* CSV  — UTF-8 with BOM (opens in Excel with Thai intact), one row per lesson.
* XLSX — openpyxl workbook: Summary, full list (with autofilter) and one sheet per view type
         (groups / teachers / rooms), each laid out as day x period grids.
* PDF  — fpdf2 with the bundled Sarabun font and HarfBuzz text shaping (correct Thai vowels / tone marks),
         A4 landscape, one page per group / teacher / room.
"""
from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from .timetable import COURSE_TYPES, DAY_TH, Lookups

View = Literal["full", "group", "teacher", "room"]
FONT_DIR = Path(__file__).resolve().parent / "fonts"
VIEW_TH = {"full": "ตารางทั้งหมด", "group": "รายกลุ่มเรียน", "teacher": "รายครู", "room": "รายห้อง"}
KEY = {"group": ("class_id", "class_name"), "teacher": ("teacher_id", "teacher_name"), "room": ("room_id", "room_name")}
COLUMNS = [("day", "วัน"), ("period", "คาบ"), ("time", "เวลา"), ("subject_id", "รหัสวิชา"), ("subject_name", "วิชา"),
           ("course_type", "ประเภท"), ("class_name", "กลุ่มเรียน"), ("teacher_name", "ครู"), ("room_name", "ห้อง")]


def _sort(entries: list[dict[str, Any]], view: View, day_order: list[str]) -> list[dict[str, Any]]:
    di = {d: i for i, d in enumerate(day_order)}
    base = lambda e: (di.get(e["day"], 99), e["period"], e["class_id"])  # noqa: E731
    if view == "full":
        return sorted(entries, key=base)
    k = KEY[view][1]
    return sorted(entries, key=lambda e: (e[k], *base(e)))


def _row(e: dict[str, Any]) -> dict[str, Any]:
    return {"day": DAY_TH.get(e["day"], e["day"]), "period": e["period"], "time": f"{e['start_time']}-{e['end_time']}",
            "subject_id": e["subject_id"], "subject_name": e["subject_name"], "course_type": COURSE_TYPES.get(e["course_type"], ""),
            "class_name": e["class_name"], "teacher_name": e["teacher_name"], "room_name": e["room_name"]}


def filename(view: View, ext: str, scope: str | None = None) -> str:
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    safe = "".join(ch for ch in (scope or "") if ch.isalnum() or ch in "-_")[:30]
    return f"next-class-{view}{('-' + safe) if safe else ''}-{stamp}.{ext}"


# ------------------------------------------------------------------------------------------- safety
_NUM = re.compile(r"-?\d+(\.\d+)?")


def safe_cell(v: Any) -> Any:
    """Phase 5: neutralise spreadsheet formulas (CSV/formula injection) in exported text cells."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") and not _NUM.fullmatch(v):
        return "'" + v
    return v


def _harden_workbook(wb: Any) -> None:
    """openpyxl stores any string starting with '=' as a formula; force such cells back to plain text."""
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if c.data_type == "f":
                    c.data_type = "s"


# ------------------------------------------------------------------------------------------- CSV
def to_csv(entries: list[dict[str, Any]], view: View, lk: Lookups) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    cols = list(COLUMNS)
    if view != "full":  # the view's key column first
        k = {"group": "class_name", "teacher": "teacher_name", "room": "room_name"}[view]
        cols = [c for c in cols if c[0] == k] + [c for c in cols if c[0] != k]
    w.writerow([th for _, th in cols])
    for e in _sort(entries, view, lk.days):
        r = _row(e)
        w.writerow([safe_cell(r[c]) for c, _ in cols])
    return ("﻿" + buf.getvalue()).encode("utf-8")


# ------------------------------------------------------------------------------------------- grids
def _grids(entries: list[dict[str, Any]], view: View) -> dict[str, dict[str, Any]]:
    idk, namek = KEY[view]
    out: dict[str, dict[str, Any]] = {}
    for e in entries:
        g = out.setdefault(e[idk], {"name": e[namek], "cells": defaultdict(list)})
        g["cells"][(e["day"], e["period"])].append(e)
    return dict(sorted(out.items(), key=lambda kv: (kv[1]["name"], kv[0])))


def _cell_lines(es: list[dict[str, Any]], view: View) -> list[str]:
    lines = []
    for e in es:
        other = {"group": f"{e['teacher_name']}\n{e['room_name']}", "teacher": f"{e['class_name']}\n{e['room_name']}",
                 "room": f"{e['class_name']}\n{e['teacher_name']}"}[view]
        lines.append(f"{e['subject_name']}\n{other}")
    return lines


def _period_header(lk: Lookups) -> list[tuple[int, str, str]]:
    """(period, time label, slot type) for each period; the slot type comes from the first day that has it."""
    out = {}
    for s in lk.slots:
        out.setdefault(s.period, (s.period, f"{s.start_time}-{s.end_time}", s.slot_type))
    return [out[p] for p in sorted(out)]


# ------------------------------------------------------------------------------------------- XLSX
def to_xlsx(entries: list[dict[str, Any]], view: View, lk: Lookups, meta: dict[str, Any]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    sage, light, grey = "4A6D4E", "E6EDE6", "F1F1EE"
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor=sage)
    thin = Side(style="thin", color="CDDBCD")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap = Alignment(wrap_text=True, vertical="top")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = "Next Class — ตารางเรียน"
    ws["A1"].font = Font(bold=True, size=16, color=sage)
    info = [("ส่งออกเมื่อ", datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")),
            ("มุมมอง", VIEW_TH[view]), ("ตัวกรอง", meta.get("filters", "ทั้งหมด")),
            ("เวอร์ชัน", f"v{meta['version_no']}" if meta.get("version_no") else f"run #{meta.get('run_id')}"),
            ("คะแนนรวม", meta.get("total_score")), ("จำนวนคาบในไฟล์", len(entries)),
            ("กลุ่มเรียน", len({e["class_id"] for e in entries})), ("ครู", len({e["teacher_id"] for e in entries})),
            ("ห้อง", len({e["room_id"] for e in entries})), ("วิชา", len({e["subject_id"] for e in entries}))]
    for i, (k, v) in enumerate(info, start=3):
        ws.cell(i, 1, k).font = Font(bold=True)
        ws.cell(i, 2, v)
    r0 = len(info) + 5
    for c, h in enumerate(["ประเภท", "ชื่อ", "คาบ/สัปดาห์"], start=1):
        cell = ws.cell(r0, c, h)
        cell.font, cell.fill, cell.border = head_font, head_fill, border
    r = r0 + 1
    for vt, label in (("group", "กลุ่มเรียน"), ("teacher", "ครู"), ("room", "ห้อง")):
        for _, g in _grids(entries, vt).items():
            for c, v in enumerate([label, g["name"], sum(len(x) for x in g["cells"].values())], start=1):
                ws.cell(r, c, v).border = border
            r += 1
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 42
    ws.column_dimensions["C"].width = 14

    # full list
    ls = wb.create_sheet("รายการทั้งหมด")
    for c, (_, th) in enumerate(COLUMNS, start=1):
        cell = ls.cell(1, c, th)
        cell.font, cell.fill, cell.alignment, cell.border = head_font, head_fill, center, border
    for i, e in enumerate(_sort(entries, view, lk.days), start=2):
        row = _row(e)
        for c, (k, _) in enumerate(COLUMNS, start=1):
            ls.cell(i, c, row[k]).border = border
    for c, wdt in enumerate([11, 6, 13, 12, 30, 10, 14, 28, 18], start=1):
        ls.column_dimensions[get_column_letter(c)].width = wdt
    ls.freeze_panes = "A2"
    if entries:
        ls.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}{len(entries) + 1}"

    # grid sheets per view type
    periods = _period_header(lk)
    days = lk.days
    for vt, title in (("group", "รายกลุ่ม"), ("teacher", "รายครู"), ("room", "รายห้อง")):
        gs = wb.create_sheet(title)
        gs.column_dimensions["A"].width = 12
        for c in range(len(periods)):
            gs.column_dimensions[get_column_letter(c + 2)].width = 24
        row = 1
        for _, g in _grids(entries, vt).items():
            gs.cell(row, 1, g["name"]).font = Font(bold=True, size=13, color=sage)
            row += 1
            hc = gs.cell(row, 1, "วัน / คาบ")
            hc.font, hc.fill, hc.alignment, hc.border = head_font, head_fill, center, border
            for c, (p, tl, _) in enumerate(periods, start=2):
                cell = gs.cell(row, c, f"คาบ {p}\n{tl}")
                cell.font, cell.fill, cell.alignment, cell.border = head_font, head_fill, center, border
            gs.row_dimensions[row].height = 30
            row += 1
            stype = {(s.day, s.period): s.slot_type for s in lk.slots}
            for d in days:
                dc = gs.cell(row, 1, DAY_TH.get(d, d))
                dc.font, dc.fill, dc.alignment, dc.border = Font(bold=True), PatternFill("solid", fgColor=light), center, border
                for c, (p, _, _) in enumerate(periods, start=2):
                    es = g["cells"].get((d, p), [])
                    st = stype.get((d, p))
                    txt = "\n".join(_cell_lines(es, vt)) if es else ("" if st in (None, "class") else st)
                    cell = gs.cell(row, c, txt)
                    cell.alignment, cell.border = wrap, border
                    if not es and st not in (None, "class"):
                        cell.fill = PatternFill("solid", fgColor=grey)
                gs.row_dimensions[row].height = 48
                row += 1
            row += 1
    _harden_workbook(wb)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ------------------------------------------------------------------------------------------- PDF
def to_pdf(entries: list[dict[str, Any]], view: View, lk: Lookups, meta: dict[str, Any]) -> bytes:
    from fpdf import FPDF
    from fpdf.enums import WrapMode

    pdf = FPDF(orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(False)
    pdf.add_font("Sarabun", "", str(FONT_DIR / "Sarabun-Regular.ttf"))
    pdf.add_font("Sarabun", "B", str(FONT_DIR / "Sarabun-Bold.ttf"))
    try:
        pdf.set_text_shaping(True)  # HarfBuzz shaping for Thai (needs uharfbuzz)
    except Exception:  # pragma: no cover - fall back to unshaped text
        pass
    pdf.set_title("Next Class Timetable")
    pdf.set_creator("Next Class")
    grid_view: View = "group" if view == "full" else view
    grids = _grids(entries, grid_view)
    periods = _period_header(lk)
    days = lk.days
    stype = {(s.day, s.period): s.slot_type for s in lk.slots}
    stamp = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")
    ver = f"v{meta['version_no']}" if meta.get("version_no") else f"run #{meta.get('run_id')}"
    label = {"group": "กลุ่มเรียน", "teacher": "ครู", "room": "ห้อง"}[grid_view]

    if not grids:
        pdf.add_page()
        pdf.set_font("Sarabun", "B", 18)
        pdf.cell(0, 12, "Next Class — ตารางเรียน", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Sarabun", "", 12)
        pdf.cell(0, 8, f"ไม่มีคาบเรียนที่ตรงกับตัวกรอง ({meta.get('filters', '')})")
    usable_w = 297 - 20
    day_w = 22
    col_w = (usable_w - day_w) / max(1, len(periods))
    for _, g in grids.items():
        pdf.add_page()
        pdf.set_margins(10, 10, 10)
        pdf.set_xy(10, 10)
        pdf.set_font("Sarabun", "B", 17)
        pdf.set_text_color(42, 59, 45)
        pdf.cell(0, 9, f"ตารางเรียน{label}: {g['name']}", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Sarabun", "", 9)
        pdf.set_text_color(107, 117, 111)
        n = sum(len(x) for x in g["cells"].values())
        pdf.cell(0, 5, f"Next Class · {ver} · {n} คาบ · ตัวกรอง: {meta.get('filters', 'ทั้งหมด')} · พิมพ์เมื่อ {stamp}",
                 new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
        pdf.set_text_color(29, 36, 32)
        avail_h = 210 - pdf.get_y() - 12
        row_h = max(12, min(30, (avail_h - 14) / max(1, len(days))))
        font = 7.5 if col_w < 28 else 8.5
        with pdf.table(col_widths=[day_w] + [col_w] * len(periods), text_align="CENTER", line_height=font * 0.45,
                       wrapmode=WrapMode.CHAR, first_row_as_headings=True, padding=1,
                       headings_style=__import__("fpdf").FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=(74, 109, 78), size_pt=8),
                       borders_layout="ALL", gutter_height=0) as t:
            h = t.row(min_height=10)
            h.cell("วัน")
            for p, tl, _ in periods:
                h.cell(f"คาบ {p}\n{tl}")
            for d in days:
                rw = t.row(min_height=row_h)
                pdf.set_font("Sarabun", "B", 9)
                rw.cell(DAY_TH.get(d, d), style=__import__("fpdf").FontFace(emphasis="BOLD", fill_color=(230, 237, 230), size_pt=9))
                for p, _, _ in periods:
                    es = g["cells"].get((d, p), [])
                    st = stype.get((d, p))
                    if es:
                        rw.cell("\n".join(_cell_lines(es, grid_view)), style=__import__("fpdf").FontFace(size_pt=font))
                    elif st not in (None, "class"):
                        rw.cell({"lunch": "พักกลางวัน", "break": "พัก", "activity": "กิจกรรม"}.get(st, st),
                                style=__import__("fpdf").FontFace(size_pt=font, color=(141, 150, 143), fill_color=(241, 241, 238)))
                    else:
                        rw.cell("")
        pdf.set_font("Sarabun", "", 8)
        pdf.set_text_color(141, 150, 143)
        pdf.set_xy(10, 200)
        pdf.cell(0, 5, f"หน้า {pdf.page_no()} · สร้างจากตารางที่ผ่าน Independent Validation ของ Next Class", align="R")
    return bytes(pdf.output())
