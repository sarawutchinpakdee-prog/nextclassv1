"""Conflict Detection for dynamic constraints (no solving).

Finds conflicts that can be proven by counting: after all hard restrictions
(constraints.csv + dynamic constraints) an assignment, group or teacher has
fewer usable slots than periods it needs, or two instances contradict each other.
Anything subtler is proven by CP-SAT (assumption literals in find_conflicts()).
"""
from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover
    from ..problem import Problem


def _f(message: str, certainty: str = "certain", **entities: Any) -> dict[str, Any]:
    return {"category": "dynamic_conflict", "category_th": "เงื่อนไขแบบ Dynamic ขัดแย้งกัน", "certainty": certainty,
            "message": message, "entities": entities}


def detect_conflicts(p: "Problem") -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    hard = [c for c in getattr(p, "dynamic", []) if c.inst.hard]
    if not hard:
        return out
    all_slots = {s.id for s in p.slots}
    # 1) type-specific certain conflicts
    for c in hard:
        for msg in c.spec.static_conflicts(c.params, p):
            out.append(_f(f"{c.inst.id}: {msg}", rules=[c.inst.id]))
    # 2) contradicting teacher overrides
    pairs: dict[tuple[str, str], list] = defaultdict(list)
    for c in hard:
        if c.inst.type == "teacher_assignment_restriction":
            pairs[(c.params.group_id, c.params.subject_id)].append(c)
    for (g, s), cs in pairs.items():
        if len({c.params.teacher_id for c in cs}) > 1:
            out.append(_f(f"{', '.join(c.inst.id for c in cs)} กำหนดครูของ {g}/{s} ต่างกัน "
                          f"({', '.join(c.params.teacher_id for c in cs)})", rules=[c.inst.id for c in cs]))
    # 3) slot counting
    forb: dict[str, set[str]] = defaultdict(set)
    who: dict[str, set[str]] = defaultdict(set)
    room_block: dict[str, set[str]] = defaultdict(set)
    room_who: dict[str, set[str]] = defaultdict(set)
    for c in hard:
        for aid, ss in c.spec.forbidden_slots(c.params, p).items():
            if ss:
                forb[aid] |= ss
                who[aid].add(c.inst.id)
        for rid, ss in c.spec.forbidden_room_slots(c.params, p).items():
            room_block[rid] |= ss
            room_who[rid].add(c.inst.id)
    for r in p.hard_rules("unavailable"):
        if r.target_type == "room":
            room_block[r.target_id] |= set(r.slots)
    allowed: dict[str, set[str]] = {}
    for a in p.assignments:
        t_blocked = set.intersection(*(set(p.blocked("teacher", t)) for t in a.teacher_options))
        base = all_slots - t_blocked - set(p.blocked("class", a.group_id)) \
            - set(p.blocked("subject", a.subject_id)) - forb[a.id]
        rooms = p.eligible_rooms(a)
        usable = {sid for sid in base if any(sid not in room_block[r.id] for r in rooms)}
        allowed[a.id] = usable
        rules = sorted(who[a.id] | {i for r in rooms for i in room_who[r.id]})
        if a.periods > len(usable) and rules:
            out.append(_f(f"{a.id} ({a.subject_id}/{a.group_id}, ครู {a.teacher_id}) ต้องการ {a.periods} คาบ "
                          f"แต่หลังใช้เงื่อนไข {', '.join(rules)} เหลือคาบที่จัดได้ {len(usable)} คาบ",
                          assignment=a.id, required=a.periods, available=len(usable), rules=rules))
    for label, key in (("กลุ่ม", "group_id"), ("ครู", "teacher_id")):
        groups: dict[str, list] = defaultdict(list)
        for a in p.assignments:
            if key == "teacher_id" and a.flexible:
                continue
            groups[getattr(a, key)].append(a)
        for ent, al in groups.items():
            need = sum(a.periods for a in al)
            union = set().union(*(allowed[a.id] for a in al))
            rules = sorted(set().union(*(who[a.id] for a in al)))
            if need > len(union) and rules:
                out.append(_f(f"{label} {ent} ต้องการ {need} คาบ แต่หลังใช้เงื่อนไข {', '.join(rules)} เหลือคาบที่จัดได้ {len(union)} คาบ",
                              **{key.replace('_id', ''): ent}, required=need, available=len(union), rules=rules))
    return out
