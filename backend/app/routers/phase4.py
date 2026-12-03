"""Phase 4 API: overview dashboard, timetable, analytics, history / restore, QR share links, exports, public viewer.

Permissions (checked here, on the backend, for every request):
  * any role ........ overview, timetable, history (read), compare, analytics sections allowed for the role,
                      exports in formats allowed for the role
  * Admin only ...... restore, share-link create / list / revoke
  * public token .... /api/public/{token}/... only: read-only timetable limited to the link's scope.
                      A share token is NOT an API token: it is never accepted by any other endpoint.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models
from ..analytics import group_analytics, quality, room_analytics, teacher_analytics
from ..auth import User, current_account, current_user, permissions, require_admin, require_analytics, require_export
from ..config import get_settings
from ..database import get_db
from ..exports import filename, to_csv, to_pdf, to_raw_csv, to_xlsx
from ..proposals import ProposalError, _make_current, _revalidate, _sync_constraints, audit, current_run, current_version, diff_entries, run_entries
from ..services import counts
from ..sheet import MAX_LOGO_CHARS, save_settings, sheet_info
from ..sheet import get_settings as load_sheet_settings
from ..subject_colors import PALETTE, color_map, set_color
from ..timetable import (Filters, apply_filters, enrich, load_lookups, no_schedule, options, resolve_run, slot_list,
                         version_info)

router = APIRouter(tags=["phase 4"])

FilterParams = dict[str, Any]


def filter_params(group: str | None = None, teacher: str | None = None, room: str | None = None, subject: str | None = None,
                  day: str | None = None, period: str | None = None, course_type: str | None = None,
                  q: str | None = None) -> Filters:
    """Comma-separated multi-select filters (e.g. ?group=M1-1,M1-2&day=MON)."""
    return Filters.parse(group, teacher, room, subject, day, period, course_type, q)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


# ------------------------------------------------------------------------------------------- overview
@router.get("/overview")
def overview(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    """Dashboard data. Every number is counted from the database / current schedule."""
    from ..validator import validate
    from ..services import load_db_inputs

    c = counts(db)
    lk = load_lookups(db)
    perms = permissions(user)
    total_rows = sum(c.values())
    report = validate(load_db_inputs(db)).to_dict() if total_rows else None
    required = sum(a.periods_per_week for a in db.scalars(select(models.TeachingAssignment)).all())
    latest = db.scalar(select(models.ScheduleRun).where((models.ScheduleRun.purpose.is_(None)) | (models.ScheduleRun.purpose != "preview"))
                       .order_by(models.ScheduleRun.id.desc()))
    run = current_run(db)
    ver = current_version(db)
    entries = enrich(run, lk) if run else []
    sched: dict[str, Any] | None = None
    if run:
        ta = teacher_analytics(entries, lk)
        ra = room_analytics(entries, lk)
        ga = group_analytics(entries, lk)
        workload = ([{"id": t["id"], "name": t["name"], "periods": t["periods_week"], "max": t["max_periods_week"],
                      "load_pct": t["load_pct"]} for t in sorted(ta["teachers"], key=lambda t: -t["periods_week"])]
                    if "teacher" in perms["analytics_sections"] else None)
        sched = {
            **version_info(ver, run), "implicit": ver is None, "hard_passed": run.hard_passed,
            "scheduled_periods": len(entries), "required_periods": required,
            "completion_pct": round(100 * len(entries) / required, 1) if required else 0.0,
            "dataset_changed": bool(report) and _fingerprint(db) != run.dataset_id,
            "per_day": {d: sum(1 for e in entries if e["day"] == d) for d in lk.days},
            "course_types": {k: sum(1 for e in entries if e["course_type"] == k) for k in ("theory", "practical")},
            "workload": workload, "workload_distribution": ta["distribution"], "workload_summary": ta["summary"],
            "room_utilization": {"overall": ra["summary"]["utilization"], "by_type": ra["by_type"],
                                 "most_used": ra["most_used"][:3], "unused": len(ra["unused"])},
            "compactness": ga["summary"]["compactness"], "group_gaps": ga["summary"]["total_gaps"],
        }
    return {
        "counts": c,
        "has_dataset": total_rows > 0,
        "dataset": None if not total_rows else {
            "fingerprint": _fingerprint(db), "quality_score": report["quality_score"], "issues": report["summary"],
            "ok": report["ok"], "required_periods": required, "class_slots": len(lk.class_slots()),
            "last_import": _last_import(db)},
        "schedule": sched,
        "latest_run": None if latest is None else {"id": latest.id, "state": latest.state, "solver_status": latest.solver_status,
                                                    "schedule_status": latest.schedule_status, "created_at": latest.created_at,
                                                    "total_score": latest.total_score},
        "versions": db.query(models.ScheduleVersion).count(),
        "share_links_active": _active_links(db) if user.is_admin else None,
        "recent_activity": _activity(db, 12),
        "permissions": perms, "role": user.role,
    }


def _fingerprint(db: Session) -> str:
    from ..engine import SolverConfig
    from ..scheduling import build
    return build(db, SolverConfig()).fingerprint


def _last_import(db: Session) -> dict[str, Any] | None:
    r = db.scalar(select(models.ImportLog).where(models.ImportLog.status == "success").order_by(models.ImportLog.id.desc()))
    return None if r is None else {"at": r.created_at, "source": r.source, "rows": r.rows_imported}


def _active_links(db: Session) -> int:
    now = _now()
    return sum(1 for s in db.scalars(select(models.ShareLink).where(models.ShareLink.revoked_at.is_(None))).all()
               if s.expires_at is None or _aware(s.expires_at) > now)


ACTION_TH = {"schedule.adopt": "ยืนยันตารางเป็นเวอร์ชันปัจจุบัน", "schedule.undo": "ย้อนกลับเวอร์ชัน (Undo)",
             "schedule.restore": "กู้คืนเวอร์ชัน (Restore)", "schedule.manual_edit": "แก้ไขตารางด้วยมือ (ลากวาง/สลับคาบ)", "change_request.create": "ครูส่งคำขอเปลี่ยนคาบ", "change_request.approve": "อนุมัติคำขอเปลี่ยนคาบ", "change_request.reject": "ปฏิเสธคำขอเปลี่ยนคาบ", "change_request.cancel": "ครูยกเลิกคำขอเปลี่ยนคาบ", "leave.create": "บันทึกครูลา", "leave.cancel": "ยกเลิกรายการครูลา", "substitution.assign": "กำหนดครูสอนแทน", "substitution.unassign": "ยกเลิกครูสอนแทน", "proposal.apply": "นำข้อเสนอไปใช้",
             "proposal.reject": "ปฏิเสธข้อเสนอ", "proposal.create": "สร้างข้อเสนอ", "share.create": "สร้าง QR Link",
             "share.revoke": "ยกเลิก QR Link", "ai.command": "สั่งงาน AI Copilot",
             "auth.login": "เข้าสู่ระบบ", "auth.logout": "ออกจากระบบ", "auth.change_password": "เปลี่ยนรหัสผ่าน",
             "user.create": "สร้างบัญชีผู้ใช้", "user.update": "แก้ไขบัญชีผู้ใช้", "user.reset_password": "รีเซ็ตรหัสผ่าน",
             "user.unlock": "ปลดล็อกบัญชี"}


def _activity(db: Session, limit: int) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for a in db.scalars(select(models.AuditLog).where(~models.AuditLog.action.like("auth.%")).order_by(models.AuditLog.id.desc()).limit(limit)).all():
        items.append({"at": a.created_at, "kind": "audit", "action": a.action, "title": ACTION_TH.get(a.action, a.action),
                      "user": a.user, "outcome": a.outcome})
    for i in db.scalars(select(models.ImportLog).order_by(models.ImportLog.id.desc()).limit(limit)).all():
        items.append({"at": i.created_at, "kind": "import", "action": f"import.{i.status}",
                      "title": f"นำเข้าข้อมูล ({i.source}) {i.rows_imported} แถว" if i.status == "success" else f"นำเข้าข้อมูลถูกปฏิเสธ ({i.errors} ข้อผิดพลาด)",
                      "user": None, "outcome": "ok" if i.status == "success" else "rejected"})
    for r in db.scalars(select(models.ScheduleRun).where((models.ScheduleRun.purpose.is_(None)) | (models.ScheduleRun.purpose != "preview"))
                        .order_by(models.ScheduleRun.id.desc()).limit(limit)).all():
        items.append({"at": r.created_at, "kind": "run", "action": f"run.{r.state}",
                      "title": f"สร้างตาราง #{r.id} · {r.solver_status or r.state}", "user": None,
                      "outcome": "ok" if r.schedule_status == "ready" else (r.state if r.state != "completed" else (r.schedule_status or ""))})
    items.sort(key=lambda x: _aware(x["at"]) or _now(), reverse=True)
    return items[:limit]


# ------------------------------------------------------------------------------------------- timetable
def personal_scope(user: User, db: Session, entries: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Teacher / student accounts only ever receive their own part of the timetable (checked here, on the backend).

    * student -> the lessons of their own student group.
    * teacher -> their own lessons, plus the full timetable of every group they teach or are homeroom teacher of
                 ("related" timetables), so they can see their groups' whole week.
    Staff (admin / viewer) get everything (scope None).
    """
    if user.role == "student":
        c = db.get(models.ClassGroup, user.class_id) if user.class_id else None
        return ([e for e in entries if e["class_id"] == user.class_id] if c else [],
                {"type": "group", "id": user.class_id, "name": c.name if c else None, "found": c is not None, "related_groups": []})
    if user.role == "teacher":
        t = db.get(models.Teacher, user.teacher_id) if user.teacher_id else None
        if t is None:
            return [], {"type": "teacher", "id": user.teacher_id, "name": None, "found": False, "related_groups": []}
        groups = {e["class_id"] for e in entries if e["teacher_id"] == t.teacher_id}
        groups |= {c.class_id for c in db.scalars(select(models.ClassGroup).where(models.ClassGroup.homeroom_teacher_id == t.teacher_id))}
        scoped = [e for e in entries if e["teacher_id"] == t.teacher_id or e["class_id"] in groups]
        return scoped, {"type": "teacher", "id": t.teacher_id, "name": t.name, "found": True, "related_groups": sorted(groups)}
    return entries, None


