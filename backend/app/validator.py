"""Smart Data Validator.

Runs in four layers and never raises on bad data; it reports issues instead:
  1. File   : encoding (UTF-8 / Thai Windows-874), delimiter, empty file
  2. Schema : missing / unknown / misspelled headers (auto-mapped when close)
  3. Row    : required values, types, ranges, enums, auto-normalisation
              (Thai digits, Thai day names, 8.30 -> 08:30, case, whitespace)
  4. Cross  : primary keys, foreign keys with "did you mean", and feasibility
              checks (teacher overload, class overload, room types and sizes,
              time-slot overlaps, constraint targets)

Severity: error blocks the import, warning should be reviewed, info is a note
about something the validator fixed or noticed.
"""
from __future__ import annotations

import csv
import difflib
import io
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from .csv_specs import DAY_ALIASES, DAYS, IMPORT_ORDER, SPECS, TARGET_DATASET, Column, DatasetSpec

Severity = Literal["error", "warning", "info"]
MAX_ISSUES = 2000
THAI_DIGITS = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TIME_RE = re.compile(r"^(\d{1,2})[:.](\d{2})$")
FORMULA_PREFIXES = ("=", "+", "-", "@")
MAX_CELL_LEN = 200


@dataclass
class Issue:
    severity: Severity
    code: str
    dataset: str
    message: str
    row: int | None = None       # line number in the CSV (header = line 1)
    column: str | None = None
    value: str | None = None
    suggestion: str | None = None


@dataclass
class DatasetInput:
    key: str
    rows: list[dict[str, str]]
    headers: list[str]
    source: Literal["upload", "database"] = "upload"
    filename: str | None = None
    line_numbers: list[int] = field(default_factory=list)


@dataclass
class DatasetResult:
    key: str
    source: str
    filename: str | None
    total_rows: int = 0
    valid_rows: int = 0
    errors: int = 0
    warnings: int = 0
    infos: int = 0
    clean_rows: list[dict[str, Any]] = field(default_factory=list)


class Report:
    def __init__(self) -> None:
        self.issues: list[Issue] = []
        self.truncated = False
        self.datasets: dict[str, DatasetResult] = {}
        self._row_errors: dict[str, set[int]] = defaultdict(set)

    def add(self, severity: Severity, code: str, dataset: str, message: str, **kw: Any) -> None:
        res = self.datasets.get(dataset)
        if res is not None:
            if severity == "error":
                res.errors += 1
                if kw.get("row") is not None:
                    self._row_errors[dataset].add(kw["row"])
            elif severity == "warning":
                res.warnings += 1
            else:
                res.infos += 1
        if len(self.issues) >= MAX_ISSUES:
            self.truncated = True
            return
        self.issues.append(Issue(severity, code, dataset, message, **kw))

    @property
    def error_count(self) -> int:
        return sum(d.errors for d in self.datasets.values()) + sum(
            1 for i in self.issues if i.severity == "error" and i.dataset not in self.datasets
        )

    @property
    def warning_count(self) -> int:
        return sum(d.warnings for d in self.datasets.values()) + sum(
            1 for i in self.issues if i.severity == "warning" and i.dataset not in self.datasets
        )

    @property
    def info_count(self) -> int:
        return sum(d.infos for d in self.datasets.values())

    def quality_score(self) -> int:
        rows = sum(d.total_rows for d in self.datasets.values()) or 1
        penalty = (self.error_count * 4 + self.warning_count * 1) / rows * 100
        return max(0, min(100, round(100 - penalty)))

    def to_dict(self, include_rows: bool = False) -> dict[str, Any]:
        datasets = []
        for key in IMPORT_ORDER:
            d = self.datasets.get(key)
            if d is None:
                continue
            d.valid_rows = d.total_rows - len(self._row_errors.get(key, set()))
            item = {k: v for k, v in asdict(d).items() if k != "clean_rows"}
            item["title_th"] = SPECS[key].title_th
            if include_rows:
                item["clean_rows"] = d.clean_rows
            datasets.append(item)
        return {
            "ok": self.error_count == 0,
            "quality_score": self.quality_score(),
            "summary": {
                "errors": self.error_count,
                "warnings": self.warning_count,
                "infos": self.info_count,
                "datasets": len(datasets),
                "rows": sum(d["total_rows"] for d in datasets),
            },
            "datasets": datasets,
            "issues": [asdict(i) for i in self.issues],
            "truncated": self.truncated,
        }


