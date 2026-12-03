"""Phase 3 — constraint registry, parameters, dynamic constraints. Solves use the REAL CP-SAT solver; no mocks."""
import copy

import pytest

from app.engine import SolverConfig, solve
from app.engine.constraints import REGISTRY, ConstraintError, ConstraintInstance, compile_set, detect_conflicts, get_type, registry_overview
from app.engine.constraints.base import ConstraintType, Params, SolverAdapter, register
from app.engine.metrics import score_schedule
from app.engine.problem import build_problem
from app.engine.schedule_validator import validate_schedule
from app.scheduling import entry_dicts

from . import scheduling_datasets as ds

CFG = SolverConfig(time_limit_seconds=10, num_workers=2, diagnosis_time_limit_seconds=10)


def run(dynamic, records=None):
    p = build_problem(records or ds.valid(), dynamic=dynamic)
    r = solve(p, CFG)
    e = entry_dicts(p, r.entries)
    vr = validate_schedule(p, e) if e else None
    return p, r, e, vr


def C(ctype, params, **kw):
    return {"type": ctype, "params": params, **kw}


# ------------------------------------------------------------------ registry (unit)
@pytest.mark.unit
def test_registry_has_all_required_types_with_metadata():
    need = {"teacher_unavailable", "group_unavailable", "room_unavailable", "subject_time_restriction", "room_restriction",
            "teacher_assignment_restriction", "practical_consecutive", "theory_before_practical", "max_practical_per_day",
            "allowed_day_restriction", "allowed_period_restriction"}
    assert need <= set(REGISTRY)
    for t in REGISTRY.values():
        m = t.meta()
        assert m["type"] and m["name"] and m["description"] and m["category"] in ("time", "room", "subject", "teacher")
        assert isinstance(m["parameters"], dict) and m["parameters"]
        assert callable(t.post) and callable(t.check) and callable(t.validate)  # solver impl + independent validation
        assert isinstance(t.supports_soft, bool)


@pytest.mark.unit
def test_registry_overview_lists_hard_soft_and_dynamic():
    o = registry_overview()
    assert [h["id"] for h in o["hard"]] == [f"H{i:02d}" for i in range(1, 11)]
    assert {s["id"] for s in o["soft"]} >= {"S11", "S20", "SC"} and all("weight" in s for s in o["soft"])
    assert len(o["dynamic_types"]) >= 11


@pytest.mark.unit
def test_new_constraint_type_can_be_added_without_touching_core():
    """A brand-new type defined in a test module is picked up by compile/solve/validate with zero core changes."""
    from app.engine.constraints.base import Check

    @register
    class NoMondayForSubject(ConstraintType):
        type = "test_no_monday_subject"
        name = "test"
        description = "test only"
        category = "subject"

        class Params(Params):
            subject_id: str

        def validate(self, params, p):
            return [] if params.subject_id in p.subjects else ["no subject"]

        def post(self, params, ad: SolverAdapter):
            for a in ad.p.assignments:
                if a.subject_id == params.subject_id:
                    ad.forbid(ad.xs(a, [s.id for s in ad.p.slots if s.day == "MON"]))

        def check(self, params, p, entries):
            return [Check("monday", {}, [e], e["day"], e["period"]) for e in entries
                    if e["subject_id"] == params.subject_id and e["day"] == "MON"]

    try:
        recs = ds.valid()
        recs["constraints"] = []            # T3 is no longer away on Tuesday
        p, r, e, vr = run([C("test_no_monday_subject", {"subject_id": "ENG"})], recs)
        assert r.status == "OPTIMAL" and vr.passed
        assert not any(x["subject_id"] == "ENG" and x["day"] == "MON" for x in e)
        assert any(c["type"] == "test_no_monday_subject" for c in vr.checks if c.get("dynamic"))
    finally:
        REGISTRY.pop("test_no_monday_subject")


