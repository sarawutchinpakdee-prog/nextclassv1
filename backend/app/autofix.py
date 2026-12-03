"""Automatic repair of uploaded CSV files after the Smart Data Validator has checked them.

Only fixes whose right answer is clear are applied; everything else stays an error for a person to fix:

* enum typos with a close match           sciense_lab -> science_lab
* ids that differ only by case / spacing / zero padding (foreign keys and constraint targets)   t001 -> T001
* numbers written as words or with units   สี่สิบ -> 40, five -> 5, 3 คาบ -> 3
* times and days in other formats           8.30 น. -> 08:30, 0830 -> 08:30, วันจันทร์ -> MON
* a period whose end is not after its start: the times of the same period on the other days
* rows that repeat an earlier row exactly (duplicate key / duplicate combination)
* leading = + - @ (spreadsheet formulas) and control characters in text
* misspelled column headers that the validator already matched are written with the template name

Guesses are never made: an id that only looks similar (T030 vs T013), a value out of range, a teacher over the
weekly limit or a missing value are left alone. The files are repaired as text and validated again; nothing is
saved to the database here.
"""
from __future__ import annotations

import csv
import difflib
import io
import re
from collections import Counter
from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy.orm import Session

from .csv_specs import DAY_ALIASES, DAYS, SPECS, TARGET_DATASET, detect_dataset
from .validator import THAI_DIGITS, DatasetInput, Report, map_headers, parse_csv

MAX_PASSES = 3


@dataclass
class Fix:
    dataset: str
    filename: str
    row: int | None
    column: str | None
    before: str
    after: str
    reason: str


# ------------------------------------------------------------------------------------------- value repair
_TH_NUM = {"ศูนย์": 0, "หนึ่ง": 1, "เอ็ด": 1, "สอง": 2, "ยี่": 2, "สาม": 3, "สี่": 4, "ห้า": 5, "หก": 6, "เจ็ด": 7,
           "แปด": 8, "เก้า": 9, "สิบ": 10, "ร้อย": 100}
_EN_NUM = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                      "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_EN_NUM.update({"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60})


def _thai_words(s: str) -> int | None:
    """สี่สิบ -> 40, ยี่สิบเอ็ด -> 21, ร้อยยี่สิบ -> 120."""
    s = s.replace(" ", "")
    if not s:
        return None
    total, cur, i = 0, None, 0
    words = sorted(_TH_NUM, key=len, reverse=True)
    while i < len(s):
        w = next((w for w in words if s.startswith(w, i)), None)
        if w is None:
            return None
        n = _TH_NUM[w]
        if n in (10, 100):
            total += (1 if cur is None else cur) * n
            cur = None
        else:
            if cur is not None:
                return None
            cur = n
        i += len(w)
    return total + (cur or 0)


def _english_words(s: str) -> int | None:
    """five -> 5, forty-five -> 45."""
    parts = [p for p in re.split(r"[\s\-]+", s.lower()) if p and p != "and"]
    if not parts or any(p not in _EN_NUM for p in parts):
        return None
    if len(parts) == 1:
        return _EN_NUM[parts[0]]
    if len(parts) == 2 and _EN_NUM[parts[0]] >= 20 and _EN_NUM[parts[1]] < 10:
        return _EN_NUM[parts[0]] + _EN_NUM[parts[1]]
    return None


def number_from_text(v: str) -> int | None:
    s = v.strip().translate(THAI_DIGITS)
    nums = re.findall(r"\d+", s.replace(",", ""))
    if len(nums) == 1 and re.fullmatch(r"[^\d]*\d+(?:\.0+)?[^\d]*", s.replace(",", "")):
        return int(nums[0])          # "3 คาบ", "40 คน"
    if nums:
        return None                  # several numbers: which one is meant is unclear
    word = re.sub(r"(คาบ|คน|ที่นั่ง|ชั่วโมง|ชม\.?|periods?|people|seats?)$", "", s.strip(), flags=re.I).strip()
    return _thai_words(word) if not word.isascii() else _english_words(word)


def time_from_text(v: str) -> str | None:
    s = v.strip().translate(THAI_DIGITS).lower()
    s = re.sub(r"\s*(น\.?|นาฬิกา|hrs?\.?|h)$", "", s).strip()
    m = (re.fullmatch(r"(\d{1,2})\s*[:.;,\-\s]\s*(\d{2})", s) or re.fullmatch(r"(\d{1,2})(\d{2})", s)
         or re.fullmatch(r"(\d{1,2})()", s))
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    return f"{h:02d}:{mi:02d}" if h <= 23 and mi <= 59 else None