# ---------------------------------------------------------------- 1. file layer
def decode_bytes(data: bytes) -> tuple[str, str]:
    for enc in ("utf-8-sig", "cp874", "tis-620"):
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace"), "utf-8 (replaced)"


def normalize_header(h: str) -> str:
    return re.sub(r"[\s\-]+", "_", h.strip().strip("﻿").lower())


def parse_csv(key: str, data: bytes, filename: str, report: Report) -> DatasetInput | None:
    text, enc = decode_bytes(data)
    if enc != "utf-8-sig":
        report.add("info", "encoding", key, f"อ่านไฟล์ด้วย encoding {enc} (แนะนำให้บันทึกเป็น UTF-8)")
    if not text.strip():
        report.add("error", "empty_file", key, "ไฟล์ว่างเปล่า", suggestion="ดาวน์โหลด Template แล้วกรอกข้อมูล")
        return None
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","
    if delimiter != ",":
        report.add("info", "delimiter", key, f"ตรวจพบตัวคั่น '{delimiter}' และอ่านให้อัตโนมัติ")
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        all_rows = list(reader)
    except csv.Error as exc:
        report.add("error", "csv_parse", key, f"อ่าน CSV ไม่ได้: {exc}")
        return None
    if not all_rows:
        report.add("error", "empty_file", key, "ไม่พบหัวตาราง")
        return None
    headers = [normalize_header(h) for h in all_rows[0]]
    renamed = [f"'{raw.strip()}'→'{h}'" for raw, h in zip(all_rows[0], headers) if raw.strip().strip("\ufeff") != h]
    if renamed:
        report.add("info", "header_normalized", key, f"ปรับรูปแบบหัวคอลัมน์ให้อัตโนมัติ: {', '.join(renamed[:5])}")
    rows: list[dict[str, str]] = []
    lines: list[int] = []
    for idx, raw in enumerate(all_rows[1:], start=2):
        if not any(cell.strip() for cell in raw):
            continue  # blank line
        if len(raw) > len(headers) and any(c.strip() for c in raw[len(headers):]):
            report.add("warning", "extra_cells", key, f"มีข้อมูลเกินจำนวนคอลัมน์ ({len(raw)} > {len(headers)})", row=idx,
                       suggestion="ตรวจสอบเครื่องหมายจุลภาคในข้อความ ให้ครอบด้วยเครื่องหมายคำพูด")
        rows.append({h: (raw[i] if i < len(raw) else "") for i, h in enumerate(headers) if h})
        lines.append(idx)
    return DatasetInput(key=key, rows=rows, headers=headers, source="upload", filename=filename, line_numbers=lines)


# -------------------------------------------------------------- 2. schema layer
def map_headers(spec: DatasetSpec, inp: DatasetInput, report: Report) -> dict[str, str]:
    """Return mapping of spec column -> header present in the file."""
    expected = spec.column_names
    present = [h for h in inp.headers if h]
    mapping: dict[str, str] = {c: c for c in expected if c in present}
    unknown = [h for h in present if h not in expected]
    for h in unknown:
        candidates = [c for c in expected if c not in mapping]
        match = difflib.get_close_matches(h, candidates, n=1, cutoff=0.75)
        if match:
            mapping[match[0]] = h
            report.add("info", "header_automap", spec.key, f"จับคู่คอลัมน์ '{h}' เป็น '{match[0]}' ให้อัตโนมัติ",
                       column=match[0], value=h, suggestion=f"เปลี่ยนชื่อหัวคอลัมน์เป็น '{match[0]}'")
        else:
            report.add("warning", "unknown_column", spec.key, f"คอลัมน์ '{h}' ไม่อยู่ในรูปแบบ และจะถูกข้าม",
                       column=h)
    for col in spec.columns:
        if col.name not in mapping and col.required:
            report.add("error", "missing_column", spec.key, f"ไม่พบคอลัมน์ที่จำเป็น '{col.name}'",
                       column=col.name, suggestion=f"เพิ่มคอลัมน์ '{col.name}' ({col.description})")
    dup = [h for h, n in Counter(present).items() if n > 1]
    for h in dup:
        report.add("error", "duplicate_column", spec.key, f"หัวคอลัมน์ '{h}' ซ้ำกัน", column=h)
    return mapping


