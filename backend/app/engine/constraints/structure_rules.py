"""Room, teacher and subject-structure constraint types."""
from __future__ import annotations

import dataclasses
from collections import defaultdict

from pydantic import Field, model_validator

from .base import DAY_TH, Check, ConstraintType, Params, SolverAdapter, register
from .time_rules import _exists


def _practical(p, a) -> bool:
    return p.is_practical(a)


def _scope(p, subject_ids, practical_only, group_id):
    out = []
    for a in p.assignments:
        if subject_ids:
            if a.subject_id not in subject_ids:
                continue
        elif practical_only and not _practical(p, a):
            continue
        if group_id and a.group_id != group_id:
            continue
        out.append(a)
    return out


def _subject_errors(p, subject_ids, group_id):
    errs = []
    for s in subject_ids or []:
        errs += _exists("subject", s, p)
    return errs + _exists("group", group_id, p)


# --------------------------------------------------------------------------- room restriction
class RoomRestrictionParams(Params):
    subject_ids: list[str] | None = Field(None, description="วิชาที่มีผล (ว่าง = ทุกวิชาของกลุ่มที่ระบุ)")
    group_id: str | None = None
    allowed_rooms: list[str] | None = Field(None, description="ใช้ได้เฉพาะห้องเหล่านี้")
    forbidden_rooms: list[str] | None = Field(None, description="ห้ามใช้ห้องเหล่านี้")

    @model_validator(mode="after")
    def _one(self):
        if not self.allowed_rooms and not self.forbidden_rooms:
            raise ValueError("ต้องระบุ allowed_rooms หรือ forbidden_rooms")
        if not self.subject_ids and not self.group_id:
            raise ValueError("ต้องระบุ subject_ids หรือ group_id")
        return self


@register
class RoomRestriction(ConstraintType):
    type = "room_restriction"
    name = "Room Restriction — จำกัดห้องเรียนของวิชา/กลุ่ม"
    description = "วิชา/กลุ่มที่ระบุใช้ได้เฉพาะห้องที่อนุญาต หรือห้ามใช้บางห้อง"
    category = "room"
    Params = RoomRestrictionParams
    supports_soft = True
    example = {"subject_ids": ["S06"], "allowed_rooms": ["R01", "R02", "R03"]}

    def lessons(self, params, p):
        return _scope(p, params.subject_ids, False, params.group_id)

    def bad_room(self, params, rid: str) -> bool:
        return bool((params.allowed_rooms and rid not in params.allowed_rooms)
                    or (params.forbidden_rooms and rid in params.forbidden_rooms))

    def validate(self, params, p):
        errs = _subject_errors(p, params.subject_ids, params.group_id)
        for r in (params.allowed_rooms or []) + (params.forbidden_rooms or []):
            errs += _exists("room", r, p)
        if not errs and not self.lessons(params, p):
            errs.append("ไม่มีการมอบหมายการสอนที่ตรงกับวิชา/กลุ่มที่ระบุ")
        return errs

    def static_conflicts(self, params, p):
        out = []
        for a in self.lessons(params, p):
            ok = [r for r in p.eligible_rooms(a) if not self.bad_room(params, r.id)]
            if not ok:
                out.append(f"{a.id} ({a.subject_id}/{a.group_id}) ไม่มีห้องที่ทั้งตรงประเภท/ความจุ และอยู่ในรายการที่อนุญาต")
        return out

    def post(self, params, ad: SolverAdapter):
        for a in self.lessons(params, ad.p):
            for rid, vs in ad.assignment_room_vars(a).items():
                if self.bad_room(params, rid):
                    ad.forbid(vs)

    def check(self, params, p, entries):
        ids = {a.id for a in self.lessons(params, p)}
        return [Check(f"{self.describe(params)} — แต่ {e['subject_id']}/{e['class_id']} ใช้ห้อง {e['room_id']} "
                      f"วัน{DAY_TH.get(e['day'], e['day'])} คาบ {e['period']}",
                      {"assignment": e["assignment_id"], "room": e["room_id"]}, [e], e["day"], e["period"])
                for e in entries if e["assignment_id"] in ids and self.bad_room(params, e["room_id"])]

    def scope_lessons(self, params, p):
        return max(1, sum(a.periods for a in self.lessons(params, p)))

    def describe(self, params):
        who = ", ".join(params.subject_ids) if params.subject_ids else "ทุกวิชา"
        if params.group_id:
            who += f" ของกลุ่ม {params.group_id}"
        parts = []
        if params.allowed_rooms:
            parts.append("ใช้ได้เฉพาะห้อง " + ", ".join(params.allowed_rooms))
        if params.forbidden_rooms:
            parts.append("ห้ามใช้ห้อง " + ", ".join(params.forbidden_rooms))
        return f"{who}: " + " และ ".join(parts)


