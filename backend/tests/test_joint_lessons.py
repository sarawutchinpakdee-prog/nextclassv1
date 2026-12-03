"""Joint lessons (teaching_assignments.joint_key): groups that study a subject together get the same slots and room."""
import copy

import pytest

from app.engine import SolverConfig, solve
from app.engine.problem import build_problem
from app.engine.schedule_validator import validate_schedule
from app.scheduling import entry_dicts

CFG = SolverConfig(time_limit_seconds=10, num_workers=2, diagnosis_time_limit_seconds=10, method="thorough")
SLOTS = [{"slot_id": f"{d}-{p}", "day": d, "period": p, "start_time": f"{7 + p:02d}:00", "end_time": f"{8 + p:02d}:00",
          "slot_type": "class"} for d in ("MON", "TUE", "WED") for p in (1, 2, 3, 4)]


def records(cap=70, joint=True, t_max=12):
    ja = "J1" if joint else None
    return {
        "teachers": [{"teacher_id": "T1", "name": "T1", "department": "IT", "max_periods_per_week": t_max, "email": None},
                     {"teacher_id": "T2", "name": "T2", "department": "IT", "max_periods_per_week": 12, "email": None}],
        "subjects": [{"subject_id": "DB", "name": "DB", "department": "IT", "periods_per_week": 3, "room_type": "general", "credits": None},
                     {"subject_id": "EN", "name": "EN", "department": "EN", "periods_per_week": 2, "room_type": "general", "credits": None}],
        "rooms": [{"room_id": "R1", "name": "R1", "room_type": "general", "capacity": cap, "building": None},
                  {"room_id": "R2", "name": "R2", "room_type": "general", "capacity": 40, "building": None}],
        "classes": [{"class_id": "G1", "name": "G1", "grade_level": "1", "student_count": 30, "homeroom_teacher_id": None},
                    {"class_id": "G2", "name": "G2", "grade_level": "1", "student_count": 30, "homeroom_teacher_id": None}],
        "timeslots": copy.deepcopy(SLOTS),
        "teaching_assignments": [
            {"assignment_id": "A1", "teacher_id": "T1", "subject_id": "DB", "class_id": "G1", "periods_per_week": 3, "joint_key": ja},
            {"assignment_id": "A2", "teacher_id": "T1", "subject_id": "DB", "class_id": "G2", "periods_per_week": 3, "joint_key": ja},
            {"assignment_id": "A3", "teacher_id": "T2", "subject_id": "EN", "class_id": "G1", "periods_per_week": 2},
            {"assignment_id": "A4", "teacher_id": "T2", "subject_id": "EN", "class_id": "G2", "periods_per_week": 2}],
        "constraints": [],
    }


def run(r):
    p = build_problem(r)
    res = solve(p, CFG)
    return p, res, entry_dicts(p, res.entries) if res.entries else []


@pytest.mark.solver
def test_joint_groups_share_slots_and_room_and_pass_validation():
    p, res, e = run(records())
    assert res.status in ("OPTIMAL", "FEASIBLE")
    a1 = sorted((x["slot_id"], x["room_id"]) for x in e if x["assignment_id"] == "A1")
    a2 = sorted((x["slot_id"], x["room_id"]) for x in e if x["assignment_id"] == "A2")
    assert a1 == a2 and len(a1) == 3
    assert validate_schedule(p, e).passed


@pytest.mark.solver
def test_without_joint_key_teacher_cannot_teach_both_at_once():
    p, res, e = run(records(joint=False))
    a1 = {x["slot_id"] for x in e if x["assignment_id"] == "A1"}
    a2 = {x["slot_id"] for x in e if x["assignment_id"] == "A2"}
    assert not (a1 & a2)


@pytest.mark.solver
def test_joint_counts_once_toward_teacher_week():
    # 3 joint periods count once: a teacher limited to 3 periods/week can still teach both groups together
    p, res, e = run(records(t_max=3))
    assert res.status in ("OPTIMAL", "FEASIBLE") and validate_schedule(p, e).passed
    assert run(records(joint=False, t_max=3))[1].status == "INFEASIBLE"


@pytest.mark.solver
def test_room_must_hold_all_joint_students():
    r = records(cap=50)            # R1 holds 50, R2 holds 40; the two groups total 60 -> no room
    p = build_problem(r)
    assert p.eligible_rooms(next(a for a in p.assignments if a.id == "A1")) == []
    assert run(r)[1].status == "INFEASIBLE"


@pytest.mark.unit
def test_mismatched_members_are_not_joined():
    r = records()
    r["teaching_assignments"][1]["periods_per_week"] = 2
    p = build_problem(r)
    assert all(not a.joint for a in p.assignments)
    assert any("เรียนรวม" in i["message"] for i in p.data_issues)


@pytest.mark.solver
def test_validator_flags_a_joint_lesson_taught_apart():
    p, res, e = run(records(joint=False))              # solved apart ...
    p2 = build_problem(records())                      # ... but declared joint
    assert not validate_schedule(p2, e).passed


@pytest.mark.solver
def test_ignore_joint_capacity_lets_small_rooms_host_a_joint_lesson():
    r = records(cap=50)                      # 2 x 30 students = 60 > 50: no room holds both groups
    r["rooms"][1]["capacity"] = 50
    assert run(r)[1].status == "INFEASIBLE"
    p = build_problem(r)
    res = solve(p, SolverConfig(time_limit_seconds=10, num_workers=2, diagnosis_time_limit_seconds=10, method="thorough",
                                ignore_joint_capacity=True))
    assert res.status in ("OPTIMAL", "FEASIBLE")
    e = entry_dicts(p, res.entries)
    assert validate_schedule(p, e).passed     # each group alone (30) fits a 50 seat room


def test_auto_joint_links_same_subject_and_teacher():
    p = build_problem(records(joint=False), auto_joint=True)
    sets = p.joint_sets()
    assert len(sets) == 2 and all(len(v) == 2 for v in sets.values())
    assert not build_problem(records(joint=False)).joint_sets()