# ----------------------------------------------------------------- 3. row layer
def _convert(col: Column, raw: str) -> tuple[Any, str | None, str | None]:
    """Return (value, error_message, info_message)."""
    v = raw.strip()
    # Phase 5 security: reject control characters, over-long cells and spreadsheet formulas
    # (CSV/formula injection: a cell like =HYPERLINK(...) would execute when an export is opened in Excel).
    if any(ord(ch) < 32 and ch not in "\t" for ch in v) or "\x7f" in v:
        return None, "มีอักขระควบคุมที่ไม่อนุญาต", None
    if len(v) > MAX_CELL_LEN:
        return None, f"ข้อความยาวเกิน {MAX_CELL_LEN} ตัวอักษร", None
    if col.type != "int" and v[:1] in FORMULA_PREFIXES and not re.fullmatch(r"-\d+(\.\d+)?", v):
        return None, "ห้ามขึ้นต้นด้วย = + - @ (ป้องกันสูตร Excel อันตราย)", None
    if col.type == "int":
        t = v.translate(THAI_DIGITS).replace(",", "")
        if re.fullmatch(r"-?\d+(\.0+)?", t):
            n = int(float(t))
            if col.min is not None and n < col.min:
                return None, f"ค่าต้องไม่น้อยกว่า {col.min}", None
            if col.max is not None and n > col.max:
                return None, f"ค่าต้องไม่เกิน {col.max}", None
            return n, None, ("แปลงเลขไทยเป็นเลขอารบิก" if t != v.replace(",", "") else None)
        return None, "ต้องเป็นจำนวนเต็ม", None
    if col.type == "day":
        key = v.upper() if v.isascii() else v
        day = DAY_ALIASES.get(key)
        if day is None:
            return None, "วันไม่ถูกต้อง (ใช้ MON–SUN หรือ จันทร์–อาทิตย์)", None
        return day, None, (f"ปรับ '{v}' เป็น '{day}'" if day != v else None)
    if col.type == "time":
        m = TIME_RE.match(v.translate(THAI_DIGITS))
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            return None, "เวลาต้องอยู่ในรูปแบบ HH:MM", None
        t = f"{int(m.group(1)):02d}:{m.group(2)}"
        return t, None, (f"ปรับ '{v}' เป็น '{t}'" if t != v else None)
    if col.type == "enum":
        norm = v.lower().replace(" ", "_").replace("-", "_")
        if norm in col.enum:
            return norm, None, (f"ปรับ '{v}' เป็น '{norm}'" if norm != v else None)
        return None, f"ค่าต้องเป็นหนึ่งใน: {', '.join(col.enum)}", None
    if col.type == "email":
        if not EMAIL_RE.match(v):
            return v, None, None  # handled as warning by caller
        return v.lower(), None, None
    return v, None, None