# --------------------------------------------------------------------------- teacher assignment restriction
class TeacherAssignmentParams(Params):
    group_id: str
    subject_id: str
    teacher_id: str


@register
class TeacherAssignmentRestriction(ConstraintType):
    type = "teacher_assignment_restriction"
    name = "Teacher Assignment Restriction — บังคับครูผู้สอน"
    description = "กลุ่มเรียนต้องเรียนวิชาที่ระบุกับครูที่ระบุเท่านั้น (แทนครูเดิมในการมอบหมาย)"
    category = "teacher"
    Params = TeacherAssignmentParams
    example = {"group_id": "G02", "subject_id": "S03", "teacher_id": "T08"}

    def _assignment(self, params, p):
        return next((a for a in p.assignments if a.group_id == params.group_id and a.subject_id == params.subject_id), None)

    def validate(self, params, p):
        errs = _exists("group", params.group_id, p) + _exists("subject", params.subject_id, p) + _exists("teacher", params.teacher_id, p)
        if not errs and self._assignment(params, p) is None:
            errs.append(f"กลุ่ม {params.group_id} ไม่ได้ลงทะเบียนวิชา {params.subject_id} จึงกำหนดครูไม่ได้")
        return errs

    def transform(self, params, p):
        p.assignments = [dataclasses.replace(a, teacher_id=params.teacher_id)
                         if a.group_id == params.group_id and a.subject_id == params.subject_id else a
                         for a in p.assignments]

    def static_conflicts(self, params, p):
        t = p.teachers.get(params.teacher_id)
        if t is None:
            return []
        load = sum(a.periods for a in p.assignments if a.teacher_id == t.id)
        return [f"ครู {t.id} จะต้องสอน {load} คาบ เกินภาระสูงสุด {t.max_per_week} คาบ/สัปดาห์"] if load > t.max_per_week else []

    def post(self, params, ad: SolverAdapter):
        # Enforced by transform(): the assignment's teacher is replaced before the model is built,
        # so H01/H08 and workload limits apply to the new teacher automatically.
        a = self._assignment(params, ad.p)
        if a is not None and a.teacher_id != params.teacher_id:  # defensive: transform must have run
            ad.require(sum(ad.xs(a, [s.id for s in ad.p.slots])) == 0)

    def check(self, params, p, entries):
        return [Check(f"{params.group_id} ต้องเรียน {params.subject_id} กับ {params.teacher_id} แต่จัดเป็น {e['teacher_id']} "
                      f"วัน{DAY_TH.get(e['day'], e['day'])} คาบ {e['period']}",
                      {"group": params.group_id, "subject": params.subject_id, "teacher": e["teacher_id"]}, [e], e["day"], e["period"])
                for e in entries if e["class_id"] == params.group_id and e["subject_id"] == params.subject_id
                and e["teacher_id"] != params.teacher_id]

    def describe(self, params):
        return f"กลุ่ม {params.group_id} ต้องเรียน {params.subject_id} กับครู {params.teacher_id} เท่านั้น"


# --------------------------------------------------------------------------- practical consecutive blocks
class PracticalConsecutiveParams(Params):
    subject_ids: list[str] | None = Field(None, description="วิชาที่มีผล ว่าง = ทุกวิชาปฏิบัติ")
    group_id: str | None = None
    block_size: int = Field(2, ge=2, le=6)
    max_blocks_per_day: int = Field(1, ge=1, le=4)


