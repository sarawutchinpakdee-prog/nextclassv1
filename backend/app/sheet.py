"""Header of the printed-style timetable sheet (like a college class timetable form).

The sheet shows: school logo + name, term ("ภาคเรียนที่ 2/2569"), who the timetable is for, a subject table
(code, name, theory / practice periods, credits, hours) and a day x period grid. School name, term, logo and the
morning-assembly column are Admin settings kept in the `app_settings` table; subject credits and group details
come from the imported data.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models
from .timetable import Lookups

DEFAULT_SCHOOL = "วิทยาลัยอาชีวศึกษาร้อยเอ็ด"
MAX_LOGO_CHARS = 400_000  # data URL, about 300 KB of image


def default_term(today: date | None = None) -> str:
    """Thai academic year: term 1 = May..Oct, term 2 = Nov..Apr (Jan..Apr belongs to the previous year)."""
    d = today or date.today()
    be = d.year + 543
    if 5 <= d.month <= 10:
        return f"1/{be}"
    return f"2/{be if d.month >= 11 else be - 1}"


DEFAULTS: dict[str, str] = {
    "school_name": DEFAULT_SCHOOL,
    "term": "",                 # empty = default_term() of today
    "logo": "",                 # data:image/... ; empty = the Next Class logo
    "assembly_label": "กิจกรรมหน้าเสาธง",
    "assembly_time": "07:40-08:00",   # empty = no assembly column
}


def get_settings(db: Session) -> dict[str, str]:
    out = dict(DEFAULTS)
    for r in db.scalars(select(models.AppSetting).where(models.AppSetting.key.in_(list(DEFAULTS)))):
        out[r.key] = r.value
    if not out["term"]:
        out["term"] = default_term()
    return out


def save_settings(db: Session, values: dict[str, str | None], user_name: str) -> None:
    """None or the default value removes the row (back to the default). The caller commits."""
    for k, v in values.items():
        if k not in DEFAULTS:
            continue
        row = db.get(models.AppSetting, k)
        if v is None or v == DEFAULTS[k]:
            if row is not None:
                db.delete(row)
            continue
        if row is None:
            db.add(models.AppSetting(key=k, value=v, updated_by=user_name))
        else:
            row.value, row.updated_by = v, user_name


def sheet_info(db: Session, lk: Lookups, entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Everything the sheet header needs that is not already in the entries."""
    subj_ids = {e["subject_id"] for e in entries}
    class_ids = {e["class_id"] for e in entries}
    teacher_ids = {e["teacher_id"] for e in entries}
    subjects = {}
    for sid in subj_ids:
        s = lk.subjects.get(sid)
        if s is not None:
            subjects[sid] = {"credits": s.credits or "", "periods_per_week": s.periods_per_week}
    groups = {}
    for cid in class_ids:
        c = lk.classes.get(cid)
        if c is None:
            continue
        hr = lk.teachers.get(c.homeroom_teacher_id) if c.homeroom_teacher_id else None
        groups[cid] = {"grade_level": c.grade_level, "student_count": c.student_count,
                       "homeroom_teacher_id": c.homeroom_teacher_id or "", "homeroom_teacher_name": hr.name if hr else ""}
    teachers = {tid: {"department": t.department} for tid in teacher_ids if (t := lk.teachers.get(tid)) is not None}
    return {"settings": get_settings(db), "subjects": subjects, "groups": groups, "teachers": teachers}
