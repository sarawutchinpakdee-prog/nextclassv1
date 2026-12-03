"""Proposals, schedule versions and audit (Phase 3).

A proposal is the only way to change the current schedule or the active dynamic
constraints. Lifecycle:

  draft --preview--> solving --> ready --apply--> applied
    |                   |          |
    +--reject--> rejected  +--> failed      (current schedule is never touched until apply)
                                  stale  (data / current schedule changed after the preview was made)

Apply re-runs the independent validator on the previewed timetable against the
*current* database before anything is written.
"""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models
from .auth import User
from .database import SessionLocal
from .engine import SolverConfig
from .engine.constraints import ConstraintError, detect_conflicts
from .engine.metrics import score_schedule
from .engine.problem import Problem, fingerprint
from .engine.schedule_validator import validate_schedule
from .solver_prefs import with_prefs
from .scheduling import _executor, _execute, active_constraints, build, load_records, make_config

log = logging.getLogger("next_class.proposals")
ENTRY_FIELDS = ("assignment_id", "teacher_id", "subject_id", "class_id", "room_id", "slot_id", "day", "period")


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ProposalError(Exception):
    def __init__(self, status: int, message: str, code: str = "proposal_error") -> None:
        super().__init__(message)
        self.status, self.message, self.code = status, message, code


# ----------------------------------------------------------------------------- audit
SENSITIVE = ("api_key", "apikey", "authorization", "token", "password", "secret")


def _scrub(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: ("***" if any(s in str(k).lower() for s in SENSITIVE) else _scrub(x)) for k, x in v.items()}
    if isinstance(v, list):
        return [_scrub(x) for x in v]
    return v


def audit(db: Session, user: User, action: str, *, entity_type: str | None = None, entity_id: Any = None,
          outcome: str = "ok", details: dict[str, Any] | None = None, ai_interaction_id: int | None = None,
          proposal_id: int | None = None, version_id: int | None = None, commit: bool = True) -> models.AuditLog:
    row = models.AuditLog(user=user.name, role=user.role, action=action, entity_type=entity_type,
                          entity_id=None if entity_id is None else str(entity_id), outcome=outcome,
                          details=_scrub(details or {}), ai_interaction_id=ai_interaction_id, proposal_id=proposal_id,
                          schedule_version_id=version_id)
    db.add(row)
    if commit:
        db.commit()
    return row


# ----------------------------------------------------------------------------- current schedule
def current_version(db: Session) -> models.ScheduleVersion | None:
    return db.scalar(select(models.ScheduleVersion).where(models.ScheduleVersion.is_current.is_(True)))


def current_run(db: Session) -> models.ScheduleRun | None:
    """The current timetable's run: the current version, else the newest validated production run."""
    v = current_version(db)
    if v is not None:
        return db.get(models.ScheduleRun, v.run_id)
    return db.scalar(select(models.ScheduleRun).where(models.ScheduleRun.schedule_status == "ready")
                     .where((models.ScheduleRun.purpose.is_(None)) | (models.ScheduleRun.purpose == "production"))
                     .order_by(models.ScheduleRun.id.desc()))


def run_entries(run: models.ScheduleRun | None) -> list[dict[str, Any]]:
    if run is None:
        return []
    return sorted(({f: getattr(e, f) for f in ENTRY_FIELDS} for e in run.entries),
                  key=lambda e: (e["class_id"], e["slot_id"], e["assignment_id"]))


_KEEP_PARENT = object()

CONCURRENT_CHANGE = "มีการบันทึกตารางเวอร์ชันใหม่พร้อมกันจากที่อื่น กรุณาโหลดหน้าใหม่แล้วลองอีกครั้ง"


