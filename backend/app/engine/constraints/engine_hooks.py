"""The single integration point between dynamic constraints and the core engine.

solver.py calls post_dynamic(); schedule_validator.py calls validate_dynamic();
metrics.py calls score_dynamic(). Nothing in those files knows about any
specific constraint type.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .base import Compiled, ConstraintError, ConstraintInstance, SolverAdapter, compile_instance

if TYPE_CHECKING:  # pragma: no cover
    from ..problem import Problem


def compile_set(instances: list[ConstraintInstance | dict], p: "Problem") -> tuple[list[Compiled], list[dict[str, Any]]]:
    """Validate a set of instances. Returns (compiled, errors). Disabled instances are skipped."""
    compiled, errors = [], []
    seen: set[str] = set()
    for i, raw in enumerate(instances):
        try:
            inst = raw if isinstance(raw, ConstraintInstance) else ConstraintInstance.model_validate(raw)
        except Exception as exc:  # pydantic error
            errors.append({"index": i, "id": None, "code": "invalid_instance", "message": "รูปแบบเงื่อนไขไม่ถูกต้อง",
                           "details": [str(exc)[:500]]})
            continue
        if not inst.id:
            inst = inst.model_copy(update={"id": f"DC{i + 1}"})
        if inst.id in seen:
            errors.append({"index": i, "id": inst.id, "code": "duplicate_id", "message": f"รหัสเงื่อนไข {inst.id} ซ้ำ", "details": []})
            continue
        seen.add(inst.id)
        if not inst.enabled:
            continue
        try:
            compiled.append(compile_instance(inst, p))
        except ConstraintError as exc:
            errors.append({"index": i, "id": inst.id, "type": inst.type, **exc.to_dict()})
    return compiled, errors


def attach(p: "Problem", instances: list[ConstraintInstance | dict] | None) -> "Problem":
    """Compile instances onto a Problem (strict) and apply problem transforms."""
    if not instances:
        return p
    compiled, errors = compile_set(instances, p)
    if len(errors) == 1:
        e = errors[0]
        raise ConstraintError(e.get("code", "invalid_constraints"), e["message"], e.get("details", []))
    if errors:
        raise ConstraintError("invalid_constraints", "มีเงื่อนไขที่ไม่ผ่านการตรวจสอบ",
                              [f"{e.get('id') or '#' + str(e['index'])}: {e['message']} {'; '.join(e.get('details', []))}".strip()
                               for e in errors])
    apply_transforms(p, compiled)
    p.dynamic = compiled
    return p


def apply_transforms(p: "Problem", compiled: list[Compiled]) -> None:
    for c in compiled:
        if c.inst.hard:
            c.spec.transform(c.params, p)


def post_dynamic(builder: Any, diagnose: bool = False) -> dict[str, int]:
    """Post every dynamic instance through the SolverAdapter. Returns soft objective coefficients."""
    coefs: dict[str, int] = {}
    for c in getattr(builder.p, "dynamic", []):
        if not c.inst.hard and diagnose:
            continue
        lit = None
        if diagnose and c.inst.hard:
            lit = builder._lit(c.key, {"constraint_id": c.key, "rule": c.inst.id, "kind": c.inst.type,
                                       "target": c.describe(), "detail": c.inst.label or ""})
        ad = SolverAdapter(builder, c, enforce=lit)
        c.spec.post(c.params, ad)
        if not c.inst.hard and ad.units and c.inst.weight > 0:
            scale = c.spec.scope_lessons(c.params, builder.p)
            coef = max(1, round(c.inst.weight * 1000 / scale))
            coefs[c.key] = coef
            builder.penalties[c.key].extend((1, u) for u in ad.units)
    return coefs


def validate_dynamic(p: "Problem", entries: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Independent check of hard dynamic instances: (violations, check rows)."""
    violations, checks = [], []
    for c in getattr(p, "dynamic", []):
        if not c.inst.hard:
            continue
        found = c.spec.check(c.params, p, entries)
        for f in found:
            violations.append({"constraint_id": c.key, "severity": "critical", "description": f.description,
                               "entities": {**f.entities, "rule": c.inst.id, "type": c.inst.type},
                               "day": f.day, "period": f.period, "entries": [dict(e) for e in f.entries]})
        checks.append({"constraint_id": c.key, "label": f"{c.spec.name} — {c.describe()}", "checked": 1,
                       "violations": len(found), "passed": not found, "dynamic": True, "type": c.inst.type})
    return violations, checks


def score_dynamic(p: "Problem", entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Soft dynamic instances as score terms (same formula as S11–S20)."""
    terms = []
    for c in getattr(p, "dynamic", []):
        if c.inst.hard:
            continue
        found = c.spec.check(c.params, p, entries)
        pen = sum(f.units for f in found)
        scale = c.spec.scope_lessons(c.params, p)
        terms.append({"constraint_id": c.key, "label": f"{c.spec.name} — {c.describe()}", "how": "จำนวนหน่วยที่ละเมิดเงื่อนไข soft",
                      "penalty": pen, "scale": scale, "score": max(0, min(100, round(100 * (1 - pen / scale)))),
                      "weight": c.inst.weight, "dynamic": True,
                      "details": [{"description": f.description, "day": f.day, "period": f.period} for f in found][:50]})
    return terms
