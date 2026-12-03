"""Specifications of the 7 CSV datasets that Next Class imports.

ASSUMPTION (Phase 1): the competition brief did not list the 7 files, so this
module defines a sensible academic set. Change a spec here and the validator,
importer, templates and API all follow.
"""
import re
from dataclasses import dataclass, field
from typing import Literal

ColType = Literal["str", "int", "day", "time", "enum", "email"]

DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
DAY_ALIASES: dict[str, str] = {
    **{d: d for d in DAYS},
    "MONDAY": "MON", "TUESDAY": "TUE", "WEDNESDAY": "WED", "THURSDAY": "THU",
    "FRIDAY": "FRI", "SATURDAY": "SAT", "SUNDAY": "SUN",
    "TUES": "TUE", "WEDS": "WED", "THUR": "THU", "THURS": "THU",
    "จันทร์": "MON", "อังคาร": "TUE", "พุธ": "WED", "พฤหัสบดี": "THU", "พฤหัส": "THU",
    "ศุกร์": "FRI", "เสาร์": "SAT", "อาทิตย์": "SUN",
    "จ": "MON", "อ": "TUE", "พ": "WED", "พฤ": "THU", "ศ": "FRI", "ส": "SAT", "อา": "SUN",
    "จ.": "MON", "อ.": "TUE", "พ.": "WED", "พฤ.": "THU", "ศ.": "FRI", "ส.": "SAT", "อา.": "SUN",
}
ROOM_TYPES = ["general", "science_lab", "computer_lab", "music", "art", "gym", "library"]
SLOT_TYPES = ["class", "break", "lunch", "activity"]
CONSTRAINT_TYPES = [
    "unavailable",         # target cannot be scheduled at day/period
    "preferred",           # target prefers day/period (soft)
    "max_periods_per_day", # value = max periods per day
    "no_consecutive",      # subject should not be scheduled back to back
    "fixed_slot",          # target must be at day/period
]
TARGET_TYPES = ["teacher", "class", "room", "subject"]
PRIORITIES = ["hard", "soft"]


@dataclass(frozen=True)
class Column:
    name: str
    type: ColType = "str"
    required: bool = True
    description: str = ""
    enum: tuple[str, ...] = ()
    min: int | None = None
    max: int | None = None
    fk: tuple[str, str] | None = None  # (dataset, column)
    example: str = ""


@dataclass(frozen=True)
class DatasetSpec:
    key: str
    filename: str
    title: str
    title_th: str
    description: str
    primary_key: str
    columns: tuple[Column, ...]
    unique_together: tuple[tuple[str, ...], ...] = field(default_factory=tuple)

    @property
    def column_names(self) -> list[str]:
        return [c.name for c in self.columns]

    def column(self, name: str) -> Column | None:
        return next((c for c in self.columns if c.name == name), None)


SPECS: dict[str, DatasetSpec] = {}


def _add(spec: DatasetSpec) -> None:
    SPECS[spec.key] = spec


