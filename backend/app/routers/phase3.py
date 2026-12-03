"""Phase 3 API: constraint registry, AI Copilot, proposals (preview / confirm / apply), versions, audit, simulation.

Every endpoint checks the caller's role at the backend (see auth.py)."""
from __future__ import annotations

import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models
from ..auth import permissions, User, current_account, current_identity, current_user, require_admin
from ..config import get_settings
from ..copilot.howto import howto_suggestions
from ..copilot.personal import personal_chat, personal_suggestions
from ..copilot.files import MAX_BYTES
from ..copilot.pipeline import process_file_message, process_message
from ..copilot.providers import ProviderError, get_provider
from ..database import get_db
from ..engine import SolverConfig
from ..engine.constraints import ConstraintError, ConstraintInstance, compile_set, registry_overview
from ..engine.problem import build_problem
from ..proposals import (ProposalError, adopt_run, apply, audit, create_draft, current_run, current_version, proposal_dict,
                         reject, run_entries, start_preview, undo)
from ..scheduling import active_constraints, load_records, make_config
from ..services import CHALLENGE_DIR, records_from_folder
from ..simulation import INFEASIBLE_SCENARIOS, SCENARIOS, run_scenarios, scenario_constraints

router = APIRouter(tags=["phase 3"])


def _err(exc: ProposalError) -> HTTPException:
    return HTTPException(exc.status, {"code": exc.code, "message": exc.message})


def _cerr(exc: ConstraintError) -> HTTPException:
    return HTTPException(422, exc.to_dict())


# ------------------------------------------------------------------------------------------- auth
@router.get("/auth/me")
def me(db: Session = Depends(get_db), user: User = Depends(current_identity)) -> dict[str, Any]:
    from .accounts import me_dict
    return me_dict(user, db)


# ------------------------------------------------------------------------------------------- constraints
@router.get("/constraints/registry")
def registry(user: User = Depends(current_user)) -> dict[str, Any]:
    """Hard / soft / dynamic constraint registry with parameter schemas."""
    return registry_overview(SolverConfig())


@router.get("/constraints/dynamic")
def list_dynamic(db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict[str, Any]]:
    from ..engine.constraints import compile_set as _cs  # noqa: F401

    p = build_problem(load_records(db), dynamic=None)
    comp, errs = compile_set(active_constraints(db), p)
    desc = {c.inst.id: c.describe() for c in comp}
    rows = db.scalars(select(models.DynamicConstraint).order_by(models.DynamicConstraint.created_at)).all()
    return [{"id": r.id, "type": r.type, "params": r.params, "hard": r.hard, "weight": r.weight, "enabled": r.enabled,
             "source": r.source, "created_by": r.created_by, "created_at": r.created_at, "proposal_id": r.proposal_id,
             "description": desc.get(r.id) or r.label, "valid": r.id in desc} for r in rows]


class ValidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    constraints: list[dict[str, Any]] = Field(..., max_length=50)


