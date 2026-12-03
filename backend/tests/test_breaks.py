"""Break times chosen before generating, and the rest rule (at most k back-to-back periods per group, H09)."""
import copy

import pytest

from app.engine import SolverConfig, solve
from app.engine.problem import build_problem
from app.engine.schedule_validator import validate_schedule
from app.scheduling import entry_dicts

from . import scheduling_datasets as ds
from .test_schedule_api import load, wait

ADMIN = {"X-Role": "admin", "X-User": "alice"}


def one_day(periods: int = 5, need: int = 4):
    """One group, one day of `periods` teaching periods, one subject of `need` periods."""
    r = copy.deepcopy(ds.BASE)
    r["timeslots"] = [{"slot_id": f"MON-{p}", "day": "MON", "period": p, "start_time": f"{7 + p:02d}:00",
                       "end_time": f"{7 + p:02d}:50", "slot_type": "class"} for p in range(1, periods + 1)]
    r["classes"] = r["classes"][:1]
    r["teaching_assignments"] = [{"assignment_id": "A-MATH", "teacher_id": "T1", "subject_id": "MATH", "class_id": "A",
                                  "periods_per_week": need}]
    r["teachers"][0]["max_periods_per_week"] = 10
    r["constraints"] = []
    return r


def entries_at(p, periods):
    a = p.assignments[0]
    return [{"assignment_id": a.id, "teacher_id": a.teacher_id, "subject_id": a.subject_id, "class_id": a.group_id,
             "room_id": "G1", "slot_id": f"MON-{q}", "day": "MON", "period": q} for q in periods]


def test_validator_flags_runs_longer_than_the_limit():
    p = build_problem(one_day())
    p.max_consecutive_periods = 2
    vr = validate_schedule(p, entries_at(p, [1, 2, 3, 5]))
    bad = [v for v in vr.violations if v.constraint_id == "H09"]
    assert len(bad) == 1 and bad[0].entities["periods"] == 3 and bad[0].period == 1
    assert not [v for v in validate_schedule(p, entries_at(p, [1, 2, 4, 5])).violations if v.constraint_id == "H09"]
    p.max_consecutive_periods = 0  # no limit
    assert not [v for v in validate_schedule(p, entries_at(p, [1, 2, 3, 5])).violations if v.constraint_id == "H09"]


@pytest.mark.solver
def test_solver_leaves_a_gap_after_k_periods():
    p = build_problem(one_day())
    cfg = SolverConfig(time_limit_seconds=10, num_workers=2, max_consecutive_periods=2)
    r = solve(p, cfg)
    assert r.status in ("OPTIMAL", "FEASIBLE")
    es = entry_dicts(p, r.entries)
    assert sorted(e["period"] for e in es) == [1, 2, 4, 5]          # the only way to fit 4 periods in 5 with k = 2
    assert validate_schedule(p, es).passed
    # 5 periods in 5 slots cannot leave a gap
    assert solve(build_problem(one_day(need=5)), cfg).status == "INFEASIBLE"


@pytest.mark.solver
def test_breaks_endpoint_and_generate_saves_break_times(client):
    load(ds.valid())
    b = client.get("/api/schedules/breaks", headers=ADMIN).json()
    assert {x["period"]: x["state"] for x in b["periods"]} == {1: "class", 2: "class", 3: "class", 4: "break"}
    assert b["max_consecutive_periods"] == 4  # saved default (settings page), not the env value

    assert client.post("/api/schedules/generate", json={"breaks": {"9": True}}, headers=ADMIN).status_code == 422
    # period 4 (the lunch on Monday) becomes a teaching period again; the run keeps the rest rule in its config
    r = client.post("/api/schedules/generate", json={"time_limit_seconds": 5, "num_workers": 2, "breaks": {"4": False},
                                                     "max_consecutive_periods": 3}, headers=ADMIN)
    assert r.status_code == 202, r.text
    run = wait(client, r.json()["schedule_id"])
    assert run["schedule_status"] == "ready"
    states = {x["period"]: x["state"] for x in client.get("/api/schedules/breaks", headers=ADMIN).json()["periods"]}
    assert states[4] == "class"
    log = client.get("/api/audit?action=timeslots.breaks", headers=ADMIN).json()
    assert log and log[0]["details"]["teaching"] == [4]

    # and back to a break: midday-ish slot names come from the time (12:00 -> lunch)
    r = client.post("/api/schedules/generate", json={"time_limit_seconds": 5, "num_workers": 2, "breaks": {"4": True}},
                    headers=ADMIN)
    assert r.status_code == 202
    wait(client, r.json()["schedule_id"])
    from app import models
    from app.database import SessionLocal
    with SessionLocal() as db:
        assert db.get(models.TimeSlot, "MON-4").slot_type == "lunch"


def test_solver_settings_saved_and_used_as_defaults(client):
    from app.scheduling import make_config
    from app.solver_prefs import SolverPrefs, prefs_overrides

    got = client.get("/api/schedules/settings", headers=ADMIN).json()
    assert got["prefs"]["max_consecutive_periods"] == 4 and got["prefs"]["spread_subjects"] is True
    assert got["configured"] is False                  # the UI makes the Admin save the settings once before generating
    assert any(h["id"] == "H01" for h in got["hard_constraints"])

    body = {**got["prefs"], "spread_subjects": False, "strict_special_rooms": True, "max_consecutive_periods": 3}
    assert client.put("/api/schedules/settings", json=body, headers={"X-Role": "viewer", "X-User": "v"}).status_code == 403
    assert client.put("/api/schedules/settings", json={**body, "bogus": 1}, headers=ADMIN).status_code == 422
    assert client.put("/api/schedules/settings", json=body, headers=ADMIN).status_code == 200
    got = client.get("/api/schedules/settings", headers=ADMIN).json()
    assert got["prefs"]["spread_subjects"] is False and got["configured"] is True

    # switched-off rules get weight 0; the strict-room switch flips allow_general_in_special_rooms
    cfg = make_config(prefs_overrides(SolverPrefs(**body)))
    assert cfg.weights()["S11"] == 0 and cfg.weights()["S19"] == 0 and cfg.weights()["S12"] == 10
    assert cfg.allow_general_in_special_rooms is False and cfg.max_consecutive_periods == 3


def test_advanced_prefs_default_to_server_values():
    from app.scheduling import make_config
    from app.solver_prefs import SolverPrefs, prefs_overrides

    base = make_config(prefs_overrides(SolverPrefs()))                       # blank = leave the server defaults alone
    assert (base.random_seed, base.num_workers) == (make_config(None).random_seed, make_config(None).num_workers)
    cfg = make_config(prefs_overrides(SolverPrefs(random_seed=7, num_workers=2, time_limit_seconds=120)))
    assert (cfg.random_seed, cfg.num_workers) == (7, 2)
    assert cfg.time_limit_seconds == make_config(None).time_limit_seconds    # the time default is used by the UI, not forced here
