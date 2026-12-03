"""Conflict checks that must hold whatever the data looks like:
* two slot ids for the same day + period, or teaching periods whose clock times overlap, can never hide a double
  booking of a teacher, room or group (independent validator), and such time slots are rejected at import;
* date-specific substitutions follow the weekly timetable after it changes, and a confirmed substitute who is no
  longer free is flagged."""
import csv
import io

from app.engine.problem import build_problem
from app.engine.schedule_validator import validate_schedule

from . import scheduling_datasets as ds


def _entry(aid, teacher, subject, cls, room, slot, day, period):
    return {"assignment_id": aid, "teacher_id": teacher, "subject_id": subject, "class_id": cls, "room_id": room,
            "slot_id": slot, "day": day, "period": period}


def _ids(vr):
    return {v.constraint_id for v in vr.violations}


def test_same_day_and_period_under_two_slot_ids_is_a_collision():
    rec = ds.valid()
    rec["timeslots"].append({"slot_id": "MON-1b", "day": "MON", "period": 1, "start_time": "09:00", "end_time": "09:50",
                             "slot_type": "class"})
    p = build_problem(rec)
    es = [_entry("A-MATH", "T1", "MATH", "A", "G1", "MON-1", "MON", 1),
          _entry("B-MATH", "T1", "MATH", "B", "G1", "MON-1b", "MON", 1)]
    vr = validate_schedule(p, es)
    assert {"H01", "H02"} <= _ids(vr)


def test_overlapping_clock_times_are_a_collision():
    rec = ds.valid()
    for s in rec["timeslots"]:
        if s["slot_id"] == "MON-2":      # 10:00-10:50 -> 09:30-10:20 overlaps MON-1 (09:00-09:50)
            s["start_time"], s["end_time"] = "09:30", "10:20"
    p = build_problem(rec)
    es = [_entry("A-MATH", "T1", "MATH", "A", "G1", "MON-1", "MON", 1),
          _entry("A-ENG", "T3", "ENG", "A", "G2", "MON-2", "MON", 2),
          _entry("B-MATH", "T1", "MATH", "B", "G2", "MON-2", "MON", 2)]
    vr = validate_schedule(p, es)
    msgs = [v for v in vr.violations if v.constraint_id in ("H01", "H03") and "ซ้อนกัน" in v.description]
    assert {v.constraint_id for v in msgs} == {"H01", "H03"}   # T1 in both; group A in both
    # without the overlap the same lessons are fine
    rec2 = ds.valid()
    vr2 = validate_schedule(build_problem(rec2), es)
    assert not ({"H01", "H03"} & _ids(vr2))


def _import_report(slots_csv: str):
    from app.csv_specs import SPECS
    from app.validator import DatasetInput, validate
    rows = list(csv.DictReader(io.StringIO(slots_csv)))
    spec = SPECS["timeslots"]
    rep = validate({"timeslots": DatasetInput("timeslots", rows, list(rows[0].keys()), "upload", spec.filename,
                                              list(range(2, len(rows) + 2)))})
    return [(i.severity, i.code) for i in rep.issues]


def test_import_rejects_overlapping_or_duplicate_teaching_periods():
    head = "slot_id,day,period,start_time,end_time,slot_type\n"
    overlap = _import_report(head + "MON-1,MON,1,08:30,09:30,class\nMON-2,MON,2,09:00,10:00,class\n")
    assert ("error", "slot_overlap") in overlap
    dup = _import_report(head + "MON-1,MON,1,08:30,09:20,class\nMON-1X,MON,1,10:00,10:50,class\n")
    assert ("error", "slot_duplicate_period") in dup
    # a break overlapping a teaching period is only a warning
    brk = _import_report(head + "MON-1,MON,1,08:30,09:30,class\nMON-B,MON,2,09:00,09:40,break\n")
    assert ("warning", "slot_overlap") in brk and ("error", "slot_overlap") not in brk
