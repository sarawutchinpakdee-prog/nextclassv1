"""Backend glue for the scheduling engine: dataset gate, background runs, persistence."""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import models
from .csv_specs import IMPORT_ORDER
from .database import SessionLocal
from .engine import SolverConfig, solve  # noqa: F401  (solve kept importable from here)
from .engine.heuristic import solve_by_method
from .engine.diagnosis import precheck, summarize
from .engine.metrics import score_schedule
from .engine.problem import Problem, build_problem
from .engine.schedule_validator import validate_schedule
from .services import MODEL_MAP, load_db_inputs, row_to_dict
from .validator import validate as validate_dataset

log = logging.getLogger("next_class.scheduling")
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="solver")

# Cancel support: run id -> the live CP-SAT solver (while it searches) and the ids the user asked to stop.
_live_solvers: dict[int, Any] = {}
_cancelled: set[int] = set()
_lock = threading.Lock()
CANCEL_MESSAGE = "ยกเลิกโดยผู้ใช้ — ไม่มีการบันทึกตาราง (กดสร้างตารางใหม่เพื่อลองอีกครั้ง)"


def cancel(db: Session, run: models.ScheduleRun) -> bool:
    """Stop a queued or running solve. Returns False when the run has already finished."""
    if run.state not in ("queued", "running"):
        return False
    with _lock:
        _cancelled.add(run.id)
        solver = _live_solvers.get(run.id)
    if solver is not None:
        solver.StopSearch()          # the solve() call returns almost at once; _execute records the cancel
    if run.state == "queued":        # never started: close it here, _execute will skip it
        run.state, run.schedule_status, run.message = "cancelled", "cancelled", CANCEL_MESSAGE
        run.finished_at = datetime.now(timezone.utc)
    db.commit()
    return True


def _is_cancelled(run_id: int) -> bool:
    with _lock:
        return run_id in _cancelled


def load_records(db: Session) -> dict[str, list[dict[str, Any]]]:
    return {k: [row_to_dict(k, o) for o in db.scalars(select(MODEL_MAP[k])).all()] for k in IMPORT_ORDER}


def dataset_gate(db: Session) -> dict[str, Any]:
    """Phase 1 Smart Data Validator must report 0 errors before solving."""
    return validate_dataset(load_db_inputs(db)).to_dict()


def make_config(overrides: dict[str, Any] | None) -> SolverConfig:
    base = SolverConfig()
    if not overrides:
        return base
    data = base.model_dump()
    weights = overrides.pop("weights", None) or {}
    data.update({k: v for k, v in overrides.items() if v is not None})
    for k, w in weights.items():
        data[f"weight_{k.lower()}"] = w
    return SolverConfig(**data)


def active_constraints(db: Session) -> list[dict[str, Any]]:
    """Dynamic constraint instances currently in force (Phase 3), as plain dicts."""
    rows = db.scalars(select(models.DynamicConstraint).order_by(models.DynamicConstraint.created_at,
                                                                 models.DynamicConstraint.id)).all()
    return [{"id": r.id, "type": r.type, "params": r.params, "hard": r.hard, "weight": r.weight, "enabled": r.enabled,
             "label": r.label, "source": r.source} for r in rows]


def build(db: Session, cfg: SolverConfig, dynamic: list[dict[str, Any]] | None = None) -> Problem:
    """Problem from the database. `dynamic=None` -> the constraints currently active in the database."""
    p = build_problem(load_records(db), cfg.allow_general_in_special_rooms,
                      dynamic=active_constraints(db) if dynamic is None else dynamic, auto_joint=cfg.auto_joint)
    p.max_consecutive_periods = cfg.max_consecutive_periods
    p.ignore_joint_capacity = cfg.ignore_joint_capacity
    p.no_student_gaps = cfg.no_student_gaps
    return p


# ------------------------------------------------------------------------------------------- solver time
AUTO_MIN_SECONDS, AUTO_MAX_SECONDS = 30, 600