def day_from_text(v: str) -> str | None:
    s = v.strip().rstrip(".").strip()
    s = re.sub(r"^วัน", "", s).strip()
    for k in (s, s.upper(), s + "."):
        if k in DAY_ALIASES:
            return DAY_ALIASES[k]
    if s.isascii() and len(s) >= 3 and s[:3].upper() in DAYS:
        return s[:3].upper()
    thai = [k for k in DAY_ALIASES if not k.isascii() and len(k) > 2]
    m = difflib.get_close_matches(s, thai, n=1, cutoff=0.75)
    return DAY_ALIASES[m[0]] if m else None


def _id_key(v: str) -> str:
    """Compare ids ignoring case, spaces, dashes / underscores and leading zeros of numbers: t-01 == T001."""
    s = re.sub(r"[\s\-_]+", "", str(v).upper())
    return re.sub(r"\d+", lambda m: str(int(m.group())), s)


def same_id(v: str, pool: set[str]) -> str | None:
    """The one id in `pool` that is `v` written differently, or None if there is none or more than one."""
    k = _id_key(v)
    hits = [p for p in pool if _id_key(p) == k]
    return hits[0] if len(hits) == 1 else None


_QUOTED = re.compile(r"'([^']+)'")
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


# ------------------------------------------------------------------------------------------- one file as a table
class Table:
    def __init__(self, filename: str, key: str, data: bytes) -> None:
        self.filename, self.key = filename, key
        self.inp: DatasetInput | None = parse_csv(key, data, filename, Report())
        self.mapping = map_headers(SPECS[key], self.inp, Report()) if self.inp else {}
        self.by_line = {ln: i for i, ln in enumerate(self.inp.line_numbers)} if self.inp else {}
        self.drop: set[int] = set()

    def row(self, line: int | None) -> dict[str, str] | None:
        if self.inp is None or line is None or line not in self.by_line:
            return None
        return self.inp.rows[self.by_line[line]]

    def header(self, column: str | None) -> str | None:
        return self.mapping.get(column) if column else None

    def to_bytes(self) -> tuple[bytes, list[tuple[str, str]]]:
        """Rewritten CSV (UTF-8, comma, template header names). Returns the bytes and the renamed headers."""
        assert self.inp is not None
        rev = {h: c for c, h in self.mapping.items()}
        headers = [h for h in self.inp.headers if h]
        out_headers = [rev.get(h, h) for h in headers]
        renamed = [(h, o) for h, o in zip(headers, out_headers) if h != o]
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(out_headers)
        for i, r in enumerate(self.inp.rows):
            if i not in self.drop:
                w.writerow([r.get(h, "") for h in headers])
        return ("﻿" + buf.getvalue()).encode("utf-8"), renamed


