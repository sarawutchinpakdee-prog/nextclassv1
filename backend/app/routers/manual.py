"""Manual timetable editing (Admin): drag & drop / swap lessons with an immediate conflict check.

  POST /api/manual-edit/check    the edited timetable -> violations, diff and score (nothing is saved)
  POST /api/manual-edit/targets  for one lesson: which periods it can move to without a conflict
  POST /api/manual-edit/apply    re-check and save as a new current version (History source "manual")
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..auth import User, require_admin
from ..database import get_db
from ..manual_edit import EditContext
from ..proposals import ProposalError

router = APIRouter(prefix="/manual-edit", tags=["manual edit"])


class Placement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entry_id: str = Field(..., max_length=80, description="lesson id in the current timetable: <assignment_id>@<slot_id>")
    slot_id: str = Field(..., max_length=32)
    room_id: str | None = Field(None, max_length=32)


class EditBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    placements: list[Placement] = Field(default_factory=list, max_length=500)
    base_version_id: int | None = None


class TargetsBody(EditBody):
    entry_id: str = Field(..., max_length=80)


class ApplyBody(EditBody):
    note: str | None = Field(None, max_length=300)


def _err(exc: ProposalError) -> HTTPException:
    return HTTPException(exc.status, {"code": exc.code, "message": exc.message})


def _ctx(db: Session, body: EditBody) -> tuple[EditContext, dict[str, dict[str, str]]]:
    ctx = EditContext(db, body.base_version_id)
    return ctx, ctx.clean([p.model_dump() for p in body.placements])


@router.post("/check")
def check(body: EditBody, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    try:
        ctx, pl = _ctx(db, body)
        return ctx.check(pl)
    except ProposalError as exc:
        raise _err(exc) from None


@router.post("/targets")
def targets(body: TargetsBody, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    try:
        ctx, pl = _ctx(db, body)
        return ctx.targets(pl, body.entry_id)
    except ProposalError as exc:
        raise _err(exc) from None


@router.post("/suggest")
def suggest(body: EditBody, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    """Suggested fix for the conflicts the edits caused (free room, nearest free period, or back where it was).
    Returns new placements to use instead; nothing is saved."""
    try:
        ctx, pl = _ctx(db, body)
        return ctx.suggest(pl)
    except ProposalError as exc:
        raise _err(exc) from None


@router.post("/apply", status_code=201)
def apply(body: ApplyBody, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    try:
        ctx, pl = _ctx(db, body)
        v = ctx.save(pl, user, note=(body.note or "").strip() or None)
    except ProposalError as exc:
        raise _err(exc) from None
    return {"version_id": v.id, "version_no": v.version_no, "run_id": v.run_id, "changes": len(pl), "note": v.note}
