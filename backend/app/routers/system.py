import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from ..config import get_settings
from ..database import SessionLocal, engine
from ..schemas import HealthOut

router = APIRouter(tags=["system"])
log = logging.getLogger("next_class.health")


@router.get("/health", response_model=HealthOut, responses={503: {"description": "database unreachable"}})
def health():
    """Liveness + database check (used by hosting health checks). Returns 503 when the database is down."""
    s = get_settings()
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception:  # never leak connection strings
        log.exception("health check: database unreachable")
        return JSONResponse(status_code=503, content={"status": "error", "app": s.app_name, "version": s.app_version,
                                                      "database": engine.dialect.name, "detail": "เชื่อมต่อฐานข้อมูลไม่ได้"})
    return HealthOut(status="ok", app=s.app_name, version=s.app_version, database=engine.dialect.name)