def validate_rows(spec: DatasetSpec, inp: DatasetInput, mapping: dict[str, str], report: Report) -> list[dict[str, Any]]:
    clean: list[dict[str, Any]] = []
    auto_fixed: Counter[str] = Counter()
    for i, raw in enumerate(inp.rows):
        line = inp.line_numbers[i] if i < len(inp.line_numbers) else i + 2
        out: dict[str, Any] = {"_line": line}
        for col in spec.columns:
            header = mapping.get(col.name)
            value = raw.get(header, "") if header else ""
            value = "" if value is None else str(value)
            if value != value.strip():
                auto_fixed["whitespace"] += 1
            if not value.strip():
                if col.required:
                    report.add("error", "required", spec.key, f"'{col.name}' ต้องไม่ว่าง", row=line, column=col.name,
                               suggestion=f"กรอก {col.description}" + (f" เช่น {col.example}" if col.example else ""))
                out[col.name] = None
                continue
            val, err, info = _convert(col, value)
            if err:
                hint = None
                if col.type == "enum":
                    m = difflib.get_close_matches(value.strip().lower(), col.enum, n=1, cutoff=0.6)
                    hint = f"หมายถึง '{m[0]}' หรือไม่?" if m else None
                report.add("error", f"invalid_{col.type}", spec.key, f"'{col.name}': {err}", row=line,
                           column=col.name, value=value, suggestion=hint)
                out[col.name] = None
                continue
            if col.type == "email" and not EMAIL_RE.match(value.strip()):
                report.add("warning", "invalid_email", spec.key, "รูปแบบอีเมลไม่ถูกต้อง", row=line, column=col.name, value=value)
            if info:
                auto_fixed[f"{col.name}: {info}" if col.type != "int" else info] += 1
            out[col.name] = val
        clean.append(out)
    for msg, n in auto_fixed.items():
        text = "ตัดช่องว่างหน้า/หลังข้อความ" if msg == "whitespace" else msg
        report.add("info", "auto_fix", spec.key, f"แก้ไขอัตโนมัติ: {text} ({n} ค่า)")
    # primary key + unique together
    pk_seen: dict[Any, int] = {}
    for r in clean:
        pk = r.get(spec.primary_key)
        if pk is None:
            continue
        key_cmp = str(pk).strip().upper()
        if key_cmp in pk_seen:
            report.add("error", "duplicate_key", spec.key, f"รหัส '{pk}' ซ้ำกับบรรทัด {pk_seen[key_cmp]}",
                       row=r["_line"], column=spec.primary_key, value=str(pk))
        else:
            pk_seen[key_cmp] = r["_line"]
    for cols in spec.unique_together:
        seen: dict[tuple, int] = {}
        for r in clean:
            k = tuple(r.get(c) for c in cols)
            if any(x is None for x in k):
                continue
            if k in seen:
                report.add("error", "duplicate_combination", spec.key,
                           f"ค่า ({', '.join(map(str, k))}) ของ {' + '.join(cols)} ซ้ำกับบรรทัด {seen[k]}",
                           row=r["_line"], column=cols[-1])
            else:
                seen[k] = r["_line"]
    return clean


# --------------------------------------------------------------- 4. cross layer
def _did_you_mean(value: str, options: list[str]) -> str | None:
    m = difflib.get_close_matches(value, options, n=1, cutoff=0.6)
    if not m:
        upper = {o.upper(): o for o in options}
        if value.upper() in upper:
            return f"หมายถึง '{upper[value.upper()]}' หรือไม่? (ตัวพิมพ์เล็ก/ใหญ่ไม่ตรง)"
        return None
    return f"หมายถึง '{m[0]}' หรือไม่?"