# ------------------------------------------------------------------------------------------- fixes for one pass
def _fix_issue(i: Any, t: Table, report: Report, put) -> None:
    """Apply the fix for one validator issue to table `t` (if its answer is clear)."""
    spec = SPECS[t.key]
    r = t.row(i.row)
    h = t.header(i.column)
    cur = (r.get(h) or "") if (r is not None and h) else ""
    code = i.code

    if code.startswith("invalid_") and r is not None and h:
        col = spec.column(i.column)
        if "อักขระควบคุม" in i.message:
            put(r, h, cur, _CTRL.sub("", cur), "ลบอักขระควบคุมที่มองไม่เห็น")
        elif "ห้ามขึ้นต้น" in i.message:
            put(r, h, cur, cur.strip().lstrip("=+-@ ").strip(), "ตัดเครื่องหมาย = + - @ หน้าข้อความ (ป้องกันสูตร Excel)")
        elif col is None or "ค่าต้อง" in i.message and col.type == "int":
            return                                    # out of range: the right value is not known
        elif col.type == "enum" and i.suggestion and (m := _QUOTED.search(i.suggestion)):
            put(r, h, cur, m.group(1), "แก้คำสะกดผิดเป็นค่าที่ใกล้เคียง")
        elif col.type == "int":
            n = number_from_text(cur)
            if n is not None and (col.min is None or n >= col.min) and (col.max is None or n <= col.max):
                put(r, h, cur, str(n), "แปลงเป็นตัวเลข")
        elif col.type == "time" and (v := time_from_text(cur)):
            put(r, h, cur, v, "ปรับรูปแบบเวลาเป็น HH:MM")
        elif col.type == "day" and (v := day_from_text(cur)):
            put(r, h, cur, v, "ปรับชื่อวันเป็นรหัสวัน")
        return

    if code == "constraint_value" and r is not None and h:
        n = number_from_text(cur)
        if n is not None:
            put(r, h, cur, str(n), "แปลงเป็นตัวเลข")
        return

    if code in ("fk_missing", "constraint_target") and r is not None and h:
        if code == "constraint_target":
            ref = TARGET_DATASET.get((r.get(t.header("target_type")) or "").strip().lower())
        else:
            col = spec.column(i.column)
            ref = col.fk[0] if col and col.fk else ("teachers" if i.column == "alt_teacher_ids" else None)
        res = report.datasets.get(ref) if ref else None
        if res is None:
            return
        pool = {str(x[SPECS[ref].primary_key]) for x in res.clean_rows if x.get(SPECS[ref].primary_key) is not None}
        bad = i.value or ""
        good = same_id(bad, pool)
        if good is None:
            return
        if i.column == "alt_teacher_ids":   # one id inside a list
            new = re.sub(rf"(?<![\w-]){re.escape(bad)}(?![\w-])", good, cur)
        else:
            new = good
        put(r, h, cur, new, f"รหัสเดียวกันแต่เขียนต่างกัน (ตัวพิมพ์/ช่องว่าง/เลขศูนย์นำหน้า) ตรงกับ {good} ใน {SPECS[ref].filename}")
        return

    if code in ("duplicate_key", "duplicate_combination") and r is not None:
        m = re.search(r"บรรทัด (\d+)", i.message)
        first = t.row(int(m.group(1))) if m else None
        norm = lambda x: {k: (v or "").strip() for k, v in x.items()}  # noqa: E731
        if first is not None and norm(first) == norm(r):
            t.drop.add(t.by_line[i.row])
            put(None, None, f"บรรทัด {i.row}", "(ลบ)", f"แถวซ้ำกับบรรทัด {m.group(1)} ทุกช่อง")
        return

    if code == "slot_time_order" and r is not None:
        hs, he, hp, hd = t.header("start_time"), t.header("end_time"), t.header("period"), t.header("day")
        res = report.datasets.get("timeslots")
        if not (hs and he and hp and res):
            return
        try:
            period = int((r.get(hp) or "").strip().translate(THAI_DIGITS))
        except ValueError:
            return
        day = (r.get(hd) or "").strip() if hd else ""
        times = Counter((x["start_time"], x["end_time"]) for x in res.clean_rows
                        if x.get("period") == period and x.get("start_time") and x.get("end_time")
                        and x["start_time"] < x["end_time"] and x.get("day") != DAY_ALIASES.get(day.upper(), day))
        if not times:
            return
        (s, e), n = times.most_common(1)[0]
        if n * 2 <= sum(times.values()):
            return                                    # the other days do not agree on one time
        before = f"{(r.get(hs) or '').strip()}–{(r.get(he) or '').strip()}"
        r[hs], r[he] = s, e
        put(None, None, before, f"{s}–{e}", f"ใช้เวลาของคาบ {period} จากวันอื่น")


def _one_pass(report: Report, tables: dict[str, Table]) -> list[Fix]:
    fixes: list[Fix] = []
    seen: set[tuple] = set()
    for i in report.issues:
        if i.severity != "error" or i.dataset not in tables:
            continue
        t = tables[i.dataset]

        def put(r, h, before, after, reason, i=i, t=t):
            if r is not None:
                if before == after:
                    return
                r[h] = after
            key = (t.key, i.row, i.column, before)
            if key in seen:
                return
            seen.add(key)
            fixes.append(Fix(t.key, t.filename, i.row, i.column, before, after, reason))

        _fix_issue(i, t, report, put)
    return fixes


# why an error that is left over was not repaired (shown next to it, so the user knows what to decide)
MANUAL_REASON = {
    "duplicate_key": "รหัสซ้ำแต่ข้อมูลในแถวไม่เหมือนกัน — เลือกเองว่าจะเก็บแถวไหน หรือเปลี่ยนรหัสให้ไม่ซ้ำ",
    "duplicate_combination": "ข้อมูลซ้ำแต่แถวไม่เหมือนกันทุกช่อง — เลือกเองว่าจะเก็บแถวไหน",
    "fk_missing": "ไม่พบรหัสนี้ และไม่มีรหัสที่ตรงกันแน่ชัด (รหัสที่คล้ายกันอาจเป็นคนละคน/คนละรายการ) — แก้รหัสหรือเพิ่มข้อมูลที่อ้างถึง",
    "constraint_target": "ไม่พบเป้าหมายของเงื่อนไข — แก้รหัส หรือลบเงื่อนไขนี้",
    "constraint_day": "ต้องเลือกวันเองว่าเงื่อนไขนี้ใช้กับวันไหน",
    "constraint_value": "ไม่รู้ค่าตัวเลขที่ต้องการ — กรอกจำนวนคาบสูงสุดเอง",
    "required": "ช่องที่จำเป็นว่างอยู่ — ระบบไม่รู้ค่าที่ถูกต้อง",
    "missing_column": "ไม่มีคอลัมน์ที่จำเป็น — เพิ่มคอลัมน์ตาม Template",
    "teacher_overload": "ต้องตัดสินใจเรื่องภาระสอน: ลดคาบ ย้ายวิชาให้ครูท่านอื่น หรือเพิ่มภาระสูงสุด",
    "teacher_exceeds_slots": "ต้องตัดสินใจเรื่องภาระสอนหรือเพิ่มคาบเวลา",
    "class_overload": "ต้องลดจำนวนคาบของกลุ่ม หรือเพิ่มคาบเวลา",
    "room_type_missing": "ต้องเพิ่มห้องประเภทนี้ หรือเปลี่ยนประเภทห้องของวิชา",
    "room_capacity": "ต้องเพิ่มห้องหรือคาบเวลา",
    "teacher_no_room": "ครูว่างไม่พอ — ลดเวลาที่ไม่ว่างหรือลดคาบสอน",
    "practice_exceeds_periods": "ไม่รู้ว่าค่าไหนถูก — แก้คาบปฏิบัติหรือคาบ/สัปดาห์เอง",
    "slot_time_order": "เวลาคาบนี้ไม่มีวันอื่นให้เทียบ — แก้เวลาเริ่ม/สิ้นสุดเอง",
    "slot_overlap": "คาบเวลาซ้อนกัน — แก้เวลาเอง",
    "slot_duplicate_period": "คาบเดียวกันมี 2 แถวที่ข้อมูลต่างกัน — ลบแถวที่ไม่ใช้",
}


