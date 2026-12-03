"""CP-SAT stops early once the objective stops improving (stall_seconds)."""
import pytest

from app.engine import SolverConfig, solve
from app.engine.problem import build_problem

from .test_joint_lessons import records


@pytest.mark.solver
def test_stops_before_the_time_limit_when_nothing_improves():
    p = build_problem(records(joint=False))
    res = solve(p, SolverConfig(time_limit_seconds=60, num_workers=2, method="thorough", stall_seconds=1, diagnosis_time_limit_seconds=5))
    assert res.status in ("OPTIMAL", "FEASIBLE") and res.entries
    assert res.wall_time < 30            # tiny model: far below the 60 s limit either way
    if res.status == "FEASIBLE":
        assert "stopped_early" in res.stats and res.stats["timed_out"] is False


@pytest.mark.unit
def test_stall_can_be_switched_off():
    assert SolverConfig(stall_seconds=0).stall_seconds == 0


def _gaps(p, e):
    from app.engine.metrics import soft_penalties
    return soft_penalties(p, e, 3)[0]["S12"]


@pytest.mark.solver
def test_no_student_gaps_is_enforced_as_a_hard_rule():
    from app.scheduling import entry_dicts
    p = build_problem(records(joint=False))
    cfg = SolverConfig(time_limit_seconds=15, num_workers=2, method="thorough", no_student_gaps=True, diagnosis_time_limit_seconds=5)
    res = solve(p, cfg)
    assert res.status in ("OPTIMAL", "FEASIBLE")
    assert _gaps(p, entry_dicts(p, res.entries)) == 0
