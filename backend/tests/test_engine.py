"""Unit tests for the scheduling engine: real CP-SAT solves, no mocks."""
import copy

import pytest

from app.engine import SolverConfig, solve
from app.engine.diagnosis import precheck, summarize
from app.engine.metrics import score_schedule, soft_penalties
from app.engine.problem import build_problem
from app.engine.schedule_validator import validate_schedule
from app.scheduling import entry_dicts

from . import scheduling_datasets as ds

CFG = SolverConfig(time_limit_seconds=10, num_workers=2, diagnosis_time_limit_seconds=10)


def solved(records, cfg=CFG):
    p = build_problem(records)
    r = solve(p, cfg)
    return p, r, entry_dicts(p, r.entries)


@pytest.fixture(scope="module")
def valid_solution():
    return solved(ds.valid())


def ids(vr):
    return {v.constraint_id for v in vr.violations}


# ------------------------------------------------------------ valid dataset
def test_valid_dataset_is_optimal_and_passes_independent_validation(valid_solution):
    p, r, entries = valid_solution
    assert r.status == "OPTIMAL"
    assert len(entries) == 10
    vr = validate_schedule(p, entries)
    assert vr.passed, vr.violations
    assert all(c["passed"] for c in vr.checks) and len(vr.checks) == 10


def test_valid_dataset_respects_specific_hard_rules(valid_solution):
    _, _, entries = valid_solution
    assert not any(e["teacher_id"] == "T3" and e["day"] == "TUE" for e in entries)       # H08
    assert not any(e["class_id"] == "B" and e["slot_id"] == "MON-1" for e in entries)    # H09
    assert all(e["room_id"] == "LAB" for e in entries if e["subject_id"] == "SCI")       # H10 type
    assert not any(e["room_id"] == "TINY" for e in entries)                              # H10 capacity
    assert not any(e["slot_id"] == "MON-4" for e in entries)                             # H07 lunch


def test_solver_penalties_match_independent_scoring(valid_solution):
    p, r, entries = valid_solution
    pen, _ = soft_penalties(p, entries, CFG.max_consecutive_theory)
    for k, v in r.solver_penalties.items():
        assert pen[k] == v, (k, pen[k], v)


# ------------------------------------------------------------ independent validator: one test per H
def mutate(entries, fn):
    es = copy.deepcopy(entries)
    fn(es)
    return es


def test_h01_teacher_collision(valid_solution):
    p, _, entries = valid_solution
    a = next(e for e in entries if e["assignment_id"] == "A-MATH")
    def f(es):
        b = next(e for e in es if e["assignment_id"] == "B-MATH")
        b.update(slot_id=a["slot_id"], day=a["day"], period=a["period"], room_id="G2")
    assert "H01" in ids(validate_schedule(p, mutate(entries, f)))


def test_h02_room_collision(valid_solution):
    p, _, entries = valid_solution
    def f(es):
        x, y = es[0], next(e for e in es if e["class_id"] != es[0]["class_id"] and e["slot_id"] != es[0]["slot_id"])
        y.update(slot_id=x["slot_id"], day=x["day"], period=x["period"], room_id=x["room_id"])
    assert "H02" in ids(validate_schedule(p, mutate(entries, f)))


def test_h03_group_collision(valid_solution):
    p, _, entries = valid_solution
    def f(es):
        a = [e for e in es if e["class_id"] == "A"]
        a[1].update(slot_id=a[0]["slot_id"], day=a[0]["day"], period=a[0]["period"])
    assert "H03" in ids(validate_schedule(p, mutate(entries, f)))


def test_h04_group_subject_eligibility(valid_solution):
    p, _, entries = valid_solution
    def f(es):
        es[0].update(subject_id="HISTORY")
    assert "H04" in ids(validate_schedule(p, mutate(entries, f)))


def test_h05_teacher_assignment(valid_solution):
    p, _, entries = valid_solution
    def f(es):
        next(e for e in es if e["subject_id"] == "MATH")["teacher_id"] = "T3"
    assert "H05" in ids(validate_schedule(p, mutate(entries, f)))


def test_h06_course_hours(valid_solution):
    p, _, entries = valid_solution
    vr = validate_schedule(p, entries[1:])
    assert "H06" in ids(vr)
    assert any(v.entities.get("scheduled") == v.entities.get("required", 0) - 1 for v in vr.violations if v.constraint_id == "H06")


def test_h07_allowed_days_and_periods(valid_solution):
    p, _, entries = valid_solution
    def f(es):
        es[0].update(slot_id="MON-4", day="MON", period=4)   # lunch
    assert "H07" in ids(validate_schedule(p, mutate(entries, f)))


