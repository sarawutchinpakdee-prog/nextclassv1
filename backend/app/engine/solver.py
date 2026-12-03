"""CP-SAT model for Next Class.

Decision variables
  x[a, s]      assignment a (teacher+subject+group) is taught in teaching slot s
  y[a, s, r]   ... and it uses room r (only rooms allowed by H10)

Hard constraints H01–H10 are posted as model constraints; soft constraints
S11–S20 (+ SC for soft rows of constraints.csv) become penalty expressions
combined in a normalised weighted objective.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from ortools.sat.python import cp_model

from .config import SOFT_IDS, SolverConfig
from .constraints import post_dynamic
from .problem import Assignment, Problem

STATUS_NAMES = {
    cp_model.OPTIMAL: "OPTIMAL",
    cp_model.FEASIBLE: "FEASIBLE",
    cp_model.INFEASIBLE: "INFEASIBLE",
    cp_model.UNKNOWN: "UNKNOWN",
    cp_model.MODEL_INVALID: "MODEL_INVALID",
}


@dataclass
class Entry:
    assignment_id: str
    slot_id: str
    room_id: str
    teacher_id: str | None = None   # set when the solver chose the teacher (flexible assignment)


@dataclass
class SolveResult:
    status: str
    entries: list[Entry] = field(default_factory=list)
    objective: float | None = None
    best_bound: float | None = None
    wall_time: float = 0.0
    solver_penalties: dict[str, int] = field(default_factory=dict)  # as the solver sees them (for cross-checking)
    stats: dict[str, Any] = field(default_factory=dict)
    message: str = ""
    conflict_core: list[dict[str, Any]] = field(default_factory=list)


class _Builder:
    def __init__(self, p: Problem, cfg: SolverConfig, diagnose: bool = False) -> None:
        self.p, self.cfg, self.diagnose = p, cfg, diagnose
        self.m = cp_model.CpModel()
        self.x: dict[tuple[str, str], cp_model.IntVar] = {}
        self.y: dict[tuple[str, str, str], cp_model.IntVar] = {}
        # flexible assignments (several candidate teachers): z[a, t] = teacher t teaches a,
        # w[a, t, s] = a is taught in slot s by teacher t (sum_t w == x, w <= z)
        self.z: dict[tuple[str, str], cp_model.IntVar] = {}
        self.w: dict[tuple[str, str, str], cp_model.IntVar] = {}
        self.assumptions: dict[int, dict[str, Any]] = {}  # literal index -> description
        self.assumption_lits: list = []
        self.penalties: dict[str, list[tuple[int, Any]]] = defaultdict(list)  # term -> [(coef, expr)]
        self.slot_index = {s.id: s for s in p.slots}
        self.dyn_coefs: dict[str, int] = {}

    # ----------------------------------------------------------- helpers
    def _lit(self, key: str, info: dict[str, Any]) -> cp_model.IntVar:
        lit = self.m.NewBoolVar(f"assume_{key}")
        self.assumptions[lit.Index()] = info
        self.assumption_lits.append(lit)
        return lit

    def _room_blocked(self, rid: str) -> dict[str, str]:
        if not hasattr(self, "_rb"):
            self._rb = {r: self.p.blocked("room", r) for r in self.p.rooms}
        return self._rb[rid]

    def _y_index(self) -> None:
        """Index room variables by (slot, room) and (group, slot, room)."""
        self.y_sr: dict[tuple[str, str], list] = defaultdict(list)
        self.y_gsr: dict[tuple[str, str, str], list] = defaultdict(list)
        gid = {a.id: a.group_id for a in self.p.assignments}
        follower = {a.id for a in self.p.assignments if not a.joint_lead}   # joint lesson: one room booking
        for (aid, sid, rid), v in self.y.items():
            if aid not in follower:
                self.y_sr[(sid, rid)].append(v)
            self.y_gsr[(gid[aid], sid, rid)].append(v)

    def _xs(self, a: Assignment, slot_ids) -> list:
        return [self.x[(a.id, s)] for s in slot_ids if (a.id, s) in self.x]

    def _occ(self, assigns: list[Assignment], slot_id: str):
        return sum(self._xs_one(a, slot_id) for a in assigns)

    def _xs_one(self, a: Assignment, slot_id: str):
        return self.x.get((a.id, slot_id), 0)

    def _bool_eq(self, expr, name: str):
        v = self.m.NewBoolVar(name)
        self.m.Add(v == expr)
        return v

    # ----------------------------------------------------------- variables
    def variables(self) -> None:
        p = self.p
        for a in p.assignments:
            # H07 allowed days/periods: only teaching slots. H08/H09: drop blocked slots
            # (in diagnose mode keep them and block through assumption literals instead).
            blocked: dict[str, str] = {}
            if not self.diagnose:
                if not a.flexible:   # flexible: per candidate teacher in _teacher_choice
                    blocked.update(p.blocked("teacher", a.teacher_id))
                blocked.update(p.blocked("class", a.group_id))
                blocked.update(p.blocked("subject", a.subject_id))
            rooms = p.eligible_rooms(a)  # H10
            for s in p.slots:
                if s.id in blocked:
                    continue
                room_ok = [r for r in rooms if self.diagnose or s.id not in self._room_blocked(r.id)]
                if not room_ok:
                    continue
                xv = self.m.NewBoolVar(f"x_{a.id}_{s.id}")
                self.x[(a.id, s.id)] = xv
                ys = []
                for r in room_ok:
                    yv = self.m.NewBoolVar(f"y_{a.id}_{s.id}_{r.id}")
                    self.y[(a.id, s.id, r.id)] = yv
                    ys.append(yv)
                self.m.Add(sum(ys) == xv)  # exactly one room when taught
            if a.flexible:
                self._teacher_choice(a)

    def _teacher_choice(self, a: Assignment) -> None:
        """One teacher from a.candidates teaches every period of a; a slot can only be taught by a
        candidate who is available then (H08, teacher 'unavailable' rows)."""
        p = self.p
        cands = [t for t in a.candidates if t in p.teachers]
        zs = []
        for t in cands:
            zv = self.m.NewBoolVar(f"z_{a.id}_{t}")
            self.z[(a.id, t)] = zv
            zs.append(zv)
        self.m.AddExactlyOne(zs)
        for t in cands:
            blocked = p.blocked("teacher", t)
            for s in p.slots:
                xv = self.x.get((a.id, s.id))
                if xv is None or s.id in blocked:
                    continue
                wv = self.m.NewBoolVar(f"w_{a.id}_{t}_{s.id}")
                self.m.AddImplication(wv, self.z[(a.id, t)])
                self.w[(a.id, t, s.id)] = wv
        for s in p.slots:
            xv = self.x.get((a.id, s.id))
            if xv is not None:
                self.m.Add(sum(self.w.get((a.id, t, s.id), 0) for t in cands) == xv)

    def _t_occ_terms(self, t: str, slot_id: str) -> list:
        """Lessons of teacher t in a slot: fixed assignments' x plus flexible assignments' w."""
        if not hasattr(self, "_bt_fixed"):
            self._bt_fixed, self._bt_flex = self.p.by_teacher(), self.p.flexible_by_teacher()
        out = [self.x[(a.id, slot_id)] for a in self._bt_fixed.get(t, []) if (a.id, slot_id) in self.x]
        out += [self.w[(a.id, t, slot_id)] for a in self._bt_flex.get(t, []) if (a.id, t, slot_id) in self.w]
        return out

    def _t_week(self, t: str):
        """Weekly load of teacher t (expression)."""
        slot_ids = [s.id for s in self.p.slots]
        fixed = [v for a in self.p.by_teacher().get(t, []) for v in self._xs(a, slot_ids)]
        flex = [a.periods * self.z[(a.id, t)] for a in self.p.flexible_by_teacher().get(t, []) if (a.id, t) in self.z]
        return sum(fixed) + sum(flex)

    # ----------------------------------------------------------- block sessions
    def _session_blocks(self) -> None:
        """subject_blocks: each assignment is a few whole blocks of back-to-back periods (start variables per block)."""
        p, m = self.p, self.m
        for a in p.assignments:
            if not a.joint_lead or a.periods < 2:      # joint followers copy the lead
                continue
            covering: dict[str, list] = defaultdict(list)
            for j, length in enumerate(p.session_lengths(a)):
                starts = []
                for d in p.days:
                    ds = p.day_slots(d)
                    for i in range(len(ds) - length + 1):
                        w = ds[i:i + length]
                        if any(w[k + 1].period != w[k].period + 1 for k in range(length - 1)):
                            continue
                        if not all((a.id, s.id) in self.x for s in w):
                            continue
                        v = m.NewBoolVar(f"blk_{a.id}_{j}_{w[0].id}")
                        starts.append(v)
                        for s in w:
                            covering[s.id].append(v)
                m.AddExactlyOne(starts)
            for s in p.slots:
                xv = self.x.get((a.id, s.id))
                if xv is not None:
                    m.Add(xv == sum(covering.get(s.id, [])))

    # ----------------------------------------------------------- hard
    def hard(self) -> None:
        p = self.p
        self._y_index()
        bt, bg = p.by_teacher(), p.by_group()
        # H06 course hours fulfilment (H04/H05 hold by construction: only assignments exist as variables)
        for a in p.assignments:
            self.m.Add(sum(self._xs(a, [s.id for s in p.slots])) == a.periods)
        teachers_used = p.all_teachers_in_use()
        for s in p.slots:
            for t in teachers_used:                                  # H01 teacher collision
                xs = self._t_occ_terms(t, s.id)
                if len(xs) > 1:
                    self.m.AddAtMostOne(xs)
            for g, al in bg.items():                                 # H03 group collision
                xs = [self.x[(a.id, s.id)] for a in al if (a.id, s.id) in self.x]
                if len(xs) > 1:
                    self.m.AddAtMostOne(xs)
            for rid in p.rooms:                                      # H02 room collision
                vs = self.y_sr.get((s.id, rid), [])
                if len(vs) > 1:
                    self.m.AddAtMostOne(vs)

        # joint lessons: every member sits in the lead's slots and room
        for members in p.joint_sets().values():
            lead = members[0]
            for f in members[1:]:
                for s in p.slots:
                    xl, xf = self.x.get((lead.id, s.id)), self.x.get((f.id, s.id))
                    if xl is None or xf is None:
                        for v in (xl, xf):
                            if v is not None:
                                self.m.Add(v == 0)
                        continue
                    self.m.Add(xl == xf)
                    for rid in p.rooms:
                        yl, yf = self.y.get((lead.id, s.id, rid)), self.y.get((f.id, s.id, rid))
                        if yl is not None and yf is not None:
                            self.m.Add(yl == yf)
                        else:
                            for v in (yl, yf):
                                if v is not None:
                                    self.m.Add(v == 0)

        if self.cfg.subject_blocks:
            self._session_blocks()

        # weekly workload limit (part of H08 teacher availability)
        for t in teachers_used:
            teacher = p.teachers.get(t)
            if not teacher:
                continue
            total = self._t_week(t)
            if self.diagnose:
                lit = self._lit(f"wk_{t}", {"constraint_id": "H08", "rule": None, "kind": "max_periods_per_week",
                                            "target": f"teacher {t}", "detail": f"ภาระสูงสุด {teacher.max_per_week} คาบ/สัปดาห์"})
                self.m.Add(total <= teacher.max_per_week).OnlyEnforceIf(lit)
            else:
                self.m.Add(total <= teacher.max_per_week)

        # rest between lessons (part of H09): in any k+1 back-to-back periods a group has at most k lessons
        k = p.max_consecutive_periods
        if k:
            lit = self._lit("max_consecutive", {"constraint_id": "H09", "rule": None, "kind": "max_consecutive_periods",
                                                "target": "ทุกกลุ่มเรียน", "detail": f"เรียนติดกันได้ไม่เกิน {k} คาบ"}) \
                if self.diagnose else None
            for g, al in bg.items():
                for d in p.days:
                    for w in p.runs(d, k + 1):
                        xs = [self.x[(a.id, s.id)] for s in w for a in al if (a.id, s.id) in self.x]
                        if len(xs) > k:
                            c = self.m.Add(sum(xs) <= k)
                            if lit is not None:
                                c.OnlyEnforceIf(lit)

        # availability rules in diagnose mode (H08 teacher, H09 group, H07 subject/room)
        if self.diagnose:
            for r in p.hard_rules("unavailable"):
                cid = {"teacher": "H08", "class": "H09"}.get(r.target_type, "H07")
                lit = self._lit(r.id, {"constraint_id": cid, "rule": r.id, "kind": "unavailable",
                                       "target": f"{r.target_type} {r.target_id}", "detail": r.note or ""})
                if r.target_type == "room":
                    for (aid, sid, rid), v in self.y.items():
                        if rid == r.target_id and sid in r.slots:
                            self.m.Add(v == 0).OnlyEnforceIf(lit)
                else:
                    for a in p.assignments_of_target(r.target_type, r.target_id):
                        for sid in r.slots:
                            if (a.id, sid) in self.x:
                                self.m.Add(self.x[(a.id, sid)] == 0).OnlyEnforceIf(lit)

        # other hard rules from constraints.csv (H08/H09 family)
        for r in p.rules:
            if not r.hard or r.kind == "unavailable" or r.kind == "preferred":
                continue
            cid = {"teacher": "H08", "class": "H09"}.get(r.target_type, "H07")
            enforce = [self._lit(r.id, {"constraint_id": cid, "rule": r.id, "kind": r.kind,
                                        "target": f"{r.target_type} {r.target_id}", "detail": r.note or ""})] if self.diagnose else []
            for ct in self._rule_constraints(r):
                c = self.m.Add(ct)
                if enforce:
                    c.OnlyEnforceIf(enforce)

    def _rule_constraints(self, r) -> list:
        p = self.p
        out = []
        assigns = p.assignments_of_target(r.target_type, r.target_id)
        if r.kind == "max_periods_per_day" and r.value and str(r.value).isdigit():
            for d in p.days:
                out.append(sum(sum(self._xs(a, [s.id for s in p.day_slots(d)])) for a in assigns) <= int(r.value))
        elif r.kind == "no_consecutive":
            for a in assigns:
                for d in p.days:
                    for s1, s2 in p.adjacent_pairs(d):
                        out.append(self._xs_one(a, s1.id) + self._xs_one(a, s2.id) <= 1)
        elif r.kind == "fixed_slot":
            for sid in r.slots:
                if r.target_type == "class":
                    pool = [a for a in assigns if not r.value or a.subject_id == r.value]
                else:
                    pool = assigns
                out.append(sum(self._xs_one(a, sid) for a in pool) == 1)
        return out

    # ----------------------------------------------------------- soft
    def soft(self) -> None:
        p, cfg = self.p, self.cfg
        m = self.m
        bg, bt = p.by_group(), p.by_teacher()
        days = p.days

        def span_terms(entity: str, assigns: list[Assignment], day: str, occ_fn=None):
            """Return (occupancy vars, sum(in_span), load expr) for a group/teacher on a day."""
            ds = p.day_slots(day)
            occ_of = occ_fn or (lambda sid: self._occ(assigns, sid))
            occ = [self._bool_eq(occ_of(s.id), f"occ_{entity}_{s.id}") for s in ds]
            n = len(occ)
            if n == 0:
                return occ, 0, 0
            st = [m.NewBoolVar(f"st_{entity}_{ds[i].id}") for i in range(n)]
            en = [m.NewBoolVar(f"en_{entity}_{ds[i].id}") for i in range(n)]
            m.Add(st[0] == occ[0])
            for i in range(1, n):
                m.AddMaxEquality(st[i], [st[i - 1], occ[i]])
            m.Add(en[n - 1] == occ[n - 1])
            for i in range(n - 2, -1, -1):
                m.AddMaxEquality(en[i], [en[i + 1], occ[i]])
            ins = []
            for i in range(n):
                v = m.NewBoolVar(f"in_{entity}_{ds[i].id}")
                m.AddMultiplicationEquality(v, [st[i], en[i]])
                m.Add(v >= occ[i])  # redundant, tightens the LP bound
                ins.append(v)
            return occ, sum(ins), sum(occ)

        # S12 / S20 (groups) and S11 daily spread
        for g, al in bg.items():
            load_week = sum(a.periods for a in al)
            target = p.daily_target(load_week)
            loads = []
            for d in days:
                occ, span, load = span_terms(f"g_{g}", al, d)
                loads.append(load)
                self.penalties["S12"].append((1, span - load))
                if cfg.no_student_gaps:
                    m.Add(span == load)          # no free period between the first and last lesson of the day
                ex = m.NewIntVar(0, len(occ), f"s20_{g}_{d}")
                m.Add(ex >= span - target)
                self.penalties["S20"].append((1, ex))
            self._range_penalty("S11", f"g_{g}", loads, p.range_baseline(load_week), len(p.slots))
            for a in al:
                if p.is_practical(a):
                    continue
                for d in days:
                    cnt = sum(self._xs(a, [s.id for s in p.day_slots(d)]))
                    ex = m.NewIntVar(0, 20, f"s11_{a.id}_{d}")
                    m.Add(ex >= cnt - 1)
                    self.penalties["S11"].append((1, ex))

        # S13 teacher gaps, S14 teacher daily balance
        flex_t = p.flexible_by_teacher()
        for t in p.all_teachers_in_use():
            al = bt.get(t, [])
            loads = []
            for d in days:
                occ, span, load = span_terms(f"t_{t}", al, d, lambda sid, t=t: sum(self._t_occ_terms(t, sid)))
                loads.append(load)
                self.penalties["S13"].append((1, span - load))
            # a teacher who may get flexible lessons has no fixed weekly load -> baseline 0 (never below the validator's count)
            base = 0 if flex_t.get(t) else p.range_baseline(sum(a.periods for a in al))
            self._range_penalty("S14", f"t_{t}", loads, base, len(p.slots))
        self._teacher_load_balance()

        # S15 long theory runs
        k = cfg.max_consecutive_theory
        for g, al in bg.items():
            theory = [a for a in al if not p.is_practical(a)]
            for d in days:
                for w in p.runs(d, k + 1):
                    v = m.NewBoolVar(f"s15_{g}_{w[0].id}")
                    m.Add(v >= sum(self._occ(theory, s.id) for s in w) - k)
                    self.penalties["S15"].append((1, v))

        # S16 practical blocks
        for a in p.assignments:
            if not p.is_practical(a) or a.periods < 2:
                continue
            pairs = []
            for d in days:
                for s1, s2 in p.adjacent_pairs(d):
                    if (a.id, s1.id) in self.x and (a.id, s2.id) in self.x:
                        v = m.NewBoolVar(f"pair_{a.id}_{s1.id}")
                        m.AddImplication(v, self.x[(a.id, s1.id)])
                        m.AddImplication(v, self.x[(a.id, s2.id)])
                        pairs.append(v)
            deficit = m.NewIntVar(0, a.periods // 2, f"s16_{a.id}")
            m.Add(deficit >= a.periods // 2 - sum(pairs))
            self.penalties["S16"].append((1, deficit))

        # S17 room changes between back-to-back lessons of a group
        for g, al in bg.items():
            rooms_g = sorted({rid for (gg, sid, rid) in self.y_gsr if gg == g})
            for d in days:
                for s1, s2 in p.adjacent_pairs(d):
                    o1 = self._occ(al, s1.id)
                    o2 = self._occ(al, s2.id)
                    sames = []
                    for r in rooms_g:
                        u1 = self.y_gsr.get((g, s1.id, r), [])
                        u2 = self.y_gsr.get((g, s2.id, r), [])
                        if not u1 or not u2:
                            continue
                        same = m.NewBoolVar(f"same_{g}_{s1.id}_{r}")
                        m.Add(same <= sum(u1))
                        m.Add(same <= sum(u2))
                        sames.append(same)
                    ch = m.NewBoolVar(f"s17_{g}_{s1.id}")
                    m.Add(ch >= o1 + o2 - 1 - sum(sames))
                    self.penalties["S17"].append((1, ch))

        # S18 room suitability
        for (aid, sid, rid), v in self.y.items():
            a = self._assign(aid)
            c = p.room_cost(a, p.rooms[rid])
            if c:
                self.penalties["S18"].append((c, v))

        # S19 related subjects (same department) crowding on one day
        for (g, dept), al in p.related_groups().items():
            target = p.daily_target(sum(a.periods for a in al))
            for d in days:
                cnt = sum(sum(self._xs(a, [s.id for s in p.day_slots(d)])) for a in al)
                ex = m.NewIntVar(0, 20, f"s19_{g}_{dept}_{d}")
                m.Add(ex >= cnt - target)
                self.penalties["S19"].append((1, ex))

        # SC soft rows of constraints.csv
        for r in p.soft_rules():
            self._soft_rule(r)

    def _teacher_load_balance(self) -> None:
        """LOAD (soft): spread the weekly load fairly over the teachers the solver can choose from.
        Penalty = periods above the average load of that pool of teachers, summed over the teachers."""
        p, m = self.p, self.m
        if not self.z or self.cfg.weight_teacher_load <= 0:
            return
        pool = sorted({t for (_, t) in self.z})
        flex_total = sum(a.periods for a in p.assignments if a.flexible)
        fixed_total = sum(a.periods for t in pool for a in p.by_teacher().get(t, []))
        target = -(-(flex_total + fixed_total) // len(pool))   # ceil
        for t in pool:
            ub = sum(a.periods for a in p.by_teacher().get(t, [])) + sum(a.periods for a in p.flexible_by_teacher().get(t, []))
            ex = m.NewIntVar(0, max(0, ub), f"load_{t}")
            m.Add(ex >= self._t_week(t) - target)
            self.penalties["LOAD"].append((1, ex))
        self.dyn_coefs["LOAD"] = max(1, round(self.cfg.weight_teacher_load * 1000 / max(1, flex_total)))

    def _range_penalty(self, term: str, key: str, loads: list, baseline: int, ub: int) -> None:
        if not loads:
            return
        hi = self.m.NewIntVar(0, ub, f"hi_{key}")
        lo = self.m.NewIntVar(0, ub, f"lo_{key}")
        for L in loads:
            self.m.Add(hi >= L)
            self.m.Add(lo <= L)
        ex = self.m.NewIntVar(0, ub, f"rng_{key}")
        self.m.Add(ex >= hi - lo - baseline)
        self.penalties[term].append((1, ex))

    def _soft_rule(self, r) -> None:
        p, m = self.p, self.m
        assigns = p.assignments_of_target(r.target_type, r.target_id)
        if r.kind == "unavailable":
            if r.target_type == "room":
                for (aid, sid, rid), v in self.y.items():
                    if rid == r.target_id and sid in r.slots:
                        self.penalties["SC"].append((1, v))
            else:
                for a in assigns:
                    for v in self._xs(a, r.slots):
                        self.penalties["SC"].append((1, v))
                if r.target_type == "teacher":   # flexible: only when this teacher is the one chosen
                    for a in p.flexible_by_teacher().get(r.target_id, []):
                        for sid in r.slots:
                            if (a.id, r.target_id, sid) in self.w:
                                self.penalties["SC"].append((1, self.w[(a.id, r.target_id, sid)]))
        elif r.kind == "preferred" and r.slots:
            total = sum(a.periods for a in assigns)
            want = min(total, len(r.slots))
            inside = sum(sum(self._xs(a, r.slots)) for a in assigns)
            ex = m.NewIntVar(0, max(want, 0), f"pref_{r.id}")
            m.Add(ex >= want - inside)
            self.penalties["SC"].append((1, ex))
        elif r.kind == "max_periods_per_day" and r.value and str(r.value).isdigit():
            for d in p.days:
                cnt = sum(sum(self._xs(a, [s.id for s in p.day_slots(d)])) for a in assigns)
                ex = m.NewIntVar(0, 20, f"mpd_{r.id}_{d}")
                m.Add(ex >= cnt - int(r.value))
                self.penalties["SC"].append((1, ex))
        elif r.kind == "no_consecutive":
            for a in assigns:
                for d in p.days:
                    for s1, s2 in p.adjacent_pairs(d):
                        if (a.id, s1.id) in self.x and (a.id, s2.id) in self.x:
                            v = m.NewBoolVar(f"nc_{r.id}_{a.id}_{s1.id}")
                            m.Add(v >= self.x[(a.id, s1.id)] + self.x[(a.id, s2.id)] - 1)
                            self.penalties["SC"].append((1, v))
        elif r.kind == "fixed_slot":
            pool = [a for a in assigns if r.target_type != "class" or not r.value or a.subject_id == r.value]
            for sid in r.slots:
                miss = m.NewBoolVar(f"fix_{r.id}_{sid}")
                m.Add(miss >= 1 - sum(self._xs_one(a, sid) for a in pool))
                self.penalties["SC"].append((1, miss))

    def _assign(self, aid: str) -> Assignment:
        if not hasattr(self, "_amap"):
            self._amap = {a.id: a for a in self.p.assignments}
        return self._amap[aid]

    # ----------------------------------------------------------- objective
    def objective(self) -> dict[str, int]:
        scales = self.p.penalty_scales(self.cfg.max_consecutive_theory)
        weights = self.cfg.weights()
        coefs = {}
        terms = []
        for k in SOFT_IDS:
            if not self.penalties.get(k) or weights[k] == 0:
                continue
            coef = max(1, round(weights[k] * 1000 / scales[k]))
            coefs[k] = coef
            terms.append(coef * sum(c * e for c, e in self.penalties[k]))
        # Phase 3: soft dynamic constraints (registry), each with its own weight/scale
        for k, coef in self.dyn_coefs.items():
            if self.penalties.get(k):
                coefs[k] = coef
                terms.append(coef * sum(c * e for c, e in self.penalties[k]))
        if terms:
            self.m.Minimize(sum(terms))
        return coefs


class _StallStop(cp_model.CpSolverSolutionCallback):
    """Stops the search once a valid timetable exists and no better one has appeared for `seconds`.

    CP-SAT only calls back on new solutions, so a small watcher thread checks the quiet period."""

    def __init__(self, solver: cp_model.CpSolver, seconds: float) -> None:
        super().__init__()
        self._solver, self._seconds = solver, seconds
        self._best: float | None = None
        self._since = time.perf_counter()
        self._done = threading.Event()
        self._thread: threading.Thread | None = None
        self.stopped = False

    def on_solution_callback(self) -> None:
        obj = self.ObjectiveValue()
        if self._best is None or obj < self._best - 1e-9:
            self._best, self._since = obj, time.perf_counter()
        if self._thread is None:
            self._thread = threading.Thread(target=self._watch, daemon=True)
            self._thread.start()

    def _watch(self) -> None:
        while not self._done.wait(0.5):
            if time.perf_counter() - self._since >= self._seconds:
                self.stopped = True
                self._solver.StopSearch()
                return

    def close(self) -> None:
        self._done.set()


def _params(cfg: SolverConfig, time_limit: float, workers: int | None = None) -> cp_model.CpSolver:
    s = cp_model.CpSolver()
    s.parameters.max_time_in_seconds = time_limit
    s.parameters.num_search_workers = workers or cfg.num_workers
    s.parameters.random_seed = cfg.random_seed
    s.parameters.log_search_progress = cfg.log_search
    return s


def solve(p: Problem, cfg: SolverConfig, hint: list[dict[str, Any]] | None = None,
          on_solver: Any = None) -> SolveResult:
    """on_solver: optional callback that receives the CpSolver right before Solve(), so a caller on another
    thread can stop the search early with solver.StopSearch() (used by the "cancel" button).
    hint (Phase 3): entries of an existing schedule used as a warm start. It only guides the
    search (CP-SAT repairs it); every constraint is still enforced."""
    t0 = time.perf_counter()
    if not p.assignments:
        return SolveResult(status="MODEL_INVALID", message="ไม่มีข้อมูลการมอบหมายการสอน (teaching_assignments) ให้จัด")
    if not p.slots:
        return SolveResult(status="MODEL_INVALID", message="ไม่มีคาบเรียน (slot_type = class) ใน timeslots")
    # the validator reads the limit from the Problem, so a schedule is checked against the rule it was solved with
    p.max_consecutive_periods = cfg.max_consecutive_periods
    p.subject_blocks = cfg.subject_blocks
    p.ignore_joint_capacity = cfg.ignore_joint_capacity
    p.no_student_gaps = cfg.no_student_gaps
    b = _Builder(p, cfg)
    b.variables()
    b.hard()
    b.dyn_coefs = post_dynamic(b)   # Phase 3: dynamic constraints via the registry / SolverAdapter
    if hint and cfg.weight_stability > 0:
        b.dyn_coefs.update(_stability(b, hint))
    b.soft()
    coefs = b.objective()
    invalid = b.m.Validate()
    stats = {"variables": len(b.m.Proto().variables), "constraints": len(b.m.Proto().constraints),
             "x_vars": len(b.x), "room_vars": len(b.y), "objective_coefficients": coefs,
             "build_seconds": round(time.perf_counter() - t0, 3), "warm_start": bool(hint)}
    if invalid:
        return SolveResult(status="MODEL_INVALID", message=invalid, stats=stats, wall_time=time.perf_counter() - t0)
    if hint:
        _add_hint(b, hint)
    solver = _params(cfg, cfg.time_limit_seconds)
    # Phase 5: repair_hint=True crashed the whole process in OR-Tools 9.12 with >=6 workers
    # ("Check failed: heuristics.fixed_search != nullptr"). The hint alone still warm-starts the search.
    if on_solver is not None:
        on_solver(solver)
    stall = _StallStop(solver, cfg.stall_seconds) if cfg.stall_seconds > 0 and b.m.HasObjective() else None
    code = solver.Solve(b.m, stall) if stall else solver.Solve(b.m)
    if stall:
        stall.close()
    status = STATUS_NAMES.get(code, "UNKNOWN")
    res = SolveResult(status=status, wall_time=round(time.perf_counter() - t0, 3), stats=stats)
    res.stats.update({"conflicts": solver.NumConflicts(), "branches": solver.NumBranches(),
                      "solve_seconds": round(solver.WallTime(), 3),
                      # Phase 5: the time limit was reached before the search finished (FEASIBLE or UNKNOWN)
                      "timed_out": code in (cp_model.FEASIBLE, cp_model.UNKNOWN)
                      and solver.WallTime() >= 0.95 * cfg.time_limit_seconds and not (stall and stall.stopped)})
    if stall and stall.stopped:
        res.stats["stopped_early"] = f"ไม่มีตารางที่ดีขึ้นอีก {cfg.stall_seconds:g} วินาที จึงหยุดค้นหา"
    if code in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        res.objective = solver.ObjectiveValue()
        res.best_bound = solver.BestObjectiveBound()
        chosen = {aid: t for (aid, t), v in b.z.items() if solver.Value(v)}
        for (aid, sid, rid), v in b.y.items():
            if solver.Value(v):
                res.entries.append(Entry(aid, sid, rid, chosen.get(aid)))
        if chosen:
            res.stats["chosen_teachers"] = chosen
        res.solver_penalties = {k: int(sum(c * solver.Value(e) if not isinstance(e, int) else c * e for c, e in v))
                                for k, v in b.penalties.items()}
        res.message = "พบคำตอบที่ดีที่สุด (พิสูจน์แล้ว)" if code == cp_model.OPTIMAL else \
            ("พบคำตอบที่ใช้ได้ — หยุดก่อนเวลาเพราะ" + res.stats["stopped_early"] if stall and stall.stopped else
             "พบคำตอบที่ใช้ได้ แต่ยังไม่พิสูจน์ว่าดีที่สุดภายในเวลาที่กำหนด")
    elif code == cp_model.INFEASIBLE:
        res.message = "Solver พิสูจน์แล้วว่าไม่มีตารางใดที่ผ่าน Hard Constraints ทั้งหมดได้"
        res.conflict_core = find_conflicts(p, cfg)
    elif code == cp_model.MODEL_INVALID:
        res.message = "โมเดลไม่ถูกต้อง: " + (b.m.Validate() or "ไม่ทราบสาเหตุ")
    else:
        res.message = (f"Solver ยังหาคำตอบไม่ได้ภายใน {cfg.time_limit_seconds:g} วินาที "
                       "(ยังไม่ได้พิสูจน์ว่าไม่มีคำตอบ) ลองเพิ่มเวลา SOLVER_TIME_LIMIT_SECONDS")
    return res


def _stability(b: _Builder, hint: list[dict[str, Any]]) -> dict[str, int]:
    """Objective-only term: lessons moved to a new slot or switched to another room versus the baseline timetable."""
    base = {(e["assignment_id"], e["slot_id"]) for e in hint}
    base_y = {(e["assignment_id"], e["slot_id"], e["room_id"]) for e in hint}
    units = [v for k, v in b.x.items() if k not in base]                       # lesson moved to a new slot
    units += [v for k, v in b.y.items() if (k[0], k[1]) in base and k not in base_y]  # same slot, different room
    total = max(1, sum(a.periods for a in b.p.assignments))
    b.penalties["STAB"].extend((1, v) for v in units)
    return {"STAB": max(1, round(b.cfg.weight_stability * 1000 / total))} if units else {}


def _add_hint(b: _Builder, hint: list[dict[str, Any]]) -> None:
    used_x = {(e["assignment_id"], e["slot_id"]) for e in hint}
    used_y = {(e["assignment_id"], e["slot_id"], e["room_id"]) for e in hint}
    for k, v in b.x.items():
        b.m.AddHint(v, 1 if k in used_x else 0)
    for k, v in b.y.items():
        b.m.AddHint(v, 1 if k in used_y else 0)
    b.hinted = True


def find_conflicts(p: Problem, cfg: SolverConfig) -> list[dict[str, Any]]:
    """Return a set of constraints.csv rules / workload limits that together cause infeasibility.

    Each rule is guarded by an assumption literal; CP-SAT returns a subset of
    assumptions sufficient for infeasibility. An empty list means the core
    structure itself (hours vs. slots, teachers, rooms) is infeasible.
    """
    b = _Builder(p, cfg, diagnose=True)
    b.variables()
    b.hard()
    post_dynamic(b, diagnose=True)   # each hard dynamic constraint gets its own assumption literal
    if not b.assumptions:
        return []
    b.m.AddAssumptions(b.assumption_lits)
    solver = _params(cfg, cfg.diagnosis_time_limit_seconds, workers=1)
    code = solver.Solve(b.m)
    if code != cp_model.INFEASIBLE:
        if code in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return []  # should not happen: same constraints as the main model
        return [{"constraint_id": "-", "rule": None, "kind": "timeout", "target": "-",
                 "detail": "วิเคราะห์หาชุดเงื่อนไขที่ขัดแย้งไม่ทันเวลาที่กำหนด"}]
    core = solver.SufficientAssumptionsForInfeasibility()
    return [b.assumptions[i] for i in core if i in b.assumptions]
