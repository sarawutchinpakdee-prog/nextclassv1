"""Phase 4: schedule analytics, computed from the stored schedule entries (never from mock numbers)."""
from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from typing import Any

from . import models
from .timetable import Lookups


def _minutes(t1: str, t2: str) -> int:
    try:
        h1, m1 = map(int, t1.split(":"))
        h2, m2 = map(int, t2.split(":"))
        return max(0, (h2 * 60 + m2) - (h1 * 60 + m1))
    except (ValueError, AttributeError):
        return 0


def _day_positions(lk: Lookups) -> dict[str, list[int]]:
    """Teaching (class-type) periods of each day in order; gaps and runs are counted on this sequence."""
    out: dict[str, list[int]] = defaultdict(list)
    for s in lk.class_slots():
        out[s.day].append(s.period)
    return {d: sorted(v) for d, v in out.items()}


def _span_stats(periods_by_day: dict[str, set[int]], order: dict[str, list[int]]) -> dict[str, Any]:
    """For one person/group: gaps (free teaching periods between the first and last lesson), spans, longest run."""
    gaps = span = longest = 0
    gap_detail = []
    for d, seq in order.items():
        mine = periods_by_day.get(d, set())
        idx = [i for i, p in enumerate(seq) if p in mine]
        if not idx:
            continue
        s = idx[-1] - idx[0] + 1
        g = s - len(idx)
        span += s
        gaps += g
        if g:
            gap_detail.append({"day": d, "gaps": g, "free_periods": [seq[i] for i in range(idx[0], idx[-1] + 1) if seq[i] not in mine]})
        run = best = 0
        prev = None
        for i in idx:
            run = run + 1 if prev is not None and i == prev + 1 else 1
            best = max(best, run)
            prev = i
        longest = max(longest, best)
    return {"gaps": gaps, "span": span, "longest_run": longest, "gap_detail": gap_detail}


def _balance(values: list[int]) -> float:
    """100 * (1 - coefficient of variation); 100 = perfectly even."""
    vals = [v for v in values]
    mean = statistics.mean(vals) if vals else 0
    if not mean:
        return 100.0
    return round(100 * max(0.0, 1 - statistics.pstdev(vals) / mean), 1)


def group_analytics(entries: list[dict[str, Any]], lk: Lookups) -> dict[str, Any]:
    order = _day_positions(lk)
    days = [d for d in lk.days if d in order]
    dur = {s.slot_id: _minutes(s.start_time, s.end_time) for s in lk.slots}
    capacity = len(lk.class_slots())
    by_group: dict[str, list[dict]] = defaultdict(list)
    for e in entries:
        by_group[e["class_id"]].append(e)
    rows = []
    for gid in sorted(by_group, key=lambda g: (by_group[g][0]["class_name"], g)):
        es = by_group[gid]
        per_day = {d: sum(1 for e in es if e["day"] == d) for d in days}
        pbd: dict[str, set[int]] = defaultdict(set)
        for e in es:
            pbd[e["day"]].add(e["period"])
        st = _span_stats(pbd, order)
        heavy = max(per_day.items(), key=lambda kv: kv[1]) if per_day else (None, 0)
        rows.append({
            "id": gid, "name": es[0]["class_name"], "periods_week": len(es),
            "hours_week": round(sum(dur.get(e["slot_id"], 0) for e in es) / 60, 1),
            "per_day": per_day, "heaviest_day": heavy[0], "heaviest_day_periods": heavy[1],
            "lightest_day": min(per_day.items(), key=lambda kv: kv[1])[0] if per_day else None,
            "free_slots": max(0, capacity - len(es)), "gaps": st["gaps"], "gap_detail": st["gap_detail"],
            "compactness": round(100 * len(es) / st["span"], 1) if st["span"] else 100.0,
            "balance": _balance(list(per_day.values())),
        })
    tot_span = sum(r["periods_week"] * 100 / r["compactness"] for r in rows if r["compactness"])
    return {"days": days, "capacity_per_week": capacity, "groups": rows,
            "summary": {"groups": len(rows), "total_gaps": sum(r["gaps"] for r in rows),
                        "avg_periods_week": round(statistics.mean([r["periods_week"] for r in rows]), 1) if rows else 0,
                        "compactness": round(100 * sum(r["periods_week"] for r in rows) / tot_span, 1) if tot_span else 100.0,
                        "groups_with_gaps": sum(1 for r in rows if r["gaps"])}}


