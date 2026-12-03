"""Run scenarios against the real CP-SAT solver and the independent validator.

Inputs are plain dataset records (from the database or a CSV folder) and a list of
constraint instances. Nothing is written anywhere: results are returned as a dict.
"""
from __future__ import annotations

import time
from typing import Any

from ..engine import SolverConfig, solve
from ..engine.constraints import ConstraintError, detect_conflicts
from ..engine.diagnosis import summarize
from ..engine.metrics import score_schedule
from ..engine.problem import build_problem, fingerprint
from ..engine.schedule_validator import validate_schedule
from .scenarios import get_scenarios, scenario_constraints

_BASELINE: dict[tuple, dict[str, Any]] = {}


def _entries(p, res) -> list[dict[str, Any]]:
    amap = {a.id: a for a in p.assignments}
    smap = {s.id: s for s in p.slots}
    out = []
    for e in res.entries:
        a, s = amap[e.assignment_id], smap[e.slot_id]
        out.append({"assignment_id": a.id, "teacher_id": getattr(e, "teacher_id", None) or a.teacher_id,
                    "subject_id": a.subject_id, "class_id": a.group_id, "room_id": e.room_id, "slot_id": s.id, "day": s.day, "period": s.period})
    return out


def _evaluate(p, cfg: SolverConfig, hint=None) -> dict[str, Any]:
    t0 = time.perf_counter()
    res = solve(p, cfg, hint=hint)
    entries = _entries(p, res)
    out: dict[str, Any] = {"solver_status": res.status, "runtime_seconds": round(time.perf_counter() - t0, 3),
                           "message": res.message, "entries": entries, "conflict_core": res.conflict_core}
    if entries:
        vr = validate_schedule(p, entries, allow_general_in_special_rooms=cfg.allow_general_in_special_rooms)
        sc = score_schedule(p, entries, cfg.weights(), cfg.max_consecutive_theory, vr.passed, vr.checks, res.solver_penalties)
        out.update(hard_passed=vr.passed, validation=vr.to_dict(), total_score=sc["total_score"], soft_score=sc["soft_score"],
                   terms=sc["terms"])
    else:
        out.update(hard_passed=None, validation=None, total_score=None, soft_score=None, terms=[])
    return out


def baseline(records: dict[str, list[dict[str, Any]]], cfg: SolverConfig) -> dict[str, Any]:
    key = (fingerprint(records), cfg.model_dump_json())
    if key not in _BASELINE:
        _BASELINE[key] = _evaluate(build_problem(records, cfg.allow_general_in_special_rooms), cfg)
    return _BASELINE[key]


def run_constraints(records: dict[str, list[dict[str, Any]]], constraints: list[dict[str, Any]], cfg: SolverConfig,
                    *, label: str = "custom", expect: str | None = None, include_entries: bool = False,
                    with_baseline: bool = True) -> dict[str, Any]:
    """Simulate one constraint set. Returns a report; never raises for bad constraints."""
    report: dict[str, Any] = {"label": label, "expect": expect, "constraints": constraints, "dataset_id": fingerprint(records)}
    try:
        p = build_problem(records, cfg.allow_general_in_special_rooms, dynamic=constraints)
    except ConstraintError as exc:
        report.update(status="rejected", solver_status=None, error=exc.to_dict(), hard_passed=None,
                      outcome="rejected")
        report["passed_expectation"] = expect == "rejected"
        return report
    report["constraint_summary"] = [{"id": c.inst.id, "type": c.inst.type, "hard": c.inst.hard, "description": c.describe()}
                                    for c in p.dynamic]
    conflicts = detect_conflicts(p)
    report["conflict_detection"] = conflicts
    before = baseline(records, cfg) if with_baseline else None
    # warm start from the baseline timetable (guides the search only; all constraints are enforced)
    r = _evaluate(p, cfg, hint=(before or {}).get("entries") or None)
    report.update(
        status="ok",
        solver_status=r["solver_status"], runtime_seconds=r["runtime_seconds"], message=r["message"],
        hard_passed=r["hard_passed"], entry_count=len(r["entries"]),
        violations=[v for v in (r["validation"] or {}).get("violations", [])][:50],
        dynamic_checks=[c for c in (r["validation"] or {}).get("checks", []) if c.get("dynamic")],
        score_before=before["total_score"] if before else None,
        score_after=r["total_score"],
        score_delta=round(r["total_score"] - before["total_score"], 1) if before and r["total_score"] is not None
        and before["total_score"] is not None else None,
        diagnostics=summarize(r["solver_status"], conflicts, r["conflict_core"], r["message"]),
    )
    feasible = r["solver_status"] in ("OPTIMAL", "FEASIBLE") and r["hard_passed"] is True
    report["outcome"] = "feasible" if feasible else ("infeasible" if r["solver_status"] == "INFEASIBLE" else r["solver_status"].lower())
    report["passed_expectation"] = None if expect is None else report["outcome"] == expect
    if include_entries:
        report["entries"] = r["entries"]
    return report


def run_scenarios(records: dict[str, list[dict[str, Any]]], ids: list[str], cfg: SolverConfig, *, combine: bool = False,
                  extra: list[dict[str, Any]] | None = None, include_entries: bool = False) -> list[dict[str, Any]]:
    """Run each scenario separately, or all of them combined into one constraint set."""
    scenarios = get_scenarios(ids)
    if combine or extra:
        expect = "infeasible" if any(s.expect == "infeasible" for s in scenarios) else None
        cons = scenario_constraints(ids) + list(extra or [])
        rep = run_constraints(records, cons, cfg, label="+".join(s.id for s in scenarios) or "custom", expect=expect,
                              include_entries=include_entries)
        rep["scenarios"] = [s.to_dict() for s in scenarios]
        return [rep]
    out = []
    for s in scenarios:
        rep = run_constraints(records, [dict(c) for c in s.constraints], cfg, label=s.id, expect=s.expect,
                              include_entries=include_entries)
        rep["scenario"] = s.to_dict()
        out.append(rep)
    return out
