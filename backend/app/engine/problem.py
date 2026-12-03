"""Scheduling problem definition built from the imported datasets.

Shared by the solver, the independent validator and the diagnosis. Only
*data* and *rule definitions* live here (which slots are teaching slots,
which rooms a subject may use, how constraints.csv rows translate into
slot sets); the solver and validator each enforce them separately.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

DAY_ORDER = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
PRACTICAL_ROOM_TYPES = {"science_lab", "computer_lab", "music", "art", "gym"}
FLEX_ROOM_TYPES = {"science_lab", "computer_lab", "library"}  # usable by general subjects when allowed


@dataclass(frozen=True)
class Slot:
    id: str
    day: str
    period: int
    start: str
    end: str


@dataclass(frozen=True)
class Teacher:
    id: str
    name: str
    department: str
    max_per_week: int


@dataclass(frozen=True)
class Room:
    id: str
    name: str
    type: str
    capacity: int


@dataclass(frozen=True)
class Group:
    id: str
    name: str
    students: int


@dataclass(frozen=True)
class Subject:
    id: str
    name: str
    department: str
    room_type: str

    @property
    def practical(self) -> bool:
        return self.room_type in PRACTICAL_ROOM_TYPES


@dataclass(frozen=True)
class Assignment:
    id: str
    teacher_id: str
    subject_id: str
    group_id: str
    periods: int
    # Teachers the solver may choose from (teacher_id first). Empty or one teacher = fixed teacher.
    # With 2+ the solver picks one teacher for the whole assignment together with the time slots.
    candidates: tuple[str, ...] = ()
    # "" = the whole subject as before; "theory" / "practice" = one part of a subject split at import
    # (teaching_assignments.practice_periods). The practice part needs a practical room and gets S16 blocks.
    kind: str = ""
    # Joint lesson ("เรียนรวม"): assignments of several groups with the same non-empty `joint` are taught together —
    # same slots, same room, one teacher who teaches them once. The first member is the lead (`joint_lead`); the
    # others follow it. `joint_students` = students of all member groups (room capacity); 0 = not a joint lesson.
    joint: str = ""
    joint_lead: bool = True
    joint_students: int = 0

    @property
    def flexible(self) -> bool:
        return len(self.candidates) > 1

    @property
    def teacher_options(self) -> tuple[str, ...]:
        return self.candidates if self.flexible else (self.teacher_id,)


def parse_teacher_list(value: Any) -> list[str]:
    """'T02|T03', 'T02;T03', 'T02 T03' or 'T02,T03' -> ['T02', 'T03'] (order kept, duplicates dropped)."""
    out: list[str] = []
    for part in re.split(r"[|;,\s]+", str(value or "")):
        part = part.strip()
        if part and part not in out:
            out.append(part)
    return out


@dataclass(frozen=True)
class Rule:
    """One row of constraints.csv translated into slot terms."""
    id: str
    kind: str          # unavailable | preferred | max_periods_per_day | no_consecutive | fixed_slot
    target_type: str   # teacher | class | room | subject
    target_id: str
    slots: frozenset[str]
    hard: bool
    value: str | None
    note: str | None


@dataclass
class Problem:
    slots: list[Slot]                      # teaching slots only (slot_type == class) — H07
    teachers: dict[str, Teacher]
    rooms: dict[str, Room]
    groups: dict[str, Group]
    subjects: dict[str, Subject]
    assignments: list[Assignment]
    rules: list[Rule]
    allow_general_in_special_rooms: bool = True
    fingerprint: str = ""
    data_issues: list[dict[str, Any]] = field(default_factory=list)
    dynamic: list[Any] = field(default_factory=list)   # Phase 3: compiled dynamic constraints (constraints.Compiled)
    # longest run of back-to-back periods a group may study (SolverConfig.max_consecutive_periods); 0 = no limit
    max_consecutive_periods: int = 0
    # SolverConfig.subject_blocks (the heuristic cannot build blocks and falls back to CP-SAT)
    subject_blocks: bool = False
    # SolverConfig.ignore_joint_capacity: a joint lesson only needs a room that holds one member group
    ignore_joint_capacity: bool = False
    # SolverConfig.no_student_gaps (the heuristic does not enforce it and falls back to CP-SAT)
    no_student_gaps: bool = False

    # ------------------------------------------------------------- derived
    @property
    def days(self) -> list[str]:
        present = {s.day for s in self.slots}
        return [d for d in DAY_ORDER if d in present]

    def day_slots(self, day: str) -> list[Slot]:
        return sorted((s for s in self.slots if s.day == day), key=lambda s: s.period)

    def adjacent_pairs(self, day: str) -> list[tuple[Slot, Slot]]:
        """Consecutive teaching periods (period numbers differ by 1, no break between)."""
        ds = self.day_slots(day)
        return [(a, b) for a, b in zip(ds, ds[1:]) if b.period == a.period + 1]

    def longest_run(self) -> int:
        """Most back-to-back teaching periods available on any day."""
        best = 0
        for d in self.days:
            run = 0
            prev = None
            for s in self.day_slots(d):
                run = run + 1 if prev is not None and s.period == prev + 1 else 1
                prev = s.period
                best = max(best, run)
        return best

    def session_lengths(self, a: "Assignment") -> list[int]:
        """Block sizes (subject_blocks): theory = one block, practice longer than 2 = two blocks; anything longer than the
        longest run of the day is cut into the fewest equal-ish blocks that fit."""
        lens = [a.periods]
        if a.kind == "practice" and a.periods > 2:
            lens = [a.periods // 2, a.periods - a.periods // 2]
        cap = max(1, self.longest_run())
        out: list[int] = []
        for n in lens:
            parts = -(-n // cap)
            out += [n // parts + (1 if i < n % parts else 0) for i in range(parts)]
        return out

    def runs(self, day: str, length: int) -> list[list[Slot]]:
        """All windows of `length` back-to-back teaching periods on a day."""
        ds = self.day_slots(day)
        out = []
        for i in range(len(ds) - length + 1):
            w = ds[i:i + length]
            if all(w[j + 1].period == w[j].period + 1 for j in range(length - 1)):
                out.append(w)
        return out

    def by_group(self) -> dict[str, list[Assignment]]:
        d: dict[str, list[Assignment]] = defaultdict(list)
        for a in self.assignments:
            d[a.group_id].append(a)
        return d

    def by_teacher(self) -> dict[str, list[Assignment]]:
        """Fixed-teacher assignments per teacher (flexible ones are in flexible_by_teacher)."""
        d: dict[str, list[Assignment]] = defaultdict(list)
        for a in self.assignments:
            if not a.flexible and a.joint_lead:   # a joint lesson is one lesson for its teacher
                d[a.teacher_id].append(a)
        return d

    def flexible_by_teacher(self) -> dict[str, list[Assignment]]:
        """Teacher -> flexible assignments the teacher is a candidate for."""
        d: dict[str, list[Assignment]] = defaultdict(list)
        for a in self.assignments:
            if a.flexible:
                for t in a.candidates:
                    d[t].append(a)
        return d

    def all_teachers_in_use(self) -> list[str]:
        seen = dict.fromkeys(a.teacher_id for a in self.assignments if not a.flexible)
        for a in self.assignments:
            if a.flexible:
                seen.update(dict.fromkeys(a.candidates))
        return list(seen)

    # ------------------------------------------------------------- rules
    def is_practical(self, a: Assignment) -> bool:
        """Practical lesson (S16 blocks, not counted as theory in S11/S15)."""
        if a.kind == "practice":
            return True
        if a.kind == "theory":
            return False
        s = self.subjects.get(a.subject_id)
        return bool(s and s.practical)

    def required_room_type(self, a: Assignment) -> str:
        """Room type a lesson needs: the subject's type, 'general' for a theory part,
        'practical' (any lab/workshop type) for a practice part of a general subject."""
        subj = self.subjects[a.subject_id]
        if a.kind == "theory":
            return "general"
        if a.kind == "practice":
            return subj.room_type if subj.room_type in PRACTICAL_ROOM_TYPES else "practical"
        return subj.room_type

    def students_of(self, a: Assignment) -> int:
        """Students in the room for this lesson: the group, or all groups of a joint lesson."""
        if a.joint_students and not self.ignore_joint_capacity:
            return a.joint_students
        grp = self.groups.get(a.group_id)
        return grp.students if grp else 0

    def joint_sets(self) -> dict[str, list[Assignment]]:
        """joint key -> members (lead first)."""
        d: dict[str, list[Assignment]] = defaultdict(list)
        for a in self.assignments:
            if a.joint:
                d[a.joint].append(a)
        return {k: sorted(v, key=lambda a: (not a.joint_lead, a.id)) for k, v in d.items()}

    def has_practical_room(self, a: Assignment) -> bool:
        need = self.students_of(a)
        return any(r.type in PRACTICAL_ROOM_TYPES and r.capacity >= need for r in self.rooms.values())

    def room_type_ok(self, a: Assignment, room: Room, allow_general: bool | None = None) -> bool:
        allow = self.allow_general_in_special_rooms if allow_general is None else allow_general
        req = self.required_room_type(a)
        if req == "practical":
            # no practical room in the data at all -> any room (reported once in data_issues)
            return room.type in PRACTICAL_ROOM_TYPES or not self.has_practical_room(a)
        if room.type == req:
            return True
        return req == "general" and allow and room.type in FLEX_ROOM_TYPES

    def room_allowed(self, a: Assignment, room: Room) -> tuple[bool, str | None]:
        """H10 rule: room type must fit the subject and capacity must fit the group."""
        subj = self.subjects[a.subject_id]
        grp = self.groups[a.group_id]
        need = self.students_of(a)
        if room.capacity < need:
            who = f"{grp.name} (เรียนรวม)" if a.joint_students and not self.ignore_joint_capacity else grp.name
            return False, f"ห้อง {room.id} จุ {room.capacity} คน แต่ {who} มี {need} คน"
        if self.room_type_ok(a, room):
            return True, None
        req = self.required_room_type(a)
        what = "ห้องปฏิบัติ" if req == "practical" else f"ห้องประเภท {req}"
        part = " (คาบปฏิบัติ)" if a.kind == "practice" else " (คาบทฤษฎี)" if a.kind == "theory" else ""
        return False, f"วิชา {subj.id}{part} ต้องใช้{what} แต่ห้อง {room.id} เป็น {room.type}"

    def eligible_rooms(self, a: Assignment) -> list[Room]:
        return [r for r in self.rooms.values() if self.room_allowed(a, r)[0]]

    def room_cost(self, a: Assignment, room: Room) -> int:
        """S18 cost of putting assignment a in room (0 = ideal)."""
        req = self.required_room_type(a)
        ok = room.type in PRACTICAL_ROOM_TYPES if req == "practical" else room.type == req
        mismatch = 0 if ok else 3
        waste = min(3, max(0, room.capacity - self.students_of(a)) // 15)
        return mismatch + waste

    ROOM_COST_MAX = 6

    def hard_rules(self, kind: str) -> list[Rule]:
        return [r for r in self.rules if r.kind == kind and r.hard]

    def soft_rules(self) -> list[Rule]:
        return [r for r in self.rules if not r.hard]

    def blocked(self, target_type: str, target_id: str) -> dict[str, str]:
        """Hard-unavailable slot -> rule id for a target."""
        out: dict[str, str] = {}
        for r in self.hard_rules("unavailable"):
            if r.target_type == target_type and r.target_id == target_id:
                for s in r.slots:
                    out.setdefault(s, r.id)
        return out

    def assignments_of_target(self, target_type: str, target_id: str) -> list[Assignment]:
        if target_type == "teacher":   # flexible assignments are handled separately (teacher not known yet)
            return [a for a in self.assignments if a.teacher_id == target_id and not a.flexible and a.joint_lead]
        if target_type == "class":
            return [a for a in self.assignments if a.group_id == target_id]
        if target_type == "subject":
            return [a for a in self.assignments if a.subject_id == target_id]
        return []

    def related_groups(self) -> dict[tuple[str, str], list[Assignment]]:
        """S19: per (group, department) when the group has 2+ subjects of that department."""
        d: dict[tuple[str, str], list[Assignment]] = defaultdict(list)
        for a in self.assignments:
            d[(a.group_id, self.subjects[a.subject_id].department)].append(a)
        return {k: v for k, v in d.items() if len(v) >= 2}

    # ------------------------------------------------------------- scales
    def penalty_scales(self, max_consecutive_theory: int) -> dict[str, int]:
        """Denominator per soft term: the size of the 'opportunity' for that penalty.

        Each term's objective coefficient is weight * 1000 / scale, and its
        score is 100 * (1 - penalty / scale). This keeps a term with many
        small units (e.g. S18) from swamping a term with few (e.g. S16).
        """
        n_days = max(1, len(self.days))
        per_day = max((len(self.day_slots(d)) for d in self.days), default=0)
        lessons = sum(a.periods for a in self.assignments)
        theory = [a for a in self.assignments if not self.is_practical(a)]
        practical_blocks = sum(a.periods // 2 for a in self.assignments
                               if self.is_practical(a) and a.periods >= 2)
        windows = sum(len(self.runs(d, max_consecutive_theory + 1)) for d in self.days) * len(self.groups)
        related = sum(a.periods for v in self.related_groups().values() for a in v)
        soft_c = 0
        for r in self.soft_rules():
            soft_c += max(1, sum(a.periods for a in self.assignments_of_target(r.target_type, r.target_id)))
        return {
            "S11": max(1, len(self.groups) * n_days + sum(a.periods for a in theory)),
            "S12": max(1, lessons),
            "S13": max(1, lessons),
            "S14": max(1, lessons),
            "S15": max(1, windows),
            "S16": max(1, practical_blocks),
            "S17": max(1, lessons),
            "S18": max(1, lessons * self.ROOM_COST_MAX),
            "S19": max(1, related),
            "S20": max(1, len(self.groups) * n_days * per_day),
            "SC": max(1, soft_c),
        }

    def daily_target(self, load: int) -> int:
        return math.ceil(load / max(1, len(self.days)))

    def range_baseline(self, load: int) -> int:
        """Smallest possible max-min daily load for `load` periods over the week."""
        return 0 if load % max(1, len(self.days)) == 0 else 1


# ----------------------------------------------------------------- builder
def build_problem(records: dict[str, list[dict[str, Any]]], allow_general_in_special_rooms: bool = True,
                  dynamic: list[Any] | None = None, auto_joint: bool = False) -> Problem:
    """Create a Problem from plain dataset rows (as stored in the database).

    `dynamic` (Phase 3): constraint instances (dicts / ConstraintInstance) validated through the
    constraint registry. Raises constraints.ConstraintError if any instance is invalid.
    """
    all_slots = records.get("timeslots", [])
    teach = [s for s in all_slots if (s.get("slot_type") or "class") == "class"]
    slots = sorted((Slot(s["slot_id"], s["day"], int(s["period"]), s["start_time"], s["end_time"]) for s in teach),
                   key=lambda s: (DAY_ORDER.index(s.day) if s.day in DAY_ORDER else 9, s.period))
    teachers = {t["teacher_id"]: Teacher(t["teacher_id"], t["name"], t["department"], int(t["max_periods_per_week"]))
                for t in records.get("teachers", [])}
    rooms = {r["room_id"]: Room(r["room_id"], r["name"], r["room_type"], int(r["capacity"])) for r in records.get("rooms", [])}
    groups = {c["class_id"]: Group(c["class_id"], c["name"], int(c["student_count"])) for c in records.get("classes", [])}
    subjects = {s["subject_id"]: Subject(s["subject_id"], s["name"], s["department"], s["room_type"])
                for s in records.get("subjects", [])}
    issues: list[dict[str, Any]] = []
    assignments = []
    all_ids = {x["assignment_id"] for x in records.get("teaching_assignments", [])}
    for a in records.get("teaching_assignments", []):
        cands = [a["teacher_id"]] + [t for t in parse_teacher_list(a.get("alt_teacher_ids")) if t != a["teacher_id"]]
        unknown = [t for t in cands[1:] if t not in teachers]
        if unknown:
            issues.append({"rule": a["assignment_id"], "message": f"{a['assignment_id']}: ไม่พบครู {', '.join(unknown)} ในรายชื่อครู จึงไม่ใช้เป็นตัวเลือก"})
            cands = [t for t in cands if t == a["teacher_id"] or t in teachers]
        base = Assignment(a["assignment_id"], a["teacher_id"], a["subject_id"], a["class_id"], int(a["periods_per_week"]),
                          tuple(cands) if len(cands) > 1 else (), joint=str(a.get("joint_key") or "").strip())
        assignments.extend(_split_practice(base, a.get("practice_periods"), all_ids))
    if auto_joint:
        _auto_joint(assignments)
    _link_joint(assignments, groups, issues)
    slot_ids = {s.id for s in slots}
    rules: list[Rule] = []
    for c in records.get("constraints", []):
        day, period = c.get("day"), c.get("period")
        if day and period:
            ids = {s.id for s in slots if s.day == day and s.period == int(period)}
        elif day:
            ids = {s.id for s in slots if s.day == day}
        else:
            ids = set()
        if day and not ids:
            issues.append({"rule": c["constraint_id"], "message": f"{c['constraint_id']}: ไม่มีคาบเรียน {day} คาบ {period or '-'} จึงไม่มีผล"})
        rules.append(Rule(c["constraint_id"], c["constraint_type"], c["target_type"], c["target_id"],
                          frozenset(ids & slot_ids), (c.get("priority") or "hard") == "hard", c.get("value"), c.get("note")))
    p = Problem(slots, teachers, rooms, groups, subjects, assignments, rules, allow_general_in_special_rooms)
    p.fingerprint = fingerprint(records)
    for a in assignments:
        if a.kind == "practice" and a.subject_id in subjects and a.group_id in groups and not p.has_practical_room(a) \
                and p.required_room_type(a) == "practical":
            issues.append({"rule": a.id, "message": f"{a.id}: วิชา {a.subject_id} มีคาบปฏิบัติ {a.periods} คาบ แต่ยังไม่มีห้องปฏิบัติ "
                                                     "(ห้องประเภท lab/workshop) ที่จุกลุ่มได้ — จัดในห้องทั่วไปไปก่อน "
                                                     "ตั้งประเภทห้องในข้อมูลห้องเพื่อให้ได้ห้องปฏิบัติ"})
    p.data_issues = issues
    if dynamic:
        from .constraints import attach
        attach(p, dynamic)
    _lock_restricted_teachers(p)
    return p


def _auto_joint(assignments: list[Assignment]) -> None:
    """Same subject + same teacher + same hours in several groups -> taught together (auto joint lessons), like a real
    timetable where one teacher teaches the same subject to classes 1 and 2 in one go. Explicit joint_key wins."""
    by: dict[tuple, list[int]] = defaultdict(list)
    for i, a in enumerate(assignments):
        if not a.joint and not a.flexible:
            by[(a.subject_id, a.teacher_id, a.periods, a.kind)].append(i)
    for (sub, tea, _per, _kind), idx in by.items():
        if len(idx) >= 2 and len({assignments[i].group_id for i in idx}) == len(idx):
            for i in idx:
                assignments[i] = dataclasses.replace(assignments[i], joint=f"auto-{sub}-{tea}")


def _link_joint(assignments: list[Assignment], groups: dict[str, Group], issues: list[dict[str, Any]]) -> None:
    """teaching_assignments.joint_key -> joint lessons. Members must be the same subject, teacher and hours of different
    groups (and not a flexible teacher); a set that does not fit is reported and taught separately."""
    sets: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i, a in enumerate(assignments):
        if a.joint:
            sets[(a.joint, a.kind)].append(i)
    for (key, kind), idx in sets.items():
        members = [assignments[i] for i in idx]
        why = None
        if len(members) < 2:
            why = "มีวิชาเดียวในชุดนี้"
        elif len({m.group_id for m in members}) < len(members):
            why = "มีกลุ่มเรียนซ้ำในชุดเดียวกัน"
        elif any(m.group_id not in groups for m in members):
            why = "มีกลุ่มเรียนที่ไม่อยู่ในข้อมูล"
        elif len({(m.subject_id, m.teacher_id, m.periods) for m in members}) > 1:
            why = "วิชา/ครู/จำนวนคาบของแต่ละกลุ่มไม่ตรงกัน"
        elif any(m.flexible for m in members):
            why = "วิชาที่ให้ระบบเลือกครูเองเรียนรวมไม่ได้"
        if why:
            issues.append({"rule": key, "message": f"เรียนรวม {key}: {why} — จัดแยกกลุ่มเหมือนเดิม"})
            for i in idx:
                assignments[i] = dataclasses.replace(assignments[i], joint="")
            continue
        total = sum(groups[m.group_id].students for m in members)
        jk = f"{key}:{kind}" if kind else key
        for n, i in enumerate(sorted(idx, key=lambda i: assignments[i].id)):
            assignments[i] = dataclasses.replace(assignments[i], joint=jk, joint_lead=(n == 0), joint_students=total)


PRACTICE_SUFFIX = "-P"


def _split_practice(a: Assignment, practice: Any, taken: set[str]) -> list[Assignment]:
    """teaching_assignments.practice_periods -> one theory part (same id) + one practice part (id + '-P').
    Blank/0 = the whole subject as before. practice >= periods = the whole assignment is practice."""
    try:
        n = int(float(practice)) if practice not in (None, "") else 0
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        return [a]
    if n >= a.periods:
        return [dataclasses.replace(a, kind="practice")]
    pid = a.id + PRACTICE_SUFFIX
    while pid in taken:
        pid += "P"
    return [dataclasses.replace(a, periods=a.periods - n, kind="theory"),
            dataclasses.replace(a, id=pid, periods=n, kind="practice")]


def _lock_restricted_teachers(p: Problem) -> None:
    """A flexible assignment goes back to its main teacher when a rule other than 'unavailable' (constraints.csv)
    or any dynamic constraint names one of its candidate teachers, or when a transform changed its teacher.
    Those rules are written for a known teacher, so the result stays exactly as before for them."""
    if not any(a.flexible for a in p.assignments):
        return
    named: set[str] = {r.target_id for r in p.rules if r.target_type == "teacher" and r.kind != "unavailable"}
    for c in p.dynamic or []:
        params = getattr(c, "params", None)
        dump = params.model_dump() if hasattr(params, "model_dump") else {}
        for v in dump.values():
            if isinstance(v, str):
                named.add(v)
            elif isinstance(v, (list, tuple)):
                named.update(x for x in v if isinstance(x, str))
    out = []
    for a in p.assignments:
        if a.flexible and (a.teacher_id not in a.candidates or named & set(a.candidates)):
            why = "มีเงื่อนไขที่ระบุครูในรายชื่อตัวเลือก" if a.teacher_id in a.candidates else "มีเงื่อนไขบังคับครูผู้สอน"
            p.data_issues.append({"rule": a.id, "message": f"{a.id}: {why} — ใช้ครู {a.teacher_id} ตามเดิม ไม่ให้ระบบเลือกครูเอง"})
            a = dataclasses.replace(a, candidates=())
        out.append(a)
    p.assignments = out


def fingerprint(records: dict[str, list[dict[str, Any]]]) -> str:
    blob = json.dumps({k: sorted(json.dumps(r, sort_keys=True, default=str) for r in v) for k, v in sorted(records.items())},
                      sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]
