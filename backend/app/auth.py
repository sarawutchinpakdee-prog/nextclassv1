"""Backend permission checks.

Roles: admin, viewer, teacher, student.

How a request is identified (first match wins):
  1. Login token  — `Authorization: Bearer <JWT>` from POST /api/auth/login (user accounts, see accounts.py).
  2. API token    — ADMIN_TOKEN / VIEWER_TOKEN (Phase 3 static tokens, still supported for scripts).
  3. Dev mode     — ONLY when no API token is configured, no user account exists yet and ENVIRONMENT is not
                    production: the role comes from the `X-Role` header (default viewer). As soon as the first
                    account is created (python -m app.create_admin) dev headers are ignored and login is required.
  Anything else -> 401.

Who may call what (deny by default):
  * `current_user`     — every existing staff endpoint: admin and viewer only. Teacher/student accounts get 403
                         there, so a new endpoint is never accidentally open to them.
  * `current_account`  — the few endpoints teacher/student accounts may use (their own timetable + export).
  * `current_identity` — /auth/me, change password, logout: also allowed while a password change is pending.
  An account that must change its password gets 403 `password_change_required` everywhere else.
"""
from __future__ import annotations

import hmac
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db

ROLES = ("admin", "viewer")          # roles selectable in dev mode / by static token
ACCOUNT_ROLES = ("admin", "viewer", "teacher", "student")
STAFF_ROLES = ("admin", "viewer")


@dataclass(frozen=True)
class User:
    name: str
    role: str
    mode: str  # account | token | dev
    account_id: int | None = None
    username: str | None = None
    teacher_id: str | None = None
    class_id: str | None = None
    must_change_password: bool = False

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def is_staff(self) -> bool:
        return self.role in STAFF_ROLES


def _clean(name: str | None, fallback: str) -> str:
    n = "".join(ch for ch in (name or "") if ch.isprintable()).strip()[:64]
    return n or fallback


def _unauthorized(msg: str = "กรุณาเข้าสู่ระบบ (ต้องใช้ Authorization: Bearer ...)") -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, msg, headers={"WWW-Authenticate": "Bearer"})


def current_identity(authorization: str | None = Header(None), x_role: str | None = Header(None),
                     x_user: str | None = Header(None), db: Session = Depends(get_db)) -> User:
    from .accounts import account_from_token, has_accounts, looks_like_jwt

    s = get_settings()
    token = authorization[7:].strip() if authorization and authorization.lower().startswith("bearer ") else ""
    if token and looks_like_jwt(token):
        acc = account_from_token(db, token)
        if acc is None:
            raise _unauthorized("การเข้าสู่ระบบหมดอายุหรือถูกยกเลิก กรุณาเข้าสู่ระบบใหม่")
        return User(acc.display_name or acc.username, acc.role, "account", acc.id, acc.username, acc.teacher_id,
                    acc.class_id, bool(acc.must_change_password))
    if s.admin_token or s.viewer_token:
        for role, secret in (("admin", s.admin_token), ("viewer", s.viewer_token)):
            if secret and token and hmac.compare_digest(token.encode(), secret.encode()):
                return User(_clean(x_user, role), role, "token")
        raise _unauthorized("ต้องใช้ API token หรือการเข้าสู่ระบบที่ถูกต้อง (Authorization: Bearer ...)")
    if token or s.is_production or has_accounts(db):
        raise _unauthorized()
    role = (x_role or "viewer").strip().lower()
    if role not in ROLES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"X-Role ต้องเป็น {' หรือ '.join(ROLES)}")
    return User(_clean(x_user, role), role, "dev")


def current_account(user: User = Depends(current_identity)) -> User:
    if user.must_change_password:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "password_change_required",
                                                        "message": "กรุณาเปลี่ยนรหัสผ่านก่อนใช้งาน"})
    return user


def current_user(user: User = Depends(current_account)) -> User:
    """Staff (admin / viewer). Teacher and student accounts only reach endpoints that use `current_account`."""
    if not user.is_staff:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"code": "forbidden_role",
                                                        "message": "บัญชีครู/นักเรียนดูได้เฉพาะตารางของตนเอง"})
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "ต้องเป็น Admin เท่านั้น (Viewer ดูข้อมูลและอ่านคำอธิบายได้อย่างเดียว)")
    return user


# ---------------------------------------------------------------- Phase 4: permission summary
EXPORT_FORMATS = ("csv", "xlsx", "pdf")
ANALYTICS_SECTIONS = ("group", "teacher", "room", "quality")


def permissions(user: User) -> dict:
    """What this user may do. The frontend uses it to show/hide actions; every endpoint still checks on its own."""
    s = get_settings()
    admin = user.is_admin
    return {
        "manage_data": admin, "generate_schedule": admin, "apply_ai": admin, "restore_version": admin,
        "manage_share": admin, "view_audit": admin, "manage_users": admin,
        "export_formats": list(EXPORT_FORMATS) if admin else [f for f in s.viewer_export_list if f in EXPORT_FORMATS],
        "analytics_sections": (list(ANALYTICS_SECTIONS) if admin else
                               [a for a in s.viewer_analytics_list if a in ANALYTICS_SECTIONS] if user.is_staff else []),
    }


def require_export(fmt: str, user: User) -> None:
    if fmt not in permissions(user)["export_formats"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"บทบาท {user.role} ไม่ได้รับอนุญาตให้ Export เป็น {fmt.upper()}")


def require_analytics(section: str, user: User) -> None:
    if section not in permissions(user)["analytics_sections"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"บทบาท {user.role} ไม่ได้รับอนุญาตให้ดู Analytics ส่วน {section}")