def _manual(issue: dict[str, Any]) -> str:
    code = issue["code"]
    if code.startswith("invalid_"):
        return ("ค่าเกินช่วงที่อนุญาต ระบบไม่รู้ค่าที่ถูกต้อง — แก้เอง" if "ค่าต้อง" in issue["message"]
                else "อ่านค่าไม่ออกแน่ชัด — แก้ให้ตรงรูปแบบใน Template")
    return MANUAL_REASON.get(code, "ต้องตรวจและแก้ไขเอง")


# ------------------------------------------------------------------------------------------- how-to-fix guidance
GUIDE: dict[str, list[str]] = {
    "duplicate_key": ["ถ้าเป็นคนละรายการจริง ให้เปลี่ยนรหัสของแถวใดแถวหนึ่งเป็นค่าที่ไม่ซ้ำ (ปุ่มแนะนำด้านล่างให้รหัสที่ยังไม่ถูกใช้)",
                      "ถ้าเป็นรายการเดียวกันที่ใส่ซ้ำ ให้ติ๊ก “ลบแถวนี้” ที่แถวที่ไม่ต้องการ"],
    "duplicate_combination": ["แถวสองแถวใช้ค่าชุดเดียวกัน — ลบแถวที่ซ้ำ หรือแก้ค่าให้ต่างกัน"],
    "fk_missing": ["รหัสนี้ไม่มีในไฟล์ที่อ้างถึง — แก้เป็นรหัสที่ถูกต้องที่มีอยู่แล้ว (ดูคำแนะนำรหัสใกล้เคียง)",
                   "หรือไปเพิ่มรหัสนั้นในไฟล์ที่ถูกอ้างถึง (เช่น เพิ่มครู/ห้อง/วิชา) แล้วตรวจอีกครั้ง"],
    "class_overload": ["กลุ่มเรียนนี้มีคาบต่อสัปดาห์มากกว่าจำนวนคาบเรียนที่มี — ลดคาบ/สัปดาห์ของบางวิชาในไฟล์การมอบหมายการสอน",
                       "หรือเพิ่มคาบเวลาในไฟล์ timeslots (เช่น เพิ่มคาบ หรือเปลี่ยนช่วงพักให้เป็นคาบเรียน)"],
    "room_type_missing": ["วิชานี้ต้องใช้ห้องประเภทที่ยังไม่มี — เพิ่มห้องประเภทนั้นในไฟล์ rooms", "หรือเปลี่ยนประเภทห้องของวิชาในไฟล์ subjects เป็นประเภทที่มีห้อง"],
    "room_capacity": ["ห้องประเภทที่ต้องใช้มีไม่พอสำหรับจำนวนคาบ — เพิ่มห้อง หรือเพิ่มคาบเวลา"],
    "teacher_no_room": ["เวลาว่างของครูไม่พอสำหรับภาระสอน — ลดเวลาที่ครูไม่ว่าง (ไฟล์เงื่อนไข) หรือลดคาบสอน"],
    "practice_exceeds_periods": ["คาบปฏิบัติต้องไม่มากกว่าคาบ/สัปดาห์ — แก้ practice_periods หรือ periods_per_week ให้สอดคล้อง"],
    "slot_overlap": ["คาบเวลาสองคาบซ้อนกัน — แก้เวลาเริ่ม/สิ้นสุดของคาบใดคาบหนึ่งไม่ให้ทับกัน (ดูปุ่มแนะนำเวลาที่ไม่ซ้อน)"],
    "slot_time_order": ["เวลาสิ้นสุดต้องหลังเวลาเริ่ม — แก้ end_time (ดูปุ่มแนะนำตามความยาวคาบปกติ)"],
    "slot_duplicate_period": ["คาบเดียวกันมีสองแถวที่ข้อมูลต่างกัน — ลบแถวที่ไม่ใช้ หรือแก้เลขคาบ"],
}


