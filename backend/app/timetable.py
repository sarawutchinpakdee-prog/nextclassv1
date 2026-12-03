"""Phase 4: timetable data for the UI, exports and the public QR viewer.

Every function works on the REAL schedule entries of a stored run (the current version by default),
joined with the master data so the UI never has to guess names. Filtering lives here once and is shared
by the timetable API and the exports, so an export always matches the filter the user sees.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models
from .csv_specs import DAYS
from .engine.problem import PRACTICAL_ROOM_TYPES
from .proposals import current_run, current_version

COURSE_TYPES = {"theory": "ทฤษฎี", "practical": "ปฏิบัติ"}
DAY_TH = {"MON": "จันทร์", "TUE": "อังคาร", "WED": "พุธ", "THU": "พฤหัสบดี", "FRI": "ศุกร์", "SAT": "เสาร์", "SUN": "อาทิตย์"}


def no_schedule(message: str = "ยังไม่มีตารางเรียนที่ผ่านการตรวจสอบ — Admin ต้องสร้างและยืนยันตารางก่อน") -> HTTPException:
    return HTTPException(404, {"code": "no_schedule", "message": message})


def resolve_run(db: Session, run_id: int | None = None, version_id: int | None = None
                ) -> tuple[models.ScheduleRun, models.ScheduleVersion | None]:
    """The run to show: a version's snapshot, an explicit validated run, or the current timetable."""
    if version_id is not None:
        v = db.get(models.ScheduleVersion, version_id)
        if v is None:
            raise HTTPException(404, {"code": "not_found", "message": f"ไม่พบเวอร์ชัน #{version_id}"})
        run = db.get(models.ScheduleRun, v.run_id)
        if run is None:
            raise no_schedule(f"Snapshot ของเวอร์ชัน {v.version_no} หายไป")
        return run, v
    if run_id is not None:
        run = db.get(models.ScheduleRun, run_id)
        if run is None:
            raise HTTPException(404, {"code": "not_found", "message": f"ไม่พบตาราง #{run_id}"})
        if run.schedule_status != "ready":
            raise HTTPException(409, {"code": "not_validated", "message": f"ตาราง #{run_id} ไม่ผ่าน Independent Validation"})
        v = db.scalar(select(models.ScheduleVersion).where(models.ScheduleVersion.run_id == run_id)
                      .order_by(models.ScheduleVersion.version_no.desc()))
        return run, v
    run = current_run(db)
    if run is None:
        raise no_schedule()
    return run, current_version(db)


# ------------------------------------------------------------------------------------------- lookups
@dataclass
class Lookups:
    teachers: dict[str, models.Teacher]
    subjects: dict[str, models.Subject]
    rooms: dict[str, models.Room]
    classes: dict[str, models.ClassGroup]
    slots: list[models.TimeSlot]

    @property
    def days(self) -> list[str]:
        have = {s.day for s in self.slots}
        return [d for d in DAYS if d in have]

    @property
    def periods(self) -> list[int]:
        return sorted({s.period for s in self.slots})

    def class_slots(self) -> list[models.TimeSlot]:
        return [s for s in self.slots if s.slot_type == "class"]


def load_lookups(db: Session) -> Lookups:
    return Lookups(
        teachers={t.teacher_id: t for t in db.scalars(select(models.Teacher)).all()},
        subjects={s.subject_id: s for s in db.scalars(select(models.Subject)).all()},
        rooms={r.room_id: r for r in db.scalars(select(models.Room)).all()},
        classes={c.class_id: c for c in db.scalars(select(models.ClassGroup)).all()},
        slots=sorted(db.scalars(select(models.TimeSlot)).all(),
                     key=lambda s: (DAYS.index(s.day) if s.day in DAYS else 99, s.period)),
    )


def course_type(room_type: str | None) -> str:
    return "practical" if (room_type or "") in PRACTICAL_ROOM_TYPES else "theory"


def enrich(run: models.ScheduleRun, lk: Lookups) -> list[dict[str, Any]]:
    """Schedule entries with names and times (ids kept, so nothing is lost if master data changed)."""
    slot_map = {s.slot_id: s for s in lk.slots}
    out = []
    for e in run.entries:
        s, t, sub = slot_map.get(e.slot_id), lk.teachers.get(e.teacher_id), lk.subjects.get(e.subject_id)
        r, c = lk.rooms.get(e.room_id), lk.classes.get(e.class_id)
        out.append({
            "id": f"{e.assignment_id}@{e.slot_id}",
            "assignment_id": e.assignment_id, "slot_id": e.slot_id, "day": e.day, "period": e.period,
            "start_time": s.start_time if s else "", "end_time": s.end_time if s else "",
            "subject_id": e.subject_id, "subject_name": sub.name if sub else e.subject_id,
            "department": sub.department if sub else "", "course_type": course_type(sub.room_type if sub else None),
            "class_id": e.class_id, "class_name": c.name if c else e.class_id,
            "teacher_id": e.teacher_id, "teacher_name": t.name if t else e.teacher_id,
            "room_id": e.room_id, "room_name": r.name if r else e.room_id, "room_type": r.room_type if r else "",
            "building": (r.building or "") if r else "",
        })
    out.sort(key=lambda x: (DAYS.index(x["day"]) if x["day"] in DAYS else 99, x["period"], x["class_id"]))
    return out