@router.post("/constraints/validate")
def validate_constraints(req: ValidateRequest, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    """Dry run: parameter + entity validation and static conflict detection. Stores nothing."""
    from ..engine.constraints import detect_conflicts

    records = load_records(db)
    p = build_problem(records)
    comp, errors = compile_set(req.constraints, p)
    out: dict[str, Any] = {"valid": not errors, "errors": errors,
                           "accepted": [{"id": c.inst.id, "type": c.inst.type, "description": c.describe()} for c in comp]}
    if not errors:
        p2 = build_problem(records, dynamic=active_constraints(db) + req.constraints)
        out["conflicts"] = detect_conflicts(p2)
    return out


class ProposeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = Field("เปลี่ยนเงื่อนไขการจัดตาราง", max_length=300)
    add: list[ConstraintInstance] = Field(default_factory=list, max_length=20)
    remove_ids: list[str] = Field(default_factory=list, max_length=20)
    weights: dict[str, int] | None = None


@router.post("/constraints/propose", status_code=201)
def propose_constraints(req: ProposeRequest, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    """Create a draft proposal from structured constraints (nothing is applied; use preview then apply)."""
    try:
        prop = create_draft(db, user, source="manual", summary=req.summary, add=[c.model_dump() for c in req.add],
                            remove_ids=req.remove_ids, config_overrides={"weights": req.weights} if req.weights else None)
    except ConstraintError as exc:
        audit(db, user, "proposal.create", outcome="rejected", details={"error": exc.to_dict()})
        raise _cerr(exc) from None
    return proposal_dict(prop)


# ------------------------------------------------------------------------------------------- copilot
class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(..., max_length=1200)
    conversation_id: str | None = Field(None, max_length=64)


SUGGESTIONS = [
    {"label": "ห้ามครู T03 สอนวันพุธ", "mutates": True}, {"label": "ปิดห้อง R09 แล้วจัดตารางใหม่", "mutates": True},
    {"label": "ย้ายวิชาปฏิบัติไปช่วงบ่าย", "mutates": True}, {"label": "ช่วยลดช่วงเวลาว่างของ G01", "mutates": True},
    {"label": "กระจายภาระครูให้สมดุลขึ้น", "mutates": True}, {"label": "จัดตารางใหม่โดยพยายามเปลี่ยนห้องให้น้อยที่สุด", "mutates": True},
    {"label": "วิเคราะห์ว่าครูคนไหนมีคาบสอนติดกันมากเกินไป", "mutates": False}, {"label": "มีห้องไหนใช้งานน้อยที่สุด", "mutates": False},
    {"label": "สรุปผลการจัดตาราง", "mutates": False}, {"label": "ทำไม Solver จัดตารางแบบนี้", "mutates": False},
]


@router.post("/copilot/chat")
def chat(req: ChatRequest, db: Session = Depends(get_db), user: User = Depends(current_account)) -> dict[str, Any]:
    if not user.is_staff:  # teacher / student: read-only, answers built only from their own part of the timetable
        return personal_chat(db, user, req.message, req.conversation_id)
    return process_message(db, user, req.message, req.conversation_id)


@router.post("/copilot/chat-file")
async def chat_file(message: str = Form("", max_length=1200), conversation_id: str | None = Form(None, max_length=64),
                    file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(current_account)) -> dict[str, Any]:
    """Ask น้องไทม์ about an attached file (CSV / Excel / PDF / image). Staff only; read-only."""
    if not user.is_staff:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "การแนบไฟล์ใช้ได้เฉพาะผู้ดูแลและเจ้าหน้าที่")
    data = await file.read(MAX_BYTES + 1)
    return process_file_message(db, user, message, file.filename or "file", data, conversation_id)


@router.get("/copilot/suggestions")
def suggestions(user: User = Depends(current_account)) -> list[dict[str, Any]]:
    if not user.is_staff:
        return personal_suggestions(user)
    return [s for s in SUGGESTIONS if user.is_admin or not s["mutates"]] + howto_suggestions(user.role)


@router.get("/copilot/status")
def copilot_status(probe: bool = False, user: User = Depends(current_user)) -> dict[str, Any]:
    """API connection status. `probe=true` makes one tiny real call to the configured AI service (only when a key is set)."""
    s = get_settings()
    out: dict[str, Any] = {"configured_provider": s.ai_provider, "gemini_key_configured": bool(s.gemini_api_key),
                           "gemini_model": s.gemini_model, "ai_key_configured": bool(s.ai_api_key),
                           "ai_base_url": s.ai_base_url, "ai_model": s.ai_model}
    try:
        prov = get_provider()
    except ProviderError as exc:
        return {**out, "active_provider": "rule_based", "active_model": None, "connected": False, "message": exc.message}
    out["active_provider"], out["active_model"] = prov.name, prov.model
    label = "Gemini" if prov.name == "gemini" else "บริการ AI (OpenAI-compatible)"
    if prov.name == "rule_based":
        out.update(connected=False, message="ยังไม่ได้ตั้งค่า API key ของ AI — ใช้ตัวแปลคำสั่งแบบกฎ (rule-based) ที่รองรับรูปแบบคำสั่งที่กำหนดเท่านั้น")
    elif probe and hasattr(prov, "probe"):
        try:
            prov.probe()
            out.update(connected=True, message=f"เชื่อมต่อ{label}สำเร็จ")
        except ProviderError as exc:
            out.update(connected=False, message=exc.message, error_code=exc.code)
    else:
        out.update(connected=None, message=f"ตั้งค่า{label}แล้ว (ยังไม่ได้ทดสอบการเชื่อมต่อ — กดปุ่มทดสอบ)")
    return out


@router.get("/copilot/history")
def history(conversation_id: str | None = None, limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db),
            user: User = Depends(current_user)) -> list[dict[str, Any]]:
    q = select(models.AIInteraction)
    if not user.is_admin:  # viewers only ever see their own conversation history
        q = q.where(models.AIInteraction.user == user.name)
    if conversation_id:
        q = q.where(models.AIInteraction.conversation_id == conversation_id)
    rows = db.scalars(q.order_by(models.AIInteraction.id.desc()).limit(limit)).all()[::-1]
    return [{"id": r.id, "conversation_id": r.conversation_id, "created_at": r.created_at, "user": r.user, "prompt": r.prompt,
             "provider": r.provider, "intent": r.intent, "status": r.status, "message": (r.response or {}).get("message"),
             "proposal_id": r.proposal_id, "latency_ms": r.latency_ms} for r in rows]


