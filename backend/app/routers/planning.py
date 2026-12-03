"""Planning helpers that write ordinary rows of constraints.csv (the same rows the solver and validator read).

* Teacher availability grid: click the periods a teacher cannot teach -> hard 'unavailable' rows.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models
from ..auth import current_user, require_admin
from ..csv_specs import DAYS
from ..database import get_db

router = APIRouter(prefix="/planning", tags=["planning"])


class Cell(BaseModel):
    day: str
    period: int = Field(ge=1, le=20)


class AvailabilityIn(BaseModel):
    cells: list[Cell] = Field(default_factory=list, max_length=500)
    note: str | None = Field(None, max_length=200)


def _grid(db: Session) -> dict:
    """Days and periods of the teaching week (slot_type = class), for drawing the grid."""
    slots = db.scalars(select(models.TimeSlot)).all()
    teach = [s for s in slots if (s.slot_type or "class") == "class"]
    days = [d for d in DAYS if any(s.day == d for s in teach)]
    periods = sorted({s.period for s in teach})
    times = {}
    for s in sorted(teach, key=lambda s: (DAYS.index(s.day) if s.day in DAYS else 9, s.period)):
        times.setdefault(s.period, f"{s.start_time}-{s.end_time}")
    return {"days": days, "periods": periods, "times": {str(k): v for k, v in times.items()},
            "teaching": sorted(f"{s.day}-{s.period}" for s in teach)}


def _teacher_or_404(db: Session, tid: str) -> models.Teacher:
    t = db.get(models.Teacher, tid)
    if t is None:
        raise HTTPException(404, f"ไม่พบครู {tid}")
    return t


def _room_or_404(db: Session, rid: str) -> models.Room:
    r = db.get(models.Room, rid)
    if r is None:
        raise HTTPException(404, f"ไม่พบห้อง {rid}")
    return r


def _rows(db: Session, tid: str, target: str = "teacher") -> list[models.Constraint]:
    return list(db.scalars(select(models.Constraint).where(models.Constraint.constraint_type == "unavailable",
                                                           models.Constraint.target_type == target,
                                                           models.Constraint.target_id == tid)).all())


def _cells_of(row: models.Constraint, grid: dict) -> list[tuple[str, int]]:
    if not row.day:
        return []
    if row.period:
        return [(row.day, int(row.period))]
    return [(row.day, p) for p in grid["periods"] if f"{row.day}-{p}" in grid["teaching"]]   # whole day


def _get_blocked(db: Session, tid: str, target: str) -> dict:
    grid = _grid(db)
    blocked, soft = [], []
    for r in _rows(db, tid, target):
        for d, p in _cells_of(r, grid):
            item = {"day": d, "period": p, "constraint_id": r.constraint_id, "note": r.note}
            (blocked if (r.priority or "hard") == "hard" else soft).append(item)
    return {**grid, "unavailable": blocked, "soft_unavailable": soft}


def _put_blocked(db: Session, tid: str, body: AvailabilityIn, target: str) -> list[str]:
    """Replace the target's HARD 'unavailable' rows with one row per selected cell (soft rows are kept).
    A cell that stays selected keeps its old note; whole-day rows become one row per period."""
    grid = _grid(db)
    wanted: dict[tuple[str, int], None] = {}
    for c in body.cells:
        day = c.day.upper()
        if day not in DAYS:
            raise HTTPException(422, f"วัน '{c.day}' ไม่ถูกต้อง (ใช้ MON..SUN)")
        if f"{day}-{c.period}" not in grid["teaching"]:
            raise HTTPException(422, f"{day} คาบ {c.period} ไม่ใช่คาบเรียน")
        wanted[(day, c.period)] = None
    old_notes: dict[tuple[str, int], str | None] = {}
    for r in _rows(db, tid, target):
        if (r.priority or "hard") != "hard":
            continue
        for cell in _cells_of(r, grid):
            old_notes.setdefault(cell, r.note)
        db.delete(r)
    db.flush()
    taken = {cid for cid in db.scalars(select(models.Constraint.constraint_id)).all()}
    created = []
    prefix = "UA" if target == "teacher" else "RU"
    default_note = "ไม่ว่าง (กำหนดจากตารางในหน้าครู)" if target == "teacher" else "ปิดห้อง (กำหนดจากตารางในหน้าห้อง)"
    for day, period in wanted:
        base = f"{prefix}-{tid}-{day}{period}"[:32]
        cid, n = base, 1
        while cid in taken:
            n += 1
            cid = f"{base[:28]}-{n}"
        taken.add(cid)
        note = body.note if body.note is not None and (day, period) not in old_notes else old_notes.get((day, period))
        db.add(models.Constraint(constraint_id=cid, constraint_type="unavailable", target_type=target, target_id=tid,
                                 day=day, period=period, value=None, priority="hard", note=note or default_note))
        created.append(cid)
    db.flush()
    _gate(db)
    db.add(models.ImportLog(source="planning", datasets="constraints", rows_imported=len(created), errors=0, warnings=0,
                            status="success"))
    db.commit()
    return created


@router.get("/teachers/{tid}/availability", dependencies=[Depends(current_user)])
def get_availability(tid: str, db: Session = Depends(get_db)) -> dict:
    t = _teacher_or_404(db, tid)
    return {"teacher": {"id": t.teacher_id, "name": t.name}, **_get_blocked(db, tid, "teacher")}


@router.put("/teachers/{tid}/availability", dependencies=[Depends(require_admin)])
def put_availability(tid: str, body: AvailabilityIn, db: Session = Depends(get_db)) -> dict:
    _teacher_or_404(db, tid)
    created = _put_blocked(db, tid, body, "teacher")
    return {"teacher_id": tid, "saved": len(created), "constraint_ids": sorted(created),
            "saved_at": datetime.now(timezone.utc).isoformat()}


# Room open / closed: the same grid, stored as hard 'unavailable' rows with target_type "room" (RU-<room>-<slot>).
# Closing every teaching period closes the room for the whole week; the solver and validator already read these rows.
@router.get("/rooms/{rid}/availability", dependencies=[Depends(current_user)])
def get_room_availability(rid: str, db: Session = Depends(get_db)) -> dict:
    r = _room_or_404(db, rid)
    return {"teacher": {"id": r.room_id, "name": r.name}, **_get_blocked(db, rid, "room")}


@router.put("/rooms/{rid}/availability", dependencies=[Depends(require_admin)])
def put_room_availability(rid: str, body: AvailabilityIn, db: Session = Depends(get_db)) -> dict:
    _room_or_404(db, rid)
    created = _put_blocked(db, rid, body, "room")
    return {"room_id": rid, "saved": len(created), "constraint_ids": sorted(created),
            "saved_at": datetime.now(timezone.utc).isoformat()}


# =============================================================================== activity templates
# Fixed-time activities (e.g. กิจกรรมองค์การวิชาชีพ on Wednesday afternoon, homeroom). One click writes ordinary rows:
#   subjects.csv              ACT-<KEY>               the activity as a subject (department "กิจกรรม")
#   teaching_assignments.csv  ACT-<KEY>-<class>       taught by the group's homeroom teacher (classes.homeroom_teacher_id)
#   constraints.csv           FX-<KEY>-<class>-<slot> hard fixed_slot (class, value = ACT-<KEY>) — the existing rule type
# A group without a usable homeroom teacher (none, shared with another group, busy then, or would be overloaded)
# gets the time reserved instead: hard 'unavailable' rows RS-<KEY>-<class>-<slot>, so no other lesson goes there.
TEMPLATES: dict[str, dict] = {
    "PROORG": {"name": "กิจกรรมองค์การวิชาชีพ", "description": "กิจกรรมองค์การนักวิชาชีพฯ ทุกกลุ่มพร้อมกัน",
               "day": "WED", "where": "last", "count": 2},
    "HOMEROOM": {"name": "โฮมรูม / พบครูที่ปรึกษา", "description": "ครูที่ปรึกษาพบกลุ่มเรียนของตนเอง",
                 "day": "MON", "where": "first", "count": 1},
    "CLUB": {"name": "กิจกรรมชมรม / ลูกเสือ / รด.", "description": "กิจกรรมเสริมหลักสูตร ทุกกลุ่มพร้อมกัน",
             "day": "THU", "where": "last", "count": 2},
}
ACT_DEPARTMENT = "กิจกรรม"


class TemplateIn(BaseModel):
    key: str = Field(max_length=20)
    day: str | None = None
    periods: list[int] | None = Field(None, max_length=12)


def _default_periods(grid: dict, day: str, where: str, count: int) -> list[int]:
    ps = [p for p in grid["periods"] if f"{day}-{p}" in grid["teaching"]]
    return ps[-count:] if where == "last" else ps[:count]


def _templates(db: Session) -> list[dict]:
    grid = _grid(db)
    out = []
    for k, t in TEMPLATES.items():
        day = t["day"] if t["day"] in grid["days"] else (grid["days"][0] if grid["days"] else t["day"])
        out.append({"key": k, "name": t["name"], "description": t["description"], "day": day,
                    "periods": _default_periods(grid, day, t["where"], t["count"])})
    return out


def _resolve(db: Session, body: TemplateIn) -> dict:
    tpl = next((t for t in _templates(db) if t["key"] == body.key.upper()), None)
    if tpl is None:
        raise HTTPException(404, f"ไม่มีเทมเพลต {body.key}")
    grid = _grid(db)
    day = (body.day or tpl["day"]).upper()
    periods = sorted(set(body.periods)) if body.periods else tpl["periods"]
    if not periods:
        raise HTTPException(422, "เลือกคาบอย่างน้อย 1 คาบ")
    bad = [p for p in periods if f"{day}-{p}" not in grid["teaching"]]
    if bad:
        raise HTTPException(422, f"{day} คาบ {', '.join(map(str, bad))} ไม่ใช่คาบเรียน")
    return {**tpl, "day": day, "periods": periods, "subject_id": f"ACT-{tpl['key']}"}


def _plan(db: Session, tpl: dict) -> dict:
    """Decide per group: 'assign' (homeroom teacher teaches the activity) or 'reserve' (time blocked only)."""
    sid, day, periods = tpl["subject_id"], tpl["day"], tpl["periods"]
    teachers = {t.teacher_id: t for t in db.scalars(select(models.Teacher)).all()}
    load: dict[str, int] = {}
    for a in db.scalars(select(models.TeachingAssignment)).all():
        if a.subject_id != sid and not a.alt_teacher_ids:
            load[a.teacher_id] = load.get(a.teacher_id, 0) + a.periods_per_week
    busy: dict[str, set[str]] = {}
    for r in db.scalars(select(models.Constraint).where(models.Constraint.target_type == "teacher",
                                                        models.Constraint.constraint_type == "unavailable")).all():
        if (r.priority or "hard") == "hard" and r.day == day and (not r.period or r.period in periods):
            busy.setdefault(r.target_id, set()).add(r.constraint_id)
    groups = sorted(db.scalars(select(models.ClassGroup)).all(), key=lambda c: c.class_id)
    used: dict[str, str] = {}
    rows, warnings = [], []
    for g in groups:
        tid = g.homeroom_teacher_id
        t = teachers.get(tid) if tid else None
        status, why = "assign", ""
        if t is None:
            status, why = "reserve", "ไม่มีครูที่ปรึกษา (homeroom_teacher_id) — กันเวลาไว้ให้กิจกรรมแทน"
        elif tid in used:
            status, why = "reserve", f"ครู {tid} เป็นที่ปรึกษาของ {used[tid]} ด้วย อยู่สองกลุ่มพร้อมกันไม่ได้ — กันเวลาไว้แทน"
        elif tid in busy:
            status, why = "reserve", f"ครู {tid} ไม่ว่างในเวลานั้น ({', '.join(sorted(busy[tid]))}) — กันเวลาไว้แทน"
        elif load.get(tid, 0) + len(periods) > t.max_periods_per_week:
            status, why = "reserve", f"ครู {tid} จะสอนเกิน {t.max_periods_per_week} คาบ/สัปดาห์ — กันเวลาไว้แทน"
        if status == "assign":
            used[tid] = g.class_id
            load[tid] = load.get(tid, 0) + len(periods)
        rows.append({"class_id": g.class_id, "name": g.name, "teacher_id": tid if t else None,
                     "teacher_name": t.name if t else None, "status": status, "reason": why})
    n_assign = sum(1 for r in rows if r["status"] == "assign")
    n_rooms = sum(1 for r in db.scalars(select(models.Room)).all() if r.room_type == "general")
    if n_assign > n_rooms:
        warnings.append(f"{n_assign} กลุ่มเรียนพร้อมกันแต่มีห้องทั่วไป {n_rooms} ห้อง — อาจจัดห้องไม่พอ")
    if not groups:
        warnings.append("ยังไม่มีกลุ่มเรียน")
    return {"template": tpl, "groups": rows, "warnings": warnings}


def _remove(db: Session, key: str) -> int:
    sid = f"ACT-{key}"
    n = 0
    for r in db.scalars(select(models.Constraint)).all():
        if r.constraint_id.startswith((f"FX-{key}-", f"RS-{key}-")):
            db.delete(r)
            n += 1
    for a in db.scalars(select(models.TeachingAssignment).where(models.TeachingAssignment.subject_id == sid)).all():
        db.delete(a)
        n += 1
    db.flush()
    subj = db.get(models.Subject, sid)
    if subj is not None:
        db.delete(subj)
        n += 1
    db.flush()
    return n


def _gate(db: Session) -> None:
    """The stored dataset must still pass the Smart Validator, otherwise nothing is saved."""
    from ..services import load_db_inputs
    from ..validator import validate
    rep = validate(load_db_inputs(db)).to_dict()
    if rep["summary"]["errors"]:
        db.rollback()
        msgs = [i["message"] for i in rep.get("issues", []) if i.get("severity") == "error"][:5]
        raise HTTPException(422, "บันทึกไม่ได้ เพราะทำให้ข้อมูลไม่ผ่านการตรวจ: " + " · ".join(msgs))


@router.get("/activity-templates", dependencies=[Depends(current_user)])
def list_templates(db: Session = Depends(get_db)) -> dict:
    applied = {s.subject_id for s in db.scalars(select(models.Subject).where(models.Subject.subject_id.like("ACT-%"))).all()}
    return {"templates": [{**t, "applied": f"ACT-{t['key']}" in applied} for t in _templates(db)]}


@router.post("/activity-templates/preview", dependencies=[Depends(current_user)])
def preview_template(body: TemplateIn, db: Session = Depends(get_db)) -> dict:
    return _plan(db, _resolve(db, body))


@router.post("/activity-templates/apply", dependencies=[Depends(require_admin)])
def apply_template(body: TemplateIn, db: Session = Depends(get_db)) -> dict:
    tpl = _resolve(db, body)
    key, sid = tpl["key"], tpl["subject_id"]
    _remove(db, key)                          # applying again replaces the previous rows of this template
    plan = _plan(db, tpl)
    db.add(models.Subject(subject_id=sid, name=tpl["name"], department=ACT_DEPARTMENT, periods_per_week=len(tpl["periods"]),
                          room_type="general", credits=None))
    db.flush()
    created = {"assignments": 0, "fixed_slot": 0, "reserved": 0}
    for g in plan["groups"]:
        for p in tpl["periods"]:
            cell = f"{tpl['day']}{p}"
            if g["status"] == "assign":
                db.add(models.Constraint(constraint_id=f"FX-{key}-{g['class_id']}-{cell}"[:32], constraint_type="fixed_slot",
                                         target_type="class", target_id=g["class_id"], day=tpl["day"], period=p, value=sid,
                                         priority="hard", note=tpl["name"]))
                created["fixed_slot"] += 1
            else:
                db.add(models.Constraint(constraint_id=f"RS-{key}-{g['class_id']}-{cell}"[:32], constraint_type="unavailable",
                                         target_type="class", target_id=g["class_id"], day=tpl["day"], period=p, value=None,
                                         priority="hard", note=f"{tpl['name']} (กันเวลา)"))
                created["reserved"] += 1
        if g["status"] == "assign":
            db.add(models.TeachingAssignment(assignment_id=f"ACT-{key}-{g['class_id']}"[:32], teacher_id=g["teacher_id"],
                                             subject_id=sid, class_id=g["class_id"], periods_per_week=len(tpl["periods"])))
            created["assignments"] += 1
    db.flush()
    _gate(db)
    db.add(models.ImportLog(source="planning", datasets="subjects,teaching_assignments,constraints",
                            rows_imported=sum(created.values()) + 1, errors=0, warnings=0, status="success"))
    db.commit()
    return {"subject_id": sid, "created": created, "groups": plan["groups"], "warnings": plan["warnings"]}


@router.delete("/activity-templates/{key}", dependencies=[Depends(require_admin)])
def remove_template(key: str, db: Session = Depends(get_db)) -> dict:
    n = _remove(db, key.upper())
    _gate(db)
    db.commit()
    return {"removed": n}


# =============================================================================== practical limit per group (before generating)
# "A class may have at most N practical subjects per day (optionally only on one day)". Stored directly as an active
# dynamic constraint (type max_practical_per_day), so the next timetable run uses it — no proposal / preview needed.
PL_TYPE = "max_practical_per_day"


class PracticalLimitIn(BaseModel):
    group_id: str | None = Field(None, max_length=32)    # None = every class
    day: str | None = Field(None, max_length=3)          # None = every day
    max_subjects: int = Field(1, ge=0, le=10)


def _pl_id(group_id: str | None, day: str | None) -> str:
    return f"PL-{group_id or 'ALL'}-{day or 'ALL'}"[:64]


@router.get("/practical-limits", dependencies=[Depends(current_user)])
def list_practical_limits(db: Session = Depends(get_db)) -> dict:
    rows = db.scalars(select(models.DynamicConstraint).where(models.DynamicConstraint.type == PL_TYPE)).all()
    return {"limits": [{"id": r.id, "group_id": (r.params or {}).get("group_id"), "day": (r.params or {}).get("day"),
                        "max_subjects": (r.params or {}).get("max_subjects", 1), "enabled": r.enabled} for r in rows]}


@router.put("/practical-limits", dependencies=[Depends(require_admin)])
def put_practical_limit(body: PracticalLimitIn, db: Session = Depends(get_db)) -> dict:
    from ..engine.constraints import compile_set, detect_conflicts
    from ..engine.problem import build_problem
    from ..scheduling import active_constraints, load_records
    day = body.day.upper() if body.day else None
    if day and day not in DAYS:
        raise HTTPException(422, f"วัน '{body.day}' ไม่ถูกต้อง (ใช้ MON..SUN)")
    cid = _pl_id(body.group_id, day)
    params = {"group_id": body.group_id, "day": day, "max_subjects": body.max_subjects}
    inst = {"id": cid, "type": PL_TYPE, "params": params, "hard": True, "weight": 20, "enabled": True}
    records = load_records(db)
    others = [c for c in active_constraints(db) if c["id"] != cid]
    comp, errors = compile_set([inst], build_problem(records))
    if errors:
        raise HTTPException(422, "; ".join([errors[0]["message"], *errors[0].get("details", [])][:3]))
    p2 = build_problem(records, dynamic=others + [inst])
    warnings = [c["message"] if isinstance(c, dict) and "message" in c else str(c) for c in detect_conflicts(p2)]
    row = db.get(models.DynamicConstraint, cid)
    if row is None:
        db.add(models.DynamicConstraint(id=cid, type=PL_TYPE, params=params, hard=True, weight=20, enabled=True,
                                        source="manual", created_by="planning"))
    else:
        row.params, row.enabled = params, True
    db.commit()
    return {"id": cid, "description": comp[0].describe() if comp else None, "warnings": warnings}


@router.delete("/practical-limits/{cid}", dependencies=[Depends(require_admin)])
def delete_practical_limit(cid: str, db: Session = Depends(get_db)) -> dict:
    row = db.get(models.DynamicConstraint, cid)
    if row is None or row.type != PL_TYPE:
        raise HTTPException(404, f"ไม่พบเงื่อนไข {cid}")
    db.delete(row)
    db.commit()
    return {"removed": cid}


# =============================================================================== joint lessons (เรียนรวม)
# Several groups that study the same subject with the same teacher at the same time, in one room. Stored as one
# shared teaching_assignments.joint_key; the solver then gives the members the same slots and room, the teacher
# teaches once, and the room must hold all the groups together.
class JointIn(BaseModel):
    sets: list[list[str]] = Field(..., min_length=1, max_length=200)    # each set = assignment ids of the groups


def _joint_view(db: Session) -> dict:
    ta = db.scalars(select(models.TeachingAssignment).order_by(models.TeachingAssignment.assignment_id)).all()
    classes = {c.class_id: c for c in db.scalars(select(models.ClassGroup)).all()}
    subjects = {s.subject_id: s for s in db.scalars(select(models.Subject)).all()}
    teachers = {t.teacher_id: t for t in db.scalars(select(models.Teacher)).all()}

    def item(a):
        c = classes.get(a.class_id)
        return {"assignment_id": a.assignment_id, "class_id": a.class_id, "class_name": c.name if c else a.class_id,
                "students": c.student_count if c else 0}

    def head(a):
        s, t = subjects.get(a.subject_id), teachers.get(a.teacher_id)
        return {"subject_id": a.subject_id, "subject_name": s.name if s else a.subject_id, "teacher_id": a.teacher_id,
                "teacher_name": t.name if t else a.teacher_id, "periods": a.periods_per_week}

    sets, free = {}, {}
    for a in ta:
        if a.joint_key:
            sets.setdefault(a.joint_key, []).append(a)
        elif not a.alt_teacher_ids:
            free.setdefault((a.subject_id, a.teacher_id, a.periods_per_week, a.practice_periods or 0), []).append(a)
    from ..solver_prefs import load_prefs
    ignore_cap = load_prefs(db).ignore_joint_capacity
    base = _joint_records(db)

    def problems(ids: list[str], key: str) -> list[str]:
        """Why this set can never be timetabled (empty = fine): built exactly as the solver would build it."""
        from ..engine.diagnosis import joint_findings
        from ..engine.problem import build_problem
        recs = dict(base)
        recs["teaching_assignments"] = [{**r, "joint_key": key} if r["assignment_id"] in ids else r
                                        for r in base["teaching_assignments"]]
        try:
            p = build_problem(recs, False, dynamic=[])
        except Exception:
            return []
        p.ignore_joint_capacity = ignore_cap
        return [f["message"] for f in joint_findings(p)]

    out_sets = [{"key": k, **head(m[0]), "groups": [item(a) for a in m], "students": sum(item(a)["students"] for a in m),
                 "problems": problems([a.assignment_id for a in m], k)} for k, m in sets.items()]
    cands = []
    for i, m in enumerate(x for x in free.values() if len({a.class_id for a in x}) >= 2):
        cands.append({**head(m[0]), "groups": [item(a) for a in m], "students": sum(item(a)["students"] for a in m),
                      "problems": problems([a.assignment_id for a in m], f"CAND-{i}")})
    return {"sets": out_sets, "candidates": cands}


def _joint_records(db: Session) -> dict:
    from ..scheduling import load_records
    return load_records(db)


@router.get("/joint-lessons", dependencies=[Depends(current_user)])
def list_joint(db: Session = Depends(get_db)) -> dict:
    return _joint_view(db)


@router.put("/joint-lessons", dependencies=[Depends(require_admin)])
def put_joint(body: JointIn, db: Session = Depends(get_db)) -> dict:
    taken = {a.joint_key for a in db.scalars(select(models.TeachingAssignment)).all() if a.joint_key}
    made = []
    for ids in body.sets:
        rows = [db.get(models.TeachingAssignment, i) for i in dict.fromkeys(ids)]
        if any(r is None for r in rows):
            raise HTTPException(404, "ไม่พบการมอบหมายการสอนบางรายการ")
        if len(rows) < 2:
            raise HTTPException(422, "เรียนรวมต้องมีอย่างน้อย 2 กลุ่ม")
        if len({r.class_id for r in rows}) < len(rows):
            raise HTTPException(422, "มีกลุ่มเรียนซ้ำในชุดเดียวกัน")
        if len({(r.subject_id, r.teacher_id, r.periods_per_week, r.practice_periods or 0) for r in rows}) > 1:
            raise HTTPException(422, "วิชา ครู และจำนวนคาบของทุกกลุ่มต้องตรงกันจึงเรียนรวมได้")
        if any(r.joint_key or r.alt_teacher_ids for r in rows):
            raise HTTPException(422, "บางรายการเรียนรวมอยู่แล้ว หรือเป็นวิชาที่ให้ระบบเลือกครูเอง")
        base = f"J-{rows[0].subject_id}"[:28]
        key, n = base, 1
        while key in taken:
            n += 1
            key = f"{base}-{n}"
        taken.add(key)
        for r in rows:
            r.joint_key = key
        made.append(key)
    db.flush()
    bad = [f"{x['subject_name']}: {'; '.join(x['problems'])}" for x in _joint_view(db)["sets"] if x["key"] in made and x["problems"]]
    if bad:
        raise HTTPException(422, "เรียนรวมไม่ได้ — " + " | ".join(bad))
    _gate(db)
    db.add(models.ImportLog(source="planning", datasets="teaching_assignments", rows_imported=len(made), errors=0, warnings=0,
                            status="success"))
    db.commit()
    return {"created": made, **_joint_view(db)}


@router.delete("/joint-lessons/{key}", dependencies=[Depends(require_admin)])
def delete_joint(key: str, db: Session = Depends(get_db)) -> dict:
    rows = db.scalars(select(models.TeachingAssignment).where(models.TeachingAssignment.joint_key == key)).all()
    if not rows:
        raise HTTPException(404, f"ไม่พบชุดเรียนรวม {key}")
    for r in rows:
        r.joint_key = None
    db.commit()
    return {"removed": key, **_joint_view(db)}
