"""subject_blocks: every subject is taught in whole blocks of back-to-back periods (hard rule)."""
import pytest

from app.engine import SolverConfig, solve
from app.engine.problem import build_problem
from app.scheduling import entry_dicts

from .test_joint_lessons import records

BASE = dict(time_limit_seconds=15, num_workers=2, diagnosis_time_limit_seconds=10, method="thorough")


def solved(blocks):
    p = build_problem(records(joint=False))
    res = solve(p, SolverConfig(**BASE, subject_blocks=blocks))
    assert res.status in ("OPTIMAL", "FEASIBLE"), res.message
    return p, entry_dicts(p, res.entries)


def runs_of(p, e, aid):
    ids = {x["slot_id"] for x in e if x["assignment_id"] == aid}
    n = 0
    for d in p.days:
        ds = p.day_slots(d)
        for i, s in enumerate(ds):
            if s.id in ids and not (i and ds[i - 1].period == s.period - 1 and ds[i - 1].id in ids):
                n += 1
    return n


@pytest.mark.solver
def test_every_subject_is_one_block_when_on():
    p, e = solved(True)
    for aid in ("A1", "A2", "A3", "A4"):                    # 3-period DB and 2-period EN per group
        assert runs_of(p, e, aid) == 1, aid


@pytest.mark.solver
def test_default_does_not_force_blocks():
    p, e = solved(False)
    assert any(runs_of(p, e, aid) > 1 for aid in ("A1", "A2")), "default spreads the 3-period subjects (S11)"


@pytest.mark.unit
def test_session_lengths():
    p = build_problem(records(joint=False))            # 4 periods per day
    a = p.assignments[0]
    assert p.longest_run() == 4 and p.session_lengths(a) == [3]
    import dataclasses
    assert p.session_lengths(dataclasses.replace(a, periods=4, kind="practice")) == [2, 2]
    assert p.session_lengths(dataclasses.replace(a, periods=5, kind="theory")) == [3, 2]   # longer than a day's run -> cut
    assert p.session_lengths(dataclasses.replace(a, periods=2, kind="practice")) == [2]


@pytest.mark.unit
def test_prefs_pass_the_flag_on():
    from app.solver_prefs import SolverPrefs, prefs_overrides
    assert prefs_overrides(SolverPrefs(subject_blocks=True))["subject_blocks"] is True
    assert prefs_overrides(SolverPrefs())["subject_blocks"] is False
