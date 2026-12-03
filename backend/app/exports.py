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


RAW_COLUMNS = ("group_id", "timeslot_id", "subject_id", "teacher_id", "room_id")


def to_raw_csv(entries: list[dict[str, Any]], lk: Lookups) -> bytes:
    """Plain id table, one row per lesson, in the same column layout as the imported data:
    group_id, timeslot_id, subject_id, teacher_id, room_id (ASCII ids, no names). Sorted by group, then day and period."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(RAW_COLUMNS)
    di = {d: i for i, d in enumerate(lk.days)}
    for e in sorted(entries, key=lambda e: (e["class_id"], di.get(e["day"], 99), e["period"])):
        w.writerow([safe_cell(e[k]) for k in ("class_id", "slot_id", "subject_id", "teacher_id", "room_id")])
    return buf.getvalue().encode("utf-8")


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


# ------------------------------------------------------------------------------------------- sheet layout
# The PDF draws the same college-style sheet as the web (frontend TimetableSheet.tsx): school header + subject
# table on top, then a day x period grid where a lesson over consecutive periods is one merged cell, coloured by
# subject. Keep the two in step when either changes.

# light-theme shades of the web palette (frontend/src/index.css .sc-*): (background, border, accent)
SC_PRINT: dict[str, tuple[tuple[int, int, int], ...]] = {
    "rose": ((255, 228, 230), (253, 164, 175), (244, 63, 94)),
    "orange": ((255, 237, 213), (253, 186, 116), (249, 115, 22)),
    "amber": ((254, 243, 199), (252, 211, 77), (217, 119, 6)),
    "lime": ((236, 252, 203), (190, 242, 100), (101, 163, 13)),
    "emerald": ((209, 250, 229), (110, 231, 183), (16, 185, 129)),
    "teal": ((204, 251, 241), (94, 234, 212), (20, 184, 166)),
    "cyan": ((207, 250, 254), (103, 232, 249), (6, 182, 212)),
    "sky": ((224, 242, 254), (125, 211, 252), (14, 165, 233)),
    "indigo": ((224, 231, 255), (165, 180, 252), (99, 102, 241)),
    "violet": ((237, 233, 254), (196, 181, 253), (139, 92, 246)),
    "fuchsia": ((250, 232, 255), (240, 171, 252), (217, 70, 239)),
    "stone": ((231, 229, 228), (168, 162, 158), (120, 113, 108)),
}
BREAK_TH = {"lunch": "พักกลางวัน", "break": "พัก", "activity": "กิจกรรม"}


def _sheet_lines(e: dict[str, Any], view: View) -> tuple[str, str, str]:
    """The three lines of a lesson cell, as on the web sheet; what the page's owner implies is left out."""
    if view == "teacher":
        return e["subject_id"], e["room_name"], e["class_name"]
    if view == "room":
        return e["subject_id"], e["class_name"], e["teacher_name"]
    return e["subject_id"], e["room_name"], e["teacher_name"]


def _runs(cells: dict[tuple[str, int], list[dict[str, Any]]], day: str,
          periods: list[int]) -> list[tuple[int, int, list[dict[str, Any]]]]:
    """One day row as (first period index, span, entries); the same lessons in consecutive periods merge."""
    def key(es: list[dict[str, Any]]) -> tuple:
        return tuple(sorted((e["assignment_id"], e["room_id"]) for e in es))

    out = []
    i = 0
    while i < len(periods):
        es = sorted(cells.get((day, periods[i]), []), key=lambda e: (e["subject_id"], e["class_id"]))
        j = i
        if es:
            k = key(es)
            while (j + 1 < len(periods) and periods[j + 1] == periods[j] + 1
                   and key(cells.get((day, periods[j + 1]), [])) == k):
                j += 1
        out.append((i, j - i + 1, es))
        i = j + 1
    return out


def _period_time(lk: Lookups, p: int) -> str:
    s = (next((x for x in lk.slots if x.period == p and x.slot_type == "class"), None)
         or next((x for x in lk.slots if x.period == p), None))
    return f"{s.start_time} - {s.end_time}" if s else ""


def _subject_rows(es: list[dict[str, Any]], lk: Lookups) -> list[dict[str, Any]]:
    """Subject table rows: ท. / ป. counted from theory / practical periods, น. = credits, ชม. = periods."""
    rows: dict[str, dict[str, Any]] = {}
    for e in es:
        r = rows.setdefault(e["subject_id"], {"id": e["subject_id"], "name": e["subject_name"], "t": 0, "p": 0})
        r["p" if e["course_type"] == "practical" else "t"] += 1
    out = []
    for sid in sorted(rows):
        s = lk.subjects.get(sid)
        out.append({**rows[sid], "credits": (s.credits if s is not None else "") or "",
                    "hours": rows[sid]["t"] + rows[sid]["p"]})
    return out