def _own_teacher_only(user: User, f: Filters) -> None:
    """A teacher sees the class timetables of their groups, but never picks another teacher's timetable."""
    if user.role == "teacher" and any(t != user.teacher_id for t in f.teachers):
        raise HTTPException(403, {"code": "own_teacher_only", "message": "ครูดูได้เฉพาะตารางสอนของตนเอง (ตารางของห้องที่สอนดูได้ที่มุมมองกลุ่มเรียน)"})


def _personal_export(user: User, view: str, entries: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]], str | None]:
    """What a teacher / student account may export: their own timetable only (+ a teacher's class timetables).
    Returns (view, entries, scope for the file name). Staff exports are unchanged."""
    if user.role == "student":
        if view not in ("full", "group"):
            raise HTTPException(403, {"code": "own_timetable_only", "message": "นักเรียน Export ได้เฉพาะตารางเรียนของกลุ่มตนเอง"})
        return "group", entries, user.class_id
    if user.role == "teacher":
        if view in ("full", "teacher"):     # "my timetable" = the teacher's own teaching timetable
            return "teacher", [e for e in entries if e["teacher_id"] == user.teacher_id], user.teacher_id
        if view == "group":                 # the class timetables of the groups this teacher teaches / is homeroom of
            return "group", entries, None
        raise HTTPException(403, {"code": "own_timetable_only", "message": "ครู Export ได้เฉพาะตารางสอนของตนเองและตารางของห้องที่สอน"})
    return view, entries, None


