"""Soft-constraint scoring and quality metrics, computed from the schedule entries.

This is a plain-Python re-implementation of the S11–S20 penalty definitions
(it does not read solver variables). The solver's own penalty totals are
compared against these numbers as an extra consistency check.

Score of a term   = round(100 * (1 - penalty / scale)), clamped to 0..100
Total soft score  = weight-averaged term scores (terms with weight 0 ignored)
"""
from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from typing import Any

from .config import SOFT_IDS, SOFT_LABELS
from .problem import Problem

HOW = {
    "S11": "ต่อกลุ่ม: (ช่วงห่างคาบรายวัน max−min ที่เกินค่าต่ำสุดที่เป็นไปได้) + ต่อวิชาทฤษฎี: คาบที่เรียนซ้ำวันเดียวกันเกิน 1",
    "S12": "ต่อกลุ่มต่อวัน: จำนวนคาบว่างระหว่างคาบแรกถึงคาบสุดท้าย",
    "S13": "ต่อครูต่อวัน: จำนวนคาบว่างระหว่างคาบแรกถึงคาบสุดท้าย",
    "S14": "ต่อครู: ช่วงห่างภาระสอนรายวัน (max−min) ที่เกินค่าต่ำสุดที่เป็นไปได้",
    "S15": "ต่อกลุ่ม: จำนวนช่วงที่เรียนทฤษฎีติดกันเกิน {k} คาบ",
    "S16": "ต่อวิชาปฏิบัติ (≥2 คาบ): จำนวนบล็อก 2 คาบติดที่ขาดไปจาก floor(คาบ/2)",
    "S17": "ต่อกลุ่ม: จำนวนครั้งที่คาบติดกันใช้ห้องต่างกัน",
    "S18": "ต่อคาบ: ห้องต่างประเภทจากที่วิชาต้องการ +3, ที่นั่งเหลือทุก 15 ที่ +1 (สูงสุด +3)",
    "S19": "ต่อกลุ่มต่อกลุ่มสาระ (มี ≥2 วิชา): คาบในวันเดียวที่เกิน ceil(คาบรวม/จำนวนวัน)",
    "S20": "ต่อกลุ่มต่อวัน: ความยาววัน (คาบแรก→คาบสุดท้าย) ที่เกิน ceil(คาบต่อสัปดาห์/จำนวนวัน)",
    "SC": "เงื่อนไข soft จาก constraints.csv: preferred ที่ไม่ได้, unavailable ที่ละเมิด, เกินคาบต่อวัน, ติดกัน, fixed_slot ที่ไม่ได้",
}


def _span_gaps(p: Problem, slot_ids: set[str], day: str) -> tuple[int, int, int]:
    """(span, load, gaps) for one entity on one day, measured over teaching slots."""
    ds = p.day_slots(day)
    idx = [i for i, s in enumerate(ds) if s.id in slot_ids]
    if not idx:
        return 0, 0, 0
    span = idx[-1] - idx[0] + 1
    return span, len(idx), span - len(idx)