def _make_current(db: Session, run: models.ScheduleRun, user: User, source: str, proposal_id: int | None,
                  snapshot: list[dict[str, Any]], note: str | None = None,
                  parent_version_id: Any = _KEEP_PARENT) -> models.ScheduleVersion:
    """Make `run` the current timetable as a new version. The new version's parent (what Undo goes back to) is the
    version that was current, unless the caller gives another one (Undo itself does, so Undo keeps walking back)."""
    prev = current_version(db)
    nxt = (db.scalar(select(models.ScheduleVersion.version_no).order_by(models.ScheduleVersion.version_no.desc())) or 0) + 1
    parent = (prev.id if prev else None) if parent_version_id is _KEEP_PARENT else parent_version_id
    v = models.ScheduleVersion(version_no=nxt, run_id=run.id, created_by=user.name, source=source, proposal_id=proposal_id,
                               is_current=True, parent_version_id=parent, constraint_snapshot=snapshot,
                               total_score=run.total_score, note=note)
    try:
        if prev is not None:
            prev.is_current = False
            db.flush()          # the old current version is switched off before the new one is written
        db.add(v)
        db.flush()
    except IntegrityError:
        # another request saved a version at the same moment (unique version number / one current version)
        db.rollback()
        raise ProposalError(409, CONCURRENT_CHANGE, "concurrent_change") from None
    # date-specific substitutions follow the new weekly timetable (lessons that moved into / out of a leave)
    from .substitutions import resync_after_timetable_change
    entries = [{f: getattr(e, f) for f in ENTRY_FIELDS}
               for e in db.scalars(select(models.ScheduleEntry).where(models.ScheduleEntry.run_id == run.id)).all()]
    resync_after_timetable_change(db, user, entries)
    return v


def _sync_constraints(db: Session, snapshot: list[dict[str, Any]], user: User, proposal_id: int | None) -> None:
    keep = {c["id"] for c in snapshot}
    for row in db.scalars(select(models.DynamicConstraint)).all():
        if row.id not in keep:
            db.delete(row)
    existing = {r.id: r for r in db.scalars(select(models.DynamicConstraint)).all()}
    for c in snapshot:
        row = existing.get(c["id"])
        if row is None:
            db.add(models.DynamicConstraint(id=c["id"], type=c["type"], params=c["params"], hard=c.get("hard", True),
                                            weight=c.get("weight", 20), enabled=c.get("enabled", True), label=c.get("label"),
                                            source=c.get("source", "manual"), created_by=user.name, proposal_id=proposal_id))
        else:
            row.type, row.params, row.hard = c["type"], c["params"], c.get("hard", True)
            row.weight, row.enabled, row.label = c.get("weight", 20), c.get("enabled", True), c.get("label")
    db.flush()


def adopt_run(db: Session, run_id: int, user: User) -> models.ScheduleVersion:
    """Make a validated production run the current schedule (initial adoption)."""
    run = db.get(models.ScheduleRun, run_id)
    if run is None:
        raise ProposalError(404, f"ไม่พบตาราง #{run_id}", "not_found")
    if run.state in ("queued", "running"):
        raise ProposalError(409, "ตารางยังประมวลผลอยู่", "run_busy")
    if run.schedule_status != "ready":
        raise ProposalError(409, "ตารางนี้ไม่ผ่าน Independent Validation จึงใช้เป็นตารางปัจจุบันไม่ได้", "not_validated")
    fresh = _revalidate(db, run)
    if not fresh["passed"]:
        raise ProposalError(409, "ตารางนี้ไม่ผ่าน Independent Validation เมื่อตรวจกับข้อมูลปัจจุบัน (ข้อมูลอาจเปลี่ยนไป)", "not_validated")
    snapshot = run.constraint_set or []
    _sync_constraints(db, snapshot, user, None)
    run.purpose = "production"
    v = _make_current(db, run, user, "adopt", None, snapshot)
    audit(db, user, "schedule.adopt", entity_type="schedule_run", entity_id=run.id, version_id=v.id,
          details={"version_no": v.version_no, "score": run.total_score}, commit=False)
    db.commit()
    return v


