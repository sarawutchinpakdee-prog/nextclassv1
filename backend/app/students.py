"""Individual students (optional): student list + extra subjects taken with another group.

A student's timetable = every lesson of their own group + the lessons of each enrolled (subject, section group).
The check below finds students who would have to be in two places at once — something a group timetable
alone cannot show (the competition brief: "ตรวจสอบตารางเรียนซ้ำของนักเรียนและกลุ่มเรียน").

CSV formats (also .xlsx / .json through file_convert):
  students.csv     student_id,name,class_id
  enrollments.csv  student_id,subject_id,section_class_id
"""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import models
from .csv_specs import DAYS
from .exports import safe_cell
from .proposals import current_run
from .timetable import enrich, load_lookups

STUDENT_COLS = ["student_id", "name", "class_id"]
ENROLL_COLS = ["student_id", "subject_id", "section_class_id"]
MAX_ROWS = 20000


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp874"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _rows(data: bytes) -> tuple[list[str], list[dict[str, str]]]:
    reader = csv.DictReader(io.StringIO(_decode(data)))
    header = [h.strip().lower() for h in (reader.fieldnames or [])]
    reader.fieldnames = header
    return header, [{k: (v or "").strip() for k, v in r.items() if k} for r in reader]


def kind_of(header: list[str]) -> str | None:
    if {"student_id", "subject_id", "section_class_id"} <= set(header):
        return "enrollments"
    if {"student_id", "name", "class_id"} <= set(header):
        return "students"
    return None


def check(db: Session, files: list[tuple[str, bytes]]) -> dict[str, Any]:
    """Validate uploaded student files against the stored groups/subjects/timetable. Saves nothing."""
    groups = set(db.scalars(select(models.ClassGroup.class_id)).all())
    subjects = set(db.scalars(select(models.Subject.subject_id)).all())
    taught = {(a.subject_id, a.class_id) for a in db.scalars(select(models.TeachingAssignment)).all()}
    issues: list[dict[str, Any]] = []
    students: list[dict[str, str]] = []
    enrolls: list[dict[str, str]] = []
    seen_files = set()
    for name, data in files:
        header, rows = _rows(data)
        kind = kind_of(header)
        if kind is None:
            issues.append({"severity": "error", "file": name, "row": 1, "message":
                           f"ไม่รู้จักไฟล์ — ต้องมีคอลัมน์ {', '.join(STUDENT_COLS)} หรือ {', '.join(ENROLL_COLS)}"})
            continue
        if kind in seen_files:
            issues.append({"severity": "error", "file": name, "row": 1, "message": f"ส่งไฟล์ {kind} ซ้ำมากกว่า 1 ไฟล์"})
            continue
        seen_files.add(kind)
        if len(rows) > MAX_ROWS:
            issues.append({"severity": "error", "file": name, "row": 1, "message": f"มีเกิน {MAX_ROWS} แถว"})
            continue
        (students if kind == "students" else enrolls).extend({**r, "_file": name, "_row": i} for i, r in enumerate(rows, 2))

    ids: dict[str, int] = {}
    for r in students:
        where = {"file": r["_file"], "row": r["_row"]}
        if not r.get("student_id") or not r.get("name") or not r.get("class_id"):
            issues.append({"severity": "error", **where, "message": "ต้องกรอก student_id, name และ class_id ให้ครบ"})
        elif r["student_id"] in ids:
            issues.append({"severity": "error", **where, "message": f"รหัสนักเรียน {r['student_id']} ซ้ำกับแถว {ids[r['student_id']]}"})
        elif r["class_id"] not in groups:
            issues.append({"severity": "error", **where, "message": f"ไม่พบกลุ่มเรียน {r['class_id']} — นำเข้าข้อมูลกลุ่มเรียนก่อน หรือแก้รหัสกลุ่ม"})
        ids.setdefault(r.get("student_id", ""), r["_row"])
    known = set(ids) if students else set(db.scalars(select(models.Student.student_id)).all())
    pairs = set()
    for r in enrolls:
        where = {"file": r["_file"], "row": r["_row"]}
        key = (r.get("student_id"), r.get("subject_id"), r.get("section_class_id"))
        if not all(key):
            issues.append({"severity": "error", **where, "message": "ต้องกรอก student_id, subject_id และ section_class_id ให้ครบ"})
        elif key[0] not in known:
            issues.append({"severity": "error", **where, "message": f"ไม่พบนักเรียน {key[0]} ในไฟล์รายชื่อนักเรียน"})
        elif key[1] not in subjects:
            issues.append({"severity": "error", **where, "message": f"ไม่พบรายวิชา {key[1]}"})
        elif key[2] not in groups:
            issues.append({"severity": "error", **where, "message": f"ไม่พบกลุ่มเรียน {key[2]}"})
        elif (key[1], key[2]) not in taught:
            issues.append({"severity": "error", **where, "message": f"กลุ่ม {key[2]} ไม่ได้เรียนวิชา {key[1]} จึงไปเรียนร่วมไม่ได้"
                           " — เลือกกลุ่มที่เปิดสอนวิชานี้"})
        elif key in pairs:
            issues.append({"severity": "warning", **where, "message": "ลงทะเบียนซ้ำ — จะนับครั้งเดียว"})
        pairs.add(key)
    errors = sum(1 for i in issues if i["severity"] == "error")
    return {"ok": errors == 0 and bool(students or enrolls), "errors": errors,
            "warnings": sum(1 for i in issues if i["severity"] == "warning"),
            "students": len({r.get("student_id") for r in students}), "enrollments": len(pairs),
            "issues": issues[:300], "_students": students, "_enrolls": enrolls, "_has_students": bool(students)}