def _runs(p, day, periods: set[int]) -> list[list[int]]:
    """Maximal runs of back-to-back teaching periods among `periods` on a day."""
    adj = {a.period for a, _ in p.adjacent_pairs(day)}
    runs, cur = [], []
    for q in sorted(periods):
        if cur and cur[-1] in adj and q == cur[-1] + 1:
            cur.append(q)
        else:
            if cur:
                runs.append(cur)
            cur = [q]
    if cur:
        runs.append(cur)
    return runs


@register
class PracticalConsecutive(ConstraintType):
    type = "practical_consecutive"
    name = "Practical Consecutive Period — วิชาปฏิบัติต้องเรียนคาบต่อเนื่อง"
    description = "ทุกคาบของวิชาปฏิบัติต้องอยู่เป็นบล็อกต่อเนื่องขนาด block_size (เช่น 2 คาบติด) ไม่เกิน max_blocks_per_day บล็อก/วัน"
    category = "subject"
    Params = PracticalConsecutiveParams
    example = {"subject_ids": None, "block_size": 2}

    def lessons(self, params, p):
        return _scope(p, params.subject_ids, True, params.group_id)

    def validate(self, params, p):
        errs = _subject_errors(p, params.subject_ids, params.group_id)
        if not errs and not self.lessons(params, p):
            errs.append("ไม่มีวิชาปฏิบัติที่ตรงกับเงื่อนไข")
        return errs

    def static_conflicts(self, params, p):
        out = []
        for a in self.lessons(params, p):
            if a.periods % params.block_size:
                out.append(f"{a.id} ({a.subject_id}/{a.group_id}) มี {a.periods} คาบ/สัปดาห์ แบ่งเป็นบล็อกละ {params.block_size} คาบไม่ลงตัว")
            cap = sum(min(params.max_blocks_per_day, len(p.runs(d, params.block_size))) for d in p.days) * params.block_size
            if a.periods > cap:
                out.append(f"{a.id} ต้องการ {a.periods} คาบ แต่จัดเป็นบล็อกได้สูงสุด {cap} คาบ")
        return out

    def post(self, params, ad: SolverAdapter):
        p, k = ad.p, params.block_size
        for a in self.lessons(params, p):
            for d in p.days:
                starts = []
                cover: dict[str, list] = defaultdict(list)
                for w in p.runs(d, k):
                    if all(ad.x(a.id, s.id) is not None for s in w):
                        b = ad.new_bool(f"blk_{a.id}_{w[0].id}")
                        starts.append(b)
                        for s in w:
                            cover[s.id].append(b)
                for s in p.day_slots(d):
                    xv = ad.x(a.id, s.id)
                    if xv is not None:
                        ad.require(xv == sum(cover.get(s.id, [])))
                if starts:
                    ad.require(sum(starts) <= params.max_blocks_per_day)

    def check(self, params, p, entries):
        out = []
        ids = {a.id for a in self.lessons(params, p)}
        by: dict[tuple[str, str], list] = defaultdict(list)
        for e in entries:
            if e["assignment_id"] in ids:
                by[(e["assignment_id"], e["day"])].append(e)
        for (aid, day), es in by.items():
            runs = _runs(p, day, {e["period"] for e in es})
            bad = [r for r in runs if len(r) % params.block_size]
            blocks = sum(len(r) // params.block_size for r in runs)
            if bad or blocks > params.max_blocks_per_day:
                why = f"มีช่วงคาบ {', '.join('–'.join(map(str, (r[0], r[-1]))) for r in runs)}"
                out.append(Check(f"{aid} วัน{DAY_TH.get(day, day)} ไม่เป็นบล็อก {params.block_size} คาบต่อเนื่อง ({why})",
                                 {"assignment": aid}, es, day, es[0]["period"]))
        return out

    def describe(self, params):
        who = ", ".join(params.subject_ids) if params.subject_ids else "ทุกวิชาปฏิบัติ"
        if params.group_id:
            who += f" ของกลุ่ม {params.group_id}"
        return f"{who} ต้องเรียนเป็นบล็อก {params.block_size} คาบต่อเนื่อง (ไม่เกิน {params.max_blocks_per_day} บล็อก/วัน)"


# --------------------------------------------------------------------------- theory before practical
class TheoryBeforePracticalParams(Params):
    theory_subject_id: str
    practical_subject_id: str
    group_id: str | None = None


@register
class TheoryBeforePractical(ConstraintType):
    type = "theory_before_practical"
    name = "Theory Before Practical — ทฤษฎีก่อนปฏิบัติ"
    description = "ในสัปดาห์ ทุกคาบทฤษฎีของวิชาต้องมาก่อนคาบปฏิบัติแรกของวิชาคู่กัน (ต่อกลุ่มเรียน)"
    category = "subject"
    Params = TheoryBeforePracticalParams
    example = {"theory_subject_id": "S04", "practical_subject_id": "S04P"}

    def pairs(self, params, p):
        th = {a.group_id: a for a in p.assignments if a.subject_id == params.theory_subject_id}
        pr = {a.group_id: a for a in p.assignments if a.subject_id == params.practical_subject_id}
        return [(th[g], pr[g]) for g in sorted(set(th) & set(pr)) if not params.group_id or g == params.group_id]

    def validate(self, params, p):
        errs = (_exists("subject", params.theory_subject_id, p) + _exists("subject", params.practical_subject_id, p)
                + _exists("group", params.group_id, p))
        if not errs and not self.pairs(params, p):
            errs.append(f"ไม่มีกลุ่มเรียนที่เรียนทั้ง {params.theory_subject_id} และ {params.practical_subject_id}")
        return errs

    def post(self, params, ad: SolverAdapter):
        order = {s.id: i for i, s in enumerate(ad.p.slots)}
        for t, pr in self.pairs(params, ad.p):
            for st in ad.p.slots:
                xt = ad.x(t.id, st.id)
                if xt is None:
                    continue
                for sp in ad.p.slots:
                    if order[sp.id] <= order[st.id]:
                        xp = ad.x(pr.id, sp.id)
                        if xp is not None:
                            ad.require(xt + xp <= 1)

    def check(self, params, p, entries):
        order = {s.id: i for i, s in enumerate(p.slots)}
        out = []
        for t, pr in self.pairs(params, p):
            te = [e for e in entries if e["assignment_id"] == t.id]
            pe = [e for e in entries if e["assignment_id"] == pr.id]
            if te and pe:
                last_t = max(te, key=lambda e: order.get(e["slot_id"], -1))
                first_p = min(pe, key=lambda e: order.get(e["slot_id"], 10 ** 6))
                if order.get(last_t["slot_id"], -1) >= order.get(first_p["slot_id"], 10 ** 6):
                    out.append(Check(f"{t.group_id}: ทฤษฎี {t.subject_id} คาบสุดท้าย ({last_t['day']} คาบ {last_t['period']}) "
                                     f"ไม่ได้มาก่อนปฏิบัติ {pr.subject_id} คาบแรก ({first_p['day']} คาบ {first_p['period']})",
                                     {"group": t.group_id, "theory": t.subject_id, "practical": pr.subject_id},
                                     [last_t, first_p], first_p["day"], first_p["period"]))
        return out

    def static_conflicts(self, params, p):
        n = len(p.slots)
        return [f"{t.group_id}: {t.periods}+{pr.periods} คาบเกินจำนวนคาบทั้งหมด {n}" for t, pr in self.pairs(params, p)
                if t.periods + pr.periods > n]

    def describe(self, params):
        g = f" (กลุ่ม {params.group_id})" if params.group_id else ""
        return f"ทฤษฎี {params.theory_subject_id} ต้องเรียนก่อนปฏิบัติ {params.practical_subject_id}{g}"


# --------------------------------------------------------------------------- max practical subjects per day
class MaxPracticalPerDayParams(Params):
    group_id: str | None = Field(None, description="ว่าง = ทุกกลุ่มเรียน")
    max_subjects: int = Field(1, ge=0, le=10)
    day: str | None = Field(None, description="ว่าง = ทุกวัน; ระบุ MON..SUN = จำกัดเฉพาะวันนั้น")


@register
class MaxPracticalPerDay(ConstraintType):
    type = "max_practical_per_day"
    name = "Maximum Practical Per Day — จำกัดวิชาปฏิบัติต่อวัน"
    description = "แต่ละกลุ่มเรียนเรียนวิชาปฏิบัติได้ไม่เกิน max_subjects วิชาต่อวัน"
    category = "subject"
    Params = MaxPracticalPerDayParams
    supports_soft = True
    example = {"max_subjects": 1}

    def groups(self, params, p):
        out = defaultdict(list)
        for a in p.assignments:
            if _practical(p, a) and (not params.group_id or a.group_id == params.group_id):
                out[a.group_id].append(a)
        return out

    def validate(self, params, p):
        errs = _exists("group", params.group_id, p)
        if params.day and params.day not in p.days:
            errs.append(f"ไม่มีคาบเรียนในวัน {params.day}")
        if not errs and not self.groups(params, p):
            errs.append("ไม่มีวิชาปฏิบัติในกลุ่มเรียนที่ระบุ")
        return errs

    def _days(self, params, p):
        return [params.day] if params.day else p.days

    def static_conflicts(self, params, p):
        out = []
        if params.day:   # one day only: no whole-week capacity check
            return out
        for g, al in self.groups(params, p).items():
            per_day_max = max((len(p.day_slots(d)) for d in p.days), default=0)
            for a in al:
                if params.max_subjects == 0:
                    out.append(f"{g} ต้องเรียนวิชาปฏิบัติ {a.subject_id} แต่จำกัด 0 วิชา/วัน")
                    break
            need_days = sum(-(-a.periods // per_day_max) for a in al) if per_day_max else 0
            if params.max_subjects and need_days > params.max_subjects * len(p.days):
                out.append(f"{g} มีวิชาปฏิบัติ {len(al)} วิชา ต้องใช้อย่างน้อย {need_days} วัน-วิชา แต่จำกัด {params.max_subjects}×{len(p.days)} วัน")
        return out

    def post(self, params, ad: SolverAdapter):
        p = ad.p
        for g, al in self.groups(params, p).items():
            for d in self._days(params, p):
                ids = [s.id for s in p.day_slots(d)]
                has = []
                for a in al:
                    xs = ad.xs(a, ids)
                    if not xs:
                        continue
                    h = ad.new_bool(f"pr_{a.id}_{d}")
                    for v in xs:
                        ad.model.AddImplication(v, h)
                    has.append(h)
                if len(has) > params.max_subjects:
                    ad.at_most(sum(has), params.max_subjects, len(has), f"mpd_{g}_{d}")

    def check(self, params, p, entries):
        out = []
        for g, al in self.groups(params, p).items():
            ids = {a.id for a in al}
            per: dict[str, set] = defaultdict(set)
            ents: dict[str, list] = defaultdict(list)
            for e in entries:
                if e["assignment_id"] in ids and (not params.day or e["day"] == params.day):
                    per[e["day"]].add(e["subject_id"])
                    ents[e["day"]].append(e)
            for d, subs in per.items():
                if len(subs) > params.max_subjects:
                    out.append(Check(f"{g} วัน{DAY_TH.get(d, d)} เรียนวิชาปฏิบัติ {len(subs)} วิชา ({', '.join(sorted(subs))}) "
                                     f"เกิน {params.max_subjects}", {"group": g, "subjects": sorted(subs)}, ents[d], d,
                                     units=len(subs) - params.max_subjects))
        return out

    def scope_lessons(self, params, p):
        return max(1, len(self.groups(params, p)) * len(self._days(params, p)))

    def describe(self, params):
        who = f"กลุ่ม {params.group_id}" if params.group_id else "แต่ละกลุ่มเรียน"
        when = f"วัน{DAY_TH.get(params.day, params.day)}" if params.day else "ต่อวัน"
        return f"{who} เรียนวิชาปฏิบัติได้ไม่เกิน {params.max_subjects} วิชา{'ใน' + when if params.day else when}"