def _personal_run_guard(user: User, run_id: int | None, version_id: int | None) -> None:
    if not user.is_staff and (run_id is not None or version_id is not None):
        raise HTTPException(403, {"code": "forbidden_role", "message": "บัญชีครู/นักเรียนดูได้เฉพาะตารางปัจจุบัน"})


@router.get("/timetable")
def timetable(run_id: int | None = None, version_id: int | None = None, f: Filters = Depends(filter_params),
              db: Session = Depends(get_db), user: User = Depends(current_account)) -> dict[str, Any]:
    _personal_run_guard(user, run_id, version_id)
    _own_teacher_only(user, f)
    run, v = resolve_run(db, run_id, version_id)
    lk = load_lookups(db)
    all_entries, scope = personal_scope(user, db, enrich(run, lk))
    entries = apply_filters(all_entries, f)
    opts = options(all_entries)
    if user.role == "teacher":   # other teachers are not offered as a filter / perspective
        opts["teachers"] = [t for t in opts["teachers"] if t["id"] == user.teacher_id]
    # substitute teaching in the next 14 days, shown on top of the weekly timetable (current timetable only)
    subst = []
    if v is None or v.is_current:
        from datetime import timedelta
        from ..substitutions import sub_dict, today, visible
        t0 = today()
        subst = [sub_dict(s, lk) for s in visible(db, user, t0, t0 + timedelta(days=13))]
    return {**version_info(v, run), "entries": entries, "total": len(all_entries), "filtered": f.active,
            "days": lk.days, "periods": lk.periods, "slots": slot_list(lk), "options": opts, "scope": scope,
            "subject_colors": color_map(db)["colors"], "substitutions": subst, "sheet": sheet_info(db, lk, all_entries)}


# ------------------------------------------------------------------------------------------- subject colours
class SubjectColorUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    color: str | None = Field(None, description="palette key; null = back to the automatic colour")


@router.get("/subject-colors")
def subject_colors(db: Session = Depends(get_db), user: User = Depends(current_account)) -> dict[str, Any]:
    return color_map(db)


@router.put("/subject-colors/{subject_id}")
def update_subject_color(subject_id: str, req: SubjectColorUpdate, db: Session = Depends(get_db),
                         user: User = Depends(require_admin)) -> dict[str, Any]:
    if req.color is not None and req.color not in PALETTE:
        raise HTTPException(422, {"code": "bad_color", "message": f"สี '{req.color}' ไม่อยู่ในชุดสีที่เลือกได้"})
    known = db.get(models.Subject, subject_id) is not None or db.get(models.SubjectColor, subject_id) is not None
    if not known:
        raise HTTPException(404, {"code": "not_found", "message": f"ไม่พบวิชา {subject_id}"})
    set_color(db, subject_id, req.color, user.name)
    audit(db, user, "subject.color", entity_type="subject", entity_id=subject_id, details={"color": req.color}, commit=False)
    db.commit()
    return color_map(db)