def _slot_count(report: Report) -> int:
    return sum(1 for r in _clean(report, "timeslots") if (r.get("slot_type") or "class") == "class")


def teacher_help(issue: dict[str, Any], rows: list[dict[str, Any]], report: Report) -> tuple[list[str], list[dict[str, Any]]]:
    """Concrete advice for a teacher with too many periods: how far over, who has room, and which lesson to move where.
    Returns (lines of guidance, one-click suggestions that reassign a lesson row to another teacher)."""
    teachers = {str(r["teacher_id"]): r for r in _clean(report, "teachers") if r.get("teacher_id")}
    words = set(re.findall(r"[\w\-./]+", issue["message"]))
    ids = sorted(set(teachers) & words)
    if not ids:
        return [], []
    tid = ids[0]
    assigns = [r for r in _clean(report, "teaching_assignments") if r.get("teacher_id")]
    slots = _slot_count(report)
    load: dict[str, int] = {}
    for a in assigns:
        load[str(a["teacher_id"])] = load.get(str(a["teacher_id"]), 0) + int(a.get("periods_per_week") or 0)

    def cap(t: str) -> int:
        mx = int(teachers[t].get("max_periods_per_week") or slots or 40)
        return min(mx, slots) if slots else mx

    me = teachers[tid]
    name = me.get("name") or tid
    over = load.get(tid, 0) - cap(tid)
    lines = [f"{name} ({tid}) มี {load.get(tid, 0)} คาบ/สัปดาห์ แต่รับได้ไม่เกิน {cap(tid)} คาบ "
             f"(คาบเรียนทั้งสัปดาห์ {slots} คาบ · ภาระสูงสุดที่ตั้งไว้ {me.get('max_periods_per_week')})"]
    if over <= 0:
        lines.append("ภาระไม่เกินแล้วตามค่าปัจจุบัน — กด “บันทึกการแก้และตรวจใหม่” เพื่อตรวจอีกครั้ง")
        return lines, []
    lines.append(f"ต้องย้ายอย่างน้อย {over} คาบให้ครูท่านอื่น หรือเพิ่มคาบเวลา")
    free = {t: cap(t) - load.get(t, 0) for t in teachers if t != tid and cap(t) - load.get(t, 0) > 0}
    dept = me.get("department")
    order = sorted(free, key=lambda t: (teachers[t].get("department") != dept, -free[t]))
    if not order:
        lines.append("ตอนนี้ไม่มีครูท่านอื่นที่ยังว่างรับเพิ่ม — ต้องเพิ่มครูหรือเพิ่มคาบเวลา")
        return lines, []
    lines.append("ครูที่ยังรับเพิ่มได้: " + ", ".join(
        f"{t} {teachers[t].get('name') or ''} (ว่าง {free[t]} คาบ{' · แผนกเดียวกัน' if teachers[t].get('department') == dept else ''})".replace("  ", " ")
        for t in order[:5]))
    # plan: move the biggest lessons first until the teacher is back under ~90% of what they can take
    goal = max(0, int(cap(tid) * 0.9))
    mine = sorted((r for r in rows if r["dataset"] == "teaching_assignments" and r["values"].get("teacher_id") == tid),
                  key=lambda r: -int(r["values"].get("periods_per_week") or 0))
    cur, room = load[tid], dict(free)
    suggestions: list[dict[str, Any]] = []
    moved: list[str] = []
    for r in mine:
        if cur <= goal:
            break
        n = int(r["values"].get("periods_per_week") or 0)
        target = next((t for t in order if room[t] >= n), None)
        if n <= 0 or target is None:
            continue
        cur -= n
        room[target] -= n
        label = f"ย้าย {r['values'].get('subject_id')} ของ {r['values'].get('class_id')} ({n} คาบ) ไปให้ {target}"
        suggestions.append({"filename": r["filename"], "line": r["line"], "set": {"teacher_id": target}, "label": label})
        moved.append(f"{label} → {tid} เหลือ {cur} คาบ, {target} เป็น {cap(target) - room[target]} คาบ")
    if moved:
        lines.append("ตัวอย่างการย้าย (กดปุ่มด้านล่างเพื่อเลือก — เลือกได้หลายรายการ): " + "; ".join(moved))
    if cur > cap(tid):
        lines.append("แม้ย้ายตามตัวอย่าง ภาระยังเกิน — ต้องเพิ่มครูหรือเพิ่มคาบเวลาด้วย")
    lines.append("หรือถ้าไม่ย้ายวิชา: เพิ่มคาบเวลาในไฟล์ timeslots ให้เพียงพอกับภาระของครู")
    return lines, suggestions


