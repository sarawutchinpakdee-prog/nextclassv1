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
from ..file_convert import EXCEL_EXT, JSON_EXT, ConvertError, to_csv_files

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
        # Phase 5: only the file's base name is kept (no paths). CSV/text files are used as they are;
        # Excel (.xlsx) and JSON files are converted to CSV first (one CSV per sheet / per list).
        name = (f.filename or "unnamed.csv").replace("\\", "/").rsplit("/", 1)[-1][:100]
        low = name.lower()
        if not low.endswith((".csv", ".txt") + EXCEL_EXT + JSON_EXT):
            raise HTTPException(415, f"'{name}' ไม่รองรับ — ใช้ไฟล์ CSV, Excel (.xlsx) หรือ JSON")
        data = await f.read(limit + 1)  # never read more than the limit into memory
        if len(data) > limit:
            raise HTTPException(413, f"{name} ใหญ่เกิน {get_settings().max_upload_mb} MB")
        if low.endswith(EXCEL_EXT + JSON_EXT):
            try:
                out.extend(to_csv_files(name, data))
            except ConvertError as exc:
                raise HTTPException(415, str(exc)) from None
            continue
        if b"\x00" in data[:8192]:
            raise HTTPException(415, f"'{name}' ไม่ใช่ไฟล์ข้อความ CSV (พบข้อมูลไบนารี)")
        out.append((name, data))
    if not out:
        raise HTTPException(400, "ไม่มีไฟล์")
    return out


@router.post("/import/convert", dependencies=_any_role)
async def convert_files(files: list[UploadFile] = File(...)) -> dict:
    """Excel (.xlsx) / JSON -> CSV files (filename + text), so the page can show and check them like any CSV.
    Nothing is validated or saved here."""
    out = await _read(files)
    return {"files": [{"filename": n, "content": d.decode("utf-8", errors="replace")} for n, d in out]}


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


SampleVariant = Literal["clean", "with_errors", "small", "medium", "large"]
SIZE_DIRS = {"small", "medium", "large"}


def _sample_path(variant: str, filename: str):
    if variant in SIZE_DIRS:
        return SAMPLE_DIR / "sizes" / variant / filename
    return SAMPLE_DIR / ("with_errors" if variant == "with_errors" else "") / filename


@router.get("/sample/files/{variant}/{key}")
def sample_file(variant: SampleVariant, key: str):
    """Download a bundled sample CSV: clean, the deliberately broken demo copy, or the small/medium/large sets."""
    spec = SPECS.get(key)
    if spec is None:
        raise HTTPException(404, f"Unknown dataset '{key}'")
    path = _sample_path(variant, spec.filename)
    if not path.is_file():
        raise HTTPException(404, f"ไม่มีไฟล์ {spec.filename} ในชุดตัวอย่าง {variant}")
    return FileResponse(path, media_type="text/csv; charset=utf-8", filename=spec.filename)


@router.get("/sample/workbook/{variant}")
def sample_workbook(variant: Literal["template", "clean", "small", "medium", "large"]):
    """One Excel file with a sheet per dataset. `template` = headers + one example row, ready to fill in."""
    import csv as _csv
    import io

    from fastapi.responses import Response
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    from ..csv_specs import IMPORT_ORDER

    wb = Workbook()
    wb.remove(wb.active)
    for key in IMPORT_ORDER:
        spec = SPECS[key]
        ws = wb.create_sheet(key)
        if variant == "template":
            rows = [list(spec.column_names), [c.example or "" for c in spec.columns]]
        else:
            text = _sample_path(variant, spec.filename).read_text(encoding="utf-8-sig")
            rows = list(_csv.reader(io.StringIO(text)))
        for r in rows:
            ws.append(r)
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="2F6FDB")
        for i, col in enumerate(spec.columns, 1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = max(12, len(col.name) + 4)
    buf = io.BytesIO()
    wb.save(buf)
    name = "nextclass_template.xlsx" if variant == "template" else f"nextclass_sample_{variant}.xlsx"
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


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