# ------------------------------------------------------------------ parameters / unsupported (unit)
@pytest.mark.unit
def test_unsupported_constraint_is_reported_clearly():
    p = build_problem(ds.valid())
    _, errs = compile_set([C("make_everyone_happy", {})], p)
    assert errs[0]["code"] == "unsupported_constraint" and "make_everyone_happy" in errs[0]["message"]


@pytest.mark.unit
@pytest.mark.parametrize("ctype,params,fragment", [
    ("teacher_unavailable", {"teacher_id": "T1", "days": ["FUNDAY"]}, "ไม่รู้จักวัน"),
    ("teacher_unavailable", {"teacher_id": "T1", "bogus": 1}, "bogus"),
    ("teacher_unavailable", {}, "teacher_id"),
    ("teacher_unavailable", {"teacher_id": "T1", "time_from": "09:00"}, "คู่กัน"),
    ("teacher_unavailable", {"teacher_id": "T1", "days": ["WED"]}, "ไม่มีวัน WED"),            # entity: day not in dataset
    ("teacher_unavailable", {"teacher_id": "T1", "periods": [9]}, "ไม่มีคาบเรียนที่ 9"),     # entity: period not in dataset
    ("teacher_unavailable", {"teacher_id": "T99", "days": ["MON"]}, "ไม่พบครู 'T99'"),
    ("group_unavailable", {"group_id": "Z", "days": ["MON"]}, "ไม่พบกลุ่ม"),
    ("room_unavailable", {"room_id": "NOPE"}, "ไม่พบห้อง"),
    ("subject_time_restriction", {"subject_ids": ["NOPE"], "window": "morning"}, "ไม่พบวิชา"),
    ("subject_time_restriction", {"subject_ids": ["SCI"]}, "อย่างน้อยหนึ่งเงื่อนไข"),
    ("teacher_assignment_restriction", {"group_id": "A", "subject_id": "MATH", "teacher_id": "NOPE"}, "ไม่พบครู"),
    ("allowed_day_restriction", {"target": "teacher", "forbidden_days": ["MON"]}, "target_id"),
    ("practical_consecutive", {"block_size": 1}, "block_size"),
    ("room_restriction", {"subject_ids": ["SCI"]}, "allowed_rooms"),
])
def test_parameter_and_entity_validation(ctype, params, fragment):
    p = build_problem(ds.valid())
    comp, errs = compile_set([C(ctype, params)], p)
    assert not comp and errs, "must be rejected"
    assert fragment in (errs[0]["message"] + " ".join(errs[0]["details"]))


@pytest.mark.unit
def test_day_aliases_thai_english_and_singular_shorthand():
    p = build_problem(ds.valid())
    for raw in (["MON"], ["Monday"], ["จันทร์"], "mon"):
        comp, errs = compile_set([C("teacher_unavailable", {"teacher_id": "T1", "days": raw})], p)
        assert not errs and comp[0].params.days == ["MON"]
    comp, errs = compile_set([C("teacher_unavailable", {"teacher_id": "T1", "day": "Tuesday", "period": 2})], p)
    assert not errs and comp[0].params.days == ["TUE"] and comp[0].params.periods == [2]


@pytest.mark.unit
def test_near_match_hint_for_padded_ids():
    p = build_problem(ds.valid())
    _, errs = compile_set([C("teacher_unavailable", {"teacher_id": "t01", "days": ["MON"]})], p)
    assert "T1" in " ".join(errs[0]["details"])


@pytest.mark.unit
def test_duplicate_ids_and_code_like_payloads_are_just_data():
    p = build_problem(ds.valid())
    _, errs = compile_set([C("teacher_unavailable", {"teacher_id": "T1", "days": ["MON"]}, id="X"),
                           C("teacher_unavailable", {"teacher_id": "T2", "days": ["MON"]}, id="X")], p)
    assert errs[0]["code"] == "duplicate_id"
    _, errs = compile_set([C("teacher_unavailable", {"teacher_id": "__import__('os').system('x')", "days": ["MON"]})], p)
    assert errs and "ไม่พบครู" in errs[0]["details"][0]          # treated as an unknown ID, never evaluated
    _, errs = compile_set([{"type": "teacher_unavailable", "params": {}, "code": "print(1)"}], p)
    assert errs[0]["code"] == "invalid_instance"                # unknown fields rejected