def _owner_info(view: View, gid: str, name: str, es: list[dict[str, Any]], lk: Lookups, term: str) -> list[tuple[str, str]]:
    info = [("ภาคเรียนที่", term or "-")]
    if view == "group":
        info.append(("กลุ่มเรียน", name))
        c = lk.classes.get(gid)
        if c is not None and c.grade_level:
            info.append(("ระดับชั้น", c.grade_level))
        hr = lk.teachers.get(c.homeroom_teacher_id) if c is not None and c.homeroom_teacher_id else None
        info.append(("ครูที่ปรึกษา", hr.name if hr else "-"))
    elif view == "teacher":
        info += [("ชื่อ-สกุล", name), ("รหัสครู", gid)]
        t = lk.teachers.get(gid)
        if t is not None and t.department:
            info.append(("แผนก", t.department))
    else:
        info.append(("ห้อง", name))
        if es and es[0].get("building"):
            info.append(("อาคาร", es[0]["building"]))
    return info


def _logo_bytes(logo: str) -> bytes | None:
    """The Admin's logo (a data URL) or the bundled Next Class mark; None when neither can be read."""
    import base64

    if logo.startswith("data:") and "," in logo:
        try:
            return base64.b64decode(logo.split(",", 1)[1])
        except Exception:
            return None
    from .config import get_settings

    settings = get_settings()

    root = Path(__file__).resolve().parents[2]
    candidates = [Path(settings.frontend_dist) / "logo-mark.png"] if settings.frontend_dist else []
    candidates += [root / "frontend" / "public" / "logo-mark.png", root / "frontend" / "dist" / "logo-mark.png"]
    for p in candidates:
        if p.is_file():
            return p.read_bytes()
    return None


