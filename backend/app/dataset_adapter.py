"""Phase 5: import the competition-style dataset (teacher, subject, room, student_group, timeslot, teach, register).

Files are recognised by their HEADER ROW (any file name). When both ``teach`` (teacher_id, subject_id) and
``register`` (group_id, subject_id) are present, the set is converted into Next Class's 7 input files:

  teacher.csv        teacher_id, teacher_name                  -> teachers.csv
  subject.csv        subject_id, subject_name, theory, practice, credit -> subjects.csv (periods = theory + practice)
  room.csv           room_id, room_name                        -> rooms.csv
  student_group.csv  group_id, group_name, student_count, advisor -> classes.csv
  timeslot.csv       timeslot_id, day, period, start, end      -> timeslots.csv
  teach.csv + register.csv                                     -> teaching_assignments.csv
  (no constraints file)                                        -> constraints.csv (header only)

Values the source format does not have get documented defaults, and every default/decision is reported
back as an info/warning issue, so nothing is invented silently. The converted files then go through the
normal Smart Validator like any upload.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field

from .validator import decode_bytes

DEFAULT_ROOM_TYPE = "general"
DEFAULT_ROOM_CAPACITY = 60
DEFAULT_MAX_PERIODS = 40
DEFAULT_DEPARTMENT = "ทั่วไป"

ROLES: dict[str, set[str]] = {
    "teacher": {"teacher_id", "teacher_name"},
    "subject": {"subject_id", "subject_name", "theory", "practice"},
    "room": {"room_id", "room_name"},   # optional: room_type, capacity
    "student_group": {"group_id", "group_name"},
    "timeslot": {"timeslot_id", "day", "period"},
    "teach": {"teacher_id", "subject_id"},
    "register": {"group_id", "subject_id"},
}
EXACT = {"teach", "register"}   # these two are recognised only when they have (almost) nothing else


@dataclass
class Note:
    severity: str   # info | warning | error
    code: str
    message: str
    suggestion: str | None = None


@dataclass
class Adapted:
    files: list[tuple[str, bytes]]
    notes: list[Note] = field(default_factory=list)
    used: list[str] = field(default_factory=list)   # original file names that were converted


def _norm(h: str) -> str:
    return re.sub(r"[\s\-]+", "_", h.strip().strip("﻿").lower())


def _read(data: bytes) -> tuple[list[str], list[dict[str, str]]]:
    text, _ = decode_bytes(data)
    rows = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    if not rows:
        return [], []
    hdr = [_norm(h) for h in rows[0]]
    return hdr, [{h: (r[i].strip() if i < len(r) else "") for i, h in enumerate(hdr)} for r in rows[1:]]


def role_of(headers: list[str]) -> str | None:
    hs = {_norm(h) for h in headers if h and h.strip()}
    for role in ("teach", "register"):
        if ROLES[role] <= hs and len(hs - ROLES[role]) <= 1 and not (hs & {"teacher_name", "group_name", "subject_name"}):
            return role
    for role, cols in ROLES.items():
        if role not in EXACT and cols <= hs:
            return role
    return None


def _csv(header: list[str], rows: list[list]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return ("﻿" + buf.getvalue()).encode("utf-8")


def _dedupe(rows: list[dict[str, str]], key: str, label: str, notes: list[Note]) -> list[dict[str, str]]:
    seen: dict[str, dict[str, str]] = {}
    for r in rows:
        k = r.get(key, "")
        if k in seen and seen[k] == r:
            notes.append(Note("info", "adapter_duplicate_row", f"{label}: แถว {key}={k} ซ้ำกันทุกค่า — ใช้แถวเดียว"))
            continue
        if k in seen:   # same id, different values: keep both so the validator reports duplicate_key with rows
            seen[k + f"#{len(seen)}"] = r
            continue
        seen[k] = r
    return list(seen.values())


def adapt(files: list[tuple[str, bytes]]) -> Adapted | None:
    """Return converted files when the upload is the competition-style set, otherwise None (upload unchanged)."""
    parsed: dict[str, tuple[str, list[dict[str, str]]]] = {}
    rest: list[tuple[str, bytes]] = []
    for name, data in files:
        hdr, rows = _read(data)
        role = role_of(hdr) if hdr else None
        if role and role not in parsed:
            parsed[role] = (name, rows)
        else:
            rest.append((name, data))
    if not {"teach", "register"} <= set(parsed):
        return None

    notes: list[Note] = [Note("info", "adapter_format",
                              "ตรวจพบชุดข้อมูลรูปแบบ teacher / subject / room / student_group / timeslot / teach / register "
                              f"({len(parsed)} ไฟล์) — แปลงเป็นข้อมูล 7 ชุดของ Next Class อัตโนมัติ")]
    out: list[tuple[str, bytes]] = []
    subj_rows = parsed.get("subject", ("", []))[1]
    subjects = {r["subject_id"]: r for r in subj_rows if r.get("subject_id")}

    if "teacher" in parsed:
        rows = _dedupe(parsed["teacher"][1], "teacher_id", "teacher", notes)
        out.append(("teachers.csv", _csv(["teacher_id", "name", "department", "max_periods_per_week"],
                                         [[r["teacher_id"], r.get("teacher_name", ""), DEFAULT_DEPARTMENT, DEFAULT_MAX_PERIODS] for r in rows])))
        notes.append(Note("info", "adapter_default", f"ครู: ไม่มีกลุ่มสาระและคาบสูงสุด/สัปดาห์ในไฟล์ต้นทาง — ใช้ '{DEFAULT_DEPARTMENT}' และ {DEFAULT_MAX_PERIODS} คาบ",
                          "ถ้ามีข้อจำกัดภาระสอนจริง แก้ในหน้าจัดการข้อมูลหรือเพิ่มเงื่อนไข"))

    if subj_rows:
        rows = _dedupe(subj_rows, "subject_id", "subject", notes)
        table = []
        for r in rows:
            try:
                periods = int(float(r.get("theory") or 0)) + int(float(r.get("practice") or 0))
            except ValueError:
                periods = 0
            table.append([r["subject_id"], r.get("subject_name", ""), DEFAULT_DEPARTMENT, periods or "", DEFAULT_ROOM_TYPE, r.get("credit", "")])
        out.append(("subjects.csv", _csv(["subject_id", "name", "department", "periods_per_week", "room_type", "credits"], table)))
        notes.append(Note("info", "adapter_default", "วิชา: คาบ/สัปดาห์ = ทฤษฎี + ปฏิบัติ · ไม่มีประเภทห้องในไฟล์ต้นทาง — ใช้ห้องทั่วไป (general)"))

    if "room" in parsed:
        rows = _dedupe(parsed["room"][1], "room_id", "room", notes)
        typed = any(r.get("room_type") for r in rows)
        out.append(("rooms.csv", _csv(["room_id", "name", "room_type", "capacity", "building"],
                                      [[r["room_id"], r.get("room_name") or r["room_id"], r.get("room_type") or DEFAULT_ROOM_TYPE,
                                        r.get("capacity") or DEFAULT_ROOM_CAPACITY, ""] for r in rows])))
        if typed:
            notes.append(Note("info", "adapter_default", "ห้อง: ใช้ประเภทห้องจากคอลัมน์ room_type (ห้องที่ไม่ระบุ = general)"))
        else:
            notes.append(Note("info", "adapter_default", f"ห้อง: ไม่มีประเภทและความจุในไฟล์ต้นทาง — ใช้ general และ {DEFAULT_ROOM_CAPACITY} ที่นั่ง",
                              "วิชาที่มีคาบปฏิบัติจะได้ห้องปฏิบัติเมื่อกำหนดประเภทห้อง (เช่น computer_lab) — เพิ่มคอลัมน์ room_type ใน room.csv "
                              "หรือแก้ในหน้าจัดการข้อมูล"))

    if "student_group" in parsed:
        rows = _dedupe(parsed["student_group"][1], "group_id", "student_group", notes)
        table = []
        for r in rows:
            name = r.get("group_name", "")
            level = (re.match(r"[^/\s-]+", name) or [name])[0] if name else ""
            table.append([r["group_id"], name or r["group_id"], level or "-", r.get("student_count", ""), ""])
        out.append(("classes.csv", _csv(["class_id", "name", "grade_level", "student_count", "homeroom_teacher_id"], table)))
        if any(r.get("advisor") for r in rows):
            notes.append(Note("info", "adapter_advisor", "กลุ่มเรียน: ครูที่ปรึกษาเป็นชื่อ ไม่ใช่รหัสครู — ไม่ได้นำเข้าเป็น homeroom_teacher_id"))

    if "timeslot" in parsed:
        rows = parsed["timeslot"][1]
        out.append(("timeslots.csv", _csv(["slot_id", "day", "period", "start_time", "end_time", "slot_type"],
                                          [[r["timeslot_id"], r.get("day", ""), r.get("period", ""), r.get("start", "") or r.get("start_time", ""),
                                            r.get("end", "") or r.get("end_time", ""), "class"] for r in rows])))
        notes.append(Note("info", "adapter_default", "คาบเวลา: ไม่มีประเภทคาบในไฟล์ต้นทาง — ทุกคาบเป็นคาบเรียน (class) ถ้ามีพักกลางวันให้เพิ่มเงื่อนไข เช่น \"ห้ามเรียน 12:00-13:00\""))

    # teach + register -> teaching assignments
    teachers_of: dict[str, list[str]] = {}
    for r in parsed["teach"][1]:
        if r.get("subject_id") and r.get("teacher_id"):
            teachers_of.setdefault(r["subject_id"], [])
            if r["teacher_id"] not in teachers_of[r["subject_id"]]:
                teachers_of[r["subject_id"]].append(r["teacher_id"])
    table, n = [], 0
    for r in parsed["register"][1]:
        g, s = r.get("group_id", ""), r.get("subject_id", "")
        if not g or not s:
            continue
        ts = teachers_of.get(s, [])
        if not ts:
            notes.append(Note("error", "adapter_no_teacher", f"วิชา {s} ของกลุ่ม {g} ไม่มีครูใน teach.csv",
                              "เพิ่มแถว teacher_id,subject_id ใน teach.csv"))
            continue
        if len(ts) > 1:
            notes.append(Note("info", "adapter_many_teachers",
                              f"วิชา {s} มีครูสอนได้ {len(ts)} คน ({', '.join(ts)}) — กลุ่ม {g}: ระบบจะเลือกครูให้เองตอนจัดตาราง "
                              "โดยไม่ให้ชนกันและเกลี่ยภาระสอน",
                              "ถ้าต้องการล็อกครูคนใดคนหนึ่ง สั่ง AI: \"บังคับให้ " + g + " เรียน " + s + " กับ " + ts[1] + "\""))
        p, prac = "", ""
        if s in subjects:
            try:
                th, pr = int(float(subjects[s].get("theory") or 0)), int(float(subjects[s].get("practice") or 0))
                p, prac = th + pr, (pr or "")
            except ValueError:
                p, prac = "", ""
        n += 1
        table.append([f"A{n:03d}", ts[0], s, g, p, "|".join(ts[1:]), prac])
    out.append(("teaching_assignments.csv", _csv(["assignment_id", "teacher_id", "subject_id", "class_id", "periods_per_week",
                                                  "alt_teacher_ids", "practice_periods"], table)))
    if any(row[6] for row in table):
        notes.append(Note("info", "adapter_practice_split",
                          "แยกคาบทฤษฎีกับคาบปฏิบัติตามคอลัมน์ theory / practice ของ subject.csv — คาบปฏิบัติจะได้ห้องปฏิบัติ "
                          "และจัดเป็นช่วงต่อเนื่อง (S16) คาบทฤษฎีใช้ห้องทั่วไป"))
    if not any(k == "constraints.csv" for k, _ in out):
        out.append(("constraints.csv", _csv(["constraint_id", "constraint_type", "target_type", "target_id", "day", "period", "value", "priority", "note"], [])))
    missing = [r for r in ("teacher", "subject", "room", "student_group", "timeslot") if r not in parsed]
    if missing:
        notes.append(Note("warning", "adapter_missing", "ไม่พบไฟล์: " + ", ".join(f"{m}.csv" for m in missing) + " — ใช้ข้อมูลเดิมในระบบแทน"))
    return Adapted(files=out + rest, notes=notes, used=[parsed[r][0] for r in parsed])