def soft_penalties(p: Problem, entries: list[dict[str, Any]], max_consecutive_theory: int) -> tuple[dict[str, int], dict[str, list[dict]]]:
    pen: Counter[str] = Counter({k: 0 for k in SOFT_IDS})
    details: dict[str, list[dict]] = defaultdict(list)
    days = p.days
    g_slots: dict[str, set[str]] = defaultdict(set)
    t_slots: dict[str, set[str]] = defaultdict(set)
    a_slots: dict[str, set[str]] = defaultdict(set)
    g_room: dict[tuple[str, str], str] = {}
    slot = {s.id: s for s in p.slots}
    for e in entries:
        g_slots[e["class_id"]].add(e["slot_id"])
        t_slots[e["teacher_id"]].add(e["slot_id"])
        a_slots[e["assignment_id"]].add(e["slot_id"])
        g_room[(e["class_id"], e["slot_id"])] = e["room_id"]
    bg, bt = p.by_group(), p.by_teacher()

    def day_load(ids: set[str], d: str) -> int:
        return sum(1 for s in ids if s in slot and slot[s].day == d)

    for g, al in bg.items():
        week = sum(a.periods for a in al)
        target = p.daily_target(week)
        loads = []
        for d in days:
            span, load, gaps = _span_gaps(p, g_slots[g], d)
            loads.append(load)
            if gaps:
                pen["S12"] += gaps
                details["S12"].append({"class": g, "day": d, "gaps": gaps})
            if span > target:
                pen["S20"] += span - target
                details["S20"].append({"class": g, "day": d, "span": span, "target": target})
        ex = max(0, max(loads) - min(loads) - p.range_baseline(week)) if loads else 0
        if ex:
            pen["S11"] += ex
            details["S11"].append({"class": g, "daily_loads": dict(zip(days, loads)), "excess_range": ex})
        for a in al:
            if p.is_practical(a):
                continue
            for d in days:
                c = day_load(a_slots[a.id], d)
                if c > 1:
                    pen["S11"] += c - 1
                    details["S11"].append({"assignment": a.id, "subject": a.subject_id, "class": g, "day": d, "same_day": c})

    for t in dict.fromkeys([*bt, *t_slots]):
        al = bt.get(t, [])
        loads = []
        for d in days:
            _, load, gaps = _span_gaps(p, t_slots[t], d)
            loads.append(load)
            if gaps:
                pen["S13"] += gaps
                details["S13"].append({"teacher": t, "day": d, "gaps": gaps})
        week = len(t_slots[t]) if t_slots[t] else sum(a.periods for a in al)
        ex = max(0, max(loads) - min(loads) - p.range_baseline(week)) if loads else 0
        if ex:
            pen["S14"] += ex
            details["S14"].append({"teacher": t, "daily_loads": dict(zip(days, loads)), "excess_range": ex})

    k = max_consecutive_theory
    for g, al in bg.items():
        theory_slots = set().union(*[a_slots[a.id] for a in al if not p.is_practical(a)] or [set()])
        for d in days:
            for w in p.runs(d, k + 1):
                if all(s.id in theory_slots for s in w):
                    pen["S15"] += 1
                    details["S15"].append({"class": g, "day": d, "from_period": w[0].period, "length": k + 1})

    for a in p.assignments:
        if not p.is_practical(a) or a.periods < 2:
            continue
        pairs = sum(1 for d in days for s1, s2 in p.adjacent_pairs(d) if s1.id in a_slots[a.id] and s2.id in a_slots[a.id])
        deficit = max(0, a.periods // 2 - pairs)
        if deficit:
            pen["S16"] += deficit
            details["S16"].append({"assignment": a.id, "subject": a.subject_id, "class": a.group_id, "missing_blocks": deficit})

    for g in bg:
        for d in days:
            for s1, s2 in p.adjacent_pairs(d):
                r1, r2 = g_room.get((g, s1.id)), g_room.get((g, s2.id))
                if r1 and r2 and r1 != r2:
                    pen["S17"] += 1
                    details["S17"].append({"class": g, "day": d, "periods": [s1.period, s2.period], "rooms": [r1, r2]})

    amap = {a.id: a for a in p.assignments}
    for e in entries:
        a, r = amap.get(e["assignment_id"]), p.rooms.get(e["room_id"])
        if a and r:
            c = p.room_cost(a, r)
            if c:
                pen["S18"] += c
                details["S18"].append({"assignment": a.id, "slot": e["slot_id"], "room": r.id, "cost": c})

    for (g, dept), al in p.related_groups().items():
        target = p.daily_target(sum(a.periods for a in al))
        for d in days:
            c = sum(day_load(a_slots[a.id], d) for a in al)
            if c > target:
                pen["S19"] += c - target
                details["S19"].append({"class": g, "department": dept, "day": d, "periods": c, "target": target})

    key_of = {"teacher": "teacher_id", "class": "class_id", "room": "room_id", "subject": "subject_id"}
    for r in p.soft_rules():
        mine = [e for e in entries if e[key_of[r.target_type]] == r.target_id]
        add = 0
        if r.kind == "unavailable":
            add = sum(1 for e in mine if e["slot_id"] in r.slots)
        elif r.kind == "preferred" and r.slots:
            total = sum(a.periods for a in p.assignments_of_target(r.target_type, r.target_id))
            add = max(0, min(total, len(r.slots)) - sum(1 for e in mine if e["slot_id"] in r.slots))
        elif r.kind == "max_periods_per_day" and r.value and str(r.value).isdigit():
            add = sum(max(0, n - int(r.value)) for n in Counter(e["day"] for e in mine).values())
        elif r.kind == "no_consecutive":
            for a in p.assignments_of_target(r.target_type, r.target_id):
                add += sum(1 for d in days for s1, s2 in p.adjacent_pairs(d) if s1.id in a_slots[a.id] and s2.id in a_slots[a.id])
        elif r.kind == "fixed_slot":
            for sid in r.slots:
                if not any(e["slot_id"] == sid and (r.target_type != "class" or not r.value or e["subject_id"] == r.value) for e in mine):
                    add += 1
        if add:
            pen["SC"] += add
            details["SC"].append({"rule": r.id, "kind": r.kind, "target": f"{r.target_type} {r.target_id}", "penalty": add})
    return dict(pen), dict(details)


def score_schedule(p: Problem, entries: list[dict[str, Any]], weights: dict[str, int], max_consecutive_theory: int,
                   hard_passed: bool, hard_checks: list[dict] | None = None,
                   solver_penalties: dict[str, int] | None = None) -> dict[str, Any]:
    pen, details = soft_penalties(p, entries, max_consecutive_theory)
    scales = p.penalty_scales(max_consecutive_theory)
    terms = []
    wsum = wtot = 0.0
    for k in SOFT_IDS:
        sc = max(0, min(100, round(100 * (1 - pen[k] / scales[k]))))
        w = weights.get(k, 0)
        if w:
            wsum += w * sc
            wtot += w
        terms.append({"constraint_id": k, "label": SOFT_LABELS[k],
                      "how": HOW[k].format(k=max_consecutive_theory), "penalty": pen[k], "scale": scales[k],
                      "score": sc, "weight": w,
                      "solver_penalty": (solver_penalties or {}).get(k),
                      "details": details.get(k, [])[:50]})
    if p.dynamic:  # Phase 3: soft dynamic constraints
        from .constraints import score_dynamic
        for t in score_dynamic(p, entries):
            t["solver_penalty"] = (solver_penalties or {}).get(t["constraint_id"])
            if t["weight"]:
                wsum += t["weight"] * t["score"]
                wtot += t["weight"]
            terms.append(t)
    soft_total = round(wsum / wtot, 1) if wtot else 100.0
    metrics = quality_metrics(p, entries, pen, hard_checks)
    return {
        "total_score": soft_total if hard_passed else 0.0,
        "soft_score": soft_total,
        "hard_passed": hard_passed,
        "terms": terms,
        "metrics": metrics,
        "penalty_consistency": all(t["solver_penalty"] is None or t["solver_penalty"] >= t["penalty"] for t in terms),
    }


def quality_metrics(p: Problem, entries: list[dict[str, Any]], pen: dict[str, int], hard_checks: list[dict] | None) -> dict[str, Any]:
    days = p.days
    # constraint satisfaction
    hard_ok = sum(1 for c in (hard_checks or []) if c["passed"])
    hard_total = len(hard_checks or []) or 10
    # teacher workload balance: 100 * (1 - mean coefficient of variation of daily loads)
    cvs = []
    for t in dict.fromkeys([*p.by_teacher(), *(e["teacher_id"] for e in entries)]):
        loads = [sum(1 for e in entries if e["teacher_id"] == t and e["day"] == d) for d in days]
        mean = statistics.mean(loads) if loads else 0
        if mean > 0:
            cvs.append(statistics.pstdev(loads) / mean)
    teacher_balance = round(100 * max(0.0, 1 - (statistics.mean(cvs) if cvs else 0)), 1)
    # student gaps and compactness (groups)
    spans = loads_total = gaps = 0
    g_slots: dict[str, set[str]] = defaultdict(set)
    for e in entries:
        g_slots[e["class_id"]].add(e["slot_id"])
    for g in p.groups:
        for d in days:
            s, l, gp = _span_gaps(p, g_slots[g], d)
            spans += s
            loads_total += l
            gaps += gp
    student_gap = round(100 * (1 - gaps / spans), 1) if spans else 100.0
    compactness = round(100 * loads_total / spans, 1) if spans else 100.0
    # room utilisation
    room_slots = len(p.rooms) * len(p.slots)
    used = len({(e["room_id"], e["slot_id"]) for e in entries})
    by_type: dict[str, dict[str, float]] = {}
    for rt in sorted({r.type for r in p.rooms.values()}):
        ids = {r.id for r in p.rooms.values() if r.type == rt}
        u = len({(e["room_id"], e["slot_id"]) for e in entries if e["room_id"] in ids})
        by_type[rt] = {"used": u, "available": len(ids) * len(p.slots),
                       "pct": round(100 * u / (len(ids) * len(p.slots)), 1) if ids and p.slots else 0.0}
    # practical blocks
    desired = sum(a.periods // 2 for a in p.assignments if p.is_practical(a) and a.periods >= 2)
    practical = round(100 * (desired - pen.get("S16", 0)) / desired, 1) if desired else 100.0
    return {
        "constraint_satisfaction": {"hard_passed": hard_ok, "hard_total": hard_total,
                                    "pct": round(100 * hard_ok / hard_total, 1)},
        "teacher_workload_balance": teacher_balance,
        "student_gap_score": student_gap,
        "room_utilization": {"pct": round(100 * used / room_slots, 1) if room_slots else 0.0, "used": used,
                             "available": room_slots, "by_type": by_type},
        "schedule_compactness": compactness,
        "practical_block_quality": practical,
    }
