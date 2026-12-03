"""Teacher leave and substitute teaching.

  GET  /api/substitutions/leaves                  admin: leaves (default: from 7 days ago, 60 days ahead) + their lessons
  POST /api/substitutions/leaves                  admin: record a leave -> its lessons become substitution slots
  POST /api/substitutions/leaves/{id}/cancel      admin
  GET  /api/substitutions/{id}/suggestions        admin: free, suitable teachers, best first
  POST /api/substitutions/{id}/assign             admin: confirm a substitute (re-checked)
  POST /api/substitutions/{id}/unassign           admin
  GET  /api/substitutions/mine                    any account: substitutions this user may see (default: next 14 days)
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models
from .. import substitutions as subs
from ..auth import User, current_account, require_admin
from ..database import get_db
from ..proposals import ProposalError
from ..timetable import load_lookups

router = APIRouter(prefix="/substitutions", tags=["substitutions"])


def _err(exc: ProposalError) -> HTTPException:
    return HTTPException(exc.status, {"code": exc.code, "message": exc.message})


class LeaveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    teacher_id: str = Field(..., max_length=32)
    date: date
    periods: list[int] | None = Field(None, max_length=20, description="null = whole day")
    reason: str | None = Field(None, max_length=500)


class AssignBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    teacher_id: str = Field(..., max_length=32)
    note: str | None = Field(None, max_length=300)


def _sub(db: Session, sid: int) -> models.Substitution:
    s = db.get(models.Substitution, sid)
    if s is None:
        raise HTTPException(404, {"code": "not_found", "message": f"ไม่พบรายการสอนแทน #{sid}"})
    return s


def _range(start: date | None, end: date | None, back: int, ahead: int) -> tuple[date, date]:
    t = subs.today()
    start, end = start or t - timedelta(days=back), end or t + timedelta(days=ahead)
    if end < start or (end - start).days > 400:
        raise HTTPException(422, {"code": "bad_range", "message": "ช่วงวันที่ไม่ถูกต้อง (ไม่เกิน 400 วัน)"})
    return start, end


@router.get("/leaves")
def leaves(start: date | None = None, end: date | None = None, db: Session = Depends(get_db),
           user: User = Depends(require_admin)) -> dict[str, Any]:
    start, end = _range(start, end, 7, 60)
    rows = db.scalars(select(models.TeacherLeave).where(models.TeacherLeave.leave_date >= start, models.TeacherLeave.leave_date <= end)
                      .order_by(models.TeacherLeave.leave_date.desc(), models.TeacherLeave.id.desc())).all()
    by_leave: dict[int, list[models.Substitution]] = {}
    if rows:
        for s in db.scalars(select(models.Substitution).where(models.Substitution.leave_id.in_([r.id for r in rows]))).all():
            by_leave.setdefault(s.leave_id, []).append(s)
    lk = load_lookups(db)
    bad = subs.conflicts(db, [s for ss in by_leave.values() for s in ss])
    out = [subs.leave_dict(r, by_leave.get(r.id, []), lk, bad) for r in rows]
    return {"start": start, "end": end, "today": subs.today(), "leaves": out,
            "open": sum(x["open"] for x in out if x["status"] == "active"),
            "conflicts": sum(x["conflicts"] for x in out if x["status"] == "active"),
            "teachers": [{"id": t.teacher_id, "name": t.name} for t in sorted(lk.teachers.values(), key=lambda t: t.name)],
            "periods": lk.periods}


@router.post("/leaves", status_code=201)
def create_leave(body: LeaveBody, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    try:
        lv = subs.create_leave(db, user, body.teacher_id, body.date, body.periods, body.reason)
    except ProposalError as exc:
        raise _err(exc) from None
    rows = list(db.scalars(select(models.Substitution).where(models.Substitution.leave_id == lv.id)).all())
    return subs.leave_dict(lv, rows, load_lookups(db), subs.conflicts(db, rows))


@router.post("/leaves/{lid}/cancel")
def cancel_leave(lid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    lv = db.get(models.TeacherLeave, lid)
    if lv is None:
        raise HTTPException(404, {"code": "not_found", "message": f"ไม่พบรายการลา #{lid}"})
    try:
        subs.cancel_leave(db, user, lv)
    except ProposalError as exc:
        raise _err(exc) from None
    rows = db.scalars(select(models.Substitution).where(models.Substitution.leave_id == lv.id)).all()
    return subs.leave_dict(lv, list(rows), load_lookups(db))


@router.get("/mine")
def mine(start: date | None = None, end: date | None = None, db: Session = Depends(get_db),
         user: User = Depends(current_account)) -> dict[str, Any]:
    start, end = _range(start, end, 0, 13)
    lk = load_lookups(db)
    rows = subs.visible(db, user, start, end)
    bad = subs.conflicts(db, rows) if user.is_staff else {}
    return {"start": start, "end": end, "today": subs.today(),
            "substitutions": [subs.sub_dict(s, lk, bad.get(s.id)) for s in rows]}


@router.get("/{sid}/suggestions")
def suggestions(sid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    s = _sub(db, sid)
    try:
        return {"substitution": subs.sub_dict(s, load_lookups(db), subs.conflicts(db, [s]).get(s.id)),
                "candidates": subs.suggestions(db, s)}
    except ProposalError as exc:
        raise _err(exc) from None


@router.post("/{sid}/assign")
def assign(sid: int, body: AssignBody, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    s = _sub(db, sid)
    try:
        subs.assign(db, user, s, body.teacher_id, body.note)
    except ProposalError as exc:
        raise _err(exc) from None
    return subs.sub_dict(s, load_lookups(db))


@router.post("/{sid}/unassign")
def unassign(sid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    s = _sub(db, sid)
    try:
        subs.unassign(db, user, s)
    except ProposalError as exc:
        raise _err(exc) from None
    return subs.sub_dict(s, load_lookups(db))
