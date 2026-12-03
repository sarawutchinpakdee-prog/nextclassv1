"""Phase 2 scheduling API.

Solving runs in a background worker; POST /generate returns 202 immediately and
the client polls /status. Extension points for later phases (export, viewer)
are intentionally not implemented here.
"""
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models
from ..auth import User, current_user, require_admin
from ..database import get_db
from ..engine.config import SOFT_IDS, SOFT_LABELS, SolverConfig
from ..engine.diagnosis import precheck
from ..engine.schedule_validator import HARD_LABELS
from ..proposals import audit
from ..solver_prefs import SolverPrefs, is_configured, load_prefs, save_prefs, with_prefs
from ..scheduling import break_periods, build, cancel, recommended_time, dataset_gate, make_config, revalidate, set_breaks, submit

router = APIRouter(prefix="/schedules", tags=["scheduling"], dependencies=[Depends(current_user)])
_admin = [Depends(require_admin)]  # Phase 4: creating/deleting schedules is Admin-only

ENTRY_FIELDS = ("assignment_id", "teacher_id", "subject_id", "class_id", "room_id", "slot_id", "day", "period")


class GenerateRequest(BaseModel):
    time_limit_seconds: float | None = Field(None, gt=0, le=3600)
    # true = choose the time limit from the size of the data (see scheduling.recommended_time); overrides the above
    auto_time: bool = False
    num_workers: int | None = Field(None, ge=1, le=64)
    random_seed: int | None = None
    method: Literal["fast", "balanced", "thorough"] | None = None   # None = the saved setting
    max_consecutive_theory: int | None = Field(None, ge=1, le=10)
    allow_general_in_special_rooms: bool | None = None
    weights: dict[str, int] | None = Field(None, description="e.g. {\"S12\": 15, \"S18\": 0}")
    # rest for students: a group studies at most this many back-to-back periods (0 = no limit)
    max_consecutive_periods: int | None = Field(None, ge=0, le=12)
    # break times chosen before solving: {period: true = break every day, false = teaching period again}.
    # Saved to the timeslots data, so the timetable, exports and later checks all show the break.
    breaks: dict[int, bool] | None = Field(None, max_length=24)


class GenerateAccepted(BaseModel):
    time_limit_seconds: float | None = None
    time_reason: str | None = None
    schedule_id: int
    dataset_id: str
    state: str
    status_url: str
    result_url: str


class RunStatus(BaseModel):
    schedule_id: int
    dataset_id: str
    state: str
    solver_status: str | None
    schedule_status: str | None
    runtime_seconds: float | None
    message: str | None
    created_at: Any
    started_at: Any
    finished_at: Any
    time_limit_seconds: float | None = None   # longest the solver may search (progress bar)
    elapsed_seconds: float | None = None      # seconds since the run started (only while running)


def _run_or_404(db: Session, run_id: int) -> models.ScheduleRun:
    run = db.get(models.ScheduleRun, run_id)
    if run is None:
        raise HTTPException(404, f"ไม่พบตาราง #{run_id}")
    return run


def _elapsed(run: models.ScheduleRun) -> float | None:
    if run.state != "running" or run.started_at is None:
        return None
    st = run.started_at if run.started_at.tzinfo else run.started_at.replace(tzinfo=timezone.utc)
    return max(0.0, (datetime.now(timezone.utc) - st).total_seconds())


def _status(run: models.ScheduleRun) -> dict[str, Any]:
    return {"time_limit_seconds": (run.config or {}).get("time_limit_seconds"), "elapsed_seconds": _elapsed(run),
            "schedule_id": run.id, "dataset_id": run.dataset_id, "state": run.state, "solver_status": run.solver_status,
            "schedule_status": run.schedule_status, "runtime_seconds": run.runtime_seconds, "message": run.message,
            "created_at": run.created_at, "started_at": run.started_at, "finished_at": run.finished_at}


def _entries(run: models.ScheduleRun) -> list[dict[str, Any]]:
    return sorted(({f: getattr(e, f) for f in ENTRY_FIELDS} for e in run.entries),
                  key=lambda e: (e["class_id"], e["slot_id"]))


def _done(run: models.ScheduleRun) -> None:
    if run.state in ("queued", "running"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"ตาราง #{run.id} ยังประมวลผลอยู่ (state={run.state})")


@router.get("/config")
def config() -> dict[str, Any]:
    """Current solver configuration from environment (SOLVER_* variables)."""
    cfg = SolverConfig()
    return {"config": cfg.model_dump(), "soft_constraints": [{"id": k, "label": SOFT_LABELS[k], "weight": cfg.weights()[k]} for k in SOFT_IDS],
            "hard_constraints": [{"id": k, "label": v} for k, v in HARD_LABELS.items()]}