def guidance(issue: dict[str, Any], rows: list[dict[str, Any]], report: Report) -> tuple[list[str], list[dict[str, Any]]]:
    """(how-to-fix lines, extra one-click suggestions) for an error left for a person."""
    if issue["code"] in ("teacher_exceeds_slots", "teacher_overload"):
        lines, extra = teacher_help(issue, rows, report)
        if lines:
            return lines, extra
    lines = list(GUIDE.get(issue["code"], []))
    if issue["code"].startswith("invalid_"):
        lines = ["แก้ค่าให้ตรงรูปแบบและช่วงที่อนุญาตของคอลัมน์นี้ (ดูคำอธิบายคอลัมน์ใน Template)"]
    if issue.get("suggestion"):
        lines.append(str(issue["suggestion"]))
    return lines, []


def tables_out(tables: dict[str, Table], limit: int = 3000) -> list[dict[str, Any]]:
    """Every row of every file (with its line number), so the page can show and edit all of them."""
    out = []
    for key, t in tables.items():
        if t.inp is None:
            continue
        cols = SPECS[key].column_names
        rows = []
        for line, idx in t.by_line.items():
            if idx in t.drop:
                continue
            r = t.inp.rows[idx]
            rows.append({"line": line, "values": {c: ((r.get(h) or "") if (h := t.header(c)) else "") for c in cols}})
        out.append({"dataset": key, "filename": t.filename, "columns": cols, "rows": rows[:limit], "truncated": len(rows) > limit})
    return out


# ------------------------------------------------------------------------------------------- entry point
def _tables(files: list[tuple[str, bytes]]) -> dict[str, Table]:
    tables: dict[str, Table] = {}
    for name, data in files:
        key = detect_dataset(name, data)
        if key and key not in tables:
            t = Table(name, key, data)
            if t.inp is not None:
                tables[key] = t
    return tables


def _row_out(t: Table, line: int, focus: str | None) -> dict[str, Any] | None:
    r = t.row(line)
    if r is None:
        return None
    values = {c: ((r.get(h) or "") if (h := t.header(c)) else "") for c in SPECS[t.key].column_names}
    return {"dataset": t.key, "filename": t.filename, "line": line, "values": values, "focus": focus}


def _rows_where(t: Table | None, column: str, value: str, focus: str) -> list[dict[str, Any]]:
    if t is None or t.inp is None or not (h := t.header(column)):
        return []
    out = []
    for line, idx in t.by_line.items():
        if (t.inp.rows[idx].get(h) or "").strip() == value and (row := _row_out(t, line, focus)):
            out.append(row)
    return out


def related_rows(issue: dict[str, Any], tables: dict[str, Table], report: Report) -> list[dict[str, Any]]:
    """The uploaded rows a person would edit to fix this error (empty when the data is not in an uploaded file)."""
    t = tables.get(issue["dataset"])
    rows: list[dict[str, Any]] = []
    if t is not None and issue.get("row") is not None:
        if row := _row_out(t, issue["row"], issue.get("column")):
            rows.append(row)
        if issue["code"] in ("duplicate_key", "duplicate_combination") and (m := re.search(r"บรรทัด (\d+)", issue["message"])):
            if first := _row_out(t, int(m.group(1)), issue.get("column")):
                rows.insert(0, first)
        return rows
    msg = issue["message"]
    words = set(re.findall(r"[\w\-./]+", msg))
    code = issue["code"]
    if code in ("teacher_overload", "teacher_exceeds_slots", "teacher_no_room"):
        ids = {str(r["teacher_id"]) for r in _clean(report, "teachers") if r.get("teacher_id")}
        for tid in sorted(ids & words):
            rows += _rows_where(tables.get("teachers"), "teacher_id", tid, "max_periods_per_week")
            rows += _rows_where(tables.get("teaching_assignments"), "teacher_id", tid, "periods_per_week")
    elif code == "class_overload":
        for c in _clean(report, "classes"):
            if c.get("class_id") and (str(c["class_id"]) in words or (c.get("name") and str(c["name"]) in msg)):
                rows += _rows_where(tables.get("teaching_assignments"), "class_id", str(c["class_id"]), "periods_per_week")
                break
    elif code == "room_type_missing" and (m := re.search(r"ประเภท '([^']+)'", msg)):
        rows += _rows_where(tables.get("subjects"), "room_type", m.group(1), "room_type")
    return rows[:40]