@pytest.mark.unit
def test_soft_not_supported_for_hard_only_type():
    p = build_problem(ds.valid())
    _, errs = compile_set([C("teacher_assignment_restriction", {"group_id": "A", "subject_id": "MATH", "teacher_id": "T2"}, hard=False)], p)
    assert errs[0]["code"] == "soft_not_supported"


# ------------------------------------------------------------------ real solver + independent validator
@pytest.mark.solver
def test_teacher_unavailable_period():
    p, r, e, vr = run([C("teacher_unavailable", {"teacher_id": "T1", "days": ["MON"], "periods": [3]})])
    assert r.status == "OPTIMAL" and vr.passed
    assert not any(x["teacher_id"] == "T1" and x["slot_id"] == "MON-3" for x in e)


@pytest.mark.solver
def test_room_unavailable_whole_week_and_partial():
    _, r, e, vr = run([C("room_unavailable", {"room_id": "G1"})])
    assert vr.passed and not any(x["room_id"] == "G1" for x in e)
    _, r, e, vr = run([C("room_unavailable", {"room_id": "LAB", "days": ["TUE"], "periods": [1, 2, 3]})])
    assert r.status == "INFEASIBLE"   # 4 science periods but LAB only has the 3 Monday slots


@pytest.mark.solver
def test_group_unavailable_and_allowed_days():
    _, r, e, vr = run([C("group_unavailable", {"group_id": "A", "days": ["MON"], "periods": [2]})])
    assert vr.passed and not any(x["class_id"] == "A" and x["slot_id"] == "MON-2" for x in e)
    _, r, e, vr = run([C("allowed_day_restriction", {"target": "subject", "target_id": "ENG", "allowed_days": ["MON"]})])
    assert vr.passed and all(x["day"] == "MON" for x in e if x["subject_id"] == "ENG")


@pytest.mark.solver
def test_subject_time_restriction_period_window():
    _, r, e, vr = run([C("subject_time_restriction", {"subject_ids": ["MATH"], "forbidden_periods": [1]})])
    assert vr.passed and not any(x["subject_id"] == "MATH" and x["period"] == 1 for x in e)


@pytest.mark.solver
def test_teacher_assignment_restriction_replaces_teacher():
    recs = ds.valid()
    recs["teachers"].append({"teacher_id": "T4", "name": "Teacher Math 2", "department": "Math", "max_periods_per_week": 6, "email": None})
    p, r, e, vr = run([C("teacher_assignment_restriction", {"group_id": "A", "subject_id": "MATH", "teacher_id": "T4"})], recs)
    assert r.status == "OPTIMAL" and vr.passed
    assert {x["teacher_id"] for x in e if x["class_id"] == "A" and x["subject_id"] == "MATH"} == {"T4"}
    assert {x["teacher_id"] for x in e if x["class_id"] == "B" and x["subject_id"] == "MATH"} == {"T1"}


@pytest.mark.solver
def test_allowed_period_restriction_by_time_window():
    # slots are 09:00-09:50, 10:00-10:50, 11:00-11:50 (+ MON 12:00 lunch is not a teaching slot)
    _, r, e, vr = run([C("allowed_period_restriction", {"target": "all", "forbidden_time_from": "09:00", "forbidden_time_to": "10:00"})])
    assert r.status == "INFEASIBLE" or (vr.passed and not any(x["period"] == 1 for x in e))


