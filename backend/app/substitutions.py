"""Teacher leave and substitute teaching.

An Admin records that a teacher is away on a date (whole day or some periods). Every lesson that teacher has
in the CURRENT timetable on that weekday becomes a substitution slot. For each slot the system suggests
teachers who can cover it and ranks them; the Admin confirms one. The weekly timetable is never changed:
substitutions are date-specific and shown on top of it (teacher, student and staff timetables).

A teacher can cover a slot only when, on that date and period, they
  * have no lesson of their own in the current timetable,
  * are not marked unavailable (hard 'unavailable' rows of constraints.csv / teacher availability grid),
  * are not on leave themselves, and
  * are not already covering another lesson.
Ranking (higher = better): teaches this subject (+3), same department (+2), already teaches this group (+2),
fewer periods that day (-1 each), fewer substitutions that week (-1 each); over the weekly maximum is a warning.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models
from .auth import User
from .csv_specs import DAYS
from .engine import SolverConfig
from .proposals import ProposalError, audit, current_run, run_entries
from .scheduling import build
from .timetable import load_lookups

TH_TZ = timezone(timedelta(hours=7))   # schools use Thai time; no tz database needed (works on Windows too)


def today() -> date:
    return datetime.now(TH_TZ).date()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def weekday(d: date) -> str:
    return DAYS[d.weekday()]


def _week(d: date) -> tuple[date, date]:
    start = d - timedelta(days=d.weekday())
    return start, start + timedelta(days=6)


def _current_entries(db: Session) -> list[dict[str, Any]]:
    run = current_run(db)
    if run is None:
        raise ProposalError(409, "ยังไม่มีตารางปัจจุบัน จึงจัดสอนแทนไม่ได้", "no_schedule")
    return run_entries(run)


# ----------------------------------------------------------------------------- leave
def create_leave(db: Session, user: User, teacher_id: str, on: date, periods: list[int] | None, reason: str | None
                 ) -> models.TeacherLeave:
    t = db.get(models.Teacher, teacher_id)
    if t is None:
        raise ProposalError(422, f"ไม่พบครู {teacher_id}", "bad_teacher")
    entries = _current_entries(db)
    day = weekday(on)
    lk = load_lookups(db)
    valid_periods = {s.period for s in lk.slots if s.day == day}
    if periods is not None:
        periods = sorted(set(periods))
        if not periods:
            periods = None
        elif any(p not in valid_periods for p in periods):
            raise ProposalError(422, "คาบที่เลือกไม่มีในวันนั้น", "bad_period")
    for other in db.scalars(select(models.TeacherLeave).where(models.TeacherLeave.teacher_id == teacher_id,
                                                             models.TeacherLeave.leave_date == on,
                                                             models.TeacherLeave.status == "active")).all():
        if other.periods is None or periods is None or set(other.periods) & set(periods):
            raise ProposalError(409, f"มีการบันทึกลาของครูคนนี้ในวัน/คาบนี้แล้ว (#{other.id})", "duplicate")
    leave = models.TeacherLeave(created_by=user.name, teacher_id=teacher_id, leave_date=on, periods=periods,
                                reason=(reason or "").strip()[:500] or None, status="active")
    db.add(leave)
    db.flush()
    n = 0
    for e in entries:
        if e["teacher_id"] != teacher_id or e["day"] != day or (periods is not None and e["period"] not in periods):
            continue
        db.add(models.Substitution(leave_id=leave.id, lesson_date=on, slot_id=e["slot_id"], day=e["day"], period=e["period"],
                                   entry_id=f"{e['assignment_id']}@{e['slot_id']}", assignment_id=e["assignment_id"],
                                   subject_id=e["subject_id"], class_id=e["class_id"], room_id=e["room_id"],
                                   original_teacher_id=teacher_id, status="open"))
        n += 1
    audit(db, user, "leave.create", entity_type="teacher_leave", entity_id=leave.id,
          details={"teacher": teacher_id, "date": on.isoformat(), "periods": periods, "lessons": n}, commit=False)
    db.commit()
    return leave


def cancel_leave(db: Session, user: User, leave: models.TeacherLeave) -> None:
    if leave.status != "active":
        raise ProposalError(409, "รายการลานี้ถูกยกเลิกไปแล้ว", "bad_state")
    leave.status = "cancelled"
    for s in db.scalars(select(models.Substitution).where(models.Substitution.leave_id == leave.id)).all():
        s.status = "cancelled"
    audit(db, user, "leave.cancel", entity_type="teacher_leave", entity_id=leave.id, commit=False)
    db.commit()


# ----------------------------------------------------------------------------- who can cover
class _Busy:
    """Everything that makes a teacher unable to cover a slot on a date."""

    def __init__(self, db: Session, on: date) -> None:
        self.entries = _current_entries(db)
        p = build(db, SolverConfig(), [])
        self.unavailable: dict[str, set[str]] = {}
        for r in p.hard_rules("unavailable"):
            if r.target_type == "teacher":
                self.unavailable.setdefault(r.target_id, set()).update(r.slots)
        self.lessons = {(e["teacher_id"], e["slot_id"]) for e in self.entries}
        self.day_load = Counter(e["teacher_id"] for e in self.entries if e["day"] == weekday(on))
        self.week_load = Counter(e["teacher_id"] for e in self.entries)
        self.on_leave: dict[str, set[int] | None] = {}
        for lv in db.scalars(select(models.TeacherLeave).where(models.TeacherLeave.leave_date == on,
                                                              models.TeacherLeave.status == "active")).all():
            cur = self.on_leave.get(lv.teacher_id, set())
            self.on_leave[lv.teacher_id] = None if (lv.periods is None or cur is None) else cur | set(lv.periods)
        self.covering = {(s.substitute_teacher_id, s.slot_id): s.id for s in db.scalars(
            select(models.Substitution).where(models.Substitution.lesson_date == on, models.Substitution.status == "confirmed")).all()}
        ws, we = _week(on)
        self.week_subs = Counter(s.substitute_teacher_id for s in db.scalars(
            select(models.Substitution).where(models.Substitution.lesson_date >= ws, models.Substitution.lesson_date <= we,
                                              models.Substitution.status == "confirmed")).all())

    def blocked(self, teacher_id: str, sub: models.Substitution) -> str | None:
        if (teacher_id, sub.slot_id) in self.lessons:
            return "มีคาบสอนของตนเองในเวลานี้"
        if sub.slot_id in self.unavailable.get(teacher_id, set()):
            return "ไม่พร้อมสอนในคาบนี้ (ตามเงื่อนไขครูไม่ว่าง)"
        if teacher_id in self.on_leave and (self.on_leave[teacher_id] is None or sub.period in self.on_leave[teacher_id]):
            return "ลาในวัน/คาบนี้"
        other = self.covering.get((teacher_id, sub.slot_id))
        if other is not None and other != sub.id:
            return "สอนแทนคาบอื่นในเวลานี้อยู่แล้ว"
        return None


def suggestions(db: Session, sub: models.Substitution, limit: int = 8) -> list[dict[str, Any]]:
    lk = load_lookups(db)
    busy = _Busy(db, sub.lesson_date)
    subj = lk.subjects.get(sub.subject_id)
    teaches_subject = {e["teacher_id"] for e in busy.entries if e["subject_id"] == sub.subject_id}
    teaches_group = {e["teacher_id"] for e in busy.entries if e["class_id"] == sub.class_id}
    out = []
    for t in lk.teachers.values():
        if t.teacher_id == sub.original_teacher_id or busy.blocked(t.teacher_id, sub):
            continue
        score, why = 0, []
        if t.teacher_id in teaches_subject:
            score += 3
            why.append("สอนวิชานี้อยู่แล้ว")
        if subj and t.department == subj.department:
            score += 2
            why.append(f"กลุ่มสาระเดียวกัน ({t.department})")
        if t.teacher_id in teaches_group:
            score += 2
            why.append("สอนกลุ่มเรียนนี้อยู่แล้ว")
        day_n, week_subs = busy.day_load[t.teacher_id], busy.week_subs[t.teacher_id]
        score -= day_n + week_subs
        why.append(f"วันนั้นสอน {day_n} คาบ")
        if week_subs:
            why.append(f"สอนแทนสัปดาห์นี้แล้ว {week_subs} คาบ")
        over = busy.week_load[t.teacher_id] + week_subs + 1 > t.max_periods_per_week
        out.append({"teacher_id": t.teacher_id, "teacher_name": t.name, "department": t.department, "score": score,
                    "reasons": why, "day_periods": day_n, "week_substitutions": week_subs, "over_weekly_max": over})
    out.sort(key=lambda x: (x["over_weekly_max"], -x["score"], x["day_periods"], x["teacher_name"]))
    return out[:limit]


def assign(db: Session, user: User, sub: models.Substitution, teacher_id: str, note: str | None) -> None:
    if sub.status == "cancelled":
        raise ProposalError(409, "รายการนี้ถูกยกเลิกแล้ว", "bad_state")
    if db.get(models.Teacher, teacher_id) is None:
        raise ProposalError(422, f"ไม่พบครู {teacher_id}", "bad_teacher")
    if teacher_id == sub.original_teacher_id:
        raise ProposalError(422, "ครูที่ลาสอนแทนตนเองไม่ได้", "same_teacher")
    why = _Busy(db, sub.lesson_date).blocked(teacher_id, sub)
    if why:
        raise ProposalError(409, f"ครู {teacher_id} สอนแทนคาบนี้ไม่ได้: {why}", "not_free")
    sub.substitute_teacher_id, sub.status = teacher_id, "confirmed"
    sub.confirmed_by, sub.confirmed_at = user.name, _now()
    sub.note = (note or "").strip()[:300] or None
    audit(db, user, "substitution.assign", entity_type="substitution", entity_id=sub.id,
          details={"date": sub.lesson_date.isoformat(), "slot": sub.slot_id, "from": sub.original_teacher_id, "to": teacher_id},
          commit=False)
    db.commit()


def unassign(db: Session, user: User, sub: models.Substitution) -> None:
    if sub.status != "confirmed":
        raise ProposalError(409, "รายการนี้ยังไม่ได้กำหนดครูสอนแทน", "bad_state")
    sub.substitute_teacher_id, sub.status, sub.confirmed_by, sub.confirmed_at = None, "open", None, None
    audit(db, user, "substitution.unassign", entity_type="substitution", entity_id=sub.id, commit=False)
    db.commit()


# ----------------------------------------------------------------------------- views
def sub_dict(s: models.Substitution, lk) -> dict[str, Any]:
    t0, t1 = lk.teachers.get(s.original_teacher_id), lk.teachers.get(s.substitute_teacher_id or "")
    sub, c, r = lk.subjects.get(s.subject_id), lk.classes.get(s.class_id), lk.rooms.get(s.room_id)
    slot = next((x for x in lk.slots if x.slot_id == s.slot_id), None)
    return {"id": s.id, "leave_id": s.leave_id, "date": s.lesson_date.isoformat(), "slot_id": s.slot_id, "day": s.day,
            "period": s.period, "start_time": slot.start_time if slot else "", "end_time": slot.end_time if slot else "",
            "entry_id": s.entry_id, "assignment_id": s.assignment_id, "subject_id": s.subject_id,
            "subject_name": sub.name if sub else s.subject_id, "class_id": s.class_id, "class_name": c.name if c else s.class_id,
            "room_id": s.room_id, "room_name": r.name if r else s.room_id,
            "original_teacher_id": s.original_teacher_id, "original_teacher_name": t0.name if t0 else s.original_teacher_id,
            "substitute_teacher_id": s.substitute_teacher_id, "substitute_teacher_name": t1.name if t1 else s.substitute_teacher_id,
            "status": s.status, "note": s.note, "confirmed_by": s.confirmed_by, "confirmed_at": s.confirmed_at}


def leave_dict(lv: models.TeacherLeave, subs: list[models.Substitution], lk) -> dict[str, Any]:
    t = lk.teachers.get(lv.teacher_id)
    return {"id": lv.id, "teacher_id": lv.teacher_id, "teacher_name": t.name if t else lv.teacher_id,
            "date": lv.leave_date.isoformat(), "day": weekday(lv.leave_date), "periods": lv.periods, "reason": lv.reason,
            "status": lv.status, "created_by": lv.created_by, "created_at": lv.created_at,
            "substitutions": [sub_dict(s, lk) for s in sorted(subs, key=lambda s: s.period)],
            "open": sum(1 for s in subs if s.status == "open"), "confirmed": sum(1 for s in subs if s.status == "confirmed")}


def visible(db: Session, user: User, start: date, end: date) -> list[models.Substitution]:
    """Substitutions a user may see between two dates (inclusive): staff all, a teacher those they are away from or
    cover, a student those of their own group."""
    q = (select(models.Substitution).where(models.Substitution.lesson_date >= start, models.Substitution.lesson_date <= end,
                                          models.Substitution.status != "cancelled")
         .order_by(models.Substitution.lesson_date, models.Substitution.period))
    if user.role == "teacher":
        tid = user.teacher_id or "-"
        q = q.where((models.Substitution.original_teacher_id == tid) | (models.Substitution.substitute_teacher_id == tid))
    elif user.role == "student":
        q = q.where(models.Substitution.class_id == (user.class_id or "-"))
    elif not user.is_staff:
        return []
    return list(db.scalars(q).all())
