from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models
from ..config import get_settings
from ..auth import current_user, require_admin
from ..database import get_db
from ..schemas import ImportLogOut, ImportResult, ValidationReport
from ..csv_specs import SPECS
from ..services import CHALLENGE_DIR, SAMPLE_DIR, commit, sample_files_from, load_db_inputs, log_rejected, reset, sample_files, validate_uploads
from ..validator import validate

router = APIRouter(tags=["import & validation"])
_any_role = [Depends(current_user)]
_admin = [Depends(require_admin)]  # Phase 4: changing data is Admin-only
MAX_FILES = 14  # 7 datasets; generous for re-uploads, blocks floods


async def _read(files: list[UploadFile]) -> list[tuple[str, bytes]]:
    limit = get_settings().max_upload_mb * 1024 * 1024
    if len(files) > MAX_FILES:
        raise HTTPException(400, f"อัปโหลดได้ครั้งละไม่เกิน {MAX_FILES} ไฟล์")
    out = []
    for f in files:
        # Phase 5: only the file's base name is kept (no paths) and only .csv / text files are accepted.
        name = (f.filename or "unnamed.csv").replace("\\", "/").rsplit("/", 1)[-1][:100]
        if not name.lower().endswith((".csv", ".txt")):
            raise HTTPException(415, f"'{name}' ไม่ใช่ไฟล์ CSV (.csv)")
        data = await f.read(limit + 1)  # never read more than the limit into memory
        if len(data) > limit:
            raise HTTPException(413, f"{name} ใหญ่เกิน {get_settings().max_upload_mb} MB")
        if b"\x00" in data[:8192]:
            raise HTTPException(415, f"'{name}' ไม่ใช่ไฟล์ข้อความ CSV (พบข้อมูลไบนารี)")
        out.append((name, data))
    if not out:
        raise HTTPException(400, "ไม่มีไฟล์")
    return out


@router.post("/import/validate", response_model=ValidationReport, dependencies=_any_role)
async def validate_files(files: list[UploadFile] = File(...), db: Session = Depends(get_db)):
    """Dry run: validate uploaded CSVs against stored data without saving anything."""
    report, _ = validate_uploads(db, await _read(files))
    return report.to_dict()


@router.post("/import/autofix", dependencies=_any_role)
async def autofix_files(files: list[UploadFile] = File(...), db: Session = Depends(get_db)):
    """Dry run: repair what is clear in the uploaded CSVs (typos, id case, number words, time/day formats, exact
    duplicate rows ...), validate again and return the repaired files with a list of every change. Nothing is saved."""
    from ..autofix import autofix

    return autofix(db, await _read(files))


@router.post("/import/edit", dependencies=_any_role)
async def edit_files(files: list[UploadFile] = File(...), edits: str = Form(...), db: Session = Depends(get_db)):
    """Dry run: apply a person's own fixes to the uploaded CSVs (set a cell / delete a row, by file and line),
    validate again and return the edited files. `edits` is a JSON list. Nothing is saved."""
    import json

    from ..autofix import apply_edits

    try:
        items = json.loads(edits)
        if not isinstance(items, list) or len(items) > 500:
            raise ValueError("edits ต้องเป็นรายการ (ไม่เกิน 500 รายการ)")
        return apply_edits(db, await _read(files), items)
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/import/commit", response_model=ImportResult, dependencies=_admin)
async def import_files(files: list[UploadFile] = File(...), db: Session = Depends(get_db)):
    """Validate and save. Nothing is written if any error is found (all-or-nothing)."""
    report, uploaded = validate_uploads(db, await _read(files))
    return _finish(db, report, uploaded, "upload")


@router.post("/sample/load", response_model=ImportResult, dependencies=_admin)
def load_sample(variant: Literal["default", "challenge"] = "default", db: Session = Depends(get_db)):
    """Replace all data with a bundled sample dataset (`challenge` = the Phase 3 Challenge-Ready dataset)."""
    report, uploaded = validate_uploads(db, sample_files_from(CHALLENGE_DIR) if variant == "challenge" else sample_files())
    return _finish(db, report, uploaded, "sample")


@router.get("/sample/files/{variant}/{key}")
def sample_file(variant: Literal["clean", "with_errors"], key: str):
    """Download a bundled sample CSV (clean, or the deliberately broken demo copy)."""
    spec = SPECS.get(key)
    if spec is None:
        raise HTTPException(404, f"Unknown dataset '{key}'")
    path = SAMPLE_DIR / ("with_errors" if variant == "with_errors" else "") / spec.filename
    return FileResponse(path, media_type="text/csv; charset=utf-8", filename=spec.filename)


@router.delete("/data", dependencies=_admin)
def clear_data(db: Session = Depends(get_db)):
    reset(db)
    return {"cleared": True}


@router.get("/validation", response_model=ValidationReport, dependencies=_any_role)
def validate_stored(db: Session = Depends(get_db)):
    """Run the Smart Data Validator on the data currently in the database."""
    return validate(load_db_inputs(db)).to_dict()


@router.get("/import/history", response_model=list[ImportLogOut], dependencies=_any_role)
def history(limit: int = 20, db: Session = Depends(get_db)):
    return db.scalars(select(models.ImportLog).order_by(models.ImportLog.id.desc()).limit(limit)).all()


def _finish(db: Session, report, uploaded: list[str], source: str) -> dict:
    data = report.to_dict()
    if report.error_count > 0 or not uploaded:
        log_rejected(db, report, source, uploaded)
        msg = "ไม่ได้บันทึกข้อมูล" if uploaded else "ไม่พบไฟล์ที่รู้จัก"
        return {"committed": False, "rows_imported": 0, "datasets": uploaded,
                "message": f"{msg}: พบข้อผิดพลาด {report.error_count} รายการ กรุณาแก้ไขแล้วลองใหม่", "report": data}
    n = commit(db, report, source, uploaded)
    return {"committed": True, "rows_imported": n, "datasets": uploaded,
            "message": f"นำเข้าสำเร็จ {n} แถว จาก {len(uploaded)} ไฟล์", "report": data}