_add(DatasetSpec(
    key="teachers", filename="teachers.csv", title="Teachers", title_th="ครูผู้สอน",
    description="รายชื่อครู กลุ่มสาระ และภาระสอนสูงสุดต่อสัปดาห์",
    primary_key="teacher_id",
    columns=(
        Column("teacher_id", description="รหัสครู (ไม่ซ้ำ)", example="T001"),
        Column("name", description="ชื่อ-นามสกุล", example="ครูสมชาย ใจดี"),
        Column("department", description="กลุ่มสาระ", example="คณิตศาสตร์"),
        Column("max_periods_per_week", "int", min=1, max=80, description="คาบสอนสูงสุด/สัปดาห์", example="20"),
        Column("email", "email", required=False, description="อีเมล", example="somchai@school.ac.th"),
    ),
))
_add(DatasetSpec(
    key="subjects", filename="subjects.csv", title="Subjects", title_th="รายวิชา",
    description="รายวิชา จำนวนคาบต่อสัปดาห์ และประเภทห้องที่ต้องใช้",
    primary_key="subject_id",
    columns=(
        Column("subject_id", description="รหัสวิชา", example="M21101"),
        Column("name", description="ชื่อวิชา", example="คณิตศาสตร์พื้นฐาน 1"),
        Column("department", description="กลุ่มสาระ", example="คณิตศาสตร์"),
        Column("periods_per_week", "int", min=1, max=20, description="คาบ/สัปดาห์ (ค่าเริ่มต้น)", example="3"),
        Column("room_type", "enum", enum=tuple(ROOM_TYPES), description="ประเภทห้องที่ต้องใช้", example="general"),
        Column("credits", required=False, description="หน่วยกิต", example="1.5"),
    ),
))
_add(DatasetSpec(
    key="rooms", filename="rooms.csv", title="Rooms", title_th="ห้องเรียน",
    description="ห้องเรียน ห้องปฏิบัติการ และความจุ",
    primary_key="room_id",
    columns=(
        Column("room_id", description="รหัสห้อง", example="R101"),
        Column("name", description="ชื่อห้อง", example="ห้อง 101"),
        Column("room_type", "enum", enum=tuple(ROOM_TYPES), description="ประเภทห้อง", example="general"),
        Column("capacity", "int", min=1, max=500, description="ความจุ (คน)", example="40"),
        Column("building", required=False, description="อาคาร", example="อาคาร 1"),
    ),
))
_add(DatasetSpec(
    key="classes", filename="classes.csv", title="Classes", title_th="ห้องเรียน/กลุ่มผู้เรียน",
    description="กลุ่มผู้เรียน (เช่น ม.1/1) จำนวนนักเรียน และครูประจำชั้น",
    primary_key="class_id",
    columns=(
        Column("class_id", description="รหัสกลุ่มผู้เรียน", example="M1-1"),
        Column("name", description="ชื่อห้อง", example="ม.1/1"),
        Column("grade_level", description="ระดับชั้น", example="ม.1"),
        Column("student_count", "int", min=1, max=500, description="จำนวนนักเรียน", example="38"),
        Column("homeroom_teacher_id", required=False, fk=("teachers", "teacher_id"), description="ครูประจำชั้น", example="T001"),
    ),
))
_add(DatasetSpec(
    key="timeslots", filename="timeslots.csv", title="Time Slots", title_th="คาบเวลา",
    description="วันและคาบเวลาที่ใช้จัดตาราง รวมถึงพักและกิจกรรม",
    primary_key="slot_id",
    unique_together=(("day", "period"),),
    columns=(
        Column("slot_id", description="รหัสคาบ", example="MON-1"),
        Column("day", "day", description="วัน (MON-SUN หรือ จันทร์-อาทิตย์)", example="MON"),
        Column("period", "int", min=1, max=20, description="คาบที่", example="1"),
        Column("start_time", "time", description="เวลาเริ่ม (HH:MM)", example="08:30"),
        Column("end_time", "time", description="เวลาสิ้นสุด (HH:MM)", example="09:20"),
        Column("slot_type", "enum", required=False, enum=tuple(SLOT_TYPES), description="ประเภทคาบ", example="class"),
    ),
))
_add(DatasetSpec(
    key="teaching_assignments", filename="teaching_assignments.csv",
    title="Teaching Assignments", title_th="การมอบหมายการสอน",
    description="ครูคนไหนสอนวิชาอะไรให้ห้องไหน กี่คาบต่อสัปดาห์",
    primary_key="assignment_id",
    unique_together=(("subject_id", "class_id"),),
    columns=(
        Column("assignment_id", description="รหัสการมอบหมาย", example="A001"),
        Column("teacher_id", fk=("teachers", "teacher_id"), description="รหัสครู", example="T001"),
        Column("subject_id", fk=("subjects", "subject_id"), description="รหัสวิชา", example="M21101"),
        Column("class_id", fk=("classes", "class_id"), description="รหัสกลุ่มผู้เรียน", example="M1-1"),
        Column("periods_per_week", "int", min=1, max=20, description="คาบ/สัปดาห์", example="3"),
        Column("alt_teacher_ids", required=False,
               description="ครูคนอื่นที่สอนวิชานี้ได้ คั่นด้วย | (ว่างได้) — ระบบจะเลือกครูให้เองพร้อมกับจัดเวลา", example=""),
        Column("practice_periods", "int", required=False, min=0, max=20,
               description="จำนวนคาบปฏิบัติในคาบ/สัปดาห์ (ที่เหลือเป็นทฤษฎี) — คาบปฏิบัติได้ห้องปฏิบัติและจัดเป็นช่วงต่อเนื่อง", example=""),
        Column("joint_key", required=False,
               description="รหัสเรียนรวม — การมอบหมายของหลายกลุ่มที่ใช้รหัสเดียวกัน (วิชา/ครู/คาบเท่ากัน) จะเรียนพร้อมกันในห้องเดียว (ว่างได้)", example=""),
    ),
))
_add(DatasetSpec(
    key="constraints", filename="constraints.csv", title="Constraints", title_th="เงื่อนไขการจัดตาราง",
    description="เงื่อนไขบังคับ/ความต้องการ เช่น ครูไม่ว่างคาบใด (ใช้ใน Phase ถัดไป)",
    primary_key="constraint_id",
    columns=(
        Column("constraint_id", description="รหัสเงื่อนไข", example="C001"),
        Column("constraint_type", "enum", enum=tuple(CONSTRAINT_TYPES), description="ชนิดเงื่อนไข", example="unavailable"),
        Column("target_type", "enum", enum=tuple(TARGET_TYPES), description="ใช้กับ", example="teacher"),
        Column("target_id", description="รหัสเป้าหมาย", example="T001"),
        Column("day", "day", required=False, description="วัน", example="MON"),
        Column("period", "int", required=False, min=1, max=20, description="คาบ", example="1"),
        Column("value", required=False, description="ค่าเพิ่มเติม (เช่น จำนวนคาบสูงสุด)", example=""),
        Column("priority", "enum", required=False, enum=tuple(PRIORITIES), description="hard / soft", example="hard"),
        Column("note", required=False, description="หมายเหตุ", example="ประชุมกลุ่มสาระ"),
    ),
))