def undo(db: Session, user: User) -> models.ScheduleVersion:
    cur = current_version(db)
    if cur is None or cur.parent_version_id is None:
        raise ProposalError(409, "ไม่มีเวอร์ชันก่อนหน้าให้ย้อนกลับ", "nothing_to_undo")
    target = db.get(models.ScheduleVersion, cur.parent_version_id)
    run = db.get(models.ScheduleRun, target.run_id) if target is not None else None
    if run is None:
        raise ProposalError(409, "ไม่พบเวอร์ชันก่อนหน้าให้ย้อนกลับ", "nothing_to_undo")
    fresh = _revalidate(db, run)
    if not fresh["passed"]:
        raise ProposalError(409, "เวอร์ชันก่อนหน้าไม่ผ่าน Independent Validation กับข้อมูลปัจจุบัน จึงย้อนกลับไม่ได้", "not_validated")
    _sync_constraints(db, target.constraint_snapshot or [], user, None)
    # The new version takes the target's place in the chain (its parent = the target's parent), so pressing Undo
    # again goes one step further back instead of jumping forward to the version that was just undone.
    v = _make_current(db, run, user, "undo", None, target.constraint_snapshot or [],
                      note=f"ย้อนจากเวอร์ชัน {cur.version_no} กลับไปเป็นเนื้อหาเวอร์ชัน {target.version_no}",
                      parent_version_id=target.parent_version_id)
    audit(db, user, "schedule.undo", entity_type="schedule_version", entity_id=v.id, version_id=v.id,
          details={"from_version": cur.version_no, "restored_version": target.version_no}, commit=False)
    db.commit()
    return v


def _revalidate(db: Session, run: models.ScheduleRun) -> dict[str, Any]:
    cfg = SolverConfig(**run.config)
    p = build(db, cfg, run.constraint_set if run.constraint_set is not None else [])
    vr = validate_schedule(p, run_entries(run), allow_general_in_special_rooms=cfg.allow_general_in_special_rooms)
    return {**vr.to_dict(), "dataset_id": p.fingerprint}


# ----------------------------------------------------------------------------- proposal creation
def constraint_summary(p: Problem) -> list[dict[str, Any]]:
    return [{"id": c.inst.id, "type": c.inst.type, "name": c.spec.name, "hard": c.inst.hard, "weight": c.inst.weight,
             "description": c.describe()} for c in p.dynamic]


def next_constraint_id(existing: list[dict[str, Any]], pending: list[dict[str, Any]], prefix: str = "DC") -> str:
    used = {c["id"] for c in existing} | {c["id"] for c in pending}
    n = 1
    while f"{prefix}{n:03d}" in used:
        n += 1
    return f"{prefix}{n:03d}"


def impact_analysis(p_new: Problem, current_entries: list[dict[str, Any]], new_ids: set[str]) -> dict[str, Any]:
    """Which lessons of the CURRENT timetable would break the new constraints (computed, not guessed)."""
    affected: list[dict[str, Any]] = []
    for c in p_new.dynamic:
        if c.inst.id not in new_ids:
            continue
        for f in c.spec.check(c.params, p_new, current_entries):
            affected.append({"constraint_id": c.inst.id, "description": f.description, "day": f.day, "period": f.period,
                             "entities": f.entities, "entries": f.entries})
    lessons = {(e["assignment_id"], e["slot_id"]) for a in affected for e in a["entries"]}
    ents = defaultdict(set)
    for a in affected:
        for e in a["entries"]:
            ents["teachers"].add(e["teacher_id"])
            ents["groups"].add(e["class_id"])
            ents["rooms"].add(e["room_id"])
            ents["subjects"].add(e["subject_id"])
    return {"has_current_schedule": bool(current_entries), "violations_in_current": len(affected),
            "lessons_affected": len(lessons), "teachers": sorted(ents["teachers"]), "groups": sorted(ents["groups"]),
            "rooms": sorted(ents["rooms"]), "subjects": sorted(ents["subjects"]),
            "requires_reschedule": bool(affected) or not current_entries,
            "details": affected[:30],
            "text": ("ตารางปัจจุบันไม่ขัดกับเงื่อนไขใหม่ อาจไม่ต้องย้ายคาบ" if current_entries and not affected else
                     f"ตารางปัจจุบันมี {len(lessons)} คาบที่ขัดกับเงื่อนไขใหม่ ต้องจัดตารางใหม่" if affected else
                     "ยังไม่มีตารางปัจจุบันให้เปรียบเทียบ")}