@pytest.mark.solver
def test_theory_before_practical_and_consecutive_on_bigger_dataset():
    recs = ds.valid()
    recs["subjects"].append({"subject_id": "SCIT", "name": "Sci theory", "department": "Science", "periods_per_week": 1,
                             "room_type": "general", "credits": None})
    recs["teaching_assignments"].append({"assignment_id": "A-SCIT", "teacher_id": "T2", "subject_id": "SCIT", "class_id": "A", "periods_per_week": 1})
    recs["teachers"][1]["max_periods_per_week"] = 8
    p, r, e, vr = run([C("theory_before_practical", {"theory_subject_id": "SCIT", "practical_subject_id": "SCI"})], recs)
    assert r.status in ("OPTIMAL", "FEASIBLE") and vr.passed, vr and vr.violations
    order = {s.id: i for i, s in enumerate(p.slots)}
    th = [order[x["slot_id"]] for x in e if x["class_id"] == "A" and x["subject_id"] == "SCIT"]
    pr = [order[x["slot_id"]] for x in e if x["class_id"] == "A" and x["subject_id"] == "SCI"]
    assert max(th) < min(pr)
    p, r, e, vr = run([C("practical_consecutive", {"block_size": 2})])
    assert vr.passed
    for cls in "AB":
        sci = sorted((x["day"], x["period"]) for x in e if x["class_id"] == cls and x["subject_id"] == "SCI")
        assert sci[0][0] == sci[1][0] and sci[1][1] - sci[0][1] == 1


@pytest.mark.solver
def test_max_practical_per_day_and_room_restriction():
    recs = ds.valid()
    recs["subjects"].append({"subject_id": "PE", "name": "PE", "department": "PE", "periods_per_week": 1, "room_type": "gym", "credits": None})
    recs["rooms"].append({"room_id": "GYM", "name": "Gym", "room_type": "gym", "capacity": 80, "building": None})
    recs["teaching_assignments"].append({"assignment_id": "A-PE", "teacher_id": "T3", "subject_id": "PE", "class_id": "A", "periods_per_week": 1})
    recs["teachers"][2]["max_periods_per_week"] = 8
    p, r, e, vr = run([C("max_practical_per_day", {"max_subjects": 1})], recs)
    assert r.status in ("OPTIMAL", "FEASIBLE") and vr.passed
    prac = {"SCI", "PE"}
    for cls in "AB":
        for d in ("MON", "TUE"):
            assert len({x["subject_id"] for x in e if x["class_id"] == cls and x["day"] == d and x["subject_id"] in prac}) <= 1
    _, r, e, vr = run([C("room_restriction", {"subject_ids": ["MATH"], "allowed_rooms": ["G2"]})])
    assert vr.passed and {x["room_id"] for x in e if x["subject_id"] == "MATH"} == {"G2"}


@pytest.mark.solver
def test_max_practical_per_day_only_on_one_day():
    recs = ds.valid()
    recs["subjects"].append({"subject_id": "PE", "name": "PE", "department": "PE", "periods_per_week": 1, "room_type": "gym", "credits": None})
    recs["rooms"].append({"room_id": "GYM", "name": "Gym", "room_type": "gym", "capacity": 80, "building": None})
    recs["teaching_assignments"].append({"assignment_id": "A-PE", "teacher_id": "T3", "subject_id": "PE", "class_id": "A", "periods_per_week": 1})
    recs["teachers"][2]["max_periods_per_week"] = 8
    p, r, e, vr = run([C("max_practical_per_day", {"max_subjects": 1, "day": "MON"})], recs)
    assert r.status in ("OPTIMAL", "FEASIBLE") and vr.passed
    for cls in "AB":
        assert len({x["subject_id"] for x in e if x["class_id"] == cls and x["day"] == "MON" and x["subject_id"] in {"SCI", "PE"}}) <= 1


