"""Fast heuristic timetable builder ("โหมดเร็ว") with CP-SAT as the safety net.

Heuristic-based constraint scheduling: lessons are placed one by one, hardest assignment first; each lesson goes to
the first slot that breaks no hard rule (teacher / group / room clashes, unavailability, weekly teacher limit, room fit,
back-to-back limit, per-day limits). When a lesson fits nowhere the whole pass restarts with a new random order.
It finishes in well under a second on the bundled sample sets, but it neither optimises nor proves anything, so:

* the result is only used if the independent validator passes it;
* anything the heuristic does not model (fixed slots, no-consecutive rules, dynamic constraints, rules on subjects)
  or any failure falls back to the full CP-SAT solve, with the reason recorded in `stats["fallback"]`.

Methods (SolverConfig.method): "fast" = heuristic only; "balanced" = heuristic, then CP-SAT polishes for a few seconds
and the better of the two valid timetables is kept; "thorough" = CP-SAT only (the previous behaviour).
"""
from __future__ import annotations

import random
import time
from collections import defaultdict
from typing import Any

from .config import SolverConfig
from .metrics import score_schedule
from .problem import Problem
from .schedule_validator import validate_schedule
from .solver import Entry, SolveResult, solve

HEURISTIC_SECONDS = 8.0          # give up (and fall back to CP-SAT) after this long
POLISH_MAX_PERIODS = 150         # "balanced" only polishes small data: measured on 270 and 810 periods it never beat the
                                 # heuristic within 10-30 s and only added 13-26 s of waiting


def unsupported_reason(p: Problem) -> str | None:
    """Why the heuristic cannot be trusted with this problem (None = it can try)."""
    if p.no_student_gaps:
        return "เปิดโหมดห้ามมีคาบว่างระหว่างวัน"
    if p.subject_blocks:
        return "เปิดโหมดจัดวิชาเป็นก้อนต่อเนื่อง"
    if any(a.joint for a in p.assignments):
        return "มีวิชาเรียนรวมหลายกลุ่ม"
    if p.dynamic:
        return "มีเงื่อนไขแบบ dynamic (น้องไทม์/ข้อเสนอ)"
    for r in p.rules:
        if not r.hard:
            continue
        if r.kind in ("fixed_slot", "no_consecutive"):
            return f"มีกฎบังคับชนิด {r.kind}"
        if r.kind == "unavailable" and r.target_type == "subject":
            return "มีกฎห้ามวิชาในช่วงเวลา (unavailable ระดับวิชา)"
        if r.kind == "max_periods_per_day" and r.target_type not in ("teacher", "class"):
            return f"กฎจำกัดคาบต่อวันระดับ {r.target_type}"
    return None


