"""Independent Schedule Validator.

Re-checks a finished schedule using only the dataset (Problem) and the list of
schedule entries. It does not read solver variables, the solver status or the
objective, so a bug in the CP-SAT model cannot hide a broken timetable.

Every violation carries: constraint_id, severity, description, related
entities, day, period, and the offending entries.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from typing import Any

from .problem import FLEX_ROOM_TYPES, Problem

HARD_IDS = ["H01", "H02", "H03", "H04", "H05", "H06", "H07", "H08", "H09", "H10"]
HARD_LABELS = {
    "H01": "Teacher Collision — ครูสอนหลายกลุ่มในเวลาเดียวกัน",
    "H02": "Room Collision — ห้องถูกใช้ซ้อนกัน",
    "H03": "Group Collision — กลุ่มเรียนเรียนหลายวิชาในเวลาเดียวกัน",
    "H04": "Group Subject Eligibility — กลุ่มเรียนเฉพาะวิชาที่กำหนด",
    "H05": "Teacher Assignment — ใช้ครูที่ได้รับมอบหมายเท่านั้น",
    "H06": "Course Hours Fulfillment — จำนวนคาบครบตามกำหนด",
    "H07": "Allowed Days and Periods — จัดเฉพาะวัน/คาบที่อนุญาต",
    "H08": "Teacher Availability — ครูพร้อมสอน",
    "H09": "Group Availability — กลุ่มเรียนพร้อมเรียน",
    "H10": "Room Capacity — ความจุและคุณสมบัติห้อง",
}


@dataclass
class Violation:
    constraint_id: str
    severity: str                  # critical (hard) | warning (soft)
    description: str
    entities: dict[str, Any]
    day: str | None = None
    period: int | None = None
    entries: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ValidationResult:
    passed: bool
    checks: list[dict[str, Any]]
    violations: list[Violation]
    entry_count: int

    def to_dict(self) -> dict[str, Any]:
        return {"passed": self.passed, "entry_count": self.entry_count, "checks": self.checks,
                "violations": [asdict(v) for v in self.violations],
                "hard_violation_count": sum(1 for v in self.violations if v.severity == "critical")}


def validate_schedule(p: Problem, entries: list[dict[str, Any]], *, allow_general_in_special_rooms: bool = True) -> ValidationResult:
    """entries: dicts with assignment_id, teacher_id, subject_id, class_id, room_id, slot_id, day, period."""
    v: list[Violation] = []
    checked: Counter[str] = Counter()
    assigns = {a.id: a for a in p.assignments}
    teaching = {s.id: s for s in p.slots}
    pairs = {(a.group_id, a.subject_id): a for a in p.assignments}
    flex_teacher: dict[str, str] = {}

    def add(cid: str, desc: str, ents: dict, es: list, day=None, period=None):
        v.append(Violation(cid, "critical", desc, ents, day, period, [dict(e) for e in es]))

    # H04 / H05 / H07 / H10 per entry
    for e in entries:
        a = assigns.get(e.get("assignment_id"))
        checked["H04"] += 1
        if a is None or (e["class_id"], e["subject_id"]) not in pairs:
            add("H04", f"กลุ่ม {e['class_id']} ไม่ได้ลงทะเบียนวิชา {e['subject_id']}",
                {"class": e["class_id"], "subject": e["subject_id"]}, [e], e.get("day"), e.get("period"))
        elif a.group_id != e["class_id"] or a.subject_id != e["subject_id"]:
            add("H04", f"รายการอ้าง {a.id} แต่กลุ่ม/วิชาไม่ตรงกับการมอบหมาย ({a.group_id}/{a.subject_id})",
                {"assignment": a.id, "class": e["class_id"], "subject": e["subject_id"]}, [e], e.get("day"), e.get("period"))
        checked["H05"] += 1
        expected = a if a is not None and (a.group_id, a.subject_id) == (e["class_id"], e["subject_id"]) \
            else pairs.get((e["class_id"], e["subject_id"]))
        if a is not None and a.flexible:   # the solver chose one of the candidate teachers
            if e["teacher_id"] not in a.candidates:
                add("H05", f"วิชา {e['subject_id']} ของ {e['class_id']} ต้องสอนโดยครูคนใดคนหนึ่งใน {', '.join(a.candidates)} แต่จัดให้ {e['teacher_id']}",
                    {"teacher": e["teacher_id"], "expected_teacher": "|".join(a.candidates), "class": e["class_id"],
                     "subject": e["subject_id"]}, [e], e.get("day"), e.get("period"))
            elif a.id in flex_teacher and flex_teacher[a.id] != e["teacher_id"]:
                add("H05", f"{a.id} ({e['subject_id']}/{e['class_id']}) ต้องสอนโดยครูคนเดียวทุกคาบ แต่พบทั้ง {flex_teacher[a.id]} และ {e['teacher_id']}",
                    {"assignment": a.id, "teacher": e["teacher_id"], "expected_teacher": flex_teacher[a.id]}, [e], e.get("day"), e.get("period"))
            flex_teacher.setdefault(a.id, e["teacher_id"])
        elif expected is not None and expected.teacher_id != e["teacher_id"]:
            add("H05", f"วิชา {e['subject_id']} ของ {e['class_id']} ต้องสอนโดย {expected.teacher_id} แต่จัดให้ {e['teacher_id']}",
                {"teacher": e["teacher_id"], "expected_teacher": expected.teacher_id, "class": e["class_id"],
                 "subject": e["subject_id"]}, [e], e.get("day"), e.get("period"))
        checked["H07"] += 1
        s = teaching.get(e["slot_id"])
        if s is None:
            add("H07", f"คาบ {e['slot_id']} ไม่ใช่คาบเรียนที่อนุญาต (ไม่มีอยู่ หรือเป็นพัก/กิจกรรม)",
                {"slot": e["slot_id"]}, [e], e.get("day"), e.get("period"))
        elif s.day != e.get("day") or s.period != e.get("period"):
            add("H07", f"วัน/คาบในรายการ ({e.get('day')} {e.get('period')}) ไม่ตรงกับ {s.id} ({s.day} {s.period})",
                {"slot": s.id}, [e], e.get("day"), e.get("period"))
        checked["H10"] += 1
        room = p.rooms.get(e["room_id"])
        grp = p.groups.get(e["class_id"])
        subj = p.subjects.get(e["subject_id"])
        if room is None:
            add("H10", f"ไม่พบห้อง {e['room_id']}", {"room": e["room_id"]}, [e], e.get("day"), e.get("period"))
        else:
            need = a.joint_students if a is not None and a.joint_students else (grp.students if grp else 0)
            if grp and room.capacity < need:
                add("H10", f"ห้อง {room.id} จุ {room.capacity} คน แต่ {grp.name}{' (เรียนรวม)' if a is not None and a.joint_students else ''} มี {need} คน",
                    {"room": room.id, "class": grp.id, "capacity": room.capacity, "students": need},
                    [e], e.get("day"), e.get("period"))
            if subj:
                if a is not None and a.subject_id == subj.id:
                    ok_type, req = p.room_type_ok(a, room, allow_general_in_special_rooms), p.required_room_type(a)
                else:
                    req = subj.room_type
                    ok_type = room.type == subj.room_type or (
                        subj.room_type == "general" and allow_general_in_special_rooms and room.type in FLEX_ROOM_TYPES)
                if not ok_type:
                    what = "ห้องปฏิบัติ" if req == "practical" else f"ห้องประเภท {req}"
                    add("H10", f"วิชา {subj.id} ต้องใช้{what} แต่จัดในห้อง {room.id} ({room.type})",
                        {"room": room.id, "subject": subj.id, "required_type": req, "room_type": room.type},
                        [e], e.get("day"), e.get("period"))

    # H01 / H02 / H03 collisions. Lessons are grouped by WHEN they happen (day + period), not by slot id, so two
    # slot ids for the same day and period can never hide a double booking. Distinct periods whose clock times
    # overlap (e.g. 08:30–09:30 and 09:00–10:00) also count as the same time.
    def when(e: dict[str, Any]) -> tuple:
        s = teaching.get(e["slot_id"])
        return (s.day, s.period) if s else (e.get("day"), e.get("period"))

    overlapping: set[frozenset] = set()
    for a in p.slots:
        for b in p.slots:
            if a.day == b.day and a.period < b.period and a.start and a.end and b.start and b.end \
                    and a.start < b.end and b.start < a.end:
                overlapping.add(frozenset({(a.day, a.period), (b.day, b.period)}))
    def joint_of(e: dict[str, Any]) -> str:
        a = assigns.get(e.get("assignment_id"))
        return a.joint if a is not None else ""

    # joint lessons: all members must be taught at the same time in the same room (they count as one lesson)
    by_joint: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for e in entries:
        if joint_of(e):
            by_joint[joint_of(e)][e["class_id"]].append(e)
    for jk, per_group in by_joint.items():
        checked["H01"] += 1
        shapes = {g: sorted((when(e), e["room_id"]) for e in es) for g, es in per_group.items()}
        members = {a.group_id for a in p.assignments if a.joint == jk}
        if len({tuple(x) for x in shapes.values()}) > 1 or set(shapes) != members:
            add("H01", f"วิชาเรียนรวม {jk.split(':')[0]} ของกลุ่ม {', '.join(sorted(members))} ต้องเรียนพร้อมกันในห้องเดียวกันทุกคาบ",
                {"joint": jk.split(":")[0]}, [e for es in per_group.values() for e in es])

    for cid, key, label in (("H01", "teacher_id", "ครู"), ("H02", "room_id", "ห้อง"), ("H03", "class_id", "กลุ่ม")):
        buckets: dict[tuple, list] = defaultdict(list)
        seen_joint: set[tuple] = set()
        for e in entries:
            jk = joint_of(e)
            if jk and cid != "H03":      # one joint lesson = one booking of its teacher / room
                k = (jk, e[key], *when(e))
                if k in seen_joint:
                    continue
                seen_joint.add(k)
            buckets[(e[key], *when(e))].append(e)
        checked[cid] += len(buckets)
        for (ent, day, period), es in buckets.items():
            if len(es) > 1:
                sid = es[0]["slot_id"]
                add(cid, f"{label} {ent} ถูกจัด {len(es)} รายการในคาบ {sid}", {key.replace("_id", ""): ent, "slot": sid},
                    es, day, period)
        if overlapping:
            for pair in overlapping:
                (d1, p1), (d2, p2) = sorted(pair)
                for ent in {k[0] for k in buckets}:
                    a_es, b_es = buckets.get((ent, d1, p1)), buckets.get((ent, d2, p2))
                    if a_es and b_es:
                        add(cid, f"{label} {ent} ถูกจัดในคาบ {p1} และคาบ {p2} วัน {d1} ซึ่งเวลาซ้อนกัน",
                            {key.replace("_id", ""): ent, "slot": a_es[0]["slot_id"]}, a_es + b_es, d1, p1)

    # H06 hours
    per_assign: Counter[str] = Counter(e["assignment_id"] for e in entries)
    for a in p.assignments:
        checked["H06"] += 1
        got = per_assign.get(a.id, 0)
        if got != a.periods:
            add("H06", f"{a.id} ({a.subject_id} / {a.group_id}) จัดได้ {got} คาบ ต้องการ {a.periods} คาบ",
                {"assignment": a.id, "subject": a.subject_id, "class": a.group_id, "scheduled": got, "required": a.periods},
                [e for e in entries if e["assignment_id"] == a.id])
    # H08 / H09 / H07 availability rules (hard rows of constraints.csv)
    for r in p.hard_rules("unavailable"):
        key = {"teacher": "teacher_id", "class": "class_id", "room": "room_id", "subject": "subject_id"}[r.target_type]
        cid = {"teacher": "H08", "class": "H09"}.get(r.target_type, "H07")
        checked[cid] += 1
        for e in entries:
            if e[key] == r.target_id and e["slot_id"] in r.slots:
                add(cid, f"{r.target_type} {r.target_id} ไม่พร้อมในคาบ {e['slot_id']} ({r.id}: {r.note or 'unavailable'})",
                    {r.target_type: r.target_id, "rule": r.id}, [e], e.get("day"), e.get("period"))
    # weekly workload limit (H08)
    tload: Counter[str] = Counter()
    seen_tl: set[tuple] = set()
    for e in entries:
        jk = joint_of(e)
        if jk:
            k = (jk, e["teacher_id"], *when(e))
            if k in seen_tl:
                continue
            seen_tl.add(k)
        tload[e["teacher_id"]] += 1
    for t in p.teachers.values():
        checked["H08"] += 1
        if tload.get(t.id, 0) > t.max_per_week:
            add("H08", f"{t.name} สอน {tload[t.id]} คาบ เกินภาระสูงสุด {t.max_per_week} คาบ/สัปดาห์",
                {"teacher": t.id, "scheduled": tload[t.id], "max": t.max_per_week}, [])
    # rest between lessons (H09): no group studies more than k back-to-back periods
    k = p.max_consecutive_periods
    if k:
        gday: dict[tuple[str, str], dict[str, dict[str, Any]]] = defaultdict(dict)
        for e in entries:
            gday[(e["class_id"], e["day"])][e["slot_id"]] = e
        for (g, day), by_slot in sorted(gday.items()):
            checked["H09"] += 1
            # split the day's lessons into runs of back-to-back teaching periods (a break slot is not teaching)
            runs: list[list[dict[str, Any]]] = []
            prev = None
            for s in p.day_slots(day):
                e = by_slot.get(s.id)
                if e is None:
                    prev = None
                    continue
                if prev is not None and s.period == prev + 1:
                    runs[-1].append(e)
                else:
                    runs.append([e])
                prev = s.period
            for run in runs:
                if len(run) > k:
                    add("H09", f"กลุ่ม {g} เรียนติดกัน {len(run)} คาบ วัน {day} (คาบ {run[0]['period']}–{run[-1]['period']}) "
                               f"เกินที่กำหนด {k} คาบ", {"class": g, "periods": len(run), "max": k}, run, day, run[0]["period"])

    # other hard rules
    for r in p.rules:
        if not r.hard or r.kind in ("unavailable", "preferred"):
            continue
        cid = {"teacher": "H08", "class": "H09"}.get(r.target_type, "H07")
        checked[cid] += 1
        key = {"teacher": "teacher_id", "class": "class_id", "room": "room_id", "subject": "subject_id"}[r.target_type]
        mine = [e for e in entries if e[key] == r.target_id]
        if r.kind == "max_periods_per_day" and r.value and str(r.value).isdigit():
            for day, n in Counter(e["day"] for e in mine).items():
                if n > int(r.value):
                    add(cid, f"{r.target_type} {r.target_id} มี {n} คาบในวัน {day} เกิน {r.value} ({r.id})",
                        {r.target_type: r.target_id, "rule": r.id}, [e for e in mine if e["day"] == day], day)
        elif r.kind == "no_consecutive":
            by = defaultdict(set)
            for e in mine:
                by[(e["assignment_id"], e["day"])].add(e["period"])
            for (aid, day), ps in by.items():
                for q in ps:
                    if q + 1 in ps and _adjacent(p, day, q):
                        add(cid, f"{aid} เรียนติดกันคาบ {q}–{q + 1} วัน {day} ({r.id})",
                            {"assignment": aid, "rule": r.id}, [e for e in mine if e["assignment_id"] == aid and e["day"] == day], day, q)
        elif r.kind == "fixed_slot":
            for sid in r.slots:
                hit = [e for e in mine if e["slot_id"] == sid and (r.target_type != "class" or not r.value or e["subject_id"] == r.value)]
                if len(hit) != 1:
                    s = teaching.get(sid)
                    add(cid, f"{r.id}: ต้องมี {r.value or 'คาบเรียน'} ของ {r.target_id} ในคาบ {sid} แต่พบ {len(hit)} รายการ",
                        {r.target_type: r.target_id, "rule": r.id}, hit, s.day if s else None, s.period if s else None)

    # Phase 3: dynamic constraints, each re-checked by its own independent check()
    dyn_checks: list[dict[str, Any]] = []
    if p.dynamic:
        from .constraints import validate_dynamic
        dv, dyn_checks = validate_dynamic(p, entries)
        v.extend(Violation(**x) for x in dv)

    checks = []
    for cid in HARD_IDS:
        n = sum(1 for x in v if x.constraint_id == cid)
        checks.append({"constraint_id": cid, "label": HARD_LABELS[cid], "checked": checked.get(cid, 0),
                       "violations": n, "passed": n == 0})
    checks.extend(dyn_checks)
    return ValidationResult(passed=not v, checks=checks, violations=v, entry_count=len(entries))


def _adjacent(p: Problem, day: str, period: int) -> bool:
    return any(a.period == period for a, _ in p.adjacent_pairs(day))