@pytest.mark.solver
def test_independent_validator_catches_every_dynamic_violation():
    """Hand-break a valid timetable: the type's own check() must flag it (no solver involved)."""
    p, r, e, vr = run([C("teacher_unavailable", {"teacher_id": "T1", "days": ["MON"], "periods": [3]}),
                       C("room_unavailable", {"room_id": "G2"}),
                       C("allowed_day_restriction", {"target": "subject", "target_id": "ENG", "forbidden_days": ["TUE"]})])
    assert vr.passed
    bad = copy.deepcopy(e)
    t1 = next(x for x in bad if x["teacher_id"] == "T1")
    t1["slot_id"], t1["day"], t1["period"] = "MON-3", "MON", 3
    bad.append({**next(x for x in bad if x["subject_id"] == "MATH"), "assignment_id": "A-MATH", "room_id": "G2", "slot_id": "TUE-3",
                "day": "TUE", "period": 3})
    eng = next(x for x in bad if x["subject_id"] == "ENG")
    eng["slot_id"], eng["day"], eng["period"] = "TUE-2", "TUE", 2
    v2 = validate_schedule(p, bad)
    ids = {x.constraint_id for x in v2.violations}
    assert {"DC:DC1", "DC:DC2", "DC:DC3"} <= ids and not v2.passed


# ------------------------------------------------------------------ soft dynamic constraints
@pytest.mark.solver
def test_soft_dynamic_constraint_is_scored_and_matches_solver_penalty():
    dyn = [C("room_unavailable", {"room_id": "G1"}, hard=False, weight=50, id="SOFT1")]
    p, r, e, vr = run(dyn)
    assert vr.passed                                  # soft constraints never make a schedule invalid
    sc = score_schedule(p, e, CFG.weights(), 3, vr.passed, vr.checks, r.solver_penalties)
    t = next(t for t in sc["terms"] if t["constraint_id"] == "DC:SOFT1")
    assert t["dynamic"] and t["weight"] == 50 and t["solver_penalty"] == t["penalty"]
    assert t["penalty"] == sum(1 for x in e if x["room_id"] == "G1")


# ------------------------------------------------------------------ conflict detection / infeasible
@pytest.mark.solver
def test_conflict_detection_counting_and_solver_proof():
    p = build_problem(ds.valid(), dynamic=[C("group_unavailable", {"group_id": "A", "days": ["MON"], "periods": [1, 2]}, id="K1")])
    conf = detect_conflicts(p)
    assert any("K1" in f["message"] and f["certainty"] == "certain" for f in conf)
    r = solve(p, CFG)
    assert r.status == "INFEASIBLE"
    assert any(c["rule"] == "K1" for c in r.conflict_core)       # CP-SAT proof names the rule


@pytest.mark.unit
def test_contradicting_teacher_overrides_detected():
    recs = ds.valid()
    recs["teachers"].append({"teacher_id": "T4", "name": "T4", "department": "Math", "max_periods_per_week": 6, "email": None})
    p = build_problem(recs, dynamic=[C("teacher_assignment_restriction", {"group_id": "A", "subject_id": "MATH", "teacher_id": "T4"}, id="P1"),
                                     C("teacher_assignment_restriction", {"group_id": "A", "subject_id": "MATH", "teacher_id": "T2"}, id="P2")])
    assert any("ต่างกัน" in f["message"] for f in detect_conflicts(p))


@pytest.mark.solver
def test_combination_of_constraints_all_hold_together():
    dyn = [C("room_unavailable", {"room_id": "G1"}), C("teacher_unavailable", {"teacher_id": "T1", "days": ["MON"], "periods": [3]}),
           C("subject_time_restriction", {"subject_ids": ["ENG"], "forbidden_periods": [1]}),
           C("group_unavailable", {"group_id": "B", "days": ["TUE"], "periods": [3]})]
    recs = ds.valid()
    recs["constraints"] = []
    p, r, e, vr = run(dyn, recs)
    assert r.status in ("OPTIMAL", "FEASIBLE") and vr.passed
    assert len([c for c in vr.checks if c.get("dynamic")]) == 4


@pytest.mark.solver
def test_phase2_behaviour_unchanged_without_dynamic_constraints():
    p, r, e, vr = run(None)
    assert r.status == "OPTIMAL" and vr.passed and len(vr.checks) == 10 and len(e) == 10