def build(p: Problem, max_run: int, seed: int, seconds: float = HEURISTIC_SECONDS) -> tuple[list[Entry], int, int, int]:
    """Returns (entries, placed, total, attempts). Stops at the first complete timetable or when time is up."""
    rnd = random.Random(seed)
    slots = {s.id: s for s in p.slots}
    days = p.days
    by_day = {d: p.day_slots(d) for d in days}
    pos = {s.id: i for d in days for i, s in enumerate(by_day[d])}
    blocked_t = {t: set(p.blocked("teacher", t)) for t in p.teachers}
    blocked_g = {g: set(p.blocked("class", g)) for g in p.groups}
    blocked_r = {r: set(p.blocked("room", r)) for r in p.rooms}
    day_cap: dict[tuple[str, str], int] = {}
    for r in p.hard_rules("max_periods_per_day"):
        try:
            day_cap[(r.target_type, r.target_id)] = int(float(r.value))
        except (TypeError, ValueError):
            pass
    rooms_of = {a.id: sorted(p.eligible_rooms(a), key=lambda r: p.room_cost(a, r)) for a in p.assignments}
    total = sum(a.periods for a in p.assignments)
    t0 = time.perf_counter()
    best: tuple[list[Entry], int, int] = ([], 0, 0)
    attempt = 0
    while time.perf_counter() - t0 < seconds:
        attempt += 1
        relax = attempt > 3                      # later attempts allow two lessons of one subject on a day
        tb: set[tuple[str, str]] = set()
        gb: set[tuple[str, str]] = set()
        rb: set[tuple[str, str]] = set()
        t_load: dict[str, int] = defaultdict(int)
        t_day: dict[tuple[str, str], int] = defaultdict(int)
        g_day: dict[tuple[str, str], int] = defaultdict(int)
        g_slots: dict[str, set[str]] = defaultdict(set)
        entries: list[Entry] = []
        placed = 0
        order = sorted(p.assignments, key=lambda a: (-a.periods, len(rooms_of[a.id]), rnd.random()))
        if attempt > 1:
            order = sorted(order, key=lambda a: (-a.periods // 2, rnd.random()))
        complete = True
        for a in order:
            opts = list(a.teacher_options)
            rnd.shuffle(opts)
            opts.sort(key=lambda t: t_load[t])
            teacher = opts[0]
            used_days: dict[str, int] = defaultdict(int)
            for _ in range(a.periods):
                day_order = sorted(days, key=lambda d: (used_days[d] > (1 if relax else 0), g_day[(a.group_id, d)], rnd.random()))
                done = False
                for d in day_order:
                    if (("teacher", teacher) in day_cap and t_day[(teacher, d)] >= day_cap[("teacher", teacher)]) or \
                       (("class", a.group_id) in day_cap and g_day[(a.group_id, d)] >= day_cap[("class", a.group_id)]):
                        continue
                    cand = by_day[d][:]
                    mine = [pos[o] for o in g_slots[a.group_id] if slots[o].day == d]

                    def key(s):
                        near = any(abs(pos[s.id] - i) == 1 for i in mine)
                        return (0 if near else 1, s.period + rnd.random() * 1.5)
                    cand.sort(key=key)
                    for s in cand:
                        sid = s.id
                        if (teacher, sid) in tb or (a.group_id, sid) in gb or sid in blocked_t[teacher] or sid in blocked_g[a.group_id]:
                            continue
                        if t_load[teacher] >= p.teachers[teacher].max_per_week:
                            continue
                        if max_run:
                            run, i = 1, pos[sid]
                            for step in (-1, 1):
                                j = i + step
                                while 0 <= j < len(by_day[d]) and by_day[d][j].id in g_slots[a.group_id] \
                                        and abs(by_day[d][j].period - by_day[d][j - step].period) == 1:
                                    run += 1
                                    j += step
                            if run > max_run:
                                continue
                        room = next((r for r in rooms_of[a.id] if (r.id, sid) not in rb and sid not in blocked_r[r.id]), None)
                        if room is None:
                            continue
                        tb.add((teacher, sid)); gb.add((a.group_id, sid)); rb.add((room.id, sid))
                        t_load[teacher] += 1; t_day[(teacher, d)] += 1; g_day[(a.group_id, d)] += 1
                        g_slots[a.group_id].add(sid); used_days[d] += 1
                        entries.append(Entry(a.id, sid, room.id, teacher if a.flexible else None))
                        placed += 1
                        done = True
                        break
                    if done:
                        break
                if not done:
                    complete = False
        if placed > best[1]:
            best = (entries, placed, attempt)
        if complete:
            return entries, placed, total, attempt
    return best[0], best[1], total, attempt


def _dicts(p: Problem, entries: list[Entry]) -> list[dict[str, Any]]:
    amap = {a.id: a for a in p.assignments}
    smap = {s.id: s for s in p.slots}
    return [{"assignment_id": e.assignment_id, "teacher_id": e.teacher_id or amap[e.assignment_id].teacher_id,
             "subject_id": amap[e.assignment_id].subject_id, "class_id": amap[e.assignment_id].group_id, "room_id": e.room_id,
             "slot_id": e.slot_id, "day": smap[e.slot_id].day, "period": smap[e.slot_id].period} for e in entries]


def _check(p: Problem, cfg: SolverConfig, entries: list[Entry]) -> tuple[bool, float]:
    """(passes the independent validator, soft score 0-100)."""
    ds = _dicts(p, entries)
    vr = validate_schedule(p, ds, allow_general_in_special_rooms=cfg.allow_general_in_special_rooms)
    if not vr.passed:
        return False, 0.0
    return True, score_schedule(p, ds, cfg.weights(), cfg.max_consecutive_theory, True, vr.checks)["soft_score"]


def solve_by_method(p: Problem, cfg: SolverConfig, hint: list[dict[str, Any]] | None = None, on_solver: Any = None) -> SolveResult:
    """Entry point used by the scheduling worker. Same contract as engine.solve()."""
    if cfg.method == "thorough" or hint:        # a warm-start re-solve (proposals) keeps its own stability objective
        return solve(p, cfg, hint=hint, on_solver=on_solver)
    t0 = time.perf_counter()
    p.max_consecutive_periods = cfg.max_consecutive_periods
    p.subject_blocks = cfg.subject_blocks
    p.ignore_joint_capacity = cfg.ignore_joint_capacity
    p.no_student_gaps = cfg.no_student_gaps
    reason = unsupported_reason(p)
    entries: list[Entry] = []
    attempts = 0
    if reason is None:
        entries, placed, total, attempts = build(p, cfg.max_consecutive_periods, cfg.random_seed)
        if placed < total:
            reason = f"วางได้ {placed}/{total} คาบ"
        else:
            ok, score = _check(p, cfg, entries)
            if not ok:
                reason = "ตารางที่ได้ไม่ผ่านตัวตรวจซ้ำ"
    if reason is not None:
        r = solve(p, cfg, hint=None, on_solver=on_solver)
        r.stats = {**r.stats, "method": "cpsat", "fallback": reason}
        r.message = f"จัดแบบเร็วไม่ได้ ({reason}) จึงใช้ CP-SAT แทน — {r.message}"
        return r
    secs = round(time.perf_counter() - t0, 3)
    fast = SolveResult(status="FEASIBLE", entries=entries, wall_time=secs,
                       stats={"method": "heuristic", "attempts": attempts, "heuristic_seconds": secs, "soft_score": score,
                              "timed_out": False, "solve_seconds": secs},
                       message=f"จัดแบบเร็ว (heuristic) ใน {secs:g} วินาที — ตารางผ่านทุกกฎ แต่ยังไม่ได้ปรับให้ดีที่สุด")
    if cfg.method == "fast":
        return fast
    if sum(a.periods for a in p.assignments) > POLISH_MAX_PERIODS:
        fast.stats["polish"] = "skipped_large"
        fast.message += " (ข้อมูลขนาดใหญ่ จึงไม่ปรับต่อด้วย CP-SAT)"
        return fast
    # balanced: let CP-SAT polish for a few seconds; keep whichever valid timetable scores better
    polish = cfg.model_copy(update={"time_limit_seconds": min(cfg.time_limit_seconds, cfg.polish_seconds)})
    r = solve(p, polish, hint=_dicts(p, entries), on_solver=on_solver)
    if r.entries:
        ok, s2 = _check(p, cfg, r.entries)
        if ok and s2 > score:
            r.stats = {**r.stats, "method": "heuristic+cpsat", "heuristic_seconds": secs, "heuristic_score": score, "soft_score": s2}
            r.message = f"จัดแบบเร็วแล้วปรับต่อด้วย CP-SAT ({score:g} → {s2:g} คะแนน) — {r.message}"
            r.wall_time = round(time.perf_counter() - t0, 3)
            return r
    fast.stats["polish"] = "no_better"
    fast.message += " (ลองปรับต่อด้วย CP-SAT แล้วไม่ดีกว่า)"
    fast.wall_time = round(time.perf_counter() - t0, 3)
    return fast
