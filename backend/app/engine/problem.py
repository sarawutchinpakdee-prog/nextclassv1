"""Scheduling problem definition built from the imported datasets.

Shared by the solver, the independent validator and the diagnosis. Only
*data* and *rule definitions* live here (which slots are teaching slots,
which rooms a subject may use, how constraints.csv rows translate into
slot sets); the solver and validator each enforce them separately.
"""
from __future__ import annotations

import hashlib
import json
import math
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
        d: dict[str, list[Assignment]] = defaultdict(list)
        for a in self.assignments:
            d[a.teacher_id].append(a)
        return d

    # ------------------------------------------------------------- rules
    def room_allowed(self, a: Assignment, room: Room) -> tuple[bool, str | None]:
        """H10 rule: room type must fit the subject and capacity must fit the group."""
        subj = self.subjects[a.subject_id]
        grp = self.groups[a.group_id]
        if room.capacity < grp.students:
            return False, f"ห้อง {room.id} จุ {room.capacity} คน แต่ {grp.name} มี {grp.students} คน"
        if room.type == subj.room_type:
            return True, None
        if subj.room_type == "general" and self.allow_general_in_special_rooms and room.type in FLEX_ROOM_TYPES:
            return True, None
        return False, f"วิชา {subj.id} ต้องใช้ห้องประเภท {subj.room_type} แต่ห้อง {room.id} เป็น {room.type}"

    def eligible_rooms(self, a: Assignment) -> list[Room]:
        return [r for r in self.rooms.values() if self.room_allowed(a, r)[0]]

    def room_cost(self, a: Assignment, room: Room) -> int:
        """S18 cost of putting assignment a in room (0 = ideal)."""
        subj = self.subjects[a.subject_id]
        grp = self.groups[a.group_id]
        mismatch = 3 if room.type != subj.room_type else 0
        waste = min(3, max(0, room.capacity - grp.students) // 15)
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
        if target_type == "teacher":
            return [a for a in self.assignments if a.teacher_id == target_id]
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
        theory = [a for a in self.assignments if not self.subjects[a.subject_id].practical]
        practical_blocks = sum(a.periods // 2 for a in self.assignments
                               if self.subjects[a.subject_id].practical and a.periods >= 2)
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
                  dynamic: list[Any] | None = None) -> Problem:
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
    assignments = [Assignment(a["assignment_id"], a["teacher_id"], a["subject_id"], a["class_id"], int(a["periods_per_week"]))
                   for a in records.get("teaching_assignments", [])]
    issues: list[dict[str, Any]] = []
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
    p.data_issues = issues
    if dynamic:
        from .constraints import attach
        attach(p, dynamic)
    return p


def fingerprint(records: dict[str, list[dict[str, Any]]]) -> str:
    blob = json.dumps({k: sorted(json.dumps(r, sort_keys=True, default=str) for r in v) for k, v in sorted(records.items())},
                      sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]
