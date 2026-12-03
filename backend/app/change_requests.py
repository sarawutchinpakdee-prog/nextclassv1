"""Teacher change requests: a teacher asks to move one of their lessons, an Admin approves or rejects.

  * The request is checked for conflicts (same independent validator as everything else) before it can be sent,
    so an Admin only ever sees requests that fitted the timetable when they were made.
  * Approve re-checks against the timetable as it is NOW, then saves it as a new version (History source
    "request") through the same path as a manual drag & drop edit.
  * A teacher sees only their own requests; an Admin sees all of them.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models
from .auth import User
from .manual_edit import EditContext, _partner, entry_id
from .proposals import ProposalError, audit
from .timetable import DAY_TH, load_lookups

STATUSES = ("pending", "approved", "rejected", "cancelled")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def own_lesson(ctx: EditContext, user: User, eid: str) -> dict[str, Any]:
    e = ctx.by_id.get(eid)
    if e is None:
        raise ProposalError(404, "ไม่พบคาบนี้ในตารางปัจจุบัน (ตารางอาจเปลี่ยนไปแล้ว) กรุณาโหลดใหม่", "not_found")
    if user.role == "teacher" and e["teacher_id"] != user.teacher_id:
        raise ProposalError(403, "ขอเปลี่ยนได้เฉพาะคาบที่ตนเองสอน", "not_your_lesson")
    return e


def plan(ctx: EditContext, eid: str, to_slot: str, to_room: str | None) -> tuple[dict[str, dict[str, str]], dict[str, Any], str | None]:
    """Placements for "move lesson eid to to_slot (room to_room)". If the group or teacher already has a lesson
    there, the two are swapped. With no room given, the current room is kept, or a free suitable room is picked."""
    me = ctx.by_id[eid]
    if to_slot == me["slot_id"] and (not to_room or to_room == me["room_id"]):
        raise ProposalError(422, "คาบใหม่ต้องต่างจากคาบเดิม", "no_change")
    if to_slot not in ctx.slots:
        raise ProposalError(422, f"คาบ {to_slot} ไม่ใช่คาบเรียนที่จัดได้", "bad_slot")
    idx = _partner(ctx.base, me, to_slot)
    partner = ctx.base[idx] if idx is not None else None

    def build(room: str) -> dict[str, dict[str, str]]:
        pl = {eid: {"slot_id": to_slot, "room_id": room}}
        if partner is not None:
            pl[entry_id(partner)] = {"slot_id": me["slot_id"], "room_id": partner["room_id"]}
        return ctx.clean(pl)

    pl = build(to_room or me["room_id"])
    res = ctx.check(pl)
    if not res["ok"] and not to_room and all(v["constraint_id"] in ("H02", "H10") for v in res["violations"]):
        for r in ctx._room_candidates(me):
            alt = build(r)
            alt_res = ctx.check(alt)
            if alt_res["ok"]:
                pl, res = alt, alt_res
                break
    return pl, res, entry_id(partner) if partner is not None else None


def create(db: Session, user: User, eid: str, to_slot: str, to_room: str | None, reason: str) -> models.ChangeRequest:
    if user.role != "teacher" or not user.teacher_id:
        raise ProposalError(403, "เฉพาะบัญชีครูที่ส่งคำขอเปลี่ยนคาบได้", "teacher_only")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise ProposalError(422, "กรุณาระบุเหตุผลของคำขอ", "reason_required")
    ctx = EditContext(db)
    me = own_lesson(ctx, user, eid)
    dup = db.scalar(select(models.ChangeRequest).where(models.ChangeRequest.entry_id == eid,
                                                       models.ChangeRequest.status == "pending"))
    if dup is not None:
        raise ProposalError(409, f"คาบนี้มีคำขอที่รออนุมัติอยู่แล้ว (#{dup.id})", "duplicate")
    pl, res, swap = plan(ctx, eid, to_slot, to_room)
    if not res["ok"]:
        raise ProposalError(409, f"คาบที่เลือกชนกัน {len(res['violations'])} จุด จึงส่งคำขอไม่ได้ กรุณาเลือกคาบอื่น", "conflict")
    req = models.ChangeRequest(requested_by=user.username or user.name, account_id=user.account_id, teacher_id=me["teacher_id"],
                               status="pending", base_version_id=ctx.version.id if ctx.version else None, entry_id=eid,
                               assignment_id=me["assignment_id"], subject_id=me["subject_id"], class_id=me["class_id"],
                               from_slot_id=me["slot_id"], from_room_id=me["room_id"], to_slot_id=to_slot,
                               to_room_id=pl[eid]["room_id"], swap_entry_id=swap, reason=reason[:500],
                               check_result=_summary(res))
    db.add(req)
    db.flush()
    audit(db, user, "change_request.create", entity_type="change_request", entity_id=req.id,
          details={"entry_id": eid, "to_slot": to_slot, "to_room": req.to_room_id, "swap": swap}, commit=False)
    db.commit()
    return req


def cancel(db: Session, user: User, req: models.ChangeRequest) -> None:
    if user.role != "teacher" or req.teacher_id != user.teacher_id:
        raise ProposalError(403, "ยกเลิกได้เฉพาะคำขอของตนเอง", "forbidden")
    _pending(req)
    req.status, req.decided_by, req.decided_at = "cancelled", user.username or user.name, _now()
    audit(db, user, "change_request.cancel", entity_type="change_request", entity_id=req.id, commit=False)
    db.commit()


def _request_placements(ctx: EditContext, req: models.ChangeRequest) -> dict[str, dict[str, str]]:
    if req.entry_id not in ctx.by_id or (req.swap_entry_id and req.swap_entry_id not in ctx.by_id):
        raise ProposalError(409, "คาบเดิมในคำขอถูกย้ายไปแล้วในตารางปัจจุบัน จึงอนุมัติไม่ได้ ให้ปฏิเสธแล้วให้ครูส่งใหม่", "stale")
    pl = {req.entry_id: {"slot_id": req.to_slot_id, "room_id": req.to_room_id}}
    if req.swap_entry_id:
        pl[req.swap_entry_id] = {"slot_id": req.from_slot_id, "room_id": ctx.by_id[req.swap_entry_id]["room_id"]}
    return ctx.clean(pl)


def suggest(db: Session, req: models.ChangeRequest) -> dict[str, Any]:
    """When the timetable changed after the request was sent and it now clashes: the nearest fix (a free room at the
    requested period, or the nearest free period). `usable` = the lesson still moves and nothing clashes."""
    _pending(req)
    ctx = EditContext(db)
    s = ctx.suggest(_request_placements(ctx, req))
    main = next((p for p in s["placements"] if p["entry_id"] == req.entry_id), None)
    return {**s, "usable": bool(s["ok"] and main), "to": main}


def approve(db: Session, user: User, req: models.ChangeRequest, note: str | None,
            use_suggestion: bool = False) -> models.ScheduleVersion:
    _pending(req)
    ctx = EditContext(db)
    pl = _request_placements(ctx, req)
    adjusted = ""
    if use_suggestion:   # approve with the suggested fix (worked out again now, never taken from the client)
        s = ctx.suggest(pl)
        pl = {p["entry_id"]: {"slot_id": p["slot_id"], "room_id": p["room_id"]} for p in s["placements"]}
        if not s["ok"] or req.entry_id not in pl:
            raise ProposalError(409, "ไม่พบการแก้ไขที่ทำให้คำขอนี้ไม่ชน — ปฏิเสธแล้วให้ครูเลือกคาบใหม่", "no_suggestion")
        pl = ctx.clean(pl)
        to = pl[req.entry_id]
        adjusted = f" (ปรับตามการแก้ไขที่แนะนำ: {_slot_text(to['slot_id'], load_lookups(db))['label']} ห้อง {to['room_id']})"
    res = ctx.check(pl)
    if not res["ok"]:
        req.check_result = _summary(res)
        db.commit()
        raise ProposalError(409, f"ตอนนี้คำขอนี้ชนกับตารางปัจจุบัน {len(res['violations'])} จุด (ตารางเปลี่ยนไปหลังส่งคำขอ) จึงอนุมัติไม่ได้",
                            "conflict")
    if adjusted:   # the request now records where the lesson really went
        req.to_slot_id, req.to_room_id = pl[req.entry_id]["slot_id"], pl[req.entry_id]["room_id"]
    lk = load_lookups(db)
    label = _lesson_label(req, lk)
    v = ctx.save(pl, user, source="request", action="change_request.approve",
                 note=f"อนุมัติคำขอเปลี่ยนคาบ #{req.id} ของ {req.teacher_id}: {label}{adjusted}",
                 details={"request_id": req.id, "suggested_fix": bool(adjusted)}, commit=False)
    req.status, req.decided_by, req.decided_at = "approved", user.name, _now()
    req.decision_note = (((note or "").strip() + adjusted).strip()[:500]) or None
    req.applied_version_id = v.id
    db.commit()
    return v


def reject(db: Session, user: User, req: models.ChangeRequest, note: str | None) -> None:
    _pending(req)
    req.status, req.decided_by, req.decided_at = "rejected", user.name, _now()
    req.decision_note = (note or "").strip()[:500] or None
    audit(db, user, "change_request.reject", entity_type="change_request", entity_id=req.id,
          details={"note": req.decision_note}, commit=False)
    db.commit()


def _pending(req: models.ChangeRequest) -> None:
    if req.status != "pending":
        raise ProposalError(409, f"คำขอ #{req.id} ไม่ได้อยู่ในสถานะรออนุมัติแล้ว ({req.status})", "bad_state")


def _summary(res: dict[str, Any]) -> dict[str, Any]:
    return {"ok": res["ok"], "violations": res["violations"][:10], "score_before": res["score_before"],
            "score_after": res["score_after"], "score_delta": res["score_delta"], "diff": res["diff"]["summary"]}


def _slot_text(sid: str, lk) -> dict[str, Any]:
    s = next((x for x in lk.slots if x.slot_id == sid), None)
    return {"slot_id": sid, "day": s.day if s else None, "period": s.period if s else None,
            "label": f"{DAY_TH.get(s.day, s.day)} คาบ {s.period}" if s else sid,
            "time": f"{s.start_time}–{s.end_time}" if s else ""}


def _lesson_label(req: models.ChangeRequest, lk) -> str:
    sub = lk.subjects.get(req.subject_id)
    return (f"{sub.name if sub else req.subject_id} ({req.class_id}) {_slot_text(req.from_slot_id, lk)['label']} → "
            f"{_slot_text(req.to_slot_id, lk)['label']}")


def to_dict(req: models.ChangeRequest, lk) -> dict[str, Any]:
    sub, t, c = lk.subjects.get(req.subject_id), lk.teachers.get(req.teacher_id), lk.classes.get(req.class_id)
    room = lambda rid: (lk.rooms[rid].name if rid in lk.rooms else rid)  # noqa: E731
    return {"id": req.id, "created_at": req.created_at, "status": req.status, "requested_by": req.requested_by,
            "teacher_id": req.teacher_id, "teacher_name": t.name if t else req.teacher_id,
            "subject_id": req.subject_id, "subject_name": sub.name if sub else req.subject_id,
            "class_id": req.class_id, "class_name": c.name if c else req.class_id, "entry_id": req.entry_id,
            "from": {**_slot_text(req.from_slot_id, lk), "room_id": req.from_room_id, "room_name": room(req.from_room_id)},
            "to": {**_slot_text(req.to_slot_id, lk), "room_id": req.to_room_id, "room_name": room(req.to_room_id)},
            "swap_entry_id": req.swap_entry_id, "reason": req.reason, "check": req.check_result,
            "decided_by": req.decided_by, "decided_at": req.decided_at, "decision_note": req.decision_note,
            "applied_version_id": req.applied_version_id}