# ------------------------------------------------------------------------------------------- sheet header settings
class SheetSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    school_name: str | None = Field(None, max_length=200)
    term: str | None = Field(None, max_length=60)
    logo: str | None = Field(None, description="data:image/... URL, or empty string for the default logo")
    assembly_label: str | None = Field(None, max_length=60)
    assembly_time: str | None = Field(None, max_length=20, description="e.g. 07:40-08:00; empty = hide the column")


@router.get("/sheet-settings")
def sheet_settings(db: Session = Depends(get_db), user: User = Depends(current_account)) -> dict[str, Any]:
    return load_sheet_settings(db)


@router.put("/sheet-settings")
def update_sheet_settings(req: SheetSettingsUpdate, db: Session = Depends(get_db),
                          user: User = Depends(require_admin)) -> dict[str, Any]:
    vals = req.model_dump(exclude_unset=True)
    logo = vals.get("logo")
    if logo:
        if not logo.startswith("data:image/") or len(logo) > MAX_LOGO_CHARS:
            raise HTTPException(422, {"code": "bad_logo", "message": "โลโก้ต้องเป็นไฟล์รูปภาพขนาดไม่เกินประมาณ 300 KB"})
    vals = {k: (v.strip() if isinstance(v, str) and k != "logo" else v) for k, v in vals.items()}
    save_settings(db, vals, user.name)
    audit(db, user, "sheet.settings", entity_type="settings", entity_id="sheet",
          details={k: (v if k != "logo" else bool(v)) for k, v in vals.items()}, commit=False)
    db.commit()
    return load_sheet_settings(db)


@router.get("/analytics")
def analytics(run_id: int | None = None, version_id: int | None = None, db: Session = Depends(get_db),
              user: User = Depends(current_user)) -> dict[str, Any]:
    run, v = resolve_run(db, run_id, version_id)
    lk = load_lookups(db)
    entries = enrich(run, lk)
    allowed = permissions(user)["analytics_sections"]
    g, t, r = group_analytics(entries, lk), teacher_analytics(entries, lk), room_analytics(entries, lk)
    return {**version_info(v, run), "allowed_sections": allowed,
            "group": g if "group" in allowed else None, "teacher": t if "teacher" in allowed else None,
            "room": r if "room" in allowed else None, "quality": quality(run, g, t) if "quality" in allowed else None}


