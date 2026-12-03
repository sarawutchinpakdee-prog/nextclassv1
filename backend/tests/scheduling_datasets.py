"""Purpose-built datasets for Phase 2 tests, each with its expected result.

Records use the same shape as the database rows (typed values).
"""
import copy

# Two days x 3 teaching periods (+ lunch on MON-4 which must never be used) = 6 teaching slots.
SLOTS = [
    {"slot_id": f"{d}-{p}", "day": d, "period": p, "start_time": f"{8 + p:02d}:00", "end_time": f"{8 + p:02d}:50",
     "slot_type": "lunch" if (d, p) == ("MON", 4) else "class"}
    for d in ("MON", "TUE") for p in (1, 2, 3, 4) if not (d == "TUE" and p == 4)
]

BASE = {
    "teachers": [
        {"teacher_id": "T1", "name": "Teacher Math", "department": "Math", "max_periods_per_week": 6, "email": None},
        {"teacher_id": "T2", "name": "Teacher Sci", "department": "Science", "max_periods_per_week": 6, "email": None},
        {"teacher_id": "T3", "name": "Teacher Eng", "department": "English", "max_periods_per_week": 6, "email": None},
    ],
    "subjects": [
        {"subject_id": "MATH", "name": "Math", "department": "Math", "periods_per_week": 2, "room_type": "general", "credits": None},
        {"subject_id": "SCI", "name": "Science", "department": "Science", "periods_per_week": 2, "room_type": "science_lab", "credits": None},
        {"subject_id": "ENG", "name": "English", "department": "English", "periods_per_week": 1, "room_type": "general", "credits": None},
    ],
    "rooms": [
        {"room_id": "G1", "name": "General 1", "room_type": "general", "capacity": 40, "building": None},
        {"room_id": "G2", "name": "General 2", "room_type": "general", "capacity": 40, "building": None},
        {"room_id": "LAB", "name": "Lab", "room_type": "science_lab", "capacity": 40, "building": None},
        {"room_id": "TINY", "name": "Tiny room", "room_type": "general", "capacity": 10, "building": None},
    ],
    "classes": [
        {"class_id": "A", "name": "Class A", "grade_level": "1", "student_count": 30, "homeroom_teacher_id": None},
        {"class_id": "B", "name": "Class B", "grade_level": "1", "student_count": 30, "homeroom_teacher_id": None},
    ],
    "timeslots": SLOTS,
    "teaching_assignments": [
        {"assignment_id": "A-MATH", "teacher_id": "T1", "subject_id": "MATH", "class_id": "A", "periods_per_week": 2},
        {"assignment_id": "A-SCI", "teacher_id": "T2", "subject_id": "SCI", "class_id": "A", "periods_per_week": 2},
        {"assignment_id": "A-ENG", "teacher_id": "T3", "subject_id": "ENG", "class_id": "A", "periods_per_week": 1},
        {"assignment_id": "B-MATH", "teacher_id": "T1", "subject_id": "MATH", "class_id": "B", "periods_per_week": 2},
        {"assignment_id": "B-SCI", "teacher_id": "T2", "subject_id": "SCI", "class_id": "B", "periods_per_week": 2},
        {"assignment_id": "B-ENG", "teacher_id": "T3", "subject_id": "ENG", "class_id": "B", "periods_per_week": 1},
    ],
    "constraints": [
        {"constraint_id": "C1", "constraint_type": "unavailable", "target_type": "teacher", "target_id": "T3",
         "day": "TUE", "period": None, "value": None, "priority": "hard", "note": "T3 away on Tuesday"},
        {"constraint_id": "C2", "constraint_type": "unavailable", "target_type": "class", "target_id": "B",
         "day": "MON", "period": 1, "value": None, "priority": "hard", "note": "B assembly"},
    ],
}


def valid():
    """EXPECTED: OPTIMAL (small model), independent validation passes, 10 entries,
    T3 never on TUE, class B never on MON-1, SCI always in LAB, lunch MON-4 unused."""
    return copy.deepcopy(BASE)


def infeasible_hours():
    """EXPECTED: INFEASIBLE; precheck 'certain' demand_exceeds_slots for class A (7 > 6)."""
    d = valid()
    d["teaching_assignments"][0]["periods_per_week"] = 4  # A: 4+2+1 = 7 periods, 6 slots
    d["teachers"][0]["max_periods_per_week"] = 10
    return d


def infeasible_rule_conflict():
    """EXPECTED: INFEASIBLE; no counting cause; CP-SAT proven conflict includes C1 and C3
    (A must have ENG on TUE-1 but its teacher T3 is away all Tuesday)."""
    d = valid()
    d["constraints"].append({"constraint_id": "C3", "constraint_type": "fixed_slot", "target_type": "class", "target_id": "A",
                             "day": "TUE", "period": 1, "value": "ENG", "priority": "hard", "note": "ENG fixed"})
    return d


def infeasible_teacher_time():
    """EXPECTED: INFEASIBLE; certain teacher_overloaded: T1 needs 4 periods, only 3 available."""
    d = valid()
    d["constraints"].append({"constraint_id": "C4", "constraint_type": "unavailable", "target_type": "teacher", "target_id": "T1",
                             "day": "MON", "period": None, "value": None, "priority": "hard", "note": "T1 away Monday"})
    return d


def infeasible_room():
    """EXPECTED: INFEASIBLE; certain rooms_insufficient: SCI needs a science_lab for 30 students, lab holds 20."""
    d = valid()
    d["rooms"][2]["capacity"] = 20
    return d


def empty_assignments():
    """EXPECTED: MODEL_INVALID (nothing to schedule)."""
    d = valid()
    d["teaching_assignments"] = []
    return d


def no_teaching_slots():
    """EXPECTED: MODEL_INVALID (no slot_type=class)."""
    d = valid()
    for s in d["timeslots"]:
        s["slot_type"] = "activity"
    return d