# Import order respects foreign keys.
IMPORT_ORDER = ["teachers", "subjects", "rooms", "classes", "timeslots", "teaching_assignments", "constraints"]
TARGET_DATASET = {"teacher": "teachers", "class": "classes", "room": "rooms", "subject": "subjects"}


# Phase 5: flexible file recognition. Order matters: more specific datasets first
# ("teaching_assignments" before "teachers", "classroom" -> rooms before "class" -> classes).
_NAME_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("teaching_assignments", ("teaching_assignment", "assignment", "assign", "workload", "มอบหมาย", "การสอน", "ภาระสอน")),
    ("constraints", ("constraint", "rule", "restriction", "เงื่อนไข", "ข้อจำกัด", "ข้อกำหนด")),
    ("timeslots", ("timeslot", "time_slot", "slot", "period", "schedule_time", "คาบ", "ช่วงเวลา", "เวลาเรียน")),
    ("subjects", ("subject", "course", "วิชา")),
    ("rooms", ("classroom", "room", "ห้องเรียน_สถานที่", "ห้อง")),
    ("classes", ("class", "group", "section", "กลุ่มเรียน", "กลุ่ม", "ชั้นเรียน", "ชั้น", "นักเรียน")),
    ("teachers", ("teacher", "instructor", "staff", "lecturer", "ครู", "อาจารย์", "ผู้สอน")),
]
_NOISE = re.compile(r"(?:^|_)(?:v\d+|ver\d*|version\d*|final|copy|new|old|data|dataset|export|import|list|ข้อมูล|ไฟล์|สำเนา|\d+)(?=_|$)")


