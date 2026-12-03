"""The solver chooses the teacher when an assignment lists several candidate teachers (alt_teacher_ids)."""
import copy

import pytest

from app.dataset_adapter import adapt
from app.engine import SolverConfig, solve
from app.engine.diagnosis import precheck
from app.engine.problem import build_problem, parse_teacher_list
from app.engine.schedule_validator import validate_schedule
from app.scheduling import entry_dicts

from . import scheduling_datasets as ds

CFG = SolverConfig(time_limit_seconds=10, num_workers=2, diagnosis_time_limit_seconds=10)


def run(records, cfg=CFG, dynamic=None):
    p = build_problem(records, dynamic=dynamic)
    r = solve(p, cfg)
    return p, r, entry_dicts(p, r.entries)


def flexible_records():
    """Two English teachers. T3 is away all Tuesday; T4 is free. A-ENG/B-ENG may be taught by either."""
    rec = copy.deepcopy(ds.BASE)
    rec["teachers"].append({"teacher_id": "T4", "name": "Teacher Eng 2", "department": "English",
                            "max_periods_per_week": 6, "email": None})
    for a in rec["teaching_assignments"]:
        if a["subject_id"] == "ENG":
            a["alt_teacher_ids"] = "T4"
    return rec


@pytest.mark.unit
def test_parse_teacher_list():
    assert parse_teacher_list("T2|T3") == ["T2", "T3"]
    assert parse_teacher_list(" T2; T3 ,T2 ") == ["T2", "T3"]
    assert parse_teacher_list(None) == [] and parse_teacher_list("") == []


@pytest.mark.unit
def test_problem_reads_candidates_and_keeps_fixed_assignments_unchanged():
    p = build_problem(flexible_records())
    eng = [a for a in p.assignments if a.subject_id == "ENG"]
    assert all(a.flexible and a.candidates == ("T3", "T4") for a in eng)
    assert all(not a.flexible and a.teacher_options == (a.teacher_id,) for a in p.assignments if a.subject_id != "ENG")
    # old datasets (no alt_teacher_ids column) behave exactly as before
    assert not any(a.flexible for a in build_problem(ds.valid()).assignments)


@pytest.mark.solver
def test_solver_picks_a_candidate_teacher_without_collisions_and_validator_passes():
    p, r, entries = run(flexible_records())
    assert r.status in ("OPTIMAL", "FEASIBLE")
    vr = validate_schedule(p, entries)
    assert vr.passed, vr.violations
    eng = [e for e in entries if e["subject_id"] == "ENG"]
    assert eng and all(e["teacher_id"] in ("T3", "T4") for e in eng)
    assert not any(e["teacher_id"] == "T3" and e["day"] == "TUE" for e in entries)   # T3 still away on Tuesday
    assert set(r.stats["chosen_teachers"]) == {"A-ENG", "B-ENG"}


@pytest.mark.solver
def test_load_balance_spreads_flexible_lessons_over_teachers():
    # 4 groups need 1 ENG period each; T3 and T4 can both teach. Balance -> 2 each.
    rec = flexible_records()
    rec["classes"] += [{"class_id": c, "name": f"Class {c}", "grade_level": "1", "student_count": 30, "homeroom_teacher_id": None}
                       for c in ("C", "D")]
    rec["teaching_assignments"] += [{"assignment_id": f"{c}-ENG", "teacher_id": "T3", "subject_id": "ENG", "class_id": c,
                                     "periods_per_week": 1, "alt_teacher_ids": "T4"} for c in ("C", "D")]
    rec["constraints"] = []
    p, r, entries = run(rec)
    assert validate_schedule(p, entries).passed
    load = {t: sum(1 for e in entries if e["teacher_id"] == t and e["subject_id"] == "ENG") for t in ("T3", "T4")}
    assert load == {"T3": 2, "T4": 2}, load


@pytest.mark.solver
def test_teacher_unavailability_forces_the_other_candidate():
    # ENG for group A must be on Tuesday (A blocked on all MON slots); T3 is away on Tuesday -> T4 must teach it.
    rec = flexible_records()
    rec["constraints"].append({"constraint_id": "C3", "constraint_type": "unavailable", "target_type": "class", "target_id": "A",
                               "day": "MON", "period": None, "value": None, "priority": "hard", "note": None})
    rec["teaching_assignments"] = [a for a in rec["teaching_assignments"] if a["class_id"] == "B" or a["subject_id"] == "ENG"]
    p, r, entries = run(rec)
    assert r.status in ("OPTIMAL", "FEASIBLE")
    assert {e["teacher_id"] for e in entries if e["assignment_id"] == "A-ENG"} == {"T4"}
    assert validate_schedule(p, entries).passed


@pytest.mark.solver
def test_weekly_limit_applies_to_the_chosen_teacher():
    rec = flexible_records()
    rec["teachers"][3]["max_periods_per_week"] = 0          # T4 cannot take anything
    p, r, entries = run(rec)
    assert all(e["teacher_id"] == "T3" for e in entries if e["subject_id"] == "ENG")


@pytest.mark.unit
def test_validator_rejects_non_candidate_and_mixed_teachers():
    p, r, entries = run(flexible_records())
    eng = [e for e in entries if e["assignment_id"] == "A-ENG"]
    bad = [dict(e, teacher_id="T1") if e is eng[0] else e for e in entries]
    assert "H05" in {v.constraint_id for v in validate_schedule(p, bad).violations}


@pytest.mark.unit
def test_dynamic_constraint_naming_a_candidate_locks_the_main_teacher():
    dyn = [{"id": "D1", "type": "teacher_unavailable", "params": {"teacher_id": "T4", "days": ["MON"]}, "hard": True}]
    p = build_problem(flexible_records(), dynamic=dyn)
    assert not any(a.flexible for a in p.assignments)
    assert any("ใช้ครู T3 ตามเดิม" in i["message"] for i in p.data_issues)


@pytest.mark.unit
def test_precheck_does_not_count_flexible_lessons_against_the_main_teacher():
    rec = flexible_records()
    rec["teachers"][2]["max_periods_per_week"] = 0          # T3 could not take the ENG lessons, T4 can
    p = build_problem(rec)
    assert not [f for f in precheck(p) if f.get("category") == "teacher_overloaded" and f.get("severity") == "certain"]


@pytest.mark.unit
def test_adapter_writes_candidate_teachers():
    files = [
        ("teach.csv", b"teacher_id,subject_id\nT1,S1\nT2,S1\n"),
        ("register.csv", b"group_id,subject_id\nG1,S1\n"),
    ]
    out = adapt(files)
    ta = dict(out.files)["teaching_assignments.csv"].decode("utf-8-sig").splitlines()
    assert "alt_teacher_ids" in ta[0] and ",T2," in ta[1] + ","
    assert any(n.code == "adapter_many_teachers" and n.severity == "info" for n in out.notes)