# ------------------------------------------------------------------------------------------- PDF
def to_pdf(entries: list[dict[str, Any]], view: View, lk: Lookups, meta: dict[str, Any],
           sheet: dict[str, Any] | None = None, colors: dict[str, str] | None = None) -> bytes:
    """A4 landscape, one sheet per group / teacher / room, drawn like the web timetable sheet.

    `sheet` = header settings (school_name, term, logo, assembly_label, assembly_time); `colors` = subject -> palette key.
    """
    from fpdf import FPDF

    st = {"school_name": "", "term": "", "logo": "", "assembly_label": "กิจกรรมหน้าเสาธง", "assembly_time": "",
          **(sheet or {})}
    colors = colors or {}
    pdf = FPDF(orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(False)
    pdf.set_margins(8, 8, 8)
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
    periods = lk.periods
    days = lk.days
    slot_type = {(s.day, s.period): s.slot_type for s in lk.slots}
    stamp = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")
    ver = f"v{meta['version_no']}" if meta.get("version_no") else f"run #{meta.get('run_id')}"
    label = {"group": "กลุ่มเรียน", "teacher": "ครู", "room": "ห้อง"}[grid_view]
    logo = _logo_bytes(st["logo"] or "")
    assembly = (st["assembly_time"] or "").strip()

    INK, SUB, MUTED, LINE, SOFT = (29, 36, 32), (60, 70, 64), (107, 117, 111), (176, 184, 178), (243, 245, 243)
    W, H, M = 297.0, 210.0, 8.0
    UW = W - 2 * M

    def font(size: float, bold: bool = False, color: tuple[int, int, int] = INK) -> None:
        pdf.set_font("Sarabun", "B" if bold else "", size)
        pdf.set_text_color(*color)

    def fit(text: Any, w: float) -> str:
        text = str(text)
        if pdf.get_string_width(text) <= w:
            return text
        while text and pdf.get_string_width(text + "…") > w:
            text = text[:-1]
        return text + "…"

    def box(x: float, y: float, w: float, h: float, fill: tuple[int, int, int] | None = None,
            line: tuple[int, int, int] = LINE, lw: float = 0.2) -> None:
        pdf.set_line_width(lw)
        pdf.set_draw_color(*line)
        if fill:
            pdf.set_fill_color(*fill)
        pdf.rect(x, y, w, h, style="DF" if fill else "D")

    # Text goes through cell(), not text(): with HarfBuzz shaping, text() places Thai marks so that copy / search /
    # pdftotext read "จันทร์" as "จนั ทร์"; cell() keeps the text extractable.
    pdf.c_margin = 0.3

    def put(x: float, y: float, w: float, h: float, text: Any, align: str = "L") -> None:
        """One line of text in a band, vertically centred, cut to fit."""
        pdf.set_xy(x, y)
        pdf.cell(w, h, fit(text, w - 0.8), align=align)

    def text_c(x: float, y: float, w: float, h: float, text: Any) -> None:
        put(x, y, w, h, text, "C")

    def text_v(x: float, y: float, w: float, h: float, text: str) -> None:
        """Text running bottom-to-top, centred in a tall box (the web's vertical labels)."""
        # turn about the box's bottom-right corner: the unrotated band then starts there (fpdf reads a negative x
        # as "from the right edge", so the band must not start left of the page)
        with pdf.rotation(90, x + w, y + h):
            put(x + w, y + h - w, h, w, text, "C")

    if not grids:
        pdf.add_page()
        font(18, True)
        pdf.cell(0, 12, "Next Class — ตารางเรียน", new_x="LMARGIN", new_y="NEXT")
        font(12)
        pdf.cell(0, 8, f"ไม่มีคาบเรียนที่ตรงกับตัวกรอง ({meta.get('filters', '')})")

    for gid, g in grids.items():
        pdf.add_page()
        cells = g["cells"]
        es_all = [e for es in cells.values() for e in es]

        # ---- header: school + owner on the left, subject table on the right
        subjects = _subject_rows(es_all, lk)
        info = _owner_info(grid_view, gid, g["name"], es_all, lk, st["term"])
        half = (len(subjects) + 1) // 2
        cols = [subjects[:half], subjects[half:]] if len(subjects) > 6 else [subjects]
        per_col = max(len(c) for c in cols)
        sub_rh = 5.0 if per_col <= 8 else 4.2
        head_h, left_w, logo_s = 5.5, 62.0, 15.0
        left_h = 3 + logo_s + 1.5 + 5 + len(info) * 4.4 + 3
        hdr_h = max(left_h, head_h + (per_col + (1 if len(cols) == 1 else 0)) * sub_rh, 30.0)
        if len(cols) > 1:
            hdr_h = max(hdr_h, head_h + (len(cols[-1]) + 1) * sub_rh)
        x0, y0 = M, M
        box(x0, y0, UW, hdr_h)
        box(x0, y0, left_w, hdr_h)
        if logo is not None:
            try:
                pdf.image(io.BytesIO(logo), x=x0 + (left_w - logo_s) / 2, y=y0 + 3, w=logo_s, h=logo_s,
                          keep_aspect_ratio=True)
            except Exception:  # unreadable / unsupported image: leave the space empty
                pass
        font(9.5, True)
        text_c(x0, y0 + 3 + logo_s + 1, left_w, 5, st["school_name"] or "Next Class")
        iy = y0 + 3 + logo_s + 1.5 + 5 + 1
        for k, v in info:
            font(8, True)
            put(x0 + 3, iy, 21, 4.4, k)
            font(8)
            put(x0 + 23.7, iy, left_w - 25, 4.4, v)
            iy += 4.4

        tw = (UW - left_w) / len(cols)
        cw = [21.0, 0.0, 6.5, 6.5, 6.5, 7.5]
        cw[1] = tw - sum(cw)

        def num(s: Any) -> float:
            try:
                return float(s)
            except (TypeError, ValueError):
                return 0.0

        tc = sum(num(r["credits"]) for r in subjects)
        totals = [str(sum(r["t"] for r in subjects)), str(sum(r["p"] for r in subjects)),
                  str(int(tc)) if tc == int(tc) else f"{tc:.1f}", str(sum(r["hours"] for r in subjects))]
        for ci, rows in enumerate(cols):
            tx = x0 + left_w + ci * tw
            x = tx
            font(7.5, True)
            for w_, h_ in zip(cw, ["รหัสวิชา", "ชื่อรายวิชา", "ท.", "ป.", "น.", "ชม."]):
                box(x, y0, w_, head_h)
                text_c(x, y0, w_, head_h, h_)
                x += w_
            ry = y0 + head_h
            for r in rows:
                x = tx
                vals = [r["id"], r["name"], r["t"], r["p"], r["credits"] or "-", r["hours"]]
                for k, (w_, v) in enumerate(zip(cw, vals)):
                    box(x, ry, w_, sub_rh)
                    font(7.5)
                    if k == 0:
                        pdf.set_fill_color(*SC_PRINT.get(colors.get(r["id"], ""), SC_PRINT["stone"])[2])
                        pdf.circle(x=x + 2.3, y=ry + sub_rh / 2, radius=0.9, style="F")
                        put(x + 3.7, ry, w_ - 3.7, sub_rh, v)
                    elif k == 1:
                        put(x + 0.7, ry, w_ - 0.7, sub_rh, v)
                    else:
                        text_c(x, ry, w_, sub_rh, v)
                    x += w_
                ry += sub_rh
            if ci == len(cols) - 1:  # total row under the last column
                font(7.5, True)
                box(tx, ry, cw[0] + cw[1], sub_rh)
                put(tx, ry, cw[0] + cw[1] - 1.7, sub_rh, "รวม", "R")
                x = tx + cw[0] + cw[1]
                for w_, v in zip(cw[2:], totals):
                    box(x, ry, w_, sub_rh)
                    text_c(x, ry, w_, sub_rh, v)
                    x += w_

        # ---- grid: days x periods
        gy = y0 + hdr_h + 3
        day_w = 20.0
        asm_w = 12.0 if assembly else 0.0
        col_w = (UW - day_w - asm_w) / max(1, len(periods))
        time_h, num_h, foot = 7.0, 6.0, 7.0
        row_h = max(12.0, min(28.0, (H - M - foot - gy - time_h - num_h) / max(1, len(days))))
        px = {p: M + day_w + asm_w + i * col_w for i, p in enumerate(periods)}
        tfs = 6.5 if col_w < 22 else 7.5
        # row 1: times
        font(8, True)
        box(M, gy, day_w, time_h)
        text_c(M, gy, day_w, time_h, "เวลา")
        if assembly:
            font(6, True)
            box(M + day_w, gy, asm_w, time_h)
            parts = [s.strip() for s in assembly.split("-", 1)]
            if len(parts) == 2:  # start over end, the column is narrow
                text_c(M + day_w, gy, asm_w, time_h / 2 + 0.4, parts[0] + " -")
                text_c(M + day_w, gy + time_h / 2 - 0.4, asm_w, time_h / 2 + 0.4, parts[1])
            else:
                text_c(M + day_w, gy, asm_w, time_h, assembly)
        font(tfs, True)
        for p in periods:
            box(px[p], gy, col_w, time_h)
            text_c(px[p], gy, col_w, time_h, _period_time(lk, p))
        # row 2: period numbers
        ny = gy + time_h
        font(8, True)
        box(M, ny, day_w, num_h)
        text_c(M, ny, day_w, num_h, "วัน/คาบ")
        for p in periods:
            box(px[p], ny, col_w, num_h)
            text_c(px[p], ny, col_w, num_h, p)
        if assembly:  # morning-assembly column down all days
            box(M + day_w, ny, asm_w, num_h + row_h * len(days))
            font(8, True)
            text_v(M + day_w, ny, asm_w, num_h + row_h * len(days), st["assembly_label"] or "กิจกรรมหน้าเสาธง")
        # a period that is the same break on every day and has no lessons: one tall cell
        col_break = {}
        for p in periods:
            types = [slot_type.get((d, p)) for d in days]
            if (types and types[0] not in (None, "class") and all(t == types[0] for t in types)
                    and not any(cells.get((d, p)) for d in days)):
                col_break[p] = types[0]
        dy = ny + num_h
        for p, t in col_break.items():
            box(px[p], dy, col_w, row_h * len(days), fill=SOFT)
            font(8, True, MUTED)
            text_v(px[p], dy, col_w, row_h * len(days), BREAK_TH.get(t, t))
        for di, d in enumerate(days):
            ry = dy + di * row_h
            font(8.5, True)
            box(M, ry, day_w, row_h)
            text_c(M, ry, day_w, row_h, f"วัน{DAY_TH.get(d, d)}")
            for i, span, es in _runs(cells, d, periods):
                p = periods[i]
                if p in col_break:
                    continue
                x, w_ = px[p], col_w * span
                if not es:
                    t = slot_type.get((d, p))
                    box(x, ry, w_, row_h, fill=None if t else SOFT)
                    if t and t != "class":
                        font(7, True, MUTED)
                        text_c(x, ry, w_, row_h, BREAK_TH.get(t, t))
                    continue
                box(x, ry, w_, row_h)
                ih = (row_h - 1.0) / len(es)
                fs = 7.5 if ih >= 11 else 6.5 if ih >= 8 else 5.5
                lh = fs * 0.42
                for k, e in enumerate(es):
                    bg, bd, _ = SC_PRINT.get(colors.get(e["subject_id"], ""), SC_PRINT["stone"])
                    cy = ry + 0.5 + k * ih
                    box(x + 0.5, cy, w_ - 1.0, ih, fill=bg, line=bd, lw=0.4)
                    top = cy + (ih - lh * 3) / 2
                    for li, line in enumerate(_sheet_lines(e, grid_view)):
                        font(fs, li == 0, INK if li == 0 else SUB)
                        text_c(x + 0.5, top + li * lh, w_ - 1.0, lh, line)

        # ---- footer
        font(7.5, color=MUTED)
        put(M, H - 7, UW - 75, 5, f"{'ตารางสอน' if grid_view == 'teacher' else 'ตารางเรียน'}{label}: {g['name']} · Next Class · {ver} · {len(es_all)} คาบ · "
                                  f"ตัวกรอง: {meta.get('filters', 'ทั้งหมด')} · พิมพ์เมื่อ {stamp}")
        put(W - M - 75, H - 7, 75, 5, f"หน้า {pdf.page_no()} · สร้างจากตารางที่ผ่าน Independent Validation", "R")
    return bytes(pdf.output())
