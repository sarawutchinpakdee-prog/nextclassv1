import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .database import init_db
from .proposals import ProposalError
from .routers import accounts, change_requests, dashboard, datasets, imports, manual, phase3, phase4, planning, schedules, students, substitutions, system

settings = get_settings()
logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("next_class")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Phase 5: a production deployment must never fall back to dev-mode (X-Role header) access control.
    if settings.is_production:
        problems = settings.production_problems()
        if problems:
            raise RuntimeError("ENVIRONMENT=production แต่การตั้งค่าไม่ปลอดภัย: " + "; ".join(problems))
    init_db()
    from .create_admin import ensure_initial_admin
    from .database import SessionLocal
    from .scheduling import recover_interrupted

    with SessionLocal() as db:
        recover_interrupted(db)
        ensure_initial_admin(db, settings)
    log.info("Next Class %s started (environment=%s, docs=%s)", settings.app_version, settings.environment,
             settings.docs_enabled)
    yield


app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan,
              docs_url="/docs" if settings.docs_enabled else None,
              redoc_url="/redoc" if settings.docs_enabled else None,
              openapi_url="/openapi.json" if settings.docs_enabled else None,
              description="Phase 1 — Foundation & Data Management · Phase 2 — Scheduling Engine (OR-Tools CP-SAT) · Phase 3 — Challenge-Ready Constraints & AI Copilot · Phase 4 — Timetable, Analytics, History, QR & Export · Phase 5 — Testing & Deployment")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list,
                   allow_origin_regex=settings.cors_origin_regex or None, allow_credentials=False,
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
                   allow_headers=["Authorization", "Content-Type", "X-Role", "X-User"],
                   expose_headers=["Content-Disposition"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith("/api/public/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.exception_handler(ProposalError)
async def proposal_error(request: Request, exc: ProposalError):
    """A ProposalError that a route did not turn into an HTTP error itself (e.g. two versions saved at the same moment)."""
    return JSONResponse(status_code=exc.status, content={"detail": {"code": exc.code, "message": exc.message}})


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    """Phase 5: never leak stack traces, SQL or secrets to clients. The full error goes to the server log."""
    ref = uuid.uuid4().hex[:8]
    log.exception("unhandled error ref=%s %s %s", ref, request.method, request.url.path)
    return JSONResponse(status_code=500,
                        content={"detail": f"เกิดข้อผิดพลาดภายในระบบ (รหัสอ้างอิง {ref}) กรุณาลองใหม่หรือติดต่อผู้ดูแล"})


for r in (system.router, accounts.router, datasets.router, imports.router, dashboard.router, schedules.router, phase3.router, phase4.router,
          planning.router, manual.router, change_requests.router, substitutions.router, students.router):
    app.include_router(r, prefix="/api")


_dist = Path(settings.frontend_dist).resolve() if settings.frontend_dist else None
if _dist and (_dist / "index.html").is_file():
    # Single-service mode: serve the built React app; unknown non-API paths fall back to index.html (SPA routes).
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/") or path == "api":
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        f = (_dist / path).resolve()
        if path and f.is_file() and _dist in f.parents:
            return FileResponse(f)
        return FileResponse(_dist / "index.html", headers={"Cache-Control": "no-cache"})
else:
    @app.get("/", include_in_schema=False)
    def root():
        return {"app": settings.app_name, "health": "/api/health", "docs": "/docs" if settings.docs_enabled else None}
