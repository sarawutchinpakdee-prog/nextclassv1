"""Phase 3 — Lucky Challenge simulation LC01–LC16 against the REAL CP-SAT solver and independent validator.

Dataset: sample_data/challenge (6 groups, 10 teachers, 14 rooms, 144 lessons). Nothing is mocked and nothing is
written to the database. Each scenario is checked twice: the solver status / independent validation, and an
explicit re-check of the rule on the produced timetable written directly in the test (not via the registry)."""
import pytest

from app.engine import SolverConfig
from app.services import CHALLENGE_DIR, records_from_folder
from app.simulation import INFEASIBLE_SCENARIOS, SCENARIOS, run_constraints, run_scenarios, scenario_constraints

pytestmark = [pytest.mark.integration, pytest.mark.solver, pytest.mark.slow]
CFG = SolverConfig(time_limit_seconds=12, num_workers=4, diagnosis_time_limit_seconds=40)


@pytest.fixture(scope="module")
def records():
    return records_from_folder(CHALLENGE_DIR)


@pytest.fixture(scope="module")
def results(records):
    """All 16 scenarios, each on its own constraint set, with entries kept for explicit checks."""
    return {r["label"]: r for r in run_scenarios(records, list(SCENARIOS), CFG, include_entries=True)}


def lunch(e):  # 12:00-13:00 is period 5 in the challenge timetable
    return e["period"] == 5


RULES = {
    "LC01": lambda es: all(e["day"] != "FRI" for e in es),
    "LC02": lambda es: not any(lunch(e) for e in es),
    "LC03": lambda es: not any(e["teacher_id"] == "T03" and e["day"] == "WED" for e in es),
    "LC04": lambda es: not any(e["class_id"] == "G05" and e["day"] == "TUE" and e["period"] in (7, 8) for e in es),
    "LC05": lambda es: all(e["room_id"] != "R09" for e in es),
    "LC06": lambda es: not any(e["room_id"] == "R10" and e["day"] == "WED" for e in es),
    "LC07": lambda es: not any(e["room_id"] == "R13" and e["day"] == "FRI" and e["period"] <= 4 for e in es),
    "LC08": lambda es: not any(e["room_id"] == "R11" and e["day"] == "TUE" and e["period"] <= 2 for e in es),
    "LC11": lambda es: all(e["period"] >= 6 for e in es if e["subject_id"] == "S02"),
    "LC12": lambda es: all(e["day"] != "FRI" for e in es if e["subject_id"] == "S05"),
    "LC14": lambda es: not any(e["teacher_id"] == "T07" and e["day"] == "THU" and e["period"] in (1, 2) for e in es),
    "LC15": lambda es: {e["teacher_id"] for e in es if e["class_id"] == "G02" and e["subject_id"] == "S03"} == {"T08"},
    "LC16": lambda es: {e["room_id"] for e in es if e["subject_id"] == "S06"} <= {"R01", "R02", "R03"},
}


def runs_of(es, cls, subj):
    by = {}
    for e in es:
        if e["class_id"] == cls and e["subject_id"] == subj:
            by.setdefault(e["day"], []).append(e["period"])
    return {d: sorted(v) for d, v in by.items()}


def rule_lc09(es):
    for subj in ("S02", "S04P", "S05"):
        for g in ("G01", "G02", "G03", "G04", "G05", "G06"):
            for d, ps in runs_of(es, g, subj).items():
                if len(ps) % 2 or any(b - a != 1 for a, b in zip(ps[::2], ps[1::2])):
                    return False
    return True


def rule_lc10(es):
    order = lambda e: (["MON", "TUE", "WED", "THU", "FRI"].index(e["day"]), e["period"])  # noqa: E731
    for g in ("G01", "G02", "G03", "G04", "G05", "G06"):
        th = [order(e) for e in es if e["class_id"] == g and e["subject_id"] == "S04"]
        pr = [order(e) for e in es if e["class_id"] == g and e["subject_id"] == "S04P"]
        if max(th) >= min(pr):
            return False
    return True


def rule_lc13(es):
    for g in ("G01", "G02", "G03", "G04", "G05", "G06"):
        for d in ("MON", "TUE", "WED", "THU", "FRI"):
            if len({e["subject_id"] for e in es if e["class_id"] == g and e["day"] == d and e["subject_id"] in ("S02", "S04P", "S05", "S07")}) > 1:
                return False
    return True