@router.post("/precheck")
def run_precheck(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Validate the dataset and run the feasibility pre-check without solving."""
    gate = dataset_gate(db)
    p = build(db, SolverConfig())
    return {"dataset_id": p.fingerprint, "dataset_ok": gate["ok"], "dataset_errors": gate["summary"]["errors"],
            "findings": precheck(p)}


@router.get("/recommended-time")
def get_recommended_time(db: Session = Depends(get_db)) -> dict[str, Any]:
    """The "auto" solver time for the data now in the system, with a short reason to show the user."""
    return recommended_time(build(db, SolverConfig()))


@router.get("/breaks")
def get_breaks(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Periods with their times and break state, and the default rest rule — asked before generating."""
    return {"periods": break_periods(db), "max_consecutive_periods": load_prefs(db).max_consecutive_periods}


class BreaksUpdate(BaseModel):
    breaks: dict[int, bool] = Field(max_length=24)


def _apply_breaks(db: Session, user: User, breaks: dict[int, bool]) -> None:
    known = {x["period"] for x in break_periods(db)}
    if unknown := sorted(set(breaks) - known):
        raise HTTPException(422, f"ไม่มีคาบ {', '.join(map(str, unknown))} ในข้อมูลคาบเวลา")
    changed = set_breaks(db, breaks)
    if changed:
        audit(db, user, "timeslots.breaks", entity_type="timeslots", details={
            "breaks": sorted(p for p, on in breaks.items() if on), "teaching": sorted(p for p, on in breaks.items() if not on),
            "slots": changed}, commit=False)
        db.commit()


@router.put("/breaks", dependencies=_admin)
def put_breaks(req: BreaksUpdate, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    """Save break periods from the settings page (same effect as choosing them before generating)."""
    _apply_breaks(db, user, req.breaks)
    return {"periods": break_periods(db), "max_consecutive_periods": load_prefs(db).max_consecutive_periods}


@router.get("/settings")
def get_settings_prefs(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Saved generation preferences (the defaults of every run) and the rules that are always enforced."""
    return {"prefs": load_prefs(db).model_dump(), "configured": is_configured(db),
            "hard_constraints": [{"id": k, "label": v} for k, v in HARD_LABELS.items()]}


@router.put("/settings", dependencies=_admin)
def put_settings_prefs(req: SolverPrefs, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    save_prefs(db, req, user.name)
    audit(db, user, "solver.settings", entity_type="settings", entity_id="solver", details=req.model_dump(), commit=False)
    db.commit()
    return get_settings_prefs(db)


@router.post("/generate", status_code=status.HTTP_202_ACCEPTED, response_model=GenerateAccepted, dependencies=_admin)
def generate(req: GenerateRequest | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    gate = dataset_gate(db)
    if not gate["ok"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, {
            "message": f"Dataset ยังไม่ผ่าน Smart Data Validator ({gate['summary']['errors']} ข้อผิดพลาด) จึงไม่ส่งให้ Solver",
            "errors": [i for i in gate["issues"] if i["severity"] == "error"][:50]})
    body = req.model_dump() if req else {}
    breaks = body.pop("breaks", None)
    auto_time = body.pop("auto_time", False)
    # saved preferences are the defaults; anything the request sets explicitly wins
    merged = with_prefs(db, body)
    try:
        cfg = make_config(merged)
    except Exception as exc:
        raise HTTPException(422, f"ค่า config ไม่ถูกต้อง: {exc}") from exc
    if breaks:
        _apply_breaks(db, user, breaks)
    p = build(db, cfg)
    if not p.assignments:
        raise HTTPException(422, "ยังไม่มีข้อมูล teaching_assignments ให้จัดตาราง")
    reason = None
    if auto_time:
        rec = recommended_time(p)
        cfg = cfg.model_copy(update={"time_limit_seconds": float(rec["seconds"])})
        reason = rec["reason"]
    run = submit(db, cfg, p.fingerprint)
    return GenerateAccepted(time_limit_seconds=cfg.time_limit_seconds, time_reason=reason, schedule_id=run.id, dataset_id=run.dataset_id, state=run.state,
                            status_url=f"/api/schedules/{run.id}/status", result_url=f"/api/schedules/{run.id}")


@router.get("", response_model=list[RunStatus])
def list_runs(limit: int = Query(20, ge=1, le=200), db: Session = Depends(get_db)):
    runs = db.scalars(select(models.ScheduleRun)
                      .where((models.ScheduleRun.purpose.is_(None)) | (models.ScheduleRun.purpose != "preview"))
                      .order_by(models.ScheduleRun.id.desc()).limit(limit)).all()
    return [_status(r) for r in runs]


@router.get("/{run_id}/status", response_model=RunStatus)
def get_status(run_id: int, db: Session = Depends(get_db)):
    return _status(_run_or_404(db, run_id))


@router.post("/{run_id}/cancel", response_model=RunStatus, dependencies=_admin)
def cancel_run(run_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Stop a queued/running solve (the "cancel" button). Nothing is saved; the user can start again."""
    run = _run_or_404(db, run_id)
    if not cancel(db, run):
        raise HTTPException(status.HTTP_409_CONFLICT, f"ตาราง #{run_id} คำนวณเสร็จแล้ว ({run.state}) จึงยกเลิกไม่ได้")
    audit(db, user, "schedule.cancel", entity_type="schedule_run", entity_id=str(run_id))
    db.refresh(run)
    return _status(run)


@router.get("/{run_id}")
def get_result(run_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Full Schedule Result. `entries` is only filled for a schedule that passed independent validation."""
    run = _run_or_404(db, run_id)
    _done(run)
    entries = _entries(run)
    ready = run.schedule_status == "ready"
    return {
        **_status(run),
        "objective_value": run.objective_value,
        "best_bound": run.best_bound,
        "hard_constraint_validation": {"passed": run.hard_passed,
                                       "checks": (run.validation or {}).get("checks", [])},
        "soft_constraint_scores": (run.scores or {}).get("terms", []),
        "quality_metrics": (run.scores or {}).get("metrics"),
        "total_score": run.total_score,
        "entries": entries if ready else [],
        "rejected_entries": entries if run.schedule_status == "rejected" else [],
        "validation_report": run.validation,
        "diagnostics": run.diagnostics,
        "config": run.config,
        "stats": run.stats,
    }


@router.get("/{run_id}/entries")
def get_entries(run_id: int, view: Literal["class", "teacher", "room"] = "class", key: str | None = None,
                db: Session = Depends(get_db)) -> dict[str, Any]:
    """Timetable grid(s) for a validated schedule, by class, teacher or room."""
    run = _run_or_404(db, run_id)
    _done(run)
    if run.schedule_status != "ready":
        raise HTTPException(409, f"ตาราง #{run.id} ไม่ผ่าน Independent Validation (status={run.schedule_status}) จึงไม่แสดงเป็นตารางสำเร็จ")
    field = {"class": "class_id", "teacher": "teacher_id", "room": "room_id"}[view]
    grids: dict[str, dict[str, Any]] = {}
    for e in _entries(run):
        if key and e[field] != key:
            continue
        grids.setdefault(e[field], {})[f"{e['day']}-{e['period']}"] = e
    return {"schedule_id": run.id, "view": view, "grids": grids}


@router.get("/{run_id}/scores")
def get_scores(run_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    run = _run_or_404(db, run_id)
    _done(run)
    if not run.scores:
        return {"schedule_id": run.id, "solver_status": run.solver_status, "scores": None,
                "message": "ไม่มีตารางให้คำนวณคะแนน"}
    return {"schedule_id": run.id, "solver_status": run.solver_status, "objective_value": run.objective_value, **run.scores}


@router.get("/{run_id}/validation")
def get_validation(run_id: int, recheck: bool = False, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Stored independent-validation report; `recheck=true` re-validates against current data."""
    run = _run_or_404(db, run_id)
    _done(run)
    if recheck and run.entries:
        return {"schedule_id": run.id, **revalidate(db, run)}
    return {"schedule_id": run.id, "dataset_id": run.dataset_id, **(run.validation or {"passed": None, "violations": [], "checks": []})}


@router.get("/{run_id}/diagnostics")
def get_diagnostics(run_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    run = _run_or_404(db, run_id)
    _done(run)
    return {"schedule_id": run.id, **(run.diagnostics or {})}


@router.delete("/{run_id}", dependencies=_admin)
def delete_run(run_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    run = _run_or_404(db, run_id)
    _done(run)
    used = db.scalar(select(models.ScheduleVersion.version_no).where(models.ScheduleVersion.run_id == run_id))
    if used is not None:  # Phase 4: a run that backs a version is a history snapshot and is never deleted
        raise HTTPException(status.HTTP_409_CONFLICT, f"ตาราง #{run_id} เป็น Snapshot ของเวอร์ชัน {used} จึงลบตารางนี้ตรง ๆ ไม่ได้ — ให้ลบที่เวอร์ชันนั้นแทน")
    db.delete(run)
    audit(db, user, "schedule.delete", entity_type="schedule_run", entity_id=run_id,
          details={"state": run.state, "schedule_status": run.schedule_status}, commit=False)
    db.commit()
    return {"deleted": run_id}