@router.get("/analytics/{section}")
def analytics_section(section: Literal["group", "teacher", "room", "quality"], run_id: int | None = None,
                      version_id: int | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    require_analytics(section, user)
    run, v = resolve_run(db, run_id, version_id)
    lk = load_lookups(db)
    entries = enrich(run, lk)
    if section == "quality":
        data = quality(run, group_analytics(entries, lk), teacher_analytics(entries, lk))
    else:
        data = {"group": group_analytics, "teacher": teacher_analytics, "room": room_analytics}[section](entries, lk)
    return {**version_info(v, run), section: data}


# ------------------------------------------------------------------------------------------- history
def _hist(v: models.ScheduleVersion, run: models.ScheduleRun | None, cur_id: int | None) -> dict[str, Any]:
    checks = ((run.validation or {}).get("checks", []) if run else [])
    snap = v.constraint_snapshot or []
    return {"id": v.id, "version_no": v.version_no, "run_id": v.run_id, "created_at": v.created_at, "created_by": v.created_by,
            "source": v.source, "note": v.note, "proposal_id": v.proposal_id, "parent_version_id": v.parent_version_id,
            "is_current": v.id == cur_id, "total_score": v.total_score,
            "solver_status": run.solver_status if run else None, "hard_passed": run.hard_passed if run else None,
            "runtime_seconds": run.runtime_seconds if run else None, "entries": len(run.entries) if run else 0,
            "snapshot_available": bool(run and run.entries),
            "constraint_summary": {"hard_checks": len(checks), "hard_passed": sum(1 for c in checks if c.get("passed")),
                                   "dynamic": len(snap), "dynamic_hard": sum(1 for c in snap if c.get("hard", True)),
                                   "dynamic_soft": sum(1 for c in snap if not c.get("hard", True))}}


@router.get("/history")
def history(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    rows = db.scalars(select(models.ScheduleVersion).order_by(models.ScheduleVersion.version_no.desc())).all()
    cur = current_version(db)
    runs = {r.id: r for r in db.scalars(select(models.ScheduleRun).where(models.ScheduleRun.id.in_({v.run_id for v in rows}))).all()} if rows else {}
    adoptable = db.scalars(select(models.ScheduleRun).where((models.ScheduleRun.purpose.is_(None)) | (models.ScheduleRun.purpose != "preview"))
                           .order_by(models.ScheduleRun.id.desc()).limit(15)).all()
    in_version = {v.run_id for v in rows}
    return {"current_version_id": cur.id if cur else None,
            "can_undo": bool(cur and cur.parent_version_id), "versions": [_hist(v, runs.get(v.run_id), cur.id if cur else None) for v in rows],
            "runs": [{"id": r.id, "state": r.state, "solver_status": r.solver_status, "schedule_status": r.schedule_status,
                      "total_score": r.total_score, "created_at": r.created_at, "runtime_seconds": r.runtime_seconds,
                      "message": r.message, "in_version": r.id in in_version} for r in adoptable],
            "permissions": {"restore": user.is_admin, "generate": user.is_admin}}


@router.get("/history/compare")
def compare(a: int, b: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    """Diff two versions: a = older/base, b = newer."""
    va, vb = db.get(models.ScheduleVersion, a), db.get(models.ScheduleVersion, b)
    if va is None or vb is None:
        raise HTTPException(404, {"code": "not_found", "message": "ไม่พบเวอร์ชันที่เลือก"})
    ra, rb = db.get(models.ScheduleRun, va.run_id), db.get(models.ScheduleRun, vb.run_id)
    d = diff_entries(run_entries(ra), run_entries(rb))
    lk = load_lookups(db)
    for ch in d["changes"]:
        s = lk.subjects.get(ch["subject_id"])
        c = lk.classes.get(ch["class_id"])
        ch["subject_name"] = s.name if s else ch["subject_id"]
        ch["class_name"] = c.name if c else ch["class_id"]
        for side in ("from", "to"):
            if ch[side]:
                t, r = lk.teachers.get(ch[side]["teacher_id"]), lk.rooms.get(ch[side]["room_id"])
                ch[side]["teacher_name"] = t.name if t else ch[side]["teacher_id"]
                ch[side]["room_name"] = r.name if r else ch[side]["room_id"]
    ca = {c["id"]: c for c in (va.constraint_snapshot or [])}
    cb = {c["id"]: c for c in (vb.constraint_snapshot or [])}
    return {"a": _hist(va, ra, None), "b": _hist(vb, rb, None), "diff": d,
            "score_delta": None if va.total_score is None or vb.total_score is None else round(vb.total_score - va.total_score, 1),
            "constraints": {"added": [cb[k] for k in cb if k not in ca], "removed": [ca[k] for k in ca if k not in cb]},
            "same_snapshot": va.run_id == vb.run_id}


# ------------------------------------------------------------------------------------------- clear everything
CLEAR_PHRASE = "ล้างทั้งหมด"


def _clear_counts(db: Session) -> dict[str, int]:
    from sqlalchemy import func

    n = lambda model, *where: db.scalar(select(func.count()).select_from(model).where(*where)) or 0  # noqa: E731
    pinned = [x for x in db.scalars(select(models.ShareLink).where(models.ShareLink.pinned_version_id.is_not(None))).all()
              if _link_state(x) == "active"]
    return {"runs": n(models.ScheduleRun), "entries": n(models.ScheduleEntry), "versions": n(models.ScheduleVersion),
            "proposals": n(models.ScheduleProposal), "pinned_links": len(pinned),
            "running": n(models.ScheduleRun, models.ScheduleRun.state.in_(["queued", "running"]))}


@router.get("/history/clear-preview")
def clear_preview(db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    """What “ล้างตารางและเวอร์ชันทั้งหมด” would delete (shown in the confirmation dialog) and the phrase to type."""
    return {**_clear_counts(db), "phrase": CLEAR_PHRASE}


class ClearRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: str = Field(..., max_length=40, description="must equal the phrase from /history/clear-preview")


@router.post("/history/clear")
def clear_all(req: ClearRequest, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    """Delete EVERY timetable and version (Admin, typed confirmation, cannot be undone): all generated timetables and their
    lessons, all versions, and the AI/manual proposals built on them. QR links pinned to a version are revoked.
    The data (teachers, subjects, rooms, groups, time slots, assignments, rules), the audit log, accounts, change requests and
    leave records are kept. Refused while a timetable is still being solved."""
    from sqlalchemy import delete

    if req.confirm.strip() != CLEAR_PHRASE:
        raise HTTPException(400, {"code": "confirm_required", "message": f"พิมพ์คำว่า “{CLEAR_PHRASE}” เพื่อยืนยัน"})
    counts = _clear_counts(db)
    if counts["running"]:
        raise HTTPException(409, {"code": "solving", "message": f"มี {counts['running']} ตารางที่กำลังคำนวณอยู่ — รอให้เสร็จหรือกดยกเลิกก่อน"})
    now = _now()
    for link in db.scalars(select(models.ShareLink).where(models.ShareLink.pinned_version_id.is_not(None))).all():
        if _link_state(link) == "active":
            link.revoked_at, link.revoked_by = now, user.name
    db.execute(delete(models.ScheduleEntry))
    db.execute(delete(models.ScheduleProposal))
    db.execute(delete(models.ScheduleVersion))
    db.execute(delete(models.ScheduleRun))
    audit(db, user, "schedule.clear_all", entity_type="schedule", details={k: v for k, v in counts.items() if k != "running"}, commit=False)
    db.commit()
    return {"cleared": {k: v for k, v in counts.items() if k != "running"}}


@router.get("/history/{vid}")
def history_detail(vid: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    v = db.get(models.ScheduleVersion, vid)
    if v is None:
        raise HTTPException(404, {"code": "not_found", "message": f"ไม่พบเวอร์ชัน #{vid}"})
    run = db.get(models.ScheduleRun, v.run_id)
    cur = current_version(db)
    lk = load_lookups(db)
    entries = enrich(run, lk) if run else []
    return {**_hist(v, run, cur.id if cur else None),
            "hard_checks": [{"id": c.get("constraint_id"), "label": c.get("label"), "passed": c.get("passed"),
                             "violations": c.get("violations", 0)} for c in ((run.validation or {}).get("checks", []) if run else [])],
            "soft_scores": [{"id": t["constraint_id"], "label": t["label"], "score": t["score"], "weight": t["weight"]}
                            for t in ((run.scores or {}).get("terms", []) if run else [])],
            "constraints": v.constraint_snapshot or [],
            "snapshot": {"entries": len(entries), "groups": len({e["class_id"] for e in entries}),
                         "teachers": len({e["teacher_id"] for e in entries}), "rooms": len({e["room_id"] for e in entries}),
                         "per_day": {d: sum(1 for e in entries if e["day"] == d) for d in lk.days}}}


@router.delete("/history/{vid}")
def delete_version(vid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    """Delete one saved version (Admin). Not the current one, and not one an active QR link is pinned to.
    The timetable behind it is deleted too unless another version still uses it. The audit log keeps a record."""
    v = db.get(models.ScheduleVersion, vid)
    if v is None:
        raise HTTPException(404, {"code": "not_found", "message": f"ไม่พบเวอร์ชัน #{vid}"})
    if v.is_current:
        raise HTTPException(409, {"code": "current_version",
                                  "message": f"เวอร์ชัน {v.version_no} เป็นเวอร์ชันปัจจุบัน ลบไม่ได้ — ยืนยันตารางอื่นหรือกู้คืนเวอร์ชันอื่นก่อน"})
    pinned = [s for s in db.scalars(select(models.ShareLink).where(models.ShareLink.pinned_version_id == vid)).all()
              if _link_state(s) == "active"]
    if pinned:
        raise HTTPException(409, {"code": "pinned_by_share_link",
                                  "message": f"มีลิงก์ QR ที่ใช้งานอยู่ {len(pinned)} ลิงก์ตรึงเวอร์ชัน {v.version_no} ไว้ — ยกเลิกลิงก์เหล่านั้นก่อน"})
    # keep the undo chain intact: children of this version now point at its parent
    for child in db.scalars(select(models.ScheduleVersion).where(models.ScheduleVersion.parent_version_id == vid)).all():
        child.parent_version_id = v.parent_version_id
    run_id, version_no = v.run_id, v.version_no
    db.delete(v)
    db.flush()
    run_deleted = False
    if db.scalar(select(models.ScheduleVersion.id).where(models.ScheduleVersion.run_id == run_id).limit(1)) is None:
        run = db.get(models.ScheduleRun, run_id)
        if run is not None and run.state not in ("queued", "running"):
            db.delete(run)
            run_deleted = True
    audit(db, user, "schedule.version_delete", entity_type="schedule_version", entity_id=vid,
          details={"version_no": version_no, "run_id": run_id, "run_deleted": run_deleted}, commit=False)
    db.commit()
    return {"deleted": vid, "version_no": version_no, "run_deleted": run_deleted}


class RestoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: bool = Field(..., description="must be true — the UI asks the admin first")
    note: str | None = Field(None, max_length=300)


@router.post("/history/{vid}/restore", status_code=201)
def restore(vid: int, req: RestoreRequest, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    """Restore = create a NEW current version from the selected version's snapshot. Nothing is deleted."""
    if not req.confirm:
        raise HTTPException(400, {"code": "confirm_required", "message": "ต้องยืนยันก่อน Restore (confirm=true)"})
    target = db.get(models.ScheduleVersion, vid)
    if target is None:
        raise HTTPException(404, {"code": "not_found", "message": f"ไม่พบเวอร์ชัน #{vid}"})
    cur = current_version(db)
    if cur is not None and cur.id == target.id:
        raise HTTPException(409, {"code": "already_current", "message": f"เวอร์ชัน {target.version_no} เป็นเวอร์ชันปัจจุบันอยู่แล้ว"})
    run = db.get(models.ScheduleRun, target.run_id)
    if run is None or not run.entries:
        raise HTTPException(409, {"code": "no_snapshot", "message": "ไม่มี Snapshot ของเวอร์ชันนี้ จึง Restore ไม่ได้"})
    try:
        fresh = _revalidate(db, run)
    except ProposalError as exc:
        raise HTTPException(exc.status, {"code": exc.code, "message": exc.message}) from None
    if not fresh["passed"]:
        audit(db, user, "schedule.restore", entity_type="schedule_version", entity_id=target.id, outcome="rejected",
              details={"reason": "not_validated", "version_no": target.version_no})
        raise HTTPException(409, {"code": "not_validated",
                                  "message": "Snapshot นี้ไม่ผ่าน Independent Validation กับข้อมูลปัจจุบัน (ข้อมูลอาจเปลี่ยนไป) จึง Restore ไม่ได้"})
    snap = target.constraint_snapshot or []
    _sync_constraints(db, snap, user, None)
    note = f"Restore จากเวอร์ชัน {target.version_no}" + (f" — {req.note}" if req.note else "")
    v = _make_current(db, run, user, "restore", None, snap, note=note)
    audit(db, user, "schedule.restore", entity_type="schedule_version", entity_id=v.id, version_id=v.id,
          details={"restored_version": target.version_no, "from_version": cur.version_no if cur else None,
                   "new_version": v.version_no}, commit=False)
    db.commit()
    return _hist(v, run, v.id)


# ------------------------------------------------------------------------------------------- exports
def _export(fmt: str, view: str, entries: list[dict[str, Any]], lk, meta: dict[str, Any], scope: str | None,
            db: Session) -> Response:
    if view == "raw" and fmt != "csv":
        raise HTTPException(422, {"code": "raw_csv_only", "message": "ข้อมูลดิบ (รหัส) ส่งออกได้เฉพาะ CSV"})
    if view == "raw":
        body, mt = to_raw_csv(entries, lk), "text/csv; charset=utf-8"
    elif fmt == "csv":
        body, mt = to_csv(entries, view, lk), "text/csv; charset=utf-8"
    elif fmt == "xlsx":
        body, mt = to_xlsx(entries, view, lk, meta), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        # the PDF is drawn like the web sheet: same header settings and subject colours
        body, mt = to_pdf(entries, view, lk, meta, load_sheet_settings(db), color_map(db)["colors"]), "application/pdf"
    name = filename(view, fmt, scope)
    return Response(body, media_type=mt, headers={
        "Content-Disposition": f"attachment; filename=\"{name}\"; filename*=UTF-8''{quote(name)}",
        "X-Export-Rows": str(len(entries)), "Access-Control-Expose-Headers": "Content-Disposition, X-Export-Rows"})


@router.get("/export/{fmt}")
def export(fmt: Literal["csv", "xlsx", "pdf"], view: Literal["full", "group", "teacher", "room", "raw"] = "full",
           run_id: int | None = None, version_id: int | None = None, f: Filters = Depends(filter_params),
           db: Session = Depends(get_db), user: User = Depends(current_account)) -> Response:
    """Export the schedule exactly as filtered in the UI (same filter parameters as /timetable)."""
    require_export(fmt, user)
    _personal_run_guard(user, run_id, version_id)
    _own_teacher_only(user, f)
    run, v = resolve_run(db, run_id, version_id)
    lk = load_lookups(db)
    entries = apply_filters(personal_scope(user, db, enrich(run, lk))[0], f)
    meta = {**version_info(v, run), "filters": f.describe()}
    scope = (f.groups or f.teachers or f.rooms or [None])[0] if len(f.groups or f.teachers or f.rooms or []) == 1 else None
    view, entries, own = _personal_export(user, view, entries)
    scope = own or scope
    return _export(fmt, view, entries, lk, meta, scope, db)


# ------------------------------------------------------------------------------------------- share links (QR)
class ShareCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope_type: Literal["group", "teacher", "room", "all"]
    scope_id: str | None = Field(None, max_length=32)
    label: str | None = Field(None, max_length=200)
    expires_in_days: int | None = Field(None, ge=1, le=730, description="None = default lifetime; 0 not allowed")
    never_expires: bool = False
    allow_export: bool = False
    pin_current_version: bool = False


def _link_state(s: models.ShareLink) -> str:
    if s.revoked_at is not None:
        return "revoked"
    if s.expires_at is not None and _aware(s.expires_at) <= _now():
        return "expired"
    return "active"


def _link(s: models.ShareLink, db: Session) -> dict[str, Any]:
    name = None
    if s.scope_type != "all":
        obj = db.get({"group": models.ClassGroup, "teacher": models.Teacher, "room": models.Room}[s.scope_type], s.scope_id)
        name = obj.name if obj else s.scope_id
    pv = db.get(models.ScheduleVersion, s.pinned_version_id) if s.pinned_version_id else None
    return {"id": s.id, "token": s.token, "path": f"/v/{s.token}", "scope_type": s.scope_type, "scope_id": s.scope_id,
            "scope_name": name, "label": s.label, "allow_export": s.allow_export, "state": _link_state(s),
            "pinned_version_no": pv.version_no if pv else None, "created_by": s.created_by, "created_at": s.created_at,
            "expires_at": s.expires_at, "revoked_at": s.revoked_at, "access_count": s.access_count,
            "last_accessed_at": s.last_accessed_at}


@router.get("/share")
def list_links(db: Session = Depends(get_db), user: User = Depends(require_admin)) -> list[dict[str, Any]]:
    return [_link(s, db) for s in db.scalars(select(models.ShareLink).order_by(models.ShareLink.id.desc())).all()]


@router.post("/share", status_code=201)
def create_link(req: ShareCreate, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    if req.scope_type != "all":
        model = {"group": models.ClassGroup, "teacher": models.Teacher, "room": models.Room}[req.scope_type]
        if not req.scope_id or db.get(model, req.scope_id) is None:
            raise HTTPException(422, {"code": "bad_scope", "message": f"ไม่พบ {req.scope_type} '{req.scope_id}'"})
    elif req.scope_id:
        raise HTTPException(422, {"code": "bad_scope", "message": "scope_type=all ต้องไม่ระบุ scope_id"})
    cur = current_version(db)
    if current_run(db) is None:
        raise no_schedule("ยังไม่มีตารางปัจจุบันให้แชร์")
    if req.pin_current_version and cur is None:
        raise HTTPException(409, {"code": "no_version", "message": "ยังไม่มีเวอร์ชันที่ยืนยันแล้วให้ปักหมุด"})
    days = None if req.never_expires else (req.expires_in_days or get_settings().share_default_days)
    s = models.ShareLink(token=secrets.token_urlsafe(24), scope_type=req.scope_type,
                         scope_id=req.scope_id if req.scope_type != "all" else None, label=req.label, allow_export=req.allow_export,
                         pinned_version_id=cur.id if (req.pin_current_version and cur) else None, created_by=user.name,
                         expires_at=_now() + timedelta(days=days) if days else None)
    db.add(s)
    db.flush()
    audit(db, user, "share.create", entity_type="share_link", entity_id=s.id,
          details={"scope": f"{s.scope_type}:{s.scope_id or '*'}", "allow_export": s.allow_export, "expires_days": days}, commit=False)
    db.commit()
    return _link(s, db)


@router.post("/share/{sid}/revoke")
def revoke_link(sid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    s = db.get(models.ShareLink, sid)
    if s is None:
        raise HTTPException(404, {"code": "not_found", "message": f"ไม่พบลิงก์ #{sid}"})
    if s.revoked_at is None:
        s.revoked_at, s.revoked_by = _now(), user.name
        audit(db, user, "share.revoke", entity_type="share_link", entity_id=s.id, details={"scope": f"{s.scope_type}:{s.scope_id or '*'}"},
              commit=False)
        db.commit()
    return _link(s, db)


# ------------------------------------------------------------------------------------------- public viewer
GONE = {"code": "link_unavailable", "message": "ลิงก์นี้ใช้ไม่ได้แล้ว (ถูกยกเลิก หมดอายุ หรือไม่มีอยู่) — ติดต่อผู้ดูแลระบบเพื่อขอ QR ใหม่"}


def _public(db: Session, token: str) -> models.ShareLink:
    if not (20 <= len(token) <= 64):
        raise HTTPException(404, GONE)
    s = db.scalar(select(models.ShareLink).where(models.ShareLink.token == token))
    if s is None or not secrets.compare_digest(s.token, token) or _link_state(s) != "active":
        raise HTTPException(404 if s is None else 410, GONE)
    return s


def _public_entries(db: Session, s: models.ShareLink):
    if s.pinned_version_id:
        run, v = resolve_run(db, version_id=s.pinned_version_id)
    else:
        run, v = resolve_run(db)
    lk = load_lookups(db)
    entries = enrich(run, lk)
    key = {"group": "class_id", "teacher": "teacher_id", "room": "room_id"}.get(s.scope_type)
    if key:
        entries = [e for e in entries if e[key] == s.scope_id]
    return run, v, lk, entries


@router.get("/public/{token}")
def public_view(token: str, f: Filters = Depends(filter_params), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Read-only timetable for a QR link. Only the link's scope is returned; no auth header is read or needed."""
    s = _public(db, token)
    run, v, lk, scoped = _public_entries(db, s)
    s.access_count = (s.access_count or 0) + 1
    s.last_accessed_at = _now()
    db.commit()
    info = _link(s, db)
    return {"link": {k: info[k] for k in ("scope_type", "scope_id", "scope_name", "label", "allow_export", "expires_at")},
            "version_no": v.version_no if v else None, "updated_at": (v.created_at if v else run.created_at),
            "entries": apply_filters(scoped, f), "total": len(scoped), "days": lk.days, "periods": lk.periods,
            "slots": slot_list(lk), "options": options(scoped), "read_only": True, "subject_colors": color_map(db)["colors"],
            "sheet": sheet_info(db, lk, scoped)}


@router.get("/public/{token}/export/{fmt}")
def public_export(token: str, fmt: Literal["csv", "xlsx", "pdf"], f: Filters = Depends(filter_params),
                  db: Session = Depends(get_db)) -> Response:
    s = _public(db, token)
    if not s.allow_export:
        raise HTTPException(403, {"code": "export_not_allowed", "message": "ลิงก์นี้ไม่ได้รับอนุญาตให้ Export"})
    run, v, lk, scoped = _public_entries(db, s)
    view = s.scope_type if s.scope_type != "all" else "full"
    return _export(fmt, view, apply_filters(scoped, f), lk, {**version_info(v, run), "filters": f.describe()}, s.scope_id, db)