# ------------------------------------------------------------------------------------------- proposals
@router.get("/proposals")
def list_proposals(status_: str | None = Query(None, alias="status"), limit: int = Query(30, ge=1, le=200),
                   db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict[str, Any]]:
    q = select(models.ScheduleProposal)
    if status_:
        q = q.where(models.ScheduleProposal.status == status_)
    return [proposal_dict(p, full=False) for p in db.scalars(q.order_by(models.ScheduleProposal.id.desc()).limit(limit)).all()]


def _prop(db: Session, pid: int) -> models.ScheduleProposal:
    p = db.get(models.ScheduleProposal, pid)
    if p is None:
        raise HTTPException(404, f"ไม่พบข้อเสนอ #{pid}")
    return p


@router.get("/proposals/{pid}")
def get_proposal(pid: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    return proposal_dict(_prop(db, pid))


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    time_limit_seconds: float | None = Field(None, gt=0, le=600)
    num_workers: int | None = Field(None, ge=1, le=64)


@router.post("/proposals/{pid}/preview", status_code=202)
def preview(pid: int, req: PreviewRequest | None = None, db: Session = Depends(get_db),
            user: User = Depends(require_admin)) -> dict[str, Any]:
    """Run the real solver + independent validator on the proposal in a separate preview run. Poll GET /proposals/{id}."""
    prop = _prop(db, pid)
    try:
        start_preview(db, prop, user, req.model_dump(exclude_none=True) if req else None)
    except ProposalError as exc:
        raise _err(exc) from None
    return proposal_dict(prop, full=False)


@router.post("/proposals/{pid}/apply")
def apply_proposal(pid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    """Admin confirmation: make the previewed timetable the new current version."""
    prop = _prop(db, pid)
    try:
        v = apply(db, prop, user)
    except ProposalError as exc:
        raise _err(exc) from None
    return {"applied": True, "version_id": v.id, "version_no": v.version_no, "run_id": v.run_id, "proposal": proposal_dict(prop, full=False)}


class RejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str | None = Field(None, max_length=300)


@router.post("/proposals/{pid}/reject")
def reject_proposal(pid: int, req: RejectRequest | None = None, db: Session = Depends(get_db),
                    user: User = Depends(require_admin)) -> dict[str, Any]:
    prop = _prop(db, pid)
    try:
        reject(db, prop, user, req.reason if req else None)
    except ProposalError as exc:
        raise _err(exc) from None
    return proposal_dict(prop, full=False)


@router.get("/proposals/{pid}/entries")
def proposal_entries(pid: int, view: Literal["class", "teacher", "room"] = "class", key: str | None = None,
                     db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    """Before / after timetable grids for the preview (only once the proposal passed solver + validator)."""
    prop = _prop(db, pid)
    if prop.status not in ("ready", "applied", "stale"):
        raise HTTPException(409, "ยังไม่มีผล Preview (Solver/Validator ยังไม่เสร็จหรือไม่ผ่าน)")
    field = {"class": "class_id", "teacher": "teacher_id", "room": "room_id"}[view]

    def grid(entries):
        g: dict[str, dict[str, Any]] = {}
        for e in entries:
            if key and e[field] != key:
                continue
            g.setdefault(e[field], {})[f"{e['day']}-{e['period']}"] = e
        return g

    after = run_entries(db.get(models.ScheduleRun, prop.run_id)) if prop.run_id else []
    before = run_entries(db.get(models.ScheduleRun, prop.base_run_id)) if prop.base_run_id else []
    return {"proposal_id": pid, "view": view, "before": grid(before), "after": grid(after)}


# ------------------------------------------------------------------------------------------- versions
def _version_dict(v: models.ScheduleVersion) -> dict[str, Any]:
    return {"id": v.id, "version_no": v.version_no, "run_id": v.run_id, "created_at": v.created_at, "created_by": v.created_by,
            "source": v.source, "proposal_id": v.proposal_id, "is_current": v.is_current, "parent_version_id": v.parent_version_id,
            "total_score": v.total_score, "note": v.note, "constraints": len(v.constraint_snapshot or [])}


@router.get("/versions")
def versions(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    rows = db.scalars(select(models.ScheduleVersion).order_by(models.ScheduleVersion.version_no.desc())).all()
    run = current_run(db)
    return {"current": _version_dict(current_version(db)) if current_version(db) else None,
            "current_run_id": run.id if run else None, "implicit_current": bool(run and current_version(db) is None),
            "versions": [_version_dict(v) for v in rows]}


class AdoptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: int


@router.post("/versions/adopt", status_code=201)
def adopt(req: AdoptRequest, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    try:
        return _version_dict(adopt_run(db, req.run_id, user))
    except ProposalError as exc:
        raise _err(exc) from None


@router.post("/versions/undo")
def undo_version(db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    try:
        return _version_dict(undo(db, user))
    except ProposalError as exc:
        raise _err(exc) from None


# ------------------------------------------------------------------------------------------- audit
@router.get("/audit")
def audit_log(action: str | None = None, limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db),
              user: User = Depends(require_admin)) -> list[dict[str, Any]]:
    q = select(models.AuditLog)
    if action:
        q = q.where(models.AuditLog.action == action)
    rows = db.scalars(q.order_by(models.AuditLog.id.desc()).limit(limit)).all()
    return [{"id": r.id, "created_at": r.created_at, "user": r.user, "role": r.role, "action": r.action, "entity_type": r.entity_type,
             "entity_id": r.entity_id, "outcome": r.outcome, "details": r.details, "ai_interaction_id": r.ai_interaction_id,
             "proposal_id": r.proposal_id, "schedule_version_id": r.schedule_version_id} for r in rows]


# ------------------------------------------------------------------------------------------- simulation
_jobs: dict[str, dict[str, Any]] = {}
_jobs_lock = threading.Lock()
_sim_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="simulation")


@router.get("/simulation/scenarios")
def scenarios(user: User = Depends(current_user)) -> dict[str, Any]:
    return {"challenge": [s.to_dict() for s in SCENARIOS.values()], "infeasible": [s.to_dict() for s in INFEASIBLE_SCENARIOS.values()],
            "datasets": ["challenge", "database"],
            "note": "จำลองด้วย Solver จริง ไม่แก้ Dataset หรือตารางปัจจุบัน (Developer/Test tool — ไม่ใช่ระบบสุ่มโจทย์)"}


class SimRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario_ids: list[str] = Field(..., min_length=1, max_length=20)
    combine: bool = False
    dataset: Literal["challenge", "database"] = "challenge"
    extra_constraints: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    time_limit_seconds: float = Field(30, gt=0, le=120)  # Phase 5: 10 s was not enough for the challenge dataset
    num_workers: int = Field(4, ge=1, le=16)


@router.post("/simulation/run", status_code=202)
def sim_run(req: SimRequest, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    """Run scenarios in the background with the real solver. Results live only in memory; nothing is saved or applied."""
    try:
        records = records_from_folder(CHALLENGE_DIR) if req.dataset == "challenge" else load_records(db)
        cfg = SolverConfig(time_limit_seconds=req.time_limit_seconds, num_workers=req.num_workers,
                           diagnosis_time_limit_seconds=req.time_limit_seconds)
        from ..simulation import get_scenarios
        get_scenarios(req.scenario_ids)
    except KeyError as exc:
        raise HTTPException(404, str(exc.args[0])) from None
    jid = uuid.uuid4().hex[:12]
    with _jobs_lock:
        _jobs[jid] = {"job_id": jid, "state": "running", "dataset": req.dataset, "results": [], "created_by": user.name}
        for old in list(_jobs)[:-20]:
            _jobs.pop(old, None)
    audit(db, user, "simulation.run", entity_type="simulation", entity_id=jid,
          details={"scenarios": req.scenario_ids, "combine": req.combine, "dataset": req.dataset})

    def work() -> None:
        try:
            res = run_scenarios(records, req.scenario_ids, cfg, combine=req.combine, extra=req.extra_constraints or None)
            with _jobs_lock:
                _jobs[jid].update(state="done", results=res)
        except Exception as exc:  # report, never crash the pool
            logging.getLogger("next_class.simulation").exception("simulation job %s failed", jid)
            with _jobs_lock:
                _jobs[jid].update(state="failed", error=f"Simulation ล้มเหลว ({type(exc).__name__}) — ดูรายละเอียดใน log ของเซิร์ฟเวอร์")

    _sim_pool.submit(work)
    return {"job_id": jid, "state": "running", "poll": f"/api/simulation/jobs/{jid}"}


@router.get("/simulation/jobs/{jid}")
def sim_job(jid: str, user: User = Depends(current_user)) -> dict[str, Any]:
    with _jobs_lock:
        j = _jobs.get(jid)
    if j is None:
        raise HTTPException(404, "ไม่พบงานจำลอง (ผลจำลองเก็บในหน่วยความจำชั่วคราว)")
    return j


class SimProposeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario_ids: list[str] = Field(..., min_length=1, max_length=20)


@router.post("/simulation/propose", status_code=201)
def sim_propose(req: SimProposeRequest, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    """Turn simulation scenarios into a normal draft proposal on the REAL dataset. Still needs preview + admin apply."""
    try:
        cons = scenario_constraints(req.scenario_ids)
    except KeyError as exc:
        raise HTTPException(404, str(exc.args[0])) from None
    cons = [{**c, "id": None, "source": "simulation"} for c in cons]
    try:
        prop = create_draft(db, user, source="simulation", summary="Apply ผลจำลอง " + ", ".join(req.scenario_ids), add=cons)
    except ConstraintError as exc:
        raise _cerr(exc) from None
    return proposal_dict(prop)