def create_draft(db: Session, user: User, *, source: str, summary: str, add: list[dict[str, Any]] | None = None,
                 remove_ids: list[str] | None = None, config_overrides: dict[str, Any] | None = None,
                 command: dict[str, Any] | None = None, ai_interaction_id: int | None = None) -> models.ScheduleProposal:
    """Validate everything cheap (no solver) and store a draft. Raises ConstraintError for bad constraints."""
    from .engine.constraints import compile_set

    add, remove_ids = add or [], remove_ids or []
    active = active_constraints(db)
    ids_now = {c["id"] for c in active}
    missing = [i for i in remove_ids if i not in ids_now]
    if missing:
        raise ConstraintError("unknown_constraint", f"ไม่พบเงื่อนไขที่ต้องการลบ: {', '.join(missing)}",
                              [f"เงื่อนไขที่ใช้อยู่: {', '.join(sorted(ids_now)) or '(ไม่มี)'}"])
    new_set = [c for c in active if c["id"] not in remove_ids]
    added: list[dict[str, Any]] = []
    for c in add:
        c = dict(c)
        if not c.get("id"):
            c["id"] = next_constraint_id(new_set, added)
        c.setdefault("enabled", True)
        added.append(c)
    new_set += added
    config_overrides = dict(config_overrides or {})
    if "weights" not in config_overrides and "weight_stability" not in config_overrides:
        config_overrides["weight_stability"] = 15   # keep the re-schedule close to the current timetable
    # the settings page ("ตั้งค่าการจัดตาราง") applies here too; what the request asks for explicitly wins
    config_overrides = with_prefs(db, config_overrides)
    cfg = make_config(dict(config_overrides))
    records = load_records(db)
    from .engine.problem import build_problem
    p = build_problem(records, cfg.allow_general_in_special_rooms)  # entity validation against the real dataset
    compiled, errors = compile_set(new_set, p)
    if errors:
        e = errors[0]
        raise ConstraintError(e.get("code", "invalid_constraints"), e["message"],
                              [f"{x.get('id')}: {x['message']} " + "; ".join(x.get("details", [])) for x in errors])
    p = build_problem(records, cfg.allow_general_in_special_rooms, dynamic=new_set)
    conflicts = [f for f in detect_conflicts(p) if f["certainty"] == "certain"]
    if conflicts:
        raise ConstraintError("constraint_conflict", "เงื่อนไขที่เสนอขัดแย้งกัน (พิสูจน์ได้โดยไม่ต้องใช้ Solver)",
                              [f["message"] for f in conflicts[:10]])
    base = current_run(db)
    ver = current_version(db)
    prop = models.ScheduleProposal(
        created_by=user.name, source=source, status="draft", summary=summary, command=command, added=added,
        removed=[c for c in active if c["id"] in remove_ids], constraint_set=new_set,
        config_overrides=config_overrides, base_version_id=ver.id if ver else None,
        base_run_id=base.id if base else None, ai_interaction_id=ai_interaction_id)
    prop.impact = {**impact_analysis(p, run_entries(base), {c["id"] for c in added}),
                   "constraints": constraint_summary(p), "conflict_hints": [f["message"] for f in detect_conflicts(p)
                                                                           if f["certainty"] != "certain"][:10]}
    db.add(prop)
    db.flush()
    audit(db, user, "proposal.create", entity_type="proposal", entity_id=prop.id, proposal_id=prop.id,
          ai_interaction_id=ai_interaction_id,
          details={"source": source, "summary": summary, "added": added, "removed": remove_ids,
                   "config_overrides": config_overrides, "command": command}, commit=False)
    db.commit()
    return prop


# ----------------------------------------------------------------------------- preview (solver)
def start_preview(db: Session, prop: models.ScheduleProposal, user: User, solver: dict[str, Any] | None = None) -> None:
    if prop.status not in ("draft", "failed"):
        raise ProposalError(409, f"ข้อเสนอ #{prop.id} อยู่ในสถานะ {prop.status} จึงเริ่ม Preview ไม่ได้", "bad_state")
    cfg = make_config({**(prop.config_overrides or {}), **(solver or {})})
    run = models.ScheduleRun(dataset_id="", state="queued", config=cfg.model_dump(), purpose="preview",
                             constraint_set=prop.constraint_set)
    db.add(run)
    db.flush()
    prop.run_id, prop.status, prop.error, prop.preview = run.id, "solving", None, None
    audit(db, user, "proposal.preview", entity_type="proposal", entity_id=prop.id, proposal_id=prop.id,
          details={"run_id": run.id, "solver": solver or {}}, commit=False)
    db.commit()
    _executor.submit(_preview_job, prop.id, run.id)


