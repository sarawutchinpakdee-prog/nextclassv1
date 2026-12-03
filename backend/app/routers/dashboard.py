from collections import Counter, defaultdict

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models
from ..csv_specs import DAYS, IMPORT_ORDER, SPECS
from ..auth import current_user
from ..database import get_db
from ..schemas import DashboardOut
from ..services import counts, load_db_inputs
from ..validator import validate

router = APIRouter(prefix="/dashboard", tags=["dashboard"], dependencies=[Depends(current_user)])


@router.get("", response_model=DashboardOut)
def dashboard(db: Session = Depends(get_db)):
    c = counts(db)
    report = validate(load_db_inputs(db)).to_dict()
    teachers = db.scalars(select(models.Teacher)).all()
    subjects = {s.subject_id: s for s in db.scalars(select(models.Subject)).all()}
    rooms = db.scalars(select(models.Room)).all()
    classes = db.scalars(select(models.ClassGroup)).all()
    slots = db.scalars(select(models.TimeSlot)).all()
    assigns = db.scalars(select(models.TeachingAssignment)).all()

    load = Counter()
    cload = Counter()
    for a in assigns:
        load[a.teacher_id] += a.periods_per_week
        cload[a.class_id] += a.periods_per_week
    class_slot_count = sum(1 for s in slots if s.slot_type == "class")

    teacher_load = sorted(
        ({"id": t.teacher_id, "name": t.name, "department": t.department, "assigned": load[t.teacher_id],
          "max": t.max_periods_per_week,
          "ratio": round(load[t.teacher_id] / t.max_periods_per_week, 2) if t.max_periods_per_week else 0}
         for t in teachers), key=lambda x: -x["ratio"])

    demand = Counter()
    for a in assigns:
        s = subjects.get(a.subject_id)
        if s:
            demand[s.room_type] += a.periods_per_week
    rt_rooms = Counter(r.room_type for r in rooms)
    rt_cap = defaultdict(int)
    for r in rooms:
        rt_cap[r.room_type] += r.capacity
    room_types = [{"type": t, "rooms": rt_rooms[t], "seats": rt_cap[t], "demand": demand[t],
                   "supply": rt_rooms[t] * class_slot_count}
                  for t in sorted(set(rt_rooms) | set(demand))]

    dept = defaultdict(lambda: {"teachers": 0, "subjects": 0})
    for t in teachers:
        dept[t.department]["teachers"] += 1
    for s in subjects.values():
        dept[s.department]["subjects"] += 1
    departments = sorted(({"name": k, **v} for k, v in dept.items()), key=lambda x: -x["teachers"])

    class_load = [{"id": cl.class_id, "name": cl.name, "students": cl.student_count, "periods": cload[cl.class_id],
                   "capacity": class_slot_count} for cl in sorted(classes, key=lambda x: x.class_id)]

    days = [d for d in DAYS if any(s.day == d for s in slots)]
    periods = sorted({s.period for s in slots})
    cells = {f"{s.day}-{s.period}": {"type": s.slot_type, "time": f"{s.start_time}–{s.end_time}"} for s in slots}

    readiness = []
    for key in IMPORT_ORDER:
        ds = next((d for d in report["datasets"] if d["key"] == key), None)
        readiness.append({"key": key, "title_th": SPECS[key].title_th, "filename": SPECS[key].filename,
                          "count": c[key], "errors": ds["errors"] if ds else 0, "warnings": ds["warnings"] if ds else 0,
                          "ready": c[key] > 0 and (ds is None or ds["errors"] == 0)})

    recent = db.scalars(select(models.ImportLog).order_by(models.ImportLog.id.desc()).limit(5)).all()
    return {
        "counts": c,
        "totals": {"periods_required": sum(a.periods_per_week for a in assigns), "class_slots": class_slot_count,
                   "students": sum(cl.student_count for cl in classes), "seats": sum(r.capacity for r in rooms)},
        "quality_score": report["quality_score"] if sum(c.values()) else 0,
        "issues": report["summary"],
        "readiness": readiness,
        "teacher_load": teacher_load,
        "room_types": room_types,
        "departments": departments,
        "class_load": class_load,
        "week_grid": {"days": days, "periods": periods, "cells": cells},
        "recent_imports": recent,
    }
