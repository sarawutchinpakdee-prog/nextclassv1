"""Theory / practice split (teaching_assignments.practice_periods): the practice part gets a practical room and S16 blocks."""
import copy

import pytest

from app.dataset_adapter import adapt
from app.engine import SolverConfig, solve
from app.engine.metrics import soft_penalties
from app.engine.problem import build_problem
from app.engine.schedule_validator import validate_schedule
from app.scheduling import entry_dicts

CFG = SolverConfig(time_limit_seconds=10, num_workers=2, diagnosis_time_limit_seconds=10)

SLOTS = [{"slot_id": f"{d}-{p}", "day": d, "period": p, "start_time": f"{7 + p:02d}:00", "end_time": f"{8 + p:02d}:00",
          "slot_type": "class"} for d in ("MON", "TUE", "WED") for p in (1, 2, 3, 4)]


def records():
    return {
        "teachers": [{"teacher_id": "T1", "name": "Teacher 1", "department": "IT", "max_periods_per_week": 12, "email": None}],
        "subjects": [{"subject_id": "OS", "name": "Operating systems", "department": "IT", "periods_per_week": 5,
                      "room_type": "general", "credits": None}],
        "rooms": [{"room_id": "G1", "name": "General", "room_type": "general", "capacity": 40, "building": None},
                  {"room_id": "LAB", "name": "Computer lab", "room_type": "computer_lab", "capacity": 40, "building": None}],
        "classes": [{"class_id": "G", "name": "Group", "grade_level": "1", "student_count": 30, "homeroom_teacher_id": None}],
        "timeslots": copy.deepcopy(SLOTS),
        "teaching_assignments": [{"assignment_id": "A1", "teacher_id": "T1", "subject_id": "OS", "class_id": "G",
                                  "periods_per_week": 5, "practice_periods": 4}],
        "constraints": [],
    }


@pytest.mark.unit
def test_assignment_is_split_into_theory_and_practice_parts():
    p = build_problem(records())
    parts = {a.id: (a.kind, a.periods) for a in p.assignments}
    assert parts == {"A1": ("theory", 1), "A1-P": ("practice", 4)}
    th, pr = p.assignments
    assert not p.is_practical(th) and p.is_practical(pr)
    assert [r.id for r in p.eligible_rooms(pr)] == ["LAB"]                 # practice -> practical room only
    assert {r.id for r in p.eligible_rooms(th)} == {"G1", "LAB"}           # theory -> general (labs allowed as flex)
    assert p.room_cost(th, p.rooms["G1"]) < p.room_cost(th, p.rooms["LAB"])


@pytest.mark.unit
def test_no_split_when_practice_periods_blank_or_zero():
    for v in (None, "", 0):
        r = records()
        r["teaching_assignments"][0]["practice_periods"] = v
        p = build_problem(r)
        assert [(a.id, a.kind, a.periods) for a in p.assignments] == [("A1", "", 5)]
    r = records()
    r["teaching_assignments"][0]["practice_periods"] = 5                    # everything is practice
    assert [(a.id, a.kind) for a in build_problem(r).assignments] == [("A1", "practice")]


@pytest.mark.solver
def test_practice_part_gets_lab_and_consecutive_blocks():
    p = build_problem(records())
    r = solve(p, CFG)
    entries = entry_dicts(p, r.entries)
    assert r.status in ("OPTIMAL", "FEASIBLE")
    assert validate_schedule(p, entries).passed
    prac = [e for e in entries if e["assignment_id"] == "A1-P"]
    assert len(prac) == 4 and all(e["room_id"] == "LAB" for e in prac)
    pen, _ = soft_penalties(p, entries, CFG.max_consecutive_theory)
    assert pen["S16"] == 0                                                   # 2 blocks of 2 back-to-back periods
    assert all(e["subject_id"] == "OS" for e in entries) and len(entries) == 5


@pytest.mark.unit
def test_validator_rejects_practice_in_general_room_when_a_lab_exists():
    p = build_problem(records())
    r = solve(p, CFG)
    entries = entry_dicts(p, r.entries)
    bad = [dict(e, room_id="G1") if e["assignment_id"] == "A1-P" else e for e in entries]
    assert "H10" in {v.constraint_id for v in validate_schedule(p, bad).violations}


@pytest.mark.solver
def test_without_any_lab_practice_falls_back_to_general_rooms_with_a_notice():
    rec = records()
    rec["rooms"] = [rec["rooms"][0]]
    p = build_problem(rec)
    assert any("ยังไม่มีห้องปฏิบัติ" in i["message"] for i in p.data_issues)
    r = solve(p, CFG)
    entries = entry_dicts(p, r.entries)
    assert r.status in ("OPTIMAL", "FEASIBLE") and validate_schedule(p, entries).passed


@pytest.mark.unit
def test_adapter_writes_practice_periods_and_room_types():
    files = [
        ("subject.csv", "subject_id,subject_name,theory,practice,credit\nS1,วิชา 1,1,4,3\nS2,วิชา 2,2,0,2\n".encode()),
        ("room.csv", b"room_id,room_name,room_type\nR1,Lab,computer_lab\nR2,Room,\n"),
        ("teach.csv", b"teacher_id,subject_id\nT1,S1\nT1,S2\n"),
        ("register.csv", b"group_id,subject_id\nG1,S1\nG1,S2\n"),
    ]
    out = adapt(files)
    f = dict(out.files)
    ta = f["teaching_assignments.csv"].decode("utf-8-sig").splitlines()
    assert ta[0].endswith("practice_periods") and ta[1].endswith(",4") and ta[2].endswith(",")
    rooms = f["rooms.csv"].decode("utf-8-sig").splitlines()
    assert ",computer_lab," in rooms[1] and ",general," in rooms[2]
    assert any(n.code == "adapter_practice_split" for n in out.notes)