def _clean(report: Report, key: str) -> list[dict[str, Any]]:
    res = report.datasets.get(key)
    return res.clean_rows if res is not None else []


# ------------------------------------------------------------------------------------------- suggested values
def _mins(t: str) -> int | None:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", (t or "").strip())
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def _hhmm(n: int) -> str | None:
    return f"{n // 60:02d}:{n % 60:02d}" if 0 <= n < 24 * 60 else None


def new_id(value: str, taken: set[str]) -> str:
    """An id like `value` that nobody uses: T003 -> T020 (after the highest T0xx), R-101 -> R-102, ABC -> ABC-2."""
    taken_k = {_id_key(x) for x in taken}
    m = re.fullmatch(r"(.*?)(\d+)", value.strip())
    if m:
        prefix, digits = m.group(1), m.group(2)
        nums = [int(mm.group(1)) for x in taken if (mm := re.fullmatch(re.escape(prefix) + r"(\d+)", x.strip()))]
        n = max(nums + [int(digits)]) + 1
        while _id_key(f"{prefix}{n:0{len(digits)}d}") in taken_k:
            n += 1
        return f"{prefix}{n:0{len(digits)}d}"
    n = 2
    while _id_key(f"{value.strip()}-{n}") in taken_k:
        n += 1
    return f"{value.strip()}-{n}"


def suggestions(issue: dict[str, Any], rows: list[dict[str, Any]], report: Report) -> list[dict[str, Any]]:
    """One-click values for the "แก้เอง" dialog that do not clash with anything: an unused id / room number, a free
    period number, times that do not overlap, the allowed limit ... Each: {filename, line, set: {column: value}, label}."""
    own = next((r for r in rows if r["line"] == issue.get("row") and r["dataset"] == issue["dataset"]), None)
    if own is None:
        return []
    code, ds, v = issue["code"], issue["dataset"], own["values"]
    out: list[dict[str, Any]] = []

    def add(values: dict[str, str], label: str) -> None:
        if any(v.get(k, "") != x for k, x in values.items()):
            out.append({"filename": own["filename"], "line": own["line"], "set": values, "label": label})

    spec = SPECS[ds]
    if code == "duplicate_key":
        pk = spec.primary_key
        taken = {str(r[pk]) for r in _clean(report, ds) if r.get(pk) is not None}
        nid = new_id(v.get(pk, ""), taken)
        add({pk: nid}, f"{'เลขห้อง' if ds == 'rooms' else 'รหัส'}ใหม่ที่ไม่ซ้ำ: {nid}")
    elif code in ("duplicate_combination", "slot_duplicate_period") and ds == "timeslots":
        day = DAY_ALIASES.get((v.get("day") or "").strip().upper(), (v.get("day") or "").strip())
        used = {r["period"] for r in _clean(report, "timeslots") if r.get("day") == day and r.get("period") is not None}
        free = (max(used) + 1) if used else 1
        add({"period": str(free)}, f"คาบที่ยังไม่มีในวันนี้: คาบ {free}")
    elif code == "slot_overlap" and (m := re.search(r"\((\d\d:\d\d)–(\d\d:\d\d)\) ซ้อนกับคาบ \S+ \((\d\d:\d\d)–(\d\d:\d\d)\)", issue["message"])):
        a_end, b_start, b_end = _mins(m.group(2)), _mins(m.group(3)), _mins(m.group(4))
        if None not in (a_end, b_start, b_end) and b_end > b_start:
            s, e = _hhmm(a_end), _hhmm(a_end + (b_end - b_start))
            if s and e:
                add({"start_time": s, "end_time": e}, f"เวลาที่ไม่ซ้อน: {s}–{e}")
    elif code == "slot_time_order":
        start = _mins(v.get("start_time", ""))
        lens = Counter(e - s for r in _clean(report, "timeslots")
                       if (s := _mins(str(r.get("start_time") or ""))) is not None
                       and (e := _mins(str(r.get("end_time") or ""))) is not None and e > s)
        if start is not None:
            n = lens.most_common(1)[0][0] if lens else 50
            if e := _hhmm(start + n):
                add({"end_time": e}, f"เวลาสิ้นสุดตามความยาวคาบปกติ ({n} นาที): {e}")
    elif code.startswith("invalid_") and issue.get("column") and (col := spec.column(issue["column"])) and col.type == "int":
        if "ไม่เกิน" in issue["message"] and col.max is not None:
            add({col.name: str(col.max)}, f"ค่าสูงสุดที่อนุญาต: {col.max}")
        elif "ไม่น้อยกว่า" in issue["message"] and col.min is not None:
            add({col.name: str(col.min)}, f"ค่าต่ำสุดที่อนุญาต: {col.min}")
    elif code == "practice_exceeds_periods" and v.get("periods_per_week"):
        add({"practice_periods": v["periods_per_week"]}, f"คาบปฏิบัติเท่ากับคาบ/สัปดาห์: {v['periods_per_week']}")
    if issue.get("suggestion") and issue.get("column") and (m := _QUOTED.search(issue["suggestion"])):
        add({issue["column"]: m.group(1)}, f"ใช้ค่าที่ระบบแนะนำ: {m.group(1)}")
    return out


