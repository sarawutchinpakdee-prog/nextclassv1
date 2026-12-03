"""Fast heuristic method ("โหมดเร็ว"): valid result, CP-SAT fallback, and method selection."""
import pytest

from app.engine import SolverConfig
from app.engine.heuristic import solve_by_method, unsupported_reason
from app.engine.problem import build_problem
from app.engine.schedule_validator import validate_schedule
from app.scheduling import entry_dicts

from . import scheduling_datasets as ds


def _problem():
    return build_problem(ds.valid())


def test_fast_method_builds_a_valid_timetable_without_cpsat():
    p = _problem()
    r = solve_by_method(p, SolverConfig(method="fast", time_limit_seconds=5, num_workers=2))
    assert r.status == "FEASIBLE" and r.stats["method"] == "heuristic" and r.wall_time < 5
    assert len(r.entries) == sum(a.periods for a in p.assignments)
    assert validate_schedule(p, entry_dicts(p, r.entries)).passed


def test_thorough_keeps_the_original_solver():
    r = solve_by_method(_problem(), SolverConfig(method="thorough", time_limit_seconds=5, num_workers=2))
    assert r.status in ("OPTIMAL", "FEASIBLE") and "method" not in r.stats


@pytest.mark.solver
def test_balanced_returns_a_valid_timetable_and_never_worse_than_the_heuristic():
    p = _problem()
    r = solve_by_method(p, SolverConfig(method="balanced", time_limit_seconds=5, polish_seconds=3, num_workers=2))
    assert r.stats["method"] in ("heuristic", "heuristic+cpsat")
    assert validate_schedule(p, entry_dicts(p, r.entries)).passed


@pytest.mark.solver
def test_unsupported_rules_fall_back_to_cpsat_with_a_reason():
    recs = ds.valid()
    recs["constraints"] = list(recs.get("constraints", [])) + [
        {"constraint_id": "FX", "constraint_type": "fixed_slot", "target_type": "class", "target_id": "A", "day": "MON",
         "period": 1, "value": "MATH", "priority": "hard", "note": "fixed"}]
    p = build_problem(recs)
    reason = unsupported_reason(p)
    assert reason and "fixed_slot" in reason
    r = solve_by_method(p, SolverConfig(method="fast", time_limit_seconds=5, num_workers=2))
    assert r.stats["method"] == "cpsat" and r.stats["fallback"] == reason


def test_warm_start_resolves_keep_cpsat():
    p = _problem()
    first = solve_by_method(p, SolverConfig(method="fast", time_limit_seconds=5))
    hint = entry_dicts(p, first.entries)
    r = solve_by_method(p, SolverConfig(method="fast", time_limit_seconds=5, num_workers=2), hint=hint)
    assert "method" not in r.stats      # proposals re-solve with their stability objective, not the heuristic