def test_h08_teacher_availability(valid_solution):
    p, _, entries = valid_solution
    def f(es):
        next(e for e in es if e["teacher_id"] == "T3").update(slot_id="TUE-3", day="TUE", period=3)
    assert "H08" in ids(validate_schedule(p, mutate(entries, f)))


def test_h09_group_availability(valid_solution):
    p, _, entries = valid_solution
    def f(es):
        next(e for e in es if e["class_id"] == "B").update(slot_id="MON-1", day="MON", period=1)
    assert "H09" in ids(validate_schedule(p, mutate(entries, f)))


def test_h10_room_capacity_and_type(valid_solution):
    p, _, entries = valid_solution
    vr = validate_schedule(p, mutate(entries, lambda es: next(e for e in es if e["subject_id"] == "MATH").update(room_id="TINY")))
    assert "H10" in ids(vr)
    vr = validate_schedule(p, mutate(entries, lambda es: next(e for e in es if e["subject_id"] == "SCI").update(room_id="G1")))
    assert "H10" in ids(vr)


def test_violation_report_fields(valid_solution):
    p, _, entries = valid_solution
    vr = validate_schedule(p, mutate(entries, lambda es: es[0].update(slot_id="MON-4", day="MON", period=4))).to_dict()
    v = vr["violations"][0]
    assert {"constraint_id", "severity", "description", "entities", "day", "period", "entries"} <= v.keys()
    assert v["severity"] == "critical" and v["entries"]


# ------------------------------------------------------------ infeasible / invalid / unknown
def test_infeasible_hours_is_proven_with_certain_cause():
    p, r, _ = solved(ds.infeasible_hours())
    assert r.status == "INFEASIBLE"
    f = precheck(p)
    assert any(x["category"] == "demand_exceeds_slots" and x["certainty"] == "certain" and x["entities"]["group"] == "A" for x in f)


def test_infeasible_rule_conflict_is_proven_by_solver():
    p, r, _ = solved(ds.infeasible_rule_conflict())
    assert r.status == "INFEASIBLE"
    rules = {c["rule"] for c in r.conflict_core}
    assert {"C1", "C3"} <= rules
    d = summarize(r.status, precheck(p), r.conflict_core, r.message)
    assert d["proven_conflicts"] and all(c["certainty"] == "proven_by_solver" for c in d["proven_conflicts"])


def test_infeasible_teacher_time():
    p, r, _ = solved(ds.infeasible_teacher_time())
    assert r.status == "INFEASIBLE"
    assert any(x["category"] == "teacher_overloaded" and x["certainty"] == "certain" for x in precheck(p))


def test_infeasible_room():
    p, r, _ = solved(ds.infeasible_room())
    assert r.status == "INFEASIBLE"
    assert any(x["category"] == "rooms_insufficient" and x["certainty"] == "certain" for x in precheck(p))


@pytest.mark.parametrize("factory", [ds.empty_assignments, ds.no_teaching_slots])
def test_model_invalid(factory):
    _, r, entries = solved(factory())
    assert r.status == "MODEL_INVALID" and not entries and r.message


def test_unknown_when_time_limit_too_short():
    from tests.conftest import sample_records
    p = build_problem(sample_records())
    r = solve(p, SolverConfig(time_limit_seconds=0.01, num_workers=1))
    assert r.status == "UNKNOWN"
    d = summarize(r.status, precheck(p), r.conflict_core, r.message)
    assert "ยังไม่ได้พิสูจน์" in d["status_explanation"] and not d["proven_conflicts"]


# ------------------------------------------------------------ soft scoring S11–S20 on a hand-made schedule
def hand_schedule():
    """Class A on MON: MATH 1, (gap 2), MATH 3 -> S11 same-day theory 1, S12 gap 1, S13 T1 gap 1, S20 span 3 > target.
    SCI in LAB on TUE 1 and TUE 3 -> S16 missing block 1. ENG TUE-2 in G1 between them -> S17 changes 2."""
    p = build_problem(ds.valid())
    E = lambda a, t, s, c, r, sid: {"assignment_id": a, "teacher_id": t, "subject_id": s, "class_id": c, "room_id": r,
                                     "slot_id": sid, "day": sid[:3], "period": int(sid[-1])}
    entries = [E("A-MATH", "T1", "MATH", "A", "G1", "MON-1"), E("A-MATH", "T1", "MATH", "A", "G1", "MON-3"),
               E("A-SCI", "T2", "SCI", "A", "LAB", "TUE-1"), E("A-SCI", "T2", "SCI", "A", "LAB", "TUE-3"),
               E("A-ENG", "T3", "ENG", "A", "G1", "TUE-2")]
    return p, entries