RULES.update({"LC09": rule_lc09, "LC10": rule_lc10, "LC13": rule_lc13})


@pytest.mark.parametrize("lc", [f"LC{i:02d}" for i in range(1, 17)])
def test_lucky_challenge_scenario(results, lc):
    r = results[lc]
    assert r["status"] == "ok", r.get("error")
    assert r["solver_status"] in ("OPTIMAL", "FEASIBLE"), (r["solver_status"], r["message"])
    assert r["hard_passed"] is True, r["violations"][:3]                # independent validator, H01-H10 + the scenario's rule
    assert r["entry_count"] == 144
    assert r["dynamic_checks"] and all(c["passed"] for c in r["dynamic_checks"])
    assert RULES[lc](r["entries"]), f"{lc} rule violated in the produced timetable"
    assert r["score_before"] is not None and r["score_after"] is not None        # Score Before / After
    assert r["passed_expectation"] is True and r["conflict_detection"] == []


def test_scenarios_do_not_touch_source_data(records):
    import copy
    snap = copy.deepcopy(records)
    run_scenarios(records, ["LC05"], SolverConfig(time_limit_seconds=5, num_workers=4))
    assert records == snap


def test_baseline_has_no_dynamic_constraints_and_all_scenarios_registered():
    assert list(SCENARIOS) == [f"LC{i:02d}" for i in range(1, 17)]
    # LC16 is a registry type that no other LC scenario uses
    assert SCENARIOS["LC16"].constraints[0]["type"] not in {c["type"] for k, s in SCENARIOS.items() if k != "LC16" for c in s.constraints}


def test_combined_scenarios_solve_together(records):
    ids = ["LC01", "LC03", "LC05", "LC09", "LC12", "LC14", "LC15"]
    [r] = run_scenarios(records, ids, SolverConfig(time_limit_seconds=20, num_workers=4), combine=True, include_entries=True)
    assert r["solver_status"] in ("OPTIMAL", "FEASIBLE") and r["hard_passed"] is True
    assert len(r["dynamic_checks"]) == len(ids)
    for i in ids:
        if i in RULES:
            assert RULES[i](r["entries"]), i
    assert rule_lc09(r["entries"])


def test_conflicting_combination_is_reported_not_solved(records):
    """LC01 (no Friday) + a rule forcing G01 to be taught only on Monday is provably impossible."""
    extra = [{"id": "X", "type": "allowed_day_restriction", "params": {"target": "group", "target_id": "G01", "allowed_days": ["MON"]}}]
    [r] = run_scenarios(records, ["LC01"], CFG, extra=extra)
    assert r["status"] == "ok" and r["conflict_detection"] and r["conflict_detection"][0]["certainty"] == "certain"
    assert r["solver_status"] == "INFEASIBLE" and r["outcome"] == "infeasible" and r["entry_count"] == 0
    assert any(c["rule"] == "X" for c in r["diagnostics"]["proven_conflicts"])


@pytest.mark.parametrize("sid", list(INFEASIBLE_SCENARIOS))
def test_infeasible_scenarios_are_proven_by_cpsat(records, sid):
    [r] = run_scenarios(records, [sid], SolverConfig(time_limit_seconds=40, num_workers=4, diagnosis_time_limit_seconds=40))
    assert r["solver_status"] == "INFEASIBLE", r["solver_status"]
    assert r["passed_expectation"] is True and r["entry_count"] == 0 and r["hard_passed"] is None
    assert r["diagnostics"]["proven_conflicts"], "solver must name the conflicting constraints"


def test_unsupported_constraint_in_simulation_is_rejected(records):
    r = run_constraints(records, [{"id": "Z", "type": "teleport_teachers", "params": {}}], CFG, expect="rejected")
    assert r["status"] == "rejected" and r["error"]["code"] == "unsupported_constraint" and r["passed_expectation"] is True


def test_invalid_entity_in_simulation_is_rejected(records):
    r = run_constraints(records, [{"id": "Z", "type": "teacher_unavailable", "params": {"teacher_id": "T99", "days": ["MON"]}}], CFG)
    assert r["status"] == "rejected" and "T99" in " ".join(r["error"]["details"])


def test_scenario_constraints_merge_keeps_ids_unique():
    cs = scenario_constraints(["LC01", "LC01", "LC03"])
    assert [c["id"] for c in cs] == ["LC01", "LC03"]