def _stem(filename: str) -> str:
    base = filename.replace("\\", "/").rsplit("/", 1)[-1].lower().strip()
    stem = re.sub(r"\.(csv|txt)$", "", base)
    stem = re.sub(r"[\s\-.()\[\]]+", "_", stem).strip("_")
    return _NOISE.sub("", stem).strip("_")


def dataset_for_filename(filename: str) -> str | None:
    """Exact name, alias, or keyword in the name (English/Thai, any case, prefixes, suffixes, versions):
    teachers.csv, Teachers_v2.csv, 2025-ครู.csv, รายชื่อครู (1).csv -> teachers."""
    stem = _stem(filename)
    if stem in SPECS:
        return stem
    for key, words in _NAME_KEYWORDS:
        if any(w in stem for w in words):
            return key
    return None


def dataset_for_headers(headers: list[str]) -> str | None:
    """Guess the dataset from the header row: the spec whose columns match best (primary key counts double)."""
    hs = {re.sub(r"[\s\-]+", "_", h.strip().strip("﻿").lower()) for h in headers if h and h.strip()}
    best, score, tie = None, 0.0, False
    for key, spec in SPECS.items():
        cols = set(spec.column_names)
        hit = len(cols & hs) + (1 if spec.primary_key in hs else 0)
        sc = hit / (len(cols) + 1)
        if sc > score:
            best, score, tie = key, sc, False
        elif sc == score and sc > 0:
            tie = True
    return best if best and not tie and score >= 0.5 else None


_SCHEDULE_COLS = ({"period", "คาบ", "timeslot_id", "slot_id", "time_slot"}, {"subject_id", "subject", "วิชา"},
                  {"teacher_id", "teacher", "ครู"}, {"room_id", "room", "ห้อง"})


def looks_like_schedule(headers: list[str]) -> bool:
    """Phase 5: a finished timetable (one row per lesson: group/day/period/subject/teacher/room) is an OUTPUT,
    not one of the 7 input files — recognise it so the user gets a clear explanation."""
    hs = {re.sub(r"[\s\-]+", "_", h.strip().strip("﻿").lower()) for h in headers if h and h.strip()}
    return all(hs & group for group in _SCHEDULE_COLS) and bool(hs & {"group_id", "class_id", "group", "class", "กลุ่ม"})


def looks_like_registration(headers: list[str]) -> bool:
    """Phase 5: a registration list (which subjects each group takes: group_id, subject_id) — only part of
    teaching_assignments (the teacher and periods per week are missing)."""
    hs = {re.sub(r"[\s\-]+", "_", h.strip().strip("\ufeff").lower()) for h in headers if h and h.strip()}
    return bool(hs & {"group_id", "class_id"}) and "subject_id" in hs and "teacher_id" not in hs and len(hs) <= 3


def header_row(data: bytes) -> list[str]:
    head = data[:4096]
    for enc in ("utf-8-sig", "cp874"):
        try:
            first = head.decode(enc).splitlines()[0] if head.strip() else ""
        except UnicodeDecodeError:
            continue
        for sep in (",", ";", "	", "|"):
            if sep in first:
                return first.split(sep)
        return [first] if first else []
    return []


def detect_dataset(filename: str, data: bytes | None = None) -> str | None:
    """The header row decides when it clearly matches one dataset (headers are more reliable than names,
    e.g. "ห้องเรียน.csv" can mean rooms or class groups); otherwise the file name."""
    if data:
        head = data[:4096]
        first = ""
        for enc in ("utf-8-sig", "cp874"):
            try:
                first = head.decode(enc).splitlines()[0] if head.strip() else ""
                break
            except UnicodeDecodeError:
                continue
        for sep in (",", ";", "	", "|"):
            if sep in first:
                key = dataset_for_headers(first.split(sep))
                if key:
                    return key
                break
    return dataset_for_filename(filename)