def recommended_time(p: Problem) -> dict[str, Any]:
    """How long to let the solver search for this dataset ("auto" time limit).

    Measured on the bundled sample sets (2 CPU cores): 81 periods/week -> a valid timetable within seconds,
    270 -> ~40 s, 810 -> ~150 s. So: 20 s + 0.2 s per weekly period, plus a little per hard rule,
    rounded up to 10 s and kept between 30 s and 10 minutes.
    """
    periods = sum(a.periods for a in p.assignments)
    rules = len(p.dynamic or [])
    raw = 20 + 0.2 * periods + 2 * rules
    seconds = int(min(AUTO_MAX_SECONDS, max(AUTO_MIN_SECONDS, -(-raw // 10) * 10)))
    groups = len({a.group_id for a in p.assignments})
    size = "เล็ก" if periods <= 150 else "กลาง" if periods <= 450 else "ใหญ่"
    return {"seconds": seconds, "periods": periods, "groups": groups, "size": size,
            "reason": f"ข้อมูลขนาด{size}: {groups} กลุ่มเรียน {periods} คาบ/สัปดาห์ → ให้ Solver คิด {seconds} วินาที"}


# ------------------------------------------------------------------------------------------- break times
BREAK_TYPES = ("lunch", "break")


def break_periods(db: Session) -> list[dict[str, Any]]:
    """Each period with its time and whether it is a break: "break" (every day), "mixed" (some days) or "class"."""
    by_p: dict[int, list[models.TimeSlot]] = {}
    for s in db.scalars(select(models.TimeSlot)).all():
        by_p.setdefault(s.period, []).append(s)
    out = []
    for p in sorted(by_p):
        ss = by_p[p]
        n = sum(1 for s in ss if s.slot_type in BREAK_TYPES)
        t = next((s for s in ss if s.slot_type == "class"), ss[0])
        out.append({"period": p, "start_time": t.start_time, "end_time": t.end_time,
                    "state": "break" if n == len(ss) else "mixed" if n else "class",
                    "activity": any(s.slot_type == "activity" for s in ss)})
    return out


def set_breaks(db: Session, changes: dict[int, bool]) -> list[str]:
    """Turn whole periods (every day) into breaks (True) or back into teaching periods (False).

    A break around midday becomes "lunch", any other "break"; activity slots are left alone. The caller commits.
    Returns the slot ids that changed.
    """
    changed = []
    for s in db.scalars(select(models.TimeSlot).where(models.TimeSlot.period.in_(list(changes)))).all():
        if changes[s.period] and s.slot_type == "class":
            s.slot_type = "lunch" if "11:00" <= s.start_time <= "13:00" else "break"
            changed.append(s.slot_id)
        elif not changes[s.period] and s.slot_type in BREAK_TYPES:
            s.slot_type = "class"
            changed.append(s.slot_id)
    return changed


def entry_dicts(p: Problem, solver_entries) -> list[dict[str, Any]]:
    amap = {a.id: a for a in p.assignments}
    smap = {s.id: s for s in p.slots}
    out = []
    for e in solver_entries:
        a, s = amap[e.assignment_id], smap[e.slot_id]
        out.append({"assignment_id": a.id, "teacher_id": getattr(e, "teacher_id", None) or a.teacher_id,
                    "subject_id": a.subject_id, "class_id": a.group_id, "room_id": e.room_id, "slot_id": s.id, "day": s.day, "period": s.period})
    return out


def submit(db: Session, cfg: SolverConfig, dataset_id: str) -> models.ScheduleRun:
    run = models.ScheduleRun(dataset_id=dataset_id, state="queued", config=cfg.model_dump(), purpose="production",
                             constraint_set=active_constraints(db))
    db.add(run)
    db.commit()
    db.refresh(run)
    _executor.submit(_execute, run.id)
    return run


# fallback ladder when the strict options leave no timetable (each step keeps fewer extras)
_RELAX_STEPS: list[tuple[str, dict[str, Any]]] = [
    ("ไม่ตรวจความจุห้องเรียนรวม / ไม่บังคับห้ามคาบว่าง / ไม่บังคับบล็อกต่อเนื่อง",
     {"ignore_joint_capacity": True, "no_student_gaps": False, "subject_blocks": False}),
    ("ปิดการเรียนรวมอัตโนมัติด้วย",
     {"ignore_joint_capacity": True, "no_student_gaps": False, "subject_blocks": False, "auto_joint": False}),
]


def _execute(run_id: int, hint: list[dict[str, Any]] | None = None) -> None:
    db = SessionLocal()
    run = None
    try:
        run = db.get(models.ScheduleRun, run_id)
        if run is None or run.state == "cancelled" or _is_cancelled(run_id):
            run = None  # cancelled while queued: nothing to do (cancel() already closed it)
            return
        run.state, run.started_at = "running", datetime.now(timezone.utc)
        db.commit()
        cfg = SolverConfig(**run.config)
        p = build(db, cfg, run.constraint_set if run.constraint_set is not None else None)
        run.dataset_id = p.fingerprint
        findings = precheck(p)
        if p.dynamic:
            from .engine.constraints import detect_conflicts
            findings = findings + detect_conflicts(p)
        def _register(solver: Any) -> None:
            with _lock:
                _live_solvers[run_id] = solver
            if _is_cancelled(run_id):
                # cancelled while the model was being built: StopSearch() before Solve() has no effect,
                # so give the search no time at all instead
                solver.parameters.max_time_in_seconds = 0.001

        try:
            result = solve_by_method(p, cfg, hint=hint, on_solver=_register)
            # Nothing found: relax the strict extras step by step so a timetable is always produced
            # (competition use) and say so in the message.
            if not result.entries and not hint and not _is_cancelled(run_id):
                for label, upd in _RELAX_STEPS:
                    if all(getattr(cfg, k) == v for k, v in upd.items()):
                        continue
                    cfg2 = cfg.model_copy(update=upd)
                    p2 = build(db, cfg2, run.constraint_set if run.constraint_set is not None else None)
                    r2 = solve_by_method(p2, cfg2, hint=None, on_solver=_register)
                    if r2.entries:
                        r2.message = f"ตัวเลือกบังคับเดิมจัดไม่ได้ จึงผ่อนปรน ({label}) — {r2.message}"
                        r2.stats = {**r2.stats, "relaxed": label}
                        result, cfg, p = r2, cfg2, p2
                        break
        finally:
            with _lock:
                _live_solvers.pop(run_id, None)
        if _is_cancelled(run_id):
            run.state, run.schedule_status, run.solver_status = "cancelled", "cancelled", result.status
            run.runtime_seconds, run.message = result.wall_time, CANCEL_MESSAGE
            return
        entries = entry_dicts(p, result.entries)
        run.solver_status = result.status
        run.runtime_seconds = result.wall_time
        run.objective_value = result.objective
        run.best_bound = result.best_bound
        run.message = result.message
        run.stats = result.stats
        if entries:
            # Independent validation: only the dataset + entries, never the solver's word.
            vr = validate_schedule(p, entries, allow_general_in_special_rooms=cfg.allow_general_in_special_rooms)
            run.validation = vr.to_dict()
            run.hard_passed = vr.passed
            run.scores = score_schedule(p, entries, cfg.weights(), cfg.max_consecutive_theory, vr.passed,
                                        vr.checks, result.solver_penalties)
            run.total_score = run.scores["total_score"]
            run.schedule_status = "ready" if vr.passed else "rejected"
            if not vr.passed:
                run.message = (run.message or "") + " — แต่ Independent Validator พบการละเมิด Hard Constraint จึงไม่อนุญาตให้ใช้งาน"
            for e in entries:
                db.add(models.ScheduleEntry(run_id=run.id, **e))
        else:
            run.schedule_status = "no_solution"
            run.hard_passed = None
        run.diagnostics = summarize(result.status, findings, result.conflict_core, result.message)
        run.state = "completed"
    except Exception as exc:  # keep the API alive; record the failure
        log.exception("solver run %s failed", run_id)
        db.rollback()
        run = db.get(models.ScheduleRun, run_id)
        if run is not None:
            run.state = "failed"
            # Phase 5: the traceback stays in the server log only; clients get a safe message.
            run.message = f"เกิดข้อผิดพลาดภายในระหว่างจัดตาราง ({type(exc).__name__}) — ดูรายละเอียดใน log ของเซิร์ฟเวอร์"
            run.stats = {"error_type": type(exc).__name__}
    finally:
        with _lock:
            _cancelled.discard(run_id)
        if run is not None:
            run.finished_at = datetime.now(timezone.utc)
            db.commit()
        db.close()


def recover_interrupted(db: Session) -> None:
    """Runs left queued/running by a previous process can never finish; mark them failed."""
    db.execute(update(models.ScheduleRun).where(models.ScheduleRun.state.in_(["queued", "running"]))
               .values(state="failed", message="ถูกยกเลิกเพราะเซิร์ฟเวอร์รีสตาร์ต"))
    db.commit()


def revalidate(db: Session, run: models.ScheduleRun) -> dict[str, Any]:
    """Re-run the independent validator against the CURRENT database contents."""
    cfg = SolverConfig(**run.config)
    p = build(db, cfg, run.constraint_set if run.constraint_set is not None else [])
    entries = [{c: getattr(e, c) for c in ("assignment_id", "teacher_id", "subject_id", "class_id", "room_id", "slot_id", "day", "period")}
               for e in run.entries]
    vr = validate_schedule(p, entries, allow_general_in_special_rooms=cfg.allow_general_in_special_rooms)
    return {**vr.to_dict(), "dataset_id": p.fingerprint, "dataset_changed": p.fingerprint != run.dataset_id}
