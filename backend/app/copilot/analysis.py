"""Read-only schedule analytics. Pure Python over (Problem, entries): the numbers the AI explains
come from here, never from the AI itself."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from ..engine.problem import Problem

DAY_TH = {"MON": "จันทร์", "TUE": "อังคาร", "WED": "พุธ", "THU": "พฤหัสบดี", "FRI": "ศุกร์", "SAT": "เสาร์", "SUN": "อาทิตย์"}


def _runs(p: Problem, day: str, periods: set[int]) -> list[list[int]]:
    adj = {a.period for a, _ in p.adjacent_pairs(day)}
    out, cur = [], []
    for q in sorted(periods):
        if cur and cur[-1] in adj and q == cur[-1] + 1:
            cur.append(q)
        else:
            if cur:
                out.append(cur)
            cur = [q]
    if cur:
        out.append(cur)
    return out


def _gaps(p: Problem, day: str, periods: set[int]) -> int:
    ds = [s.period for s in p.day_slots(day)]
    idx = [i for i, q in enumerate(ds) if q in periods]
    return (idx[-1] - idx[0] + 1 - len(idx)) if idx else 0


def teacher_workload(p: Problem, entries, teacher_id: str | None = None) -> dict[str, Any]:
    rows = []
    for t in p.teachers.values():
        if teacher_id and t.id != teacher_id:
            continue
        mine = [e for e in entries if e["teacher_id"] == t.id]
        per_day = Counter(e["day"] for e in mine)
        loads = [per_day.get(d, 0) for d in p.days]
        rows.append({"teacher_id": t.id, "name": t.name, "periods": len(mine), "max_per_week": t.max_per_week,
                     "utilization_pct": round(100 * len(mine) / t.max_per_week, 1) if t.max_per_week else None,
                     "daily": dict(zip(p.days, loads)), "max_daily": max(loads, default=0),
                     "daily_range": (max(loads) - min(loads)) if loads else 0})
    rows.sort(key=lambda r: (-r["periods"], r["teacher_id"]))
    return {"type": "teacher_workload", "rows": rows,
            "highlights": {"heaviest": rows[0] if rows else None, "lightest": rows[-1] if rows else None,
                           "most_unbalanced": max(rows, key=lambda r: r["daily_range"]) if rows else None}}


def gaps(p: Problem, entries, who: str, ident: str | None = None) -> dict[str, Any]:
    key = "class_id" if who == "group" else "teacher_id"
    pool = p.groups if who == "group" else p.teachers
    rows = []
    for eid in pool:
        if ident and eid != ident:
            continue
        mine = [e for e in entries if e[key] == eid]
        by = defaultdict(set)
        for e in mine:
            by[e["day"]].add(e["period"])
        per_day = {d: _gaps(p, d, by.get(d, set())) for d in p.days}
        rows.append({"id": eid, "name": pool[eid].name, "total_gaps": sum(per_day.values()), "gaps_by_day": per_day,
                     "periods": len(mine)})
    rows.sort(key=lambda r: (-r["total_gaps"], r["id"]))
    return {"type": "student_gaps" if who == "group" else "teacher_gaps", "rows": rows,
            "total_gaps": sum(r["total_gaps"] for r in rows)}


def consecutive_teaching(p: Problem, entries, threshold: int = 3) -> dict[str, Any]:
    rows = []
    for t in p.teachers.values():
        by = defaultdict(set)
        for e in entries:
            if e["teacher_id"] == t.id:
                by[e["day"]].add(e["period"])
        longest, where, over = 0, None, []
        for d, ps in by.items():
            for r in _runs(p, d, ps):
                if len(r) > longest:
                    longest, where = len(r), {"day": d, "from_period": r[0], "to_period": r[-1]}
                if len(r) > threshold:
                    over.append({"day": d, "from_period": r[0], "to_period": r[-1], "length": len(r)})
        rows.append({"teacher_id": t.id, "name": t.name, "longest_run": longest, "longest_at": where, "over_threshold": over})
    rows.sort(key=lambda r: (-r["longest_run"], r["teacher_id"]))
    return {"type": "consecutive_teaching", "threshold": threshold, "rows": rows,
            "flagged": [r for r in rows if r["over_threshold"]]}


def room_utilization(p: Problem, entries) -> dict[str, Any]:
    used = Counter(e["room_id"] for e in entries)
    total = len(p.slots)
    rows = [{"room_id": r.id, "name": r.name, "type": r.type, "periods_used": used.get(r.id, 0), "available_periods": total,
             "utilization_pct": round(100 * used.get(r.id, 0) / total, 1) if total else 0.0} for r in p.rooms.values()]
    rows.sort(key=lambda r: (r["periods_used"], r["room_id"]))
    return {"type": "room_utilization", "rows": rows, "least_used": rows[0] if rows else None,
            "most_used": rows[-1] if rows else None, "unused": [r["room_id"] for r in rows if r["periods_used"] == 0]}


def free_rooms(p: Problem, entries, days: list[str] | None = None) -> dict[str, Any]:
    busy: dict[str, set[str]] = {}
    for e in entries:
        busy.setdefault(e["slot_id"], set()).add(e["room_id"])
    want = [d for d in (days or p.days) if d in p.days]
    by_day = {d: {s.period: sorted(r for r in p.rooms if r not in busy.get(s.id, set())) for s in p.day_slots(d)} for d in want}
    counts = {d: sum(len(v) for v in per.values()) for d, per in by_day.items()}
    return {"type": "free_rooms", "days": want, "free_by_day": by_day, "free_room_periods": counts,
            "rooms_total": len(p.rooms)}


def free_periods(p: Problem, entries, group_id: str | None = None, teacher_id: str | None = None,
                 days: list[str] | None = None) -> dict[str, Any]:
    if group_id:
        key, ident = "class_id", group_id
    elif teacher_id:
        key, ident = "teacher_id", teacher_id
    else:  # Phase 5: no group/teacher -> free ROOMS per day/period (e.g. "หาห้องว่างวันพุธ")
        return free_rooms(p, entries, days)
    busy = {e["slot_id"] for e in entries if e[key] == ident}
    return {"type": "free_periods", "entity": ident,
            "free_by_day": {d: [s.period for s in p.day_slots(d) if s.id not in busy] for d in p.days}}


def summary(p: Problem, entries, run=None) -> dict[str, Any]:
    gaps_g = gaps(p, entries, "group")
    gaps_t = gaps(p, entries, "teacher")
    load = teacher_workload(p, entries)
    rooms = room_utilization(p, entries)
    out = {"type": "summary", "lessons": len(entries), "groups": len(p.groups), "teachers": len(p.teachers),
           "rooms": len(p.rooms), "student_gaps_total": gaps_g["total_gaps"], "teacher_gaps_total": gaps_t["total_gaps"],
           "busiest_teacher": load["highlights"]["heaviest"], "least_used_room": rooms["least_used"],
           "active_dynamic_constraints": [{"id": c.inst.id, "description": c.describe(), "hard": c.inst.hard} for c in p.dynamic]}
    if run is not None:
        out.update(run_id=run.id, solver_status=run.solver_status, total_score=run.total_score, hard_passed=run.hard_passed,
                   runtime_seconds=run.runtime_seconds,
                   weakest_soft_terms=sorted(({"id": t["constraint_id"], "label": t["label"], "score": t["score"]}
                                              for t in (run.scores or {}).get("terms", []) if t.get("weight")),
                                             key=lambda t: t["score"])[:3])
    return out


def run_analysis(kind: str, p: Problem, entries, params: dict[str, Any], run=None) -> dict[str, Any]:
    if kind == "summary":
        return summary(p, entries, run)
    if kind == "teacher_workload":
        return teacher_workload(p, entries, params.get("teacher_id"))
    if kind == "student_gaps":
        return gaps(p, entries, "group", params.get("group_id"))
    if kind == "teacher_gaps":
        return gaps(p, entries, "teacher", params.get("teacher_id"))
    if kind == "room_utilization":
        return room_utilization(p, entries)
    if kind == "consecutive_teaching":
        th = params.get("threshold", 3)
        return consecutive_teaching(p, entries, th if isinstance(th, int) and 2 <= th <= 8 else 3)
    if kind == "free_periods":
        d = params.get("days")
        return free_periods(p, entries, params.get("group_id"), params.get("teacher_id"),
                            [x for x in d if isinstance(x, str)] if isinstance(d, list) else None)
    raise ValueError(kind)


def explain_assignment(p: Problem, entries, group_id: str, subject_id: str) -> dict[str, Any]:
    a = next((x for x in p.assignments if x.group_id == group_id and x.subject_id == subject_id), None)
    if a is None:
        return {"type": "assignment", "found": False}
    mine = sorted((e for e in entries if e["assignment_id"] == a.id), key=lambda e: e["slot_id"])
    tb = p.blocked("teacher", a.teacher_id)
    gb = p.blocked("class", a.group_id)
    rooms = p.eligible_rooms(a)
    dyn = [c.describe() for c in p.dynamic if c.inst.hard and a.id in c.spec.forbidden_slots(c.params, p)]
    return {"type": "assignment", "found": True, "assignment": a.id, "group": group_id, "subject": subject_id,
            "teacher": a.teacher_id, "periods_required": a.periods,
            "placed": [{"day": e["day"], "period": e["period"], "room": e["room_id"]} for e in mine],
            "teacher_unavailable_slots": sorted(tb), "group_unavailable_slots": sorted(gb),
            "eligible_rooms": [r.id for r in rooms], "restricting_dynamic_constraints": dyn,
            "is_practical": p.subjects[subject_id].practical}


def explain_solver(run, p: Problem) -> dict[str, Any]:
    terms = [t for t in (run.scores or {}).get("terms", []) if t.get("weight")]
    terms.sort(key=lambda t: t["score"])
    return {"type": "solver_result", "solver_status": run.solver_status, "runtime_seconds": run.runtime_seconds,
            "objective_value": run.objective_value, "best_bound": run.best_bound, "total_score": run.total_score,
            "hard_passed": run.hard_passed,
            "optimality": ("พิสูจน์แล้วว่าเป็นคำตอบที่ดีที่สุดตาม Objective" if run.solver_status == "OPTIMAL" else
                           "เป็นคำตอบที่ใช้ได้ แต่ยังไม่พิสูจน์ว่าดีที่สุดภายในเวลาที่กำหนด" if run.solver_status == "FEASIBLE" else ""),
            "objective": "Solver ลดผลรวมถ่วงน้ำหนักของคะแนนปรับ (penalty) ของ S11–S20 และเงื่อนไข soft โดยเงื่อนไข hard ต้องผ่านทั้งหมดเสมอ",
            "weakest_terms": [{"id": t["constraint_id"], "label": t["label"], "score": t["score"], "weight": t["weight"]} for t in terms[:4]],
            "strongest_terms": [{"id": t["constraint_id"], "label": t["label"], "score": t["score"]} for t in terms[-3:]],
            "active_dynamic_constraints": [c.describe() for c in p.dynamic if c.inst.hard]}