def cross_validate(data: dict[str, list[dict[str, Any]]], report: Report) -> None:
    ids = {k: {r[SPECS[k].primary_key] for r in rows if r.get(SPECS[k].primary_key) is not None}
           for k, rows in data.items()}

    # foreign keys
    for key, rows in data.items():
        spec = SPECS[key]
        for col in spec.columns:
            if not col.fk:
                continue
            ref_ds, _ = col.fk
            ref_ids = ids.get(ref_ds)
            if ref_ids is None:
                report.add("warning", "fk_unchecked", key, f"ตรวจ '{col.name}' ไม่ได้ เพราะยังไม่มีข้อมูล {SPECS[ref_ds].filename}")
                continue
            for r in rows:
                v = r.get(col.name)
                if v is not None and v not in ref_ids:
                    report.add("error", "fk_missing", key, f"'{col.name}' = '{v}' ไม่พบใน {SPECS[ref_ds].filename}",
                               row=r["_line"], column=col.name, value=str(v),
                               suggestion=_did_you_mean(str(v), sorted(ref_ids)))

    def first_by(key: str, pk: str) -> dict[Any, dict]:
        out: dict[Any, dict] = {}
        for r in data.get(key, []):
            if r.get(pk) is not None:
                out.setdefault(r[pk], r)
        return out

    teachers = first_by("teachers", "teacher_id")
    subjects = first_by("subjects", "subject_id")
    rooms = [r for r in data.get("rooms", []) if r.get("room_id")]
    classes = first_by("classes", "class_id")
    slots = [r for r in data.get("timeslots", []) if r.get("slot_id")]
    assignments = [r for r in data.get("teaching_assignments", []) if r.get("assignment_id")]
    constraints = data.get("constraints", [])
    class_slots = [s for s in slots if (s.get("slot_type") or "class") == "class"]

    # time slots: order and overlap
    by_day: dict[str, list[dict]] = defaultdict(list)
    for s in slots:
        if s.get("start_time") and s.get("end_time"):
            if s["end_time"] <= s["start_time"]:
                report.add("error", "slot_time_order", "timeslots", "เวลาสิ้นสุดต้องหลังเวลาเริ่ม",
                           row=s["_line"], column="end_time", value=f"{s['start_time']}–{s['end_time']}")
            elif s.get("day"):
                by_day[s["day"]].append(s)
    for day, items in by_day.items():
        items.sort(key=lambda x: x["start_time"])
        for a, b in zip(items, items[1:]):
            if b["start_time"] < a["end_time"]:
                # Two TEACHING periods at the same time would let a teacher, room or group be booked twice at once
                # -> error. An overlap that involves a break/activity slot stays a warning.
                both_class = all((x.get("slot_type") or "class") == "class" for x in (a, b))
                report.add("error" if both_class else "warning", "slot_overlap", "timeslots",
                           f"{day} คาบ {a.get('period')} ({a['start_time']}–{a['end_time']}) ซ้อนกับคาบ {b.get('period')} ({b['start_time']}–{b['end_time']})"
                           + (" — คาบเรียนสองคาบเวลาซ้อนกันทำให้ครู/ห้อง/กลุ่มเรียนถูกจัดชนกันได้" if both_class else ""),
                           row=b["_line"], column="start_time")
        periods = sorted(s["period"] for s in items if s.get("period") is not None)
        if periods and periods != list(range(periods[0], periods[0] + len(periods))):
            report.add("info", "period_gap", "timeslots", f"วัน {day} มีลำดับคาบไม่ต่อเนื่อง: {periods}")
    seen_dp: dict[tuple, dict] = {}
    for s in class_slots:
        if s.get("day") and s.get("period") is not None:
            first = seen_dp.setdefault((s["day"], s["period"]), s)
            if first is not s:
                report.add("error", "slot_duplicate_period", "timeslots",
                           f"วัน {s['day']} คาบ {s['period']} มีซ้ำ 2 แถว ({first['slot_id']} และ {s['slot_id']}) — คาบเรียนเดียวกันต้องมีแถวเดียว",
                           row=s["_line"], column="period", value=s["slot_id"])
    if slots:
        counts = Counter(s["day"] for s in class_slots if s.get("day"))
        if len(set(counts.values())) > 1:
            detail = ", ".join(f"{d} {counts[d]}" for d in DAYS if d in counts)
            report.add("info", "uneven_days", "timeslots", f"จำนวนคาบเรียนแต่ละวันไม่เท่ากัน ({detail})")

    # teacher load
    load: Counter[str] = Counter()
    class_load: Counter[str] = Counter()
    for a in assignments:
        alts = [t for t in re.split(r"[|;,\s]+", str(a.get("alt_teacher_ids") or "")) if t]
        for t in alts:   # candidate teachers: the solver chooses one, so their load is not known yet
            load[t] += 0
            if t not in teachers and teachers:
                report.add("error", "fk_missing", "teaching_assignments", f"'alt_teacher_ids' = '{t}' ไม่พบใน teachers.csv",
                           row=a["_line"], column="alt_teacher_ids", value=t, suggestion=_did_you_mean(t, sorted(teachers)))
        if a.get("periods_per_week"):
            if a.get("teacher_id") and not [t for t in alts if t != a["teacher_id"]]:
                load[a["teacher_id"]] += a["periods_per_week"]
            elif a.get("teacher_id"):
                load[a["teacher_id"]] += 0
            if a.get("class_id"):
                class_load[a["class_id"]] += a["periods_per_week"]
        if a.get("practice_periods") and a.get("periods_per_week") and a["practice_periods"] > a["periods_per_week"]:
            report.add("error", "practice_exceeds_periods", "teaching_assignments",
                       f"คาบปฏิบัติ ({a['practice_periods']}) มากกว่าคาบ/สัปดาห์ ({a['periods_per_week']})",
                       row=a["_line"], column="practice_periods", suggestion="practice_periods ต้องไม่เกิน periods_per_week")
        subj = subjects.get(a.get("subject_id"))
        if subj and a.get("periods_per_week") and subj.get("periods_per_week") and a["periods_per_week"] != subj["periods_per_week"]:
            report.add("info", "periods_differ", "teaching_assignments",
                       f"จำนวนคาบ ({a['periods_per_week']}) ต่างจากค่าเริ่มต้นของวิชา {subj['subject_id']} ({subj['periods_per_week']})",
                       row=a["_line"], column="periods_per_week")
        t = teachers.get(a.get("teacher_id"))
        if t and subj and t.get("department") and subj.get("department") and t["department"] != subj["department"]:
            report.add("info", "cross_department", "teaching_assignments",
                       f"{t['name']} ({t['department']}) สอนวิชา {subj['name']} ของกลุ่มสาระ {subj['department']}",
                       row=a["_line"], column="teacher_id")
    for tid, n in load.items():
        t = teachers.get(tid)
        if t and t.get("max_periods_per_week") and n > t["max_periods_per_week"]:
            report.add("error", "teacher_overload", "teaching_assignments",
                       f"{t['name']} ({tid}) ได้รับ {n} คาบ/สัปดาห์ เกินภาระสูงสุด {t['max_periods_per_week']} คาบ",
                       value=str(n), suggestion="ลดคาบ ย้ายบางวิชาให้ครูท่านอื่น หรือเพิ่ม max_periods_per_week")
        if class_slots and n > len(class_slots):
            # a warning, not an error: the data can still be imported and fixed in the app; generating a timetable
            # is what cannot work until it is fixed (the pre-check then names the teacher)
            t = teachers.get(tid)
            who = f"{t['name']} ({tid})" if t else tid
            report.add("warning", "teacher_exceeds_slots", "teaching_assignments",
                       f"{who} มี {n} คาบ/สัปดาห์ แต่ทั้งสัปดาห์มีคาบเรียนเพียง {len(class_slots)} คาบ — นำเข้าได้ แต่จะจัดตารางไม่ได้จนกว่าจะแก้",
                       value=str(n), suggestion="ย้ายบางวิชาให้ครูท่านอื่น (teach.csv / หน้าจัดการข้อมูล) หรือเพิ่มคาบเวลา")
    if assignments:
        for tid, t in teachers.items():
            if tid not in load:
                report.add("info", "teacher_unassigned", "teachers", f"{t['name']} ({tid}) ยังไม่มีวิชาที่สอน", row=t["_line"])
        for cid, c in classes.items():
            if cid not in class_load:
                report.add("warning", "class_unassigned", "classes", f"{c['name']} ({cid}) ยังไม่มีรายวิชา", row=c["_line"])

    # class load vs. available slots
    if class_slots:
        for cid, n in class_load.items():
            c = classes.get(cid)
            if n > len(class_slots):
                report.add("error", "class_overload", "teaching_assignments",
                           f"{c['name'] if c else cid} ต้องเรียน {n} คาบ แต่มีคาบเรียนเพียง {len(class_slots)} คาบ/สัปดาห์",
                           suggestion="ลดจำนวนคาบ หรือเพิ่มคาบเวลาใน timeslots.csv")
            elif n < len(class_slots) * 0.5:
                report.add("info", "class_light", "teaching_assignments",
                           f"{c['name'] if c else cid} มีเพียง {n}/{len(class_slots)} คาบ")

    # rooms: type exists and big enough; overall capacity
    if rooms:
        rooms_by_type: dict[str, list[dict]] = defaultdict(list)
        for r in rooms:
            if r.get("room_type"):
                rooms_by_type[r["room_type"]].append(r)
        demand: Counter[str] = Counter()
        flagged_type: set[str] = set()
        for a in assignments:
            subj = subjects.get(a.get("subject_id"))
            c = classes.get(a.get("class_id"))
            if not subj or not subj.get("room_type"):
                continue
            rt = subj["room_type"]
            demand[rt] += a.get("periods_per_week") or 0
            avail = rooms_by_type.get(rt, [])
            if not avail and rt not in flagged_type:
                flagged_type.add(rt)
                report.add("error", "room_type_missing", "rooms",
                           f"วิชา {subj['subject_id']} ต้องใช้ห้องประเภท '{rt}' แต่ไม่มีห้องประเภทนี้",
                           suggestion=f"เพิ่มห้อง room_type = {rt} ใน rooms.csv")
            elif avail and c and c.get("student_count"):
                biggest = max(r.get("capacity") or 0 for r in avail)
                if biggest < c["student_count"]:
                    report.add("warning", "room_too_small", "teaching_assignments",
                               f"{c['name']} มี {c['student_count']} คน แต่ห้อง '{rt}' ใหญ่สุดจุได้ {biggest} คน",
                               row=a["_line"], column="class_id")
        if class_slots:
            for rt, need in demand.items():
                cap = len(rooms_by_type.get(rt, [])) * len(class_slots)
                if cap and need > cap:
                    report.add("error", "room_capacity", "rooms",
                               f"ห้องประเภท '{rt}' ต้องใช้ {need} คาบ/สัปดาห์ แต่รองรับได้ {cap} คาบ",
                               suggestion="เพิ่มห้องประเภทนี้ หรือเพิ่มคาบเวลา")
                elif cap and need > cap * 0.9:
                    report.add("warning", "room_tight", "rooms",
                               f"ห้องประเภท '{rt}' ใช้ {need}/{cap} คาบ (เกิน 90%) จัดตารางได้ยาก")

    # homeroom duplicates
    hr = Counter(c.get("homeroom_teacher_id") for c in classes.values() if c.get("homeroom_teacher_id"))
    for tid, n in hr.items():
        if n > 1:
            report.add("warning", "homeroom_multiple", "classes", f"ครู {tid} เป็นครูประจำชั้น {n} ห้อง")

    # constraints
    slot_keys = {(s.get("day"), s.get("period")) for s in slots}
    unavailable: Counter[str] = Counter()
    for c in constraints:
        tt, tid, ctype = c.get("target_type"), c.get("target_id"), c.get("constraint_type")
        ds = TARGET_DATASET.get(tt or "")
        if ds and tid is not None:
            pool = ids.get(ds)
            if pool is not None and tid not in pool:
                report.add("error", "constraint_target", "constraints", f"ไม่พบ {tt} '{tid}' ใน {SPECS[ds].filename}",
                           row=c["_line"], column="target_id", value=str(tid), suggestion=_did_you_mean(str(tid), sorted(pool)))
        if ctype in ("unavailable", "fixed_slot", "preferred") and not c.get("day"):
            report.add("error", "constraint_day", "constraints", f"เงื่อนไข '{ctype}' ต้องระบุวัน", row=c["_line"], column="day")
        if ctype == "max_periods_per_day":
            if not (c.get("value") or "").strip().isdigit():
                report.add("error", "constraint_value", "constraints", "max_periods_per_day ต้องระบุ value เป็นตัวเลข",
                           row=c["_line"], column="value", value=c.get("value"))
        if c.get("day") and c.get("period") and slots and (c["day"], c["period"]) not in slot_keys:
            report.add("warning", "constraint_slot", "constraints", f"ไม่มีคาบ {c['day']} คาบ {c['period']} ใน timeslots.csv",
                       row=c["_line"], column="period")
        if ctype == "preferred" and c.get("priority") == "hard":
            report.add("info", "preferred_hard", "constraints", "'preferred' มักเป็น soft แต่ถูกตั้งเป็น hard", row=c["_line"])
        if ctype == "unavailable" and tt == "teacher" and tid:
            per_day = 1 if c.get("period") else sum(1 for s in class_slots if s.get("day") == c.get("day"))
            unavailable[tid] += per_day
    for tid, blocked in unavailable.items():
        if tid in load and class_slots and load[tid] > len(class_slots) - blocked:
            report.add("error", "teacher_no_room", "constraints",
                       f"{tid} สอน {load[tid]} คาบ แต่ว่างเพียง {len(class_slots) - blocked} คาบ หลังหักเวลาที่ไม่ว่าง")

    # minimum dataset presence for scheduling in later phases
    for key in IMPORT_ORDER:
        if key != "constraints" and not data.get(key):
            report.add("warning", "dataset_empty", key, f"ยังไม่มีข้อมูล {SPECS[key].filename}")


# ---------------------------------------------------------------- entry point
def validate(inputs: dict[str, DatasetInput], report: Report | None = None) -> Report:
    report = report or Report()
    clean_all: dict[str, list[dict[str, Any]]] = {}
    for key in IMPORT_ORDER:
        inp = inputs.get(key)
        if inp is None:
            continue
        spec = SPECS[key]
        res = report.datasets.setdefault(key, DatasetResult(key, inp.source, inp.filename))
        res.total_rows = len(inp.rows)
        if not inp.rows:
            if inp.source == "upload":
                report.add("warning", "no_rows", key, "ไฟล์ไม่มีข้อมูล (มีแต่หัวตาราง)")
            clean_all[key] = []
            continue
        mapping = map_headers(spec, inp, report)
        res.clean_rows = validate_rows(spec, inp, mapping, report)
        clean_all[key] = res.clean_rows
    cross_validate(clean_all, report)
    return report