def _preview_job(proposal_id: int, run_id: int) -> None:
    with SessionLocal() as db:
        prop = db.get(models.ScheduleProposal, proposal_id)
        base_entries = run_entries(db.get(models.ScheduleRun, prop.base_run_id)) if prop.base_run_id else []
    _execute(run_id, hint=base_entries or None)
    with SessionLocal() as db:
        prop = db.get(models.ScheduleProposal, proposal_id)
        run = db.get(models.ScheduleRun, run_id)
        try:
            if run.state != "completed" or run.schedule_status != "ready" or not run.hard_passed:
                prop.status = "failed"
                prop.error = {"code": "solver_failed" if run.state == "completed" else "run_failed",
                              "solver_status": run.solver_status, "message": run.message,
                              "diagnostics": run.diagnostics, "validation_ok": run.hard_passed}
                prop.preview = None
            else:
                prop.preview = build_preview(db, prop, run)
                prop.status = "ready"
        except Exception as exc:  # never leave a proposal stuck in "solving"
            log.exception("preview %s failed", proposal_id)
            db.rollback()
            prop = db.get(models.ScheduleProposal, proposal_id)
            prop.status, prop.error = "failed", {"code": "preview_error", "message": f"สร้าง Preview ไม่สำเร็จ ({type(exc).__name__}) — ดูรายละเอียดใน log ของเซิร์ฟเวอร์"}
        db.commit()


def _loc(e: dict[str, Any]) -> dict[str, Any]:
    return {"day": e["day"], "period": e["period"], "slot_id": e["slot_id"], "room_id": e["room_id"], "teacher_id": e["teacher_id"]}


