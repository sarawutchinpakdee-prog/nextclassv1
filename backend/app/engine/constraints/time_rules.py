"""Day/time constraint types. All compile to "these lessons may not use these slots"
(or "this room may not be used in these slots"), so they share one solver
implementation and one independent check."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from .base import (DAY_TH, TARGET_TH, Check, ConstraintType, DaysMixin, Params, SolverAdapter, entry_key,
                   norm_time, register)


# --------------------------------------------------------------------------- slot selection helpers
def _fmt_days(days: list[str] | None) -> str:
    return "ทุกวัน" if not days else ", ".join(DAY_TH.get(d, d) for d in days)


def _fmt_periods(periods: list[int] | None) -> str:
    if not periods:
        return ""
    ps = sorted(periods)
    if len(ps) > 1 and ps == list(range(ps[0], ps[-1] + 1)):
        return f" คาบ {ps[0]}–{ps[-1]}"
    return " คาบ " + ", ".join(map(str, ps))


def select_slots(p, days=None, periods=None, time_from: str | None = None, time_to: str | None = None) -> set[str]:
    """Teaching slots matching every given filter (None = no filter). Time window = overlap with [from, to)."""
    out = set()
    for s in p.slots:
        if days and s.day not in days:
            continue
        if periods and s.period not in periods:
            continue
        if time_from and time_to and not (s.start < time_to and s.end > time_from):
            continue
        out.add(s.id)
    return out


def _check_periods(p, periods: list[int] | None) -> list[str]:
    if not periods:
        return []
    known = {s.period for s in p.slots}
    bad = [x for x in periods if x not in known]
    return [f"ไม่มีคาบเรียนที่ {', '.join(map(str, bad))} ในตารางเวลา (มีคาบ {min(known)}–{max(known)})"] if bad and known else []


def _check_days(p, *lists) -> list[str]:
    have = set(p.days)
    bad = sorted({d for lst in lists for d in (lst or []) if d not in have})
    return [f"ไม่มีวัน {', '.join(bad)} ในตารางเวลา (มี {', '.join(p.days)})"] if bad else []


def _exists(kind: str, ident: str | None, p) -> list[str]:
    if ident is None:
        return []
    pool = {"teacher": p.teachers, "group": p.groups, "room": p.rooms, "subject": p.subjects}[kind]
    if ident in pool:
        return []
    import re

    def canon(x: str) -> str:
        m = re.fullmatch(r"([A-Za-z]+)[-_ ]?0*(\d+)([A-Za-z]*)", x.strip())
        return f"{m.group(1).upper()}{int(m.group(2))}{m.group(3).upper()}" if m else x.strip().upper()
    near = [k for k in pool if canon(k) == canon(ident)]
    hint = f" (หมายถึง {near[0]} หรือไม่)" if near else ""
    return [f"ไม่พบ{TARGET_TH[kind]} '{ident}' ใน Dataset{hint}"]


class SlotBlockType(ConstraintType):
    """Shared engine for constraint types that forbid slots."""
    supports_soft = True

    # subclasses implement these two
    def target(self, params) -> tuple[str, str | None]:
        """('teacher'|'group'|'room'|'subject'|'all'|'subjects', id or None)."""
        raise NotImplementedError

    def blocked(self, params, p) -> set[str]:
        raise NotImplementedError

    def lessons(self, params, p) -> list:
        kind, ident = self.target(params)
        if kind == "all" or kind == "room":
            return list(p.assignments)
        if kind == "teacher":
            return [a for a in p.assignments if a.teacher_id == ident]
        if kind == "group":
            return [a for a in p.assignments if a.group_id == ident]
        if kind == "subject":
            return [a for a in p.assignments if a.subject_id == ident]
        return self.custom_lessons(params, p)

    def custom_lessons(self, params, p) -> list:
        return []

    # ---- engine
    def post(self, params, ad: SolverAdapter) -> None:
        kind, ident = self.target(params)
        slots = self.blocked(params, ad.p)
        if kind == "room":
            ad.forbid(ad.room_vars(ident, slots))
            return
        for a in self.lessons(params, ad.p):
            ad.forbid(ad.xs(a, slots))

    def check(self, params, p, entries) -> list[Check]:
        kind, ident = self.target(params)
        slots = self.blocked(params, p)
        out = []
        if kind == "room":
            mine = [e for e in entries if e["room_id"] == ident]
        else:
            ids = {a.id for a in self.lessons(params, p)}
            mine = [e for e in entries if e["assignment_id"] in ids]
        for e in mine:
            if e["slot_id"] in slots:
                out.append(Check(f"{self.describe(params)} — แต่พบ {e['subject_id']}/{e['class_id']} ({e['teacher_id']}, {e['room_id']}) "
                                 f"วัน{DAY_TH.get(e['day'], e['day'])} คาบ {e['period']}",
                                 {"assignment": e["assignment_id"], "teacher": e["teacher_id"], "group": e["class_id"],
                                  "room": e["room_id"], "subject": e["subject_id"]}, [e], e["day"], e["period"]))
        return out

    def scope_lessons(self, params, p) -> int:
        kind, ident = self.target(params)
        if kind == "room":
            return max(1, len(self.blocked(params, p)))
        return max(1, sum(a.periods for a in self.lessons(params, p)))

    def forbidden_slots(self, params, p) -> dict[str, set[str]]:
        kind, _ = self.target(params)
        if kind == "room":
            return {}
        slots = self.blocked(params, p)
        return {a.id: set(slots) for a in self.lessons(params, p)}

    def forbidden_room_slots(self, params, p) -> dict[str, set[str]]:
        kind, ident = self.target(params)
        return {ident: self.blocked(params, p)} if kind == "room" else {}


class _When(Params, DaysMixin):
    days: list[str] | None = Field(None, description="วันที่มีผล (MON–SUN / Monday / จันทร์) ว่าง = ทุกวัน")
    periods: list[int] | None = Field(None, description="คาบที่มีผล ว่าง = ทุกคาบ")
    time_from: str | None = Field(None, description="เริ่มช่วงเวลา HH:MM (ใช้คู่กับ time_to)")
    time_to: str | None = Field(None, description="สิ้นสุดช่วงเวลา HH:MM")

    @model_validator(mode="after")
    def _times(self):
        if (self.time_from is None) != (self.time_to is None):
            raise ValueError("ต้องระบุ time_from และ time_to คู่กัน")
        if self.time_from:
            self.time_from, self.time_to = norm_time(self.time_from), norm_time(self.time_to)
            if self.time_from >= self.time_to:
                raise ValueError("time_from ต้องน้อยกว่า time_to")
        if self.periods is not None and any(x < 1 for x in self.periods):
            raise ValueError("คาบต้องเป็นเลขบวก")
        return self

    def when(self) -> str:
        t = f" เวลา {self.time_from}–{self.time_to}" if self.time_from else ""
        return f"วัน{_fmt_days(self.days)}{_fmt_periods(self.periods)}{t}"


def _when_errors(params: _When, p) -> list[str]:
    errs = _check_days(p, params.days) + _check_periods(p, params.periods)
    if not errs and not select_slots(p, params.days, params.periods, params.time_from, params.time_to):
        errs.append(f"ช่วง {params.when()} ไม่ตรงกับคาบเรียนใดเลย")
    return errs


# --------------------------------------------------------------------------- entity unavailability
class TeacherUnavailableParams(_When):
    teacher_id: str


@register
class TeacherUnavailable(SlotBlockType):
    type = "teacher_unavailable"
    name = "Teacher Unavailable — ครูไม่ว่าง"
    description = "ครูไม่สามารถสอนในวัน/คาบ/ช่วงเวลาที่กำหนด"
    category = "teacher"
    Params = TeacherUnavailableParams
    example = {"teacher_id": "T03", "days": ["WED"]}

    def target(self, params):
        return "teacher", params.teacher_id

    def blocked(self, params, p):
        return select_slots(p, params.days, params.periods, params.time_from, params.time_to)

    def validate(self, params, p):
        return _exists("teacher", params.teacher_id, p) + _when_errors(params, p)

    def describe(self, params):
        return f"ครู {params.teacher_id} ไม่สอน{params.when()}"


class GroupUnavailableParams(_When):
    group_id: str


@register
class GroupUnavailable(SlotBlockType):
    type = "group_unavailable"
    name = "Group Unavailable — กลุ่มเรียนไม่ว่าง"
    description = "กลุ่มเรียนไม่สามารถเรียนในวัน/คาบ/ช่วงเวลาที่กำหนด"
    category = "time"
    Params = GroupUnavailableParams
    example = {"group_id": "G05", "days": ["TUE"], "periods": [7, 8]}

    def target(self, params):
        return "group", params.group_id

    def blocked(self, params, p):
        return select_slots(p, params.days, params.periods, params.time_from, params.time_to)

    def validate(self, params, p):
        return _exists("group", params.group_id, p) + _when_errors(params, p)

    def describe(self, params):
        return f"กลุ่ม {params.group_id} ไม่เรียน{params.when()}"


class RoomUnavailableParams(_When):
    room_id: str


@register
class RoomUnavailable(SlotBlockType):
    type = "room_unavailable"
    name = "Room Unavailable — ปิดห้อง"
    description = "ห้องใช้ไม่ได้ในวัน/คาบที่กำหนด ถ้าไม่ระบุวันและคาบ = ปิดห้องทั้งสัปดาห์"
    category = "room"
    Params = RoomUnavailableParams
    example = {"room_id": "R09"}

    def target(self, params):
        return "room", params.room_id

    def blocked(self, params, p):
        return select_slots(p, params.days, params.periods, params.time_from, params.time_to)

    def validate(self, params, p):
        errs = _exists("room", params.room_id, p)
        if params.days or params.periods or params.time_from:
            errs += _when_errors(params, p)
        return errs

    def describe(self, params):
        if not (params.days or params.periods or params.time_from):
            return f"ปิดห้อง {params.room_id} ทั้งสัปดาห์"
        return f"ปิดห้อง {params.room_id} {params.when()}"


# --------------------------------------------------------------------------- subject time restriction
class SubjectTimeParams(Params, DaysMixin):
    subject_ids: list[str] | None = Field(None, description="วิชาที่มีผล ว่าง = ใช้ตัวกรอง practical_only")
    practical_only: bool = Field(False, description="เมื่อไม่ระบุ subject_ids: true = ทุกวิชาปฏิบัติ")
    group_id: str | None = Field(None, description="จำกัดเฉพาะกลุ่มเรียนนี้ (ไม่บังคับ)")
    window: Literal["morning", "afternoon"] | None = Field(None, description="จัดได้เฉพาะช่วงเช้า/บ่าย")
    morning_until: str = "12:00"
    afternoon_from: str = "13:00"
    allowed_days: list[str] | None = None
    forbidden_days: list[str] | None = None
    allowed_periods: list[int] | None = None
    forbidden_periods: list[int] | None = None

    @model_validator(mode="after")
    def _any(self):
        if not any([self.window, self.allowed_days, self.forbidden_days, self.allowed_periods, self.forbidden_periods]):
            raise ValueError("ต้องระบุอย่างน้อยหนึ่งเงื่อนไข: window, allowed_days, forbidden_days, allowed_periods, forbidden_periods")
        if not self.subject_ids and not self.practical_only:
            raise ValueError("ต้องระบุ subject_ids หรือ practical_only=true")
        self.morning_until, self.afternoon_from = norm_time(self.morning_until), norm_time(self.afternoon_from)
        return self


@register
class SubjectTimeRestriction(SlotBlockType):
    type = "subject_time_restriction"
    name = "Subject Time Restriction — จำกัดช่วงเวลาของวิชา"
    description = "วิชาจัดได้เฉพาะช่วงเช้า/บ่าย หรือวัน/คาบที่อนุญาต หรือห้ามบางวัน/คาบ"
    category = "subject"
    Params = SubjectTimeParams
    example = {"subject_ids": ["S02"], "window": "afternoon"}

    def target(self, params):
        return "subjects", None

    def custom_lessons(self, params, p):
        out = []
        for a in p.assignments:
            subj = p.subjects.get(a.subject_id)
            if params.subject_ids:
                if a.subject_id not in params.subject_ids:
                    continue
            elif not (subj and subj.practical):
                continue
            if params.group_id and a.group_id != params.group_id:
                continue
            out.append(a)
        return out

    def blocked(self, params, p):
        out = set()
        for s in p.slots:
            ok = True
            if params.window == "morning":
                ok &= s.end <= params.morning_until
            elif params.window == "afternoon":
                ok &= s.start >= params.afternoon_from
            if params.allowed_days:
                ok &= s.day in params.allowed_days
            if params.forbidden_days:
                ok &= s.day not in params.forbidden_days
            if params.allowed_periods:
                ok &= s.period in params.allowed_periods
            if params.forbidden_periods:
                ok &= s.period not in params.forbidden_periods
            if not ok:
                out.add(s.id)
        return out

    def validate(self, params, p):
        errs = []
        for sid in params.subject_ids or []:
            errs += _exists("subject", sid, p)
        errs += _exists("group", params.group_id, p)
        errs += _check_days(p, params.allowed_days, params.forbidden_days)
        errs += _check_periods(p, params.allowed_periods) + _check_periods(p, params.forbidden_periods)
        if not errs and not self.custom_lessons(params, p):
            errs.append("ไม่มีการมอบหมายการสอนที่ตรงกับวิชา/กลุ่มที่ระบุ")
        return errs

    def describe(self, params):
        who = ", ".join(params.subject_ids) if params.subject_ids else "ทุกวิชาปฏิบัติ"
        if params.group_id:
            who += f" ของกลุ่ม {params.group_id}"
        parts = []
        if params.window:
            parts.append("เฉพาะช่วงเช้า" if params.window == "morning" else "เฉพาะช่วงบ่าย")
        if params.allowed_days:
            parts.append(f"เฉพาะวัน{_fmt_days(params.allowed_days)}")
        if params.forbidden_days:
            parts.append(f"ห้ามวัน{_fmt_days(params.forbidden_days)}")
        if params.allowed_periods:
            parts.append(f"เฉพาะ{_fmt_periods(params.allowed_periods).strip()}")
        if params.forbidden_periods:
            parts.append(f"ห้าม{_fmt_periods(params.forbidden_periods).strip()}")
        return f"วิชา {who} จัด" + " ".join(parts)


# --------------------------------------------------------------------------- generic day / period restrictions
Target = Literal["all", "teacher", "group", "room", "subject"]


class _Targeted(Params, DaysMixin):
    target: Target = Field("all", description="all | teacher | group | room | subject")
    target_id: str | None = None

    @model_validator(mode="after")
    def _tid(self):
        if self.target != "all" and not self.target_id:
            raise ValueError(f"ต้องระบุ target_id เมื่อ target = {self.target}")
        if self.target == "all":
            self.target_id = None
        return self

    def who(self) -> str:
        return "ทุกคาบเรียน" if self.target == "all" else f"{TARGET_TH[self.target]} {self.target_id}"


class AllowedDayParams(_Targeted):
    allowed_days: list[str] | None = None
    forbidden_days: list[str] | None = None

    @model_validator(mode="after")
    def _one(self):
        if not self.allowed_days and not self.forbidden_days:
            raise ValueError("ต้องระบุ allowed_days หรือ forbidden_days")
        return self


class _TargetedSlotBlock(SlotBlockType):
    def target(self, params):
        return params.target, params.target_id

    def _target_errors(self, params, p):
        return [] if params.target == "all" else _exists(params.target, params.target_id, p)


@register
class AllowedDayRestriction(_TargetedSlotBlock):
    type = "allowed_day_restriction"
    name = "Allowed Day Restriction — จำกัดวันเรียน"
    description = "กำหนดวันที่อนุญาต/ห้าม สำหรับทุกคาบ หรือครู/กลุ่ม/ห้อง/วิชาที่ระบุ"
    category = "time"
    Params = AllowedDayParams
    example = {"target": "all", "forbidden_days": ["FRI"]}

    def blocked(self, params, p):
        return {s.id for s in p.slots if (params.allowed_days and s.day not in params.allowed_days)
                or (params.forbidden_days and s.day in params.forbidden_days)}

    def validate(self, params, p):
        errs = self._target_errors(params, p) + _check_days(p, params.allowed_days, params.forbidden_days)
        return errs

    def describe(self, params):
        parts = []
        if params.allowed_days:
            parts.append(f"เรียนได้เฉพาะวัน{_fmt_days(params.allowed_days)}")
        if params.forbidden_days:
            parts.append(f"ห้ามจัดวัน{_fmt_days(params.forbidden_days)}")
        return f"{params.who()}: " + " และ ".join(parts)


class AllowedPeriodParams(_Targeted):
    days: list[str] | None = Field(None, description="มีผลเฉพาะวันเหล่านี้ (ว่าง = ทุกวัน)")
    allowed_periods: list[int] | None = None
    forbidden_periods: list[int] | None = None
    forbidden_time_from: str | None = None
    forbidden_time_to: str | None = None

    @model_validator(mode="after")
    def _one(self):
        if (self.forbidden_time_from is None) != (self.forbidden_time_to is None):
            raise ValueError("ต้องระบุ forbidden_time_from และ forbidden_time_to คู่กัน")
        if self.forbidden_time_from:
            self.forbidden_time_from = norm_time(self.forbidden_time_from)
            self.forbidden_time_to = norm_time(self.forbidden_time_to)
            if self.forbidden_time_from >= self.forbidden_time_to:
                raise ValueError("forbidden_time_from ต้องน้อยกว่า forbidden_time_to")
        if not (self.allowed_periods or self.forbidden_periods or self.forbidden_time_from):
            raise ValueError("ต้องระบุ allowed_periods, forbidden_periods หรือ forbidden_time_from/to")
        return self


@register
class AllowedPeriodRestriction(_TargetedSlotBlock):
    type = "allowed_period_restriction"
    name = "Allowed Period Restriction — จำกัดคาบ/ช่วงเวลา"
    description = "กำหนดคาบที่อนุญาต/ห้าม หรือช่วงเวลาที่ห้ามจัด (เช่น พักกลางวัน 12:00–13:00)"
    category = "time"
    Params = AllowedPeriodParams
    example = {"target": "all", "forbidden_time_from": "12:00", "forbidden_time_to": "13:00"}

    def blocked(self, params, p):
        out = set()
        for s in p.slots:
            if params.days and s.day not in params.days:
                continue
            bad = (params.allowed_periods and s.period not in params.allowed_periods) \
                or (params.forbidden_periods and s.period in params.forbidden_periods) \
                or (params.forbidden_time_from and s.start < params.forbidden_time_to and s.end > params.forbidden_time_from)
            if bad:
                out.add(s.id)
        return out

    def validate(self, params, p):
        return (self._target_errors(params, p) + _check_days(p, params.days)
                + _check_periods(p, params.allowed_periods) + _check_periods(p, params.forbidden_periods))

    def describe(self, params):
        parts = []
        if params.allowed_periods:
            parts.append(f"จัดได้เฉพาะ{_fmt_periods(params.allowed_periods).strip()}")
        if params.forbidden_periods:
            parts.append(f"ห้าม{_fmt_periods(params.forbidden_periods).strip()}")
        if params.forbidden_time_from:
            parts.append(f"ห้ามจัดช่วง {params.forbidden_time_from}–{params.forbidden_time_to}")
        scope = f" (เฉพาะวัน{_fmt_days(params.days)})" if params.days else ""
        return f"{params.who()}: " + " และ ".join(parts) + scope


def slot_label(p, sid: str) -> dict[str, Any]:
    s = next((x for x in p.slots if x.id == sid), None)
    return {"slot": sid, "day": s.day if s else None, "period": s.period if s else None}


__all__ = ["select_slots", "entry_key"]
