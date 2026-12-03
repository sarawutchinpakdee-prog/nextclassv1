"""Individual students API (optional data): import, list, per-student timetable and clash check."""
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from .. import students as st
from ..auth import User, current_user, require_admin
from ..database import get_db
from ..proposals import audit
from .imports import _read

router = APIRouter(prefix="/students", tags=["students"], dependencies=[Depends(current_user)])


@router.post("/check")
async def check(files: list[UploadFile] = File(...), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Preview: validate students.csv / enrollments.csv (or .xlsx/.json) without saving."""
    return st.public(st.check(db, await _read(files)))


@router.post("/import", dependencies=[Depends(require_admin)])
async def import_students(files: list[UploadFile] = File(...), db: Session = Depends(get_db),
                          user: User = Depends(current_user)) -> dict[str, Any]:
    checked = st.check(db, await _read(files))
    if not checked["ok"]:
        return {**st.public(checked), "committed": False, "message": "ยังไม่บันทึก — แก้ข้อผิดพลาดก่อน"}
    st.commit(db, checked)
    audit(db, user, "students.import", details={"students": checked["students"], "enrollments": checked["enrollments"]})
    return {**st.public(checked), "committed": True,
            "message": f"บันทึกนักเรียน {checked['students']} คน · ลงทะเบียนเพิ่ม {checked['enrollments']} รายการ"}


@router.get("")
def list_students(q: str = Query("", max_length=100), db: Session = Depends(get_db)) -> dict[str, Any]:
    return st.overview(db, q)


@router.get("/sample/{size}/{kind}")
def sample(size: str, kind: str) -> Response:
    """Bundled example students.csv / enrollments.csv for the small / medium / large sample sets."""
    from ..services import SAMPLE_DIR
    if size not in ("small", "medium", "large") or kind not in ("students", "enrollments"):
        raise HTTPException(404, "ไม่มีไฟล์ตัวอย่างนี้")
    return Response((SAMPLE_DIR / "sizes" / size / "students" / f"{kind}.csv").read_bytes(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{kind}.csv"'})


@router.get("/{student_id}/timetable")
def timetable(student_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    data = st.student_timetable(db, student_id)
    if data is None:
        raise HTTPException(404, f"ไม่พบนักเรียน {student_id}")
    return data


@router.get("/{student_id}/timetable.csv")
def timetable_csv(student_id: str, db: Session = Depends(get_db)) -> Response:
    data = st.student_timetable(db, student_id)
    if data is None:
        raise HTTPException(404, f"ไม่พบนักเรียน {student_id}")
    return Response(st.timetable_csv(data), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="timetable_{student_id}.csv"'})