def slot_list(lk: Lookups) -> list[dict[str, Any]]:
    return [{"slot_id": s.slot_id, "day": s.day, "period": s.period, "start_time": s.start_time, "end_time": s.end_time,
             "slot_type": s.slot_type} for s in lk.slots]


def options(entries: list[dict[str, Any]]) -> dict[str, list[dict[str, str]]]:
    """Filter options = the values that actually occur in the schedule."""
    def uniq(idk: str, namek: str) -> list[dict[str, str]]:
        seen = {e[idk]: e[namek] for e in entries}
        return [{"id": k, "name": v} for k, v in sorted(seen.items(), key=lambda kv: (kv[1], kv[0]))]
    return {"groups": uniq("class_id", "class_name"), "teachers": uniq("teacher_id", "teacher_name"),
            "rooms": uniq("room_id", "room_name"), "subjects": uniq("subject_id", "subject_name"),
            "course_types": [{"id": k, "name": v} for k, v in COURSE_TYPES.items()]}


# ------------------------------------------------------------------------------------------- filters
def _split(v: str | None) -> list[str]:
    return [x.strip() for x in (v or "").split(",") if x.strip()]


@dataclass
class Filters:
    groups: list[str] = field(default_factory=list)
    teachers: list[str] = field(default_factory=list)
    rooms: list[str] = field(default_factory=list)
    subjects: list[str] = field(default_factory=list)
    days: list[str] = field(default_factory=list)
    periods: list[int] = field(default_factory=list)
    course_types: list[str] = field(default_factory=list)
    q: str = ""

    @classmethod
    def parse(cls, group: str | None = None, teacher: str | None = None, room: str | None = None, subject: str | None = None,
              day: str | None = None, period: str | None = None, course_type: str | None = None, q: str | None = None) -> "Filters":
        periods = []
        for p in _split(period):
            if not p.isdigit():
                raise HTTPException(422, {"code": "bad_filter", "message": f"period ต้องเป็นตัวเลข: {p}"})
            periods.append(int(p))
        days = [d.upper() for d in _split(day)]
        bad = [d for d in days if d not in DAYS]
        if bad:
            raise HTTPException(422, {"code": "bad_filter", "message": f"day ไม่ถูกต้อง: {', '.join(bad)}"})
        cts = _split(course_type)
        if any(c not in COURSE_TYPES for c in cts):
            raise HTTPException(422, {"code": "bad_filter", "message": "course_type ต้องเป็น theory หรือ practical"})
        return cls(_split(group), _split(teacher), _split(room), _split(subject), days, periods, cts, (q or "").strip()[:100])

    @property
    def active(self) -> bool:
        return bool(self.groups or self.teachers or self.rooms or self.subjects or self.days or self.periods
                    or self.course_types or self.q)

    def describe(self) -> str:
        parts = []
        for label, vals in (("กลุ่ม", self.groups), ("ครู", self.teachers), ("ห้อง", self.rooms), ("วิชา", self.subjects),
                            ("วัน", [DAY_TH.get(d, d) for d in self.days]), ("คาบ", [str(p) for p in self.periods]),
                            ("ประเภท", [COURSE_TYPES[c] for c in self.course_types])):
            if vals:
                parts.append(f"{label}: {', '.join(vals)}")
        if self.q:
            parts.append(f"ค้นหา: \"{self.q}\"")
        return " · ".join(parts) or "ทั้งหมด (ไม่มีตัวกรอง)"


def search_text(e: dict[str, Any]) -> str:
    return " ".join(str(e[k]) for k in ("subject_id", "subject_name", "class_id", "class_name", "teacher_id", "teacher_name",
                                        "room_id", "room_name", "department")).lower()


def apply_filters(entries: list[dict[str, Any]], f: Filters) -> list[dict[str, Any]]:
    """AND across filter types, OR within one type; search is a case-insensitive substring (same rule as the UI)."""
    q = f.q.lower()
    out = []
    for e in entries:
        if f.groups and e["class_id"] not in f.groups:
            continue
        if f.teachers and e["teacher_id"] not in f.teachers:
            continue
        if f.rooms and e["room_id"] not in f.rooms:
            continue
        if f.subjects and e["subject_id"] not in f.subjects:
            continue
        if f.days and e["day"] not in f.days:
            continue
        if f.periods and e["period"] not in f.periods:
            continue
        if f.course_types and e["course_type"] not in f.course_types:
            continue
        if q and q not in search_text(e):
            continue
        out.append(e)
    return out


def version_info(v: models.ScheduleVersion | None, run: models.ScheduleRun) -> dict[str, Any]:
    return {"run_id": run.id, "version_id": v.id if v else None, "version_no": v.version_no if v else None,
            "is_current": bool(v and v.is_current), "total_score": run.total_score, "solver_status": run.solver_status,
            "created_at": (v.created_at if v else run.created_at)}
