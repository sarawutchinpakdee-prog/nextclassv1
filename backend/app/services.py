"""Import pipeline: parse uploaded CSVs, merge with stored data, validate, commit."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import models
from .csv_specs import IMPORT_ORDER, SPECS, dataset_for_headers, detect_dataset, header_row, looks_like_registration, looks_like_schedule
from .validator import DatasetInput, DatasetResult, Report, parse_csv, validate

MODEL_MAP: dict[str, type] = {
    "teachers": models.Teacher,
    "subjects": models.Subject,
    "rooms": models.Room,
    "classes": models.ClassGroup,
    "timeslots": models.TimeSlot,
    "teaching_assignments": models.TeachingAssignment,
    "constraints": models.Constraint,
}
SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def row_to_dict(key: str, obj: Any) -> dict[str, Any]:
    return {c: getattr(obj, c) for c in SPECS[key].column_names}


def load_db_inputs(db: Session) -> dict[str, DatasetInput]:
    out: dict[str, DatasetInput] = {}
    for key in IMPORT_ORDER:
        model = MODEL_MAP[key]
        objs = db.scalars(select(model)).all()
        rows = [{k: "" if v is None else str(v) for k, v in row_to_dict(key, o).items()} for o in objs]
        out[key] = DatasetInput(key=key, rows=rows, headers=SPECS[key].column_names, source="database",
                                line_numbers=list(range(2, len(rows) + 2)))
    return out


def counts(db: Session) -> dict[str, int]:
    return {k: db.scalar(select(func.count()).select_from(MODEL_MAP[k])) or 0 for k in IMPORT_ORDER}


def validate_uploads(db: Session, files: list[tuple[str, bytes]]) -> tuple[Report, list[str]]:
    """Validate uploaded files merged on top of the data already stored."""
    report = Report()
    inputs = load_db_inputs(db)
    uploaded: list[str] = []
    from .dataset_adapter import adapt  # Phase 5: competition-style dataset (teach/register/...) -> 7 files
    adapted = adapt(files)
    if adapted is not None:
        files = adapted.files
    for filename, data in files:
        key = detect_dataset(filename, data)
        hdr = header_row(data)
        if looks_like_schedule(hdr) and dataset_for_headers(hdr) is None:
            report.add("warning", "schedule_file", "files",
                       f"'{filename}' เป็นตารางสอนที่จัดเสร็จแล้ว (1 แถว = 1 คาบ: กลุ่ม/วัน/คาบ/วิชา/ครู/ห้อง) ไม่ใช่ข้อมูลนำเข้า 7 ชุด — ข้ามไฟล์นี้",
                       suggestion="ระบบรับข้อมูลต้นทาง (ครู วิชา ห้อง กลุ่มเรียน คาบเวลา การมอบหมายการสอน เงื่อนไข) แล้วจัดตารางเอง — ตารางที่จัดแล้วดู/ส่งออกได้ที่หน้าตารางเรียน")
            continue
        if key is None and looks_like_registration(hdr):
            report.add("warning", "registration_file", "files",
                       f"'{filename}' เป็นรายการลงทะเบียน (กลุ่มเรียน–วิชา) ซึ่งเป็นเพียงส่วนหนึ่งของ teaching_assignments.csv",
                       suggestion="เพิ่มคอลัมน์ assignment_id, teacher_id (ครูผู้สอน) และ periods_per_week (คาบ/สัปดาห์) แล้วนำเข้าเป็นการมอบหมายการสอน")
            continue
        if key is None:
            report.add("error", "unknown_file", "files", f"ไม่รู้จักไฟล์ '{filename}'",
                       suggestion="ระบุประเภทไม่ได้จากชื่อไฟล์หรือหัวคอลัมน์ — ใส่หัวคอลัมน์ตาม Template หรือใส่คำในชื่อไฟล์ เช่น "
                       + ", ".join(s.filename for s in SPECS.values()))
            continue
        if key in uploaded:
            report.add("error", "duplicate_file", key, f"อัปโหลด {SPECS[key].filename} ซ้ำมากกว่า 1 ไฟล์")
            continue
        uploaded.append(key)
        report.datasets[key] = DatasetResult(key, "upload", filename)
        parsed = parse_csv(key, data, filename, report)
        inputs[key] = parsed or DatasetInput(key=key, rows=[], headers=[], source="upload", filename=filename)
    validate(inputs, report)
    if adapted is not None:
        for n in adapted.notes:
            report.add(n.severity, n.code, "files", n.message, suggestion=n.suggestion)
    return report, uploaded


def commit(db: Session, report: Report, source: str, uploaded: list[str]) -> int:
    """Replace stored data with the validated, merged dataset (atomic)."""
    rows_written = 0
    try:
        for key in reversed(IMPORT_ORDER):
            db.execute(delete(MODEL_MAP[key]))
        for key in IMPORT_ORDER:
            res = report.datasets.get(key)
            if res is None:
                continue
            model = MODEL_MAP[key]
            for r in res.clean_rows:
                data = {c: r.get(c) for c in SPECS[key].column_names}
                if key == "timeslots" and not data.get("slot_type"):
                    data["slot_type"] = "class"
                if key == "constraints" and not data.get("priority"):
                    data["priority"] = "hard"
                db.add(model(**data))
                if key in uploaded:
                    rows_written += 1
            db.flush()
        db.add(models.ImportLog(source=source, datasets=",".join(uploaded), rows_imported=rows_written,
                                errors=report.error_count, warnings=report.warning_count, status="success"))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return rows_written


def log_rejected(db: Session, report: Report, source: str, uploaded: list[str]) -> None:
    db.add(models.ImportLog(source=source, datasets=",".join(uploaded), rows_imported=0,
                            errors=report.error_count, warnings=report.warning_count, status="rejected"))
    db.commit()


def sample_files() -> list[tuple[str, bytes]]:
    return [(SPECS[k].filename, (SAMPLE_DIR / SPECS[k].filename).read_bytes()) for k in IMPORT_ORDER]


def reset(db: Session) -> None:
    from . import models  # students depend on the groups being cleared
    db.execute(delete(models.StudentEnrollment))
    db.execute(delete(models.Student))
    for key in reversed(IMPORT_ORDER):
        db.execute(delete(MODEL_MAP[key]))
    db.commit()


# ---------------------------------------------------------------- Phase 3
CHALLENGE_DIR = SAMPLE_DIR / "challenge"


def records_from_folder(folder: Path) -> dict[str, list[dict[str, Any]]]:
    """Typed dataset rows from a CSV folder, cleaned by the Phase 1 validator (no database involved)."""
    import csv

    inputs: dict[str, DatasetInput] = {}
    for k, spec in SPECS.items():
        path = folder / spec.filename
        with path.open(encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
            headers = list(reader.fieldnames or [])
        inputs[k] = DatasetInput(k, rows, headers, "upload", spec.filename, list(range(2, len(rows) + 2)))
    rep = validate(inputs)
    if rep.error_count:
        raise ValueError(f"{folder} มีข้อผิดพลาด {rep.error_count} รายการ")
    return {k: [{c: r.get(c) for c in SPECS[k].column_names} for r in d.clean_rows] for k, d in rep.datasets.items()}


def sample_files_from(folder: Path) -> list[tuple[str, bytes]]:
    return [(spec.filename, (folder / spec.filename).read_bytes()) for spec in SPECS.values() if (folder / spec.filename).exists()]