def commit(db: Session, checked: dict[str, Any]) -> None:
    """Save checked rows. A students file replaces the whole student list (and its enrollments);
    an enrollments file alone replaces only the enrollments."""
    if checked["_has_students"]:
        db.execute(delete(models.StudentEnrollment))
        db.execute(delete(models.Student))
        db.flush()
        for r in checked["_students"]:
            db.add(models.Student(student_id=r["student_id"], name=r["name"], class_id=r["class_id"]))
    if checked["_enrolls"]:
        if not checked["_has_students"]:
            db.execute(delete(models.StudentEnrollment))
        seen = set()
        for r in checked["_enrolls"]:
            key = (r["student_id"], r["subject_id"], r["section_class_id"])
            if key not in seen:
                seen.add(key)
                db.add(models.StudentEnrollment(student_id=key[0], subject_id=key[1], section_class_id=key[2]))
    db.commit()


def public(checked: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in checked.items() if not k.startswith("_")}


# ----------------------------------------------------------------------------------------- timetables
def _lessons_by_student(db: Session, student_ids: list[str] | None = None) -> tuple[dict[str, list[dict]], dict[str, Any]]:
    run = current_run(db)
    q = select(models.Student)
    if student_ids is not None:
        q = q.where(models.Student.student_id.in_(student_ids))
    studs = {s.student_id: s for s in db.scalars(q).all()}
    if run is None:
        return {sid: [] for sid in studs}, {"version": None, "students": studs}
    lessons = enrich(run, load_lookups(db))
    by_group: dict[str, list[dict]] = defaultdict(list)
    by_section: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for e in lessons:
        by_group[e["class_id"]].append(e)
        by_section[(e["subject_id"], e["class_id"])].append(e)
    extra: dict[str, list[models.StudentEnrollment]] = defaultdict(list)
    eq = select(models.StudentEnrollment)
    if student_ids is not None:
        eq = eq.where(models.StudentEnrollment.student_id.in_(student_ids))
    for en in db.scalars(eq).all():
        extra[en.student_id].append(en)
    out = {}
    for sid, s in studs.items():
        items = [{**e, "source": "group"} for e in by_group.get(s.class_id, [])]
        for en in extra.get(sid, []):
            items += [{**e, "source": "enrolled"} for e in by_section.get((en.subject_id, en.section_class_id), [])]
        items.sort(key=lambda x: (DAYS.index(x["day"]) if x["day"] in DAYS else 99, x["period"]))
        out[sid] = items
    return out, {"run_id": run.id, "students": studs}


def _clashes(items: list[dict]) -> list[dict[str, Any]]:
    by_slot: dict[str, list[dict]] = defaultdict(list)
    for e in items:
        by_slot[e["slot_id"]].append(e)
    return [{"slot_id": k, "day": v[0]["day"], "period": v[0]["period"],
             "lessons": [f"{e['subject_id']} {e['subject_name']} ({e['class_name']})" for e in v]}
            for k, v in by_slot.items() if len({(e["subject_id"], e["class_id"]) for e in v}) > 1]


def student_timetable(db: Session, student_id: str) -> dict[str, Any] | None:
    s = db.get(models.Student, student_id)
    if s is None:
        return None
    lessons, meta = _lessons_by_student(db, [student_id])
    items = lessons.get(student_id, [])
    g = db.get(models.ClassGroup, s.class_id)
    enrolled = db.scalars(select(models.StudentEnrollment).where(models.StudentEnrollment.student_id == student_id)).all()
    return {"student": {"student_id": s.student_id, "name": s.name, "class_id": s.class_id,
                        "class_name": g.name if g else s.class_id},
            "enrollments": [{"subject_id": e.subject_id, "section_class_id": e.section_class_id} for e in enrolled],
            "run_id": meta.get("run_id"), "entries": items, "clashes": _clashes(items)}


def overview(db: Session, q: str = "", limit: int = 200) -> dict[str, Any]:
    lessons, meta = _lessons_by_student(db)
    studs = meta["students"]
    groups = {g.class_id: g.name for g in db.scalars(select(models.ClassGroup)).all()}
    n_extra: dict[str, int] = defaultdict(int)
    for en in db.scalars(select(models.StudentEnrollment)).all():
        n_extra[en.student_id] += 1
    rows, clash_total = [], 0
    ql = q.strip().lower()
    for sid, s in sorted(studs.items()):
        c = _clashes(lessons.get(sid, []))
        clash_total += bool(c)
        if ql and ql not in sid.lower() and ql not in s.name.lower() and ql not in s.class_id.lower():
            continue
        rows.append({"student_id": sid, "name": s.name, "class_id": s.class_id, "class_name": groups.get(s.class_id, s.class_id),
                     "periods": len({e["slot_id"] for e in lessons.get(sid, [])}), "extra_subjects": n_extra.get(sid, 0),
                     "clashes": len(c)})
    rows.sort(key=lambda r: (-r["clashes"], r["student_id"]))
    return {"total": len(studs), "with_enrollments": len(n_extra), "students_with_clashes": clash_total,
            "run_id": meta.get("run_id"), "students": rows[:limit]}


def timetable_csv(data: dict[str, Any]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["student_id", "name", "day", "period", "start_time", "end_time", "subject_id", "subject_name", "with_group",
                "teacher", "room", "source"])
    s = data["student"]
    for e in data["entries"]:
        w.writerow([safe_cell(v) for v in (
            s["student_id"], s["name"], e["day"], e["period"], e["start_time"], e["end_time"], e["subject_id"],
            e["subject_name"], e["class_name"], e["teacher_name"], e["room_name"],
            "ลงทะเบียนเพิ่ม" if e["source"] == "enrolled" else "กลุ่มเรียนของตนเอง")])
    return ("﻿" + buf.getvalue()).encode("utf-8")