def teacher_analytics(entries: list[dict[str, Any]], lk: Lookups) -> dict[str, Any]:
    order = _day_positions(lk)
    days = [d for d in lk.days if d in order]
    dur = {s.slot_id: _minutes(s.start_time, s.end_time) for s in lk.slots}
    capacity = len(lk.class_slots())
    by_t: dict[str, list[dict]] = defaultdict(list)
    for e in entries:
        by_t[e["teacher_id"]].append(e)
    rows = []
    for tid, t in sorted(lk.teachers.items(), key=lambda kv: kv[0]):
        es = by_t.get(tid, [])
        per_day = {d: sum(1 for e in es if e["day"] == d) for d in days}
        pbd: dict[str, set[int]] = defaultdict(set)
        for e in es:
            pbd[e["day"]].add(e["period"])
        st = _span_stats(pbd, order)
        rows.append({
            "id": tid, "name": t.name, "department": t.department, "periods_week": len(es),
            "hours_week": round(sum(dur.get(e["slot_id"], 0) for e in es) / 60, 1),
            "max_periods_week": t.max_periods_per_week,
            "load_pct": round(100 * len(es) / t.max_periods_per_week, 1) if t.max_periods_per_week else 0.0,
            "per_day": per_day, "max_per_day": max(per_day.values()) if per_day else 0,
            "max_consecutive": st["longest_run"], "gaps": st["gaps"], "free_periods": max(0, capacity - len(es)),
            "teaching_days": sum(1 for v in per_day.values() if v), "balance": _balance(list(per_day.values())) if es else None,
            "groups": len({e["class_id"] for e in es}), "subjects": len({e["subject_id"] for e in es}),
        })
    loads = [r["periods_week"] for r in rows if r["periods_week"]]
    buckets = Counter()
    edges = [(0, 0), (1, 5), (6, 10), (11, 15), (16, 20), (21, 25), (26, 999)]
    for r in rows:
        for lo, hi in edges:
            if lo <= r["periods_week"] <= hi:
                buckets[f"{lo}" if lo == hi else (f"{lo}+" if hi == 999 else f"{lo}–{hi}")] += 1
                break
    dist = [{"range": (f"{lo}" if lo == hi else (f"{lo}+" if hi == 999 else f"{lo}–{hi}")),
             "teachers": buckets[(f"{lo}" if lo == hi else (f"{lo}+" if hi == 999 else f"{lo}–{hi}"))]} for lo, hi in edges]
    balances = [r["balance"] for r in rows if r["balance"] is not None]
    return {"days": days, "teachers": rows, "distribution": dist,
            "summary": {"teachers": len(rows), "teaching": len(loads),
                        "mean": round(statistics.mean(loads), 1) if loads else 0,
                        "stdev": round(statistics.pstdev(loads), 1) if loads else 0,
                        "min": min(loads) if loads else 0, "max": max(loads) if loads else 0,
                        "workload_balance": _balance(loads) if loads else 100.0,
                        "daily_balance": round(statistics.mean(balances), 1) if balances else 100.0,
                        "over_max": sum(1 for r in rows if r["max_periods_week"] and r["periods_week"] > r["max_periods_week"]),
                        "total_gaps": sum(r["gaps"] for r in rows),
                        "max_consecutive": max((r["max_consecutive"] for r in rows), default=0)}}


def room_analytics(entries: list[dict[str, Any]], lk: Lookups) -> dict[str, Any]:
    cls = lk.class_slots()
    capacity = len(cls)
    days = lk.days
    periods = sorted({s.period for s in cls})
    use = Counter(e["room_id"] for e in entries)
    rows = []
    for rid, r in sorted(lk.rooms.items()):
        es = [e for e in entries if e["room_id"] == rid]
        rows.append({"id": rid, "name": r.name, "room_type": r.room_type, "building": r.building or "", "capacity": r.capacity,
                     "uses": use[rid], "utilization": round(100 * use[rid] / capacity, 1) if capacity else 0.0,
                     "per_day": {d: sum(1 for e in es if e["day"] == d) for d in days}})
    heat = {d: {str(p): 0 for p in periods} for d in days}
    for e in entries:
        if e["day"] in heat and str(e["period"]) in heat[e["day"]]:
            heat[e["day"]][str(e["period"])] += 1
    by_type: dict[str, dict[str, Any]] = {}
    for r in rows:
        t = by_type.setdefault(r["room_type"], {"type": r["room_type"], "rooms": 0, "uses": 0, "available": 0})
        t["rooms"] += 1
        t["uses"] += r["uses"]
        t["available"] += capacity
    for t in by_type.values():
        t["utilization"] = round(100 * t["uses"] / t["available"], 1) if t["available"] else 0.0
    ranked = sorted(rows, key=lambda r: (-r["uses"], r["id"]))
    total_avail = capacity * len(rows)
    return {"days": days, "periods": periods, "capacity_per_room": capacity, "rooms": rows, "heatmap": heat,
            "room_count": len(rows), "by_type": sorted(by_type.values(), key=lambda t: -t["utilization"]),
            "most_used": ranked[:5], "least_used": list(reversed(ranked[-5:])) if ranked else [],
            "unused": [r["id"] for r in rows if r["uses"] == 0],
            "summary": {"rooms": len(rows), "uses": len(entries),
                        "utilization": round(100 * len(entries) / total_avail, 1) if total_avail else 0.0,
                        "peak": max(((d, p, n) for d, ps in heat.items() for p, n in ps.items()), key=lambda x: x[2], default=None)}}


def quality(run: models.ScheduleRun, groups: dict[str, Any], teachers: dict[str, Any]) -> dict[str, Any]:
    scores = run.scores or {}
    checks = (run.validation or {}).get("checks", [])
    return {
        "hard_passed": run.hard_passed,
        "hard_checks": [{"id": c.get("constraint_id") or c.get("id"), "label": c.get("label") or c.get("name"),
                         "passed": c.get("passed"), "violations": c.get("violations", 0)} for c in checks],
        "soft_scores": [{"id": t["constraint_id"], "label": t["label"], "score": t["score"], "weight": t["weight"],
                         "penalty": t["penalty"]} for t in scores.get("terms", [])],
        "total_score": run.total_score, "soft_score": scores.get("soft_score"),
        "metrics": scores.get("metrics") or {},
        "compactness": groups["summary"]["compactness"],
        "gap_analysis": {"group_gaps": groups["summary"]["total_gaps"], "groups_with_gaps": groups["summary"]["groups_with_gaps"],
                         "teacher_gaps": teachers["summary"]["total_gaps"]},
        "workload_balance": teachers["summary"]["workload_balance"],
        "daily_balance": teachers["summary"]["daily_balance"],
        "solver_status": run.solver_status, "runtime_seconds": run.runtime_seconds,
    }
