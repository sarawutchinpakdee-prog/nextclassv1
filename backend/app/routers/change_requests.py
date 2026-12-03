"""Teacher change requests (teacher asks, Admin approves).

  GET  /api/change-requests                   teacher: own requests · admin: all (?status=pending)
  GET  /api/change-requests/options?entry_id  where this lesson could go (green / red per period)
  POST /api/change-requests/check             conflict check of one request (nothing saved)
  POST /api/change-requests                   send (teacher; refused if it conflicts)
  POST /api/change-requests/{id}/cancel       teacher, own pending request
  POST /api/change-requests/{id}/approve      admin: re-check, then the timetable changes (new version)
  POST /api/change-requests/{id}/reject       admin
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import change_requests as cr
from .. import models
from ..auth import User, current_account
from ..database import get_db
from ..manual_edit import EditContext
from ..proposals import ProposalError
from ..timetable import load_lookups

router = APIRouter(prefix="/change-requests", tags=["change requests"])


def _err(exc: ProposalError) -> HTTPException:
    return HTTPException(exc.status, {"code": exc.code, "message": exc.message})


def teacher_or_admin(user: User = Depends(current_account)) -> User:
    if user.is_admin or (user.role == "teacher" and user.teacher_id):
        return user
    raise HTTPException(403, {"code": "forbidden_role", "message": "คำขอเปลี่ยนคาบใช้ได้เฉพาะครูและผู้ดูแลระบบ"})


def admin_only(user: User = Depends(teacher_or_admin)) -> User:
    if not user.is_admin:
        raise HTTPException(403, {"code": "forbidden_role", "message": "ต้องเป็น Admin เท่านั้น"})
    return user


class RequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entry_id: str = Field(..., max_length=80)
    to_slot_id: str = Field(..., max_length=32)
    to_room_id: str | None = Field(None, max_length=32)


class CreateBody(RequestBody):
    reason: str = Field(..., max_length=500)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str | None = Field(None, max_length=500)
    # approve with the suggested fix (free room / nearest free period), worked out again on the server
    use_suggestion: bool = False


def _get(db: Session, rid: int, user: User) -> models.ChangeRequest:
    req = db.get(models.ChangeRequest, rid)
    if req is None or (not user.is_admin and req.teacher_id != user.teacher_id):
        raise HTTPException(404, {"code": "not_found", "message": f"ไม่พบคำขอ #{rid}"})
    return req


@router.get("")
def list_requests(status: str | None = None, db: Session = Depends(get_db), user: User = Depends(teacher_or_admin)) -> dict[str, Any]:
    q = select(models.ChangeRequest).order_by(models.ChangeRequest.id.desc())
    if not user.is_admin:
        q = q.where(models.ChangeRequest.teacher_id == user.teacher_id)
    if status:
        if status not in cr.STATUSES:
            raise HTTPException(422, {"code": "bad_status", "message": f"status ต้องเป็น {', '.join(cr.STATUSES)}"})
        q = q.where(models.ChangeRequest.status == status)
    lk = load_lookups(db)
    rows = db.scalars(q.limit(300)).all()
    cq = select(models.ChangeRequest.status, func.count()).group_by(models.ChangeRequest.status)
    if not user.is_admin:
        cq = cq.where(models.ChangeRequest.teacher_id == user.teacher_id)
    counts = {s: 0 for s in cr.STATUSES} | {s: n for s, n in db.execute(cq).all()}
    return {"requests": [cr.to_dict(r, lk) for r in rows], "counts": counts, "can_decide": user.is_admin,
            "can_request": user.role == "teacher"}


@router.get("/options")
def options(entry_id: str, db: Session = Depends(get_db), user: User = Depends(teacher_or_admin)) -> dict[str, Any]:
    try:
        ctx = EditContext(db)
        cr.own_lesson(ctx, user, entry_id)
        return ctx.targets({}, entry_id)
    except ProposalError as exc:
        raise _err(exc) from None


@router.post("/check")
def check(body: RequestBody, db: Session = Depends(get_db), user: User = Depends(teacher_or_admin)) -> dict[str, Any]:
    try:
        ctx = EditContext(db)
        cr.own_lesson(ctx, user, body.entry_id)
        pl, res, swap = cr.plan(ctx, body.entry_id, body.to_slot_id, body.to_room_id)
    except ProposalError as exc:
        raise _err(exc) from None
    return {**res, "swap_entry_id": swap, "to_room_id": pl.get(body.entry_id, {}).get("room_id")}


@router.post("", status_code=201)
def create(body: CreateBody, db: Session = Depends(get_db), user: User = Depends(teacher_or_admin)) -> dict[str, Any]:
    try:
        req = cr.create(db, user, body.entry_id, body.to_slot_id, body.to_room_id, body.reason)
    except ProposalError as exc:
        raise _err(exc) from None
    return cr.to_dict(req, load_lookups(db))


@router.post("/{rid}/cancel")
def cancel(rid: int, db: Session = Depends(get_db), user: User = Depends(teacher_or_admin)) -> dict[str, Any]:
    req = _get(db, rid, user)
    try:
        cr.cancel(db, user, req)
    except ProposalError as exc:
        raise _err(exc) from None
    return cr.to_dict(req, load_lookups(db))


@router.post("/{rid}/suggest")
def suggest(rid: int, db: Session = Depends(get_db), user: User = Depends(admin_only)) -> dict[str, Any]:
    """A request that now clashes (the timetable changed after it was sent): the suggested fix. Nothing is saved."""
    req = _get(db, rid, user)
    try:
        return cr.suggest(db, req)
    except ProposalError as exc:
        raise _err(exc) from None


@router.post("/{rid}/approve")
def approve(rid: int, body: Decision | None = None, db: Session = Depends(get_db), user: User = Depends(admin_only)) -> dict[str, Any]:
    req = _get(db, rid, user)
    try:
        v = cr.approve(db, user, req, body.note if body else None, use_suggestion=bool(body and body.use_suggestion))
    except ProposalError as exc:
        raise _err(exc) from None
    return {**cr.to_dict(req, load_lookups(db)), "version_no": v.version_no}


@router.post("/{rid}/reject")
def reject(rid: int, body: Decision | None = None, db: Session = Depends(get_db), user: User = Depends(admin_only)) -> dict[str, Any]:
    req = _get(db, rid, user)
    try:
        cr.reject(db, user, req, body.note if body else None)
    except ProposalError as exc:
        raise _err(exc) from None
    return cr.to_dict(req, load_lookups(db))