def _result(db: Session, before: dict[str, Any], current: list[tuple[str, bytes]], fixes: list[Fix]) -> dict[str, Any]:
    from .services import validate_uploads

    after, _ = validate_uploads(db, current)
    rep = after.to_dict()
    tables = _tables(current)
    return {
        "fixes": [asdict(f) for f in fixes],
        "before": before,
        "report": rep,
        "manual": [{**i, "reason": _manual(i), "rows": rows, "suggestions": suggestions(i, rows, after) + extra, "guidance": lines}
                   for i in rep["issues"] if i["severity"] == "error"
                   for rows in [related_rows(i, tables, after)] for lines, extra in [guidance(i, rows, after)]],
        "files": [{"filename": n, "content": d.decode("utf-8-sig")} for n, d in current],
        "tables": tables_out(tables),
    }


def autofix(db: Session, files: list[tuple[str, bytes]]) -> dict[str, Any]:
    """Validate, repair what is clear, validate again. Returns the repaired files, the fixes and both reports."""
    from .dataset_adapter import adapt
    from .services import validate_uploads

    adapted = adapt(files)
    current = list(adapted.files) if adapted is not None else list(files)
    before, _ = validate_uploads(db, files)
    fixes: list[Fix] = []
    renamed: dict[str, list[tuple[str, str]]] = {}
    # a fix can uncover the next error (e.g. a repaired id lets a duplicate show), so repeat a few times
    for _pass in range(MAX_PASSES):
        report, _uploaded = validate_uploads(db, current)
        tables = _tables(current)
        got = _one_pass(report, tables)
        # every file is rewritten at least once: UTF-8, comma separated, template header names
        out = []
        for name, data in current:
            t = next((x for x in tables.values() if x.filename == name), None)
            if t is None:
                out.append((name, data))
                continue
            new, ren = t.to_bytes()
            if ren:
                renamed[name] = ren
            out.append((name, new))
        current = out
        fixes += got
        if not got:
            break
    for name, ren in renamed.items():
        key = detect_dataset(name, dict(current)[name]) or name
        for old, new in ren:
            fixes.append(Fix(key, name, 1, new, old, new, "เปลี่ยนชื่อหัวคอลัมน์ให้ตรงกับ Template"))
    return _result(db, before.to_dict()["summary"], current, fixes)


def apply_edits(db: Session, files: list[tuple[str, bytes]], edits: list[dict[str, Any]]) -> dict[str, Any]:
    """A person's own fixes: set cells or delete rows (by file name and line), then validate again.

    edits: [{"filename", "line", "column", "value"}] or [{"filename", "line", "delete": true}].
    Lines are the line numbers of the files as sent (the ones the report and `rows` showed).
    """
    from .dataset_adapter import adapt
    from .services import validate_uploads

    adapted = adapt(files)
    if adapted is not None:           # teacher/subject/.../teach/register set: edit the converted (canonical) files
        files = list(adapted.files)
    before, _ = validate_uploads(db, files)
    tables = {t.filename: t for t in _tables(files).values()}
    done: list[Fix] = []
    for e in edits:
        t = tables.get(e.get("filename") or "")
        if t is None or t.inp is None:
            raise ValueError(f"ไม่พบไฟล์ '{e.get('filename')}'")
        line = int(e.get("line") or 0)
        r = t.row(line)
        if r is None:
            raise ValueError(f"{t.filename}: ไม่พบบรรทัด {line}")
        if e.get("delete"):
            t.drop.add(t.by_line[line])
            done.append(Fix(t.key, t.filename, line, None, f"บรรทัด {line}", "(ลบ)", "แก้เอง: ลบแถว"))
            continue
        col = e.get("column")
        if SPECS[t.key].column(col or "") is None:
            raise ValueError(f"{t.filename}: ไม่มีคอลัมน์ '{col}'")
        value = str(e.get("value") or "")[:500]
        h = t.header(col)
        if h is None:   # the file lacks this column: add it
            t.inp.headers.append(col)
            t.mapping[col] = h = col
        before_v = r.get(h) or ""
        if before_v != value:
            r[h] = value
            done.append(Fix(t.key, t.filename, line, col, before_v, value, "แก้เอง"))
    current = []
    for name, data in files:
        t = tables.get(name)
        current.append((name, t.to_bytes()[0]) if t is not None else (name, data))
    return _result(db, before.to_dict()["summary"], current, done)