def test_soft_penalties_known_values():
    p, entries = hand_schedule()
    pen, det = soft_penalties(p, entries, max_consecutive_theory=1)
    a_only = {k: [d for d in v if d.get("class", "A") == "A"] for k, v in det.items()}
    assert pen["S12"] == 1                                    # MON-2 gap for A
    assert any(d["teacher"] == "T1" and d["gaps"] == 1 for d in det["S13"])
    assert any(d.get("assignment") == "A-MATH" and d["same_day"] == 2 for d in det["S11"])
    assert any(d["assignment"] == "A-SCI" and d["missing_blocks"] == 1 for d in det["S16"])
    assert pen["S17"] == 2                                    # LAB -> G1 -> LAB on TUE
    assert pen["S15"] == 0                                    # no 2 theory periods in a row for A (k=1)
    assert not a_only.get("S20")                             # span 3 == target ceil(5/2)=3 -> no penalty
    # S18: MATH (30 students) in G1 (40 seats): waste 10//15 = 0, no mismatch -> 0
    assert pen["S18"] == 0
    # S14: T2 teaches 0 on MON and 2 on TUE; baseline 0 -> excess 2
    assert any(d["teacher"] == "T2" and d["excess_range"] == 2 for d in det["S14"])


def test_s20_long_day():
    d = ds.valid()
    d["teaching_assignments"] = [a for a in d["teaching_assignments"] if a["assignment_id"] == "A-MATH"]
    p = build_problem(d)
    E = lambda sid: {"assignment_id": "A-MATH", "teacher_id": "T1", "subject_id": "MATH", "class_id": "A", "room_id": "G1",
                     "slot_id": sid, "day": sid[:3], "period": int(sid[-1])}
    pen, det = soft_penalties(p, [E("MON-1"), E("MON-3")], 3)
    assert pen["S20"] == 2 and det["S20"][0]["span"] == 3 and det["S20"][0]["target"] == 1  # 2 periods/week over 2 days
    assert pen["S11"] == 3   # daily-load range 2-0 (baseline 0) = 2, plus MATH twice on MON = 1

    p, entries = hand_schedule()
    entries[4]["slot_id"], entries[4]["period"] = "TUE-2", 2
    # put ENG in the lab: mismatch +3
    entries[4]["room_id"] = "LAB"
    pen, _ = soft_penalties(p, entries, max_consecutive_theory=1)
    assert pen["S18"] == 3
    # two theory lessons back to back for A on MON (k=1 -> window of 2)
    e2 = copy.deepcopy(entries)
    e2[1].update(slot_id="MON-2", period=2)
    pen2, _ = soft_penalties(p, e2, max_consecutive_theory=1)
    assert pen2["S15"] == 1 and pen2["S12"] == 0
    # S19: add a 2nd Math-department subject for A on the same day
    d = ds.valid()
    d["subjects"].append({"subject_id": "MATH2", "name": "Math 2", "department": "Math", "periods_per_week": 1, "room_type": "general", "credits": None})
    d["teaching_assignments"].append({"assignment_id": "A-MATH2", "teacher_id": "T1", "subject_id": "MATH2", "class_id": "A", "periods_per_week": 1})
    p19 = build_problem(d)
    e19 = copy.deepcopy(entries) + [{"assignment_id": "A-MATH2", "teacher_id": "T1", "subject_id": "MATH2", "class_id": "A",
                                     "room_id": "G1", "slot_id": "MON-2", "day": "MON", "period": 2}]
    pen19, _ = soft_penalties(p19, e19, 3)
    assert pen19["S19"] == 1   # 3 Math-dept periods on MON, target ceil(3/2)=2
    # SC: soft preferred rule not met
    d["constraints"].append({"constraint_id": "P1", "constraint_type": "preferred", "target_type": "subject", "target_id": "ENG",
                             "day": "MON", "period": 2, "value": None, "priority": "soft", "note": None})
    pen_sc, _ = soft_penalties(build_problem(d), e19, 3)
    assert pen_sc["SC"] == 1


def test_scores_are_derived_from_penalties():
    p, entries = hand_schedule()
    s = score_schedule(p, entries, CFG.weights(), CFG.max_consecutive_theory, hard_passed=False)
    assert s["total_score"] == 0.0              # hard failed -> total 0
    for t in s["terms"]:
        assert t["score"] == max(0, min(100, round(100 * (1 - t["penalty"] / t["scale"]))))
    m = s["metrics"]
    assert m["practical_block_quality"] == 0.0  # 0 of 1 desired SCI block for A... and B not scheduled
    assert 0 <= m["student_gap_score"] <= 100


def test_weights_change_objective_coefficients():
    p = build_problem(ds.valid())
    r1 = solve(p, CFG)
    r2 = solve(p, CFG.model_copy(update={"weight_s12": 0}))
    assert "S12" in r1.stats["objective_coefficients"] and "S12" not in r2.stats["objective_coefficients"]