def diff_entries(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> dict[str, Any]:
    """Pair removed and added lessons per assignment to describe each change."""
    b = defaultdict(list)
    a = defaultdict(list)
    kb = {(e["assignment_id"], e["slot_id"], e["room_id"], e["teacher_id"]) for e in before}
    ka = {(e["assignment_id"], e["slot_id"], e["room_id"], e["teacher_id"]) for e in after}
    for e in before:
        if (e["assignment_id"], e["slot_id"], e["room_id"], e["teacher_id"]) not in ka:
            b[e["assignment_id"]].append(e)
    for e in after:
        if (e["assignment_id"], e["slot_id"], e["room_id"], e["teacher_id"]) not in kb:
            a[e["assignment_id"]].append(e)
    changes = []
    for aid in sorted(set(b) | set(a)):
        rb = sorted(b.get(aid, []), key=lambda e: e["slot_id"])
        ra = sorted(a.get(aid, []), key=lambda e: e["slot_id"])
        # pair lessons that keep the slot (room/teacher change only) first
        for x in list(rb):
            y = next((y for y in ra if y["slot_id"] == x["slot_id"]), None)
            if y:
                rb.remove(x), ra.remove(y)
                changes.append(_change(x, y))
        for x, y in zip(rb, ra):
            changes.append(_change(x, y))
        for x in rb[len(ra):]:
            changes.append({**_who(x), "from": _loc(x), "to": None, "fields": ["removed"]})
        for y in ra[len(rb):]:
            changes.append({**_who(y), "from": None, "to": _loc(y), "fields": ["added"]})
    moved = sum(1 for c in changes if c["from"] and c["to"] and "slot" in c["fields"])
    return {"changes": changes,
            "summary": {"lessons_before": len(before), "lessons_after": len(after), "changed": len(changes),
                        "moved_slot": moved,
                        "room_changed": sum(1 for c in changes if "room" in c["fields"]),
                        "teacher_changed": sum(1 for c in changes if "teacher" in c["fields"]),
                        "unchanged": len(kb & ka),
                        "teachers_affected": sorted({t for c in changes for t in (c["from"] and [c["from"]["teacher_id"]] or [])
                                                      + (c["to"] and [c["to"]["teacher_id"]] or [])}),
                        "groups_affected": sorted({c["class_id"] for c in changes})}}


def _who(e):
    return {"assignment_id": e["assignment_id"], "subject_id": e["subject_id"], "class_id": e["class_id"]}


def _change(x, y):
    fields = [n for n, k in (("slot", "slot_id"), ("room", "room_id"), ("teacher", "teacher_id")) if x[k] != y[k]]
    return {**_who(x), "from": _loc(x), "to": _loc(y), "fields": fields}


def build_preview(db: Session, prop: models.ScheduleProposal, run: models.ScheduleRun) -> dict[str, Any]:
    """Before/after comparison. 'Before' is re-validated and re-scored with the SAME constraints and
    weights as 'after', so the numbers are comparable."""
    cfg = SolverConfig(**run.config)
    p = build(db, cfg, prop.constraint_set)
    after = run_entries(run)
    base_run = db.get(models.ScheduleRun, prop.base_run_id) if prop.base_run_id else None
    before = run_entries(base_run)
    out: dict[str, Any] = {"after": {"run_id": run.id, "solver_status": run.solver_status, "runtime_seconds": run.runtime_seconds,
                                     "hard_passed": run.hard_passed, "total_score": run.total_score,
                                     "entry_count": len(after), "dataset_id": run.dataset_id}}
    out["hard_constraint_status"] = (run.validation or {}).get("checks", [])
    after_terms = {t["constraint_id"]: t for t in (run.scores or {}).get("terms", [])}
    out["soft_scores"] = [{"constraint_id": k, "label": t["label"], "weight": t["weight"], "after": t["score"]}
                          for k, t in after_terms.items()]
    if before:
        vr = validate_schedule(p, before, allow_general_in_special_rooms=cfg.allow_general_in_special_rooms)
        sc = score_schedule(p, before, cfg.weights(), cfg.max_consecutive_theory, vr.passed, vr.checks)
        before_terms = {t["constraint_id"]: t for t in sc["terms"]}
        out["before"] = {"run_id": base_run.id, "hard_passed_under_new_constraints": vr.passed,
                         "hard_violations": vr.to_dict()["hard_violation_count"], "soft_score": sc["soft_score"],
                         "entry_count": len(before)}
        for row in out["soft_scores"]:
            b = before_terms.get(row["constraint_id"])
            row["before"] = b["score"] if b else None
            row["delta"] = None if b is None else row["after"] - b["score"]
        out["score_delta"] = round((run.scores or {}).get("soft_score", 0) - sc["soft_score"], 1)
        out["diff"] = diff_entries(before, after)
    else:
        out["before"] = None
        out["diff"] = diff_entries([], after)
    out["dataset_id"] = p.fingerprint
    out["constraints"] = constraint_summary(p)
    return out


# ----------------------------------------------------------------------------- apply / reject
def apply(db: Session, prop: models.ScheduleProposal, user: User) -> models.ScheduleVersion:
    if prop.status != "ready":
        raise ProposalError(409, f"ข้อเสนอ #{prop.id} อยู่ในสถานะ {prop.status} Apply ได้เฉพาะข้อเสนอที่ Solver และ Validator ผ่านแล้ว (ready)",
                            "not_ready")
    run = db.get(models.ScheduleRun, prop.run_id)
    if run is None or run.schedule_status != "ready" or not run.hard_passed:
        raise ProposalError(409, "ผล Preview ไม่ผ่านการตรวจสอบ จึง Apply ไม่ได้", "not_validated")
    ver = current_version(db)
    base = current_run(db)
    stale_reason = None
    if (ver.id if ver else None) != prop.base_version_id or (base.id if base else None) != prop.base_run_id:
        stale_reason = "ตารางปัจจุบันเปลี่ยนไปหลังสร้าง Preview"
    elif fingerprint(load_records(db)) != run.dataset_id:
        stale_reason = "ข้อมูล Dataset เปลี่ยนไปหลังสร้าง Preview"
    elif sorted(active_constraints(db), key=lambda c: c["id"]) != _expected_active(prop):
        stale_reason = "เงื่อนไขที่ใช้อยู่เปลี่ยนไปหลังสร้าง Preview"
    if stale_reason:
        prop.status = "stale"
        audit(db, user, "proposal.apply", entity_type="proposal", entity_id=prop.id, proposal_id=prop.id, outcome="stale",
              details={"reason": stale_reason}, commit=False)
        db.commit()
        raise ProposalError(409, f"{stale_reason} กรุณาสร้างข้อเสนอใหม่", "stale")
    # last gate: independent validator against the current database
    fresh = _revalidate(db, run)
    if not fresh["passed"]:
        audit(db, user, "proposal.apply", entity_type="proposal", entity_id=prop.id, proposal_id=prop.id, outcome="blocked",
              details={"reason": "independent validation failed at apply time",
                       "violations": fresh["hard_violation_count"]}, commit=False)
        db.commit()
        raise ProposalError(409, "Independent Validator ไม่ผ่านตอน Apply จึงไม่บันทึก", "not_validated")
    _sync_constraints(db, prop.constraint_set, user, prop.id)
    run.purpose = "production"
    v = _make_current(db, run, user, "proposal", prop.id, prop.constraint_set, note=prop.summary)
    prop.status, prop.decided_by, prop.decided_at, prop.applied_version_id = "applied", user.name, _now(), v.id
    audit(db, user, "proposal.apply", entity_type="proposal", entity_id=prop.id, proposal_id=prop.id,
          ai_interaction_id=prop.ai_interaction_id, version_id=v.id,
          details={"version_no": v.version_no, "run_id": run.id, "solver_status": run.solver_status,
                   "score_after": run.total_score, "before_run_id": prop.base_run_id,
                   "constraint_changes": {"added": [c["id"] for c in prop.added], "removed": [c["id"] for c in prop.removed]},
                   "validation_passed": True, "diff_summary": (prop.preview or {}).get("diff", {}).get("summary")},
          commit=False)
    db.commit()
    return v


def _expected_active(prop: models.ScheduleProposal) -> list[dict[str, Any]]:
    """The active set the proposal was derived from = its set minus additions, plus removals (sorted by id)."""
    added = {c["id"] for c in prop.added}
    base = [c for c in prop.constraint_set if c["id"] not in added] + list(prop.removed)
    return sorted(base, key=lambda c: c["id"])


def reject(db: Session, prop: models.ScheduleProposal, user: User, reason: str | None = None) -> None:
    if prop.status in ("applied", "rejected"):
        raise ProposalError(409, f"ข้อเสนอ #{prop.id} อยู่ในสถานะ {prop.status} แล้ว", "bad_state")
    if prop.status == "solving":
        raise ProposalError(409, "Solver กำลังทำงาน กรุณารอให้เสร็จก่อนยกเลิก", "bad_state")
    prop.status, prop.decided_by, prop.decided_at = "rejected", user.name, _now()
    if prop.run_id:  # the preview run is just a scratch result; drop it so it never looks like a real schedule
        run = db.get(models.ScheduleRun, prop.run_id)
        if run is not None and run.purpose == "preview":
            db.delete(run)
            prop.run_id = None
    audit(db, user, "proposal.reject", entity_type="proposal", entity_id=prop.id, proposal_id=prop.id,
          ai_interaction_id=prop.ai_interaction_id, details={"reason": reason or ""}, commit=False)
    db.commit()


def proposal_dict(prop: models.ScheduleProposal, *, full: bool = True) -> dict[str, Any]:
    d = {"id": prop.id, "status": prop.status, "source": prop.source, "summary": prop.summary, "created_by": prop.created_by,
         "created_at": prop.created_at, "run_id": prop.run_id, "base_run_id": prop.base_run_id,
         "applied_version_id": prop.applied_version_id, "ai_interaction_id": prop.ai_interaction_id,
         "added": prop.added, "removed": prop.removed, "config_overrides": prop.config_overrides, "error": prop.error,
         "can_apply": prop.status == "ready", "decided_by": prop.decided_by, "decided_at": prop.decided_at}
    if full:
        d.update(command=prop.command, impact=prop.impact, preview=prop.preview)
    return d
