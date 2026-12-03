"""Login, logout, change password, and Admin user management.

  POST /api/auth/login             open (rate limited, accounts lock after repeated wrong passwords)
  POST /api/auth/logout            any signed-in account: every login token of this account stops working
  POST /api/auth/change-password   any signed-in account (also while a password change is required)
  GET/POST/PATCH /api/users...     Admin only. Accounts are never deleted, only deactivated.
"""
from __future__ import annotations

import re
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models
from ..accounts import (ROLE_TH, USERNAME_RE, LoginError, PasswordError, authenticate, aware, check_password_policy,
                        generate_password, has_accounts, hash_password, issue_token, normalize_username, now,
                        register_limiter, set_password, verify_password)
from ..auth import User, current_identity, permissions, require_admin
from ..database import get_db
from ..proposals import audit

router = APIRouter(tags=["accounts"])


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _scope_name(db: Session, acc_or_user) -> dict[str, Any] | None:
    if acc_or_user.role == "teacher":
        t = db.get(models.Teacher, acc_or_user.teacher_id) if acc_or_user.teacher_id else None
        return {"type": "teacher", "id": acc_or_user.teacher_id, "name": t.name if t else None, "found": t is not None}
    if acc_or_user.role == "student":
        c = db.get(models.ClassGroup, acc_or_user.class_id) if acc_or_user.class_id else None
        return {"type": "group", "id": acc_or_user.class_id, "name": c.name if c else None, "found": c is not None}
    return None


def me_dict(user: User, db: Session) -> dict[str, Any]:
    staff_admin = user.is_admin
    return {"user": user.name, "username": user.username, "role": user.role, "role_th": ROLE_TH.get(user.role, user.role),
            "mode": user.mode, "account_id": user.account_id, "must_change_password": user.must_change_password,
            "scope": _scope_name(db, user),
            "permissions": {"use_copilot": staff_admin, "ask_questions": user.is_staff, "create_constraints": staff_admin,
                            "reschedule": staff_admin, "preview": staff_admin, "apply": staff_admin, "undo": staff_admin,
                            "read_explanations": user.is_staff, **permissions(user)}}


# ------------------------------------------------------------------------------------------- login / logout
class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    username: str = Field("", max_length=64)
    password: str = Field("", max_length=256)
    # Which tab the login page used. Optional (scripts may omit it). "admin" covers staff accounts (admin + viewer).
    login_as: Literal["admin", "teacher", "student"] | None = None


LOGIN_AS_ROLES = {"admin": ("admin", "viewer"), "teacher": ("teacher",), "student": ("student",)}
LOGIN_AS_TH = {"admin": "ผู้ดูแลระบบ", "teacher": "ครู", "student": "นักเรียน", "viewer": "ผู้ดูแลระบบ"}


@router.post("/auth/login")
def login(request: Request, req: LoginRequest | None = Body(None), db: Session = Depends(get_db)):
    """Username + password -> login token (JWT). Always the same error for unknown user / wrong password."""
    if req is None or not req.username or not req.password:
        return JSONResponse(status_code=401, content={"detail": {"code": "bad_credentials", "message": "กรุณากรอกชื่อผู้ใช้และรหัสผ่าน"}},
                            headers={"WWW-Authenticate": "Bearer"})
    ip = _client_ip(request)
    try:
        acc = authenticate(db, req.username, req.password, ip)
    except LoginError as e:
        uname = normalize_username(req.username)[:64]
        if e.code != "too_many_attempts":  # blocked attempts are not logged (bounded audit log)
            audit(db, User(uname or "?", "-", "account"), "auth.login", entity_type="user_account", outcome="failed",
                  details={"username": uname, "reason": e.code, "ip": ip})
        headers = {"Retry-After": str(e.retry_after)} if e.retry_after else None
        return JSONResponse(status_code=e.status, content={"detail": {"code": e.code, "message": e.message}}, headers=headers)
    if req.login_as and acc.role not in LOGIN_AS_ROLES[req.login_as]:
        # Right password, wrong tab: no token is issued; say which tab this account belongs to.
        msg = (f"บัญชีนี้ไม่ใช่บัญชี{LOGIN_AS_TH[req.login_as]} "
               f"กรุณาเลือก \"{LOGIN_AS_TH.get(acc.role, acc.role)}\" ด้านบนแล้วเข้าสู่ระบบอีกครั้ง")
        return JSONResponse(status_code=403, content={"detail": {"code": "wrong_role", "message": msg,
                                                                 "role": "admin" if acc.role == "viewer" else acc.role}})
    token, exp = issue_token(acc)
    user = User(acc.display_name, acc.role, "account", acc.id, acc.username, acc.teacher_id, acc.class_id,
                bool(acc.must_change_password))
    audit(db, user, "auth.login", entity_type="user_account", entity_id=acc.id, details={"ip": ip})
    return {"access_token": token, "token_type": "bearer", "expires_at": exp, "me": me_dict(user, db)}


# ------------------------------------------------------------------------------------------- first Admin (web setup)
class SetupRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    username: str = Field(..., max_length=64)
    display_name: str = Field("", max_length=200)
    password: str = Field(..., max_length=256)


def _setup_allowed() -> bool:
    """Web setup is for a fresh local install only. Production creates its first Admin with `python -m app.create_admin`
    (an open setup page on a public server could be taken by whoever finds it first)."""
    from ..config import get_settings
    return not get_settings().is_production


@router.get("/auth/setup")
def setup_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Open: tells the login screen whether the first Admin still has to be created."""
    needs = not has_accounts(db)
    return {"needs_setup": needs, "allowed": needs and _setup_allowed()}


@router.post("/auth/setup", status_code=201)
def setup_first_admin(request: Request, req: SetupRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Create the very first Admin account from the web page and sign it in. Works only while no account exists."""
    if not _setup_allowed():
        raise _err(403, "setup_disabled", "บนเซิร์ฟเวอร์จริงให้สร้าง Admin คนแรกด้วยคำสั่ง python -m app.create_admin")
    if has_accounts(db):
        raise _err(409, "already_setup", "ระบบมีบัญชีผู้ใช้แล้ว กรุณาเข้าสู่ระบบ")
    uname = normalize_username(req.username)
    if not USERNAME_RE.match(uname):
        raise _err(422, "bad_username", "ชื่อผู้ใช้ต้องยาว 3–64 ตัว ใช้ได้เฉพาะ a-z 0-9 . _ - @ และขึ้นต้นด้วยตัวอักษรหรือตัวเลข")
    try:
        check_password_policy(req.password, uname)
    except PasswordError as e:
        raise _err(422, "weak_password", str(e))
    name = "".join(ch for ch in req.display_name if ch.isprintable()).strip()[:200] or uname
    acc = models.UserAccount(username=uname, display_name=name, password_hash=hash_password(req.password), role="admin",
                             active=True, must_change_password=False, token_version=0, failed_logins=0,
                             created_by="web-setup")
    db.add(acc)
    db.flush()
    if (db.scalar(select(func.count(models.UserAccount.id))) or 0) > 1:  # someone else finished setup at the same moment
        db.rollback()
        raise _err(409, "already_setup", "ระบบมีบัญชีผู้ใช้แล้ว กรุณาเข้าสู่ระบบ")
    user = User(name, "admin", "account", acc.id, uname)
    audit(db, user, "user.setup_first_admin", entity_type="user_account", entity_id=acc.id,
          details={"username": uname, "ip": _client_ip(request)}, commit=False)
    db.commit()
    token, exp = issue_token(acc)
    return {"access_token": token, "token_type": "bearer", "expires_at": exp, "me": me_dict(user, db)}


# ------------------------------------------------------------------------------------------- self-registration
EMAIL_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*@[a-z0-9-]+(\.[a-z0-9-]+)+$")


def _registration_open(db: Session) -> bool:
    from ..config import get_settings
    return get_settings().allow_registration and has_accounts(db)


@router.get("/auth/register")
def register_options(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Open: whether self-registration is on, and the class groups a student can pick."""
    if not _registration_open(db):
        return {"enabled": False, "classes": []}
    return {"enabled": True,
            "classes": [{"id": c.class_id, "name": c.name} for c in db.scalars(select(models.ClassGroup).order_by(models.ClassGroup.class_id))]}


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    role: Literal["teacher", "student"]
    first_name: str = Field(..., max_length=100)
    last_name: str = Field(..., max_length=100)
    phone: str = Field(..., max_length=32)
    email: str = Field(..., max_length=254)
    password: str = Field(..., max_length=256)
    class_id: str | None = Field(None, max_length=32)


def _clean_name(s: str) -> str:
    return " ".join("".join(ch for ch in s if ch.isprintable()).split())


@router.post("/auth/register", status_code=201)
def register(request: Request, req: RegisterRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Create an account from the login page. The e-mail address is the username.
    student -> active at once, linked to the chosen class group, signed in right away.
    teacher -> inactive with approval "pending" until an Admin approves it and links it to a teacher."""
    if not _registration_open(db):
        raise _err(403, "registration_closed", "ระบบนี้ไม่เปิดให้ลงทะเบียนเอง กรุณาติดต่อผู้ดูแลระบบ")
    ip = _client_ip(request)
    if not register_limiter.hit(ip):
        raise _err(429, "too_many_registrations", "มีการลงทะเบียนจากเครือข่ายนี้มากเกินไป กรุณารอสักครู่แล้วลองใหม่")
    first, last = _clean_name(req.first_name), _clean_name(req.last_name)
    if not first or not last:
        raise _err(422, "bad_name", "กรุณากรอกชื่อและนามสกุล")
    phone = re.sub(r"[\s-]", "", req.phone.strip())
    if not re.fullmatch(r"\+?\d{9,15}", phone):
        raise _err(422, "bad_phone", "เบอร์โทรศัพท์ไม่ถูกต้อง (ตัวเลข 9–15 หลัก เช่น 0812345678)")
    email = normalize_username(req.email)
    if len(email) > 64 or not EMAIL_RE.match(email) or not USERNAME_RE.match(email):
        raise _err(422, "bad_email", "อีเมลไม่ถูกต้อง (ใช้ได้เฉพาะ a-z 0-9 . _ - และยาวไม่เกิน 64 ตัว)")
    if db.scalar(select(models.UserAccount).where(models.UserAccount.username == email)):
        raise _err(409, "email_taken", "อีเมลนี้ลงทะเบียนไว้แล้ว ให้เข้าสู่ระบบ หรือติดต่อผู้ดูแลระบบถ้าลืมรหัสผ่าน")
    try:
        check_password_policy(req.password, email)
    except PasswordError as e:
        raise _err(422, "weak_password", str(e))
    student = req.role == "student"
    class_id = _check_link(db, "student", None, req.class_id)[1] if student else None
    acc = models.UserAccount(username=email, display_name=f"{first} {last}"[:200], password_hash=hash_password(req.password),
                             role=req.role, class_id=class_id, active=student, must_change_password=False,
                             token_version=0, failed_logins=0, created_by="self-register", phone=phone, email=email,
                             approval=None if student else "pending")
    db.add(acc)
    db.flush()
    user = User(acc.display_name, acc.role, "account", acc.id, email, None, class_id)
    audit(db, user, "user.register", entity_type="user_account", entity_id=acc.id,
          details={"username": email, "role": req.role, "class_id": class_id, "ip": ip}, commit=False)
    db.commit()
    if not student:
        return {"status": "pending", "username": email}
    acc.last_login_at = now()
    db.commit()
    token, exp = issue_token(acc)
    return {"status": "active", "username": email, "access_token": token, "token_type": "bearer", "expires_at": exp,
            "me": me_dict(user, db)}


def _own_account(db: Session, user: User) -> models.UserAccount:
    acc = db.get(models.UserAccount, user.account_id) if user.account_id else None
    if acc is None:
        raise _err(400, "not_an_account", "ใช้ได้เฉพาะบัญชีผู้ใช้ที่เข้าสู่ระบบด้วยรหัสผ่าน")
    return acc


@router.post("/auth/logout")
def logout(db: Session = Depends(get_db), user: User = Depends(current_identity)) -> dict[str, Any]:
    """Ends every login of this account (all devices): the token version is bumped."""
    if user.account_id:
        acc = _own_account(db, user)
        acc.token_version = (acc.token_version or 0) + 1
        audit(db, user, "auth.logout", entity_type="user_account", entity_id=acc.id, commit=False)
        db.commit()
    return {"logged_out": True}


class ChangePassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(..., max_length=256)
    new_password: str = Field(..., max_length=256)


@router.post("/auth/change-password")
def change_password(req: ChangePassword, db: Session = Depends(get_db), user: User = Depends(current_identity)) -> dict[str, Any]:
    acc = _own_account(db, user)
    if not verify_password(req.current_password, acc.password_hash):
        raise _err(400, "bad_current_password", "รหัสผ่านปัจจุบันไม่ถูกต้อง")
    if req.new_password == req.current_password:
        raise _err(422, "weak_password", "รหัสผ่านใหม่ต้องไม่เหมือนรหัสเดิม")
    try:
        set_password(acc, req.new_password, must_change=False)
    except PasswordError as e:
        raise _err(422, "weak_password", str(e))
    audit(db, user, "auth.change_password", entity_type="user_account", entity_id=acc.id, commit=False)
    db.commit()
    token, exp = issue_token(acc)  # the old token is revoked; continue with a new one
    fresh = User(acc.display_name, acc.role, "account", acc.id, acc.username, acc.teacher_id, acc.class_id, False)
    return {"access_token": token, "token_type": "bearer", "expires_at": exp, "me": me_dict(fresh, db)}


# ------------------------------------------------------------------------------------------- user management (Admin)
def _account(acc: models.UserAccount, db: Session) -> dict[str, Any]:
    locked = aware(acc.locked_until)
    return {"id": acc.id, "username": acc.username, "display_name": acc.display_name, "role": acc.role,
            "role_th": ROLE_TH.get(acc.role, acc.role), "teacher_id": acc.teacher_id, "class_id": acc.class_id,
            "scope": _scope_name(db, acc), "active": acc.active, "must_change_password": acc.must_change_password,
            "locked": bool(locked and locked > now()), "locked_until": locked if locked and locked > now() else None,
            "last_login_at": acc.last_login_at, "created_at": acc.created_at, "created_by": acc.created_by,
            "phone": acc.phone, "email": acc.email, "approval": acc.approval}


def _check_link(db: Session, role: str, teacher_id: str | None, class_id: str | None) -> tuple[str | None, str | None]:
    teacher_id = (teacher_id or "").strip() or None
    class_id = (class_id or "").strip() or None
    if role == "teacher":
        if not teacher_id or db.get(models.Teacher, teacher_id) is None:
            raise _err(422, "bad_link", f"บัญชีครูต้องผูกกับรหัสครูที่มีอยู่ในข้อมูล (ไม่พบ '{teacher_id or ''}')")
        return teacher_id, None
    if role == "student":
        if not class_id or db.get(models.ClassGroup, class_id) is None:
            raise _err(422, "bad_link", f"บัญชีนักเรียนต้องผูกกับกลุ่มเรียนที่มีอยู่ในข้อมูล (ไม่พบ '{class_id or ''}')")
        return None, class_id
    return None, None


def _active_admins(db: Session) -> int:
    return len(db.scalars(select(models.UserAccount.id).where(models.UserAccount.role == "admin",
                                                              models.UserAccount.active.is_(True))).all())


@router.get("/users")
def list_users(db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    accs = db.scalars(select(models.UserAccount).order_by(models.UserAccount.role, models.UserAccount.username)).all()
    return {"users": [_account(a, db) for a in accs],
            "teachers": [{"id": t.teacher_id, "name": t.name} for t in db.scalars(select(models.Teacher).order_by(models.Teacher.teacher_id))],
            "classes": [{"id": c.class_id, "name": c.name} for c in db.scalars(select(models.ClassGroup).order_by(models.ClassGroup.class_id))],
            "roles": [{"id": r, "name": ROLE_TH[r]} for r in ("admin", "teacher", "student", "viewer")]}


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(..., max_length=64)
    display_name: str = Field(..., min_length=1, max_length=200)
    role: Literal["admin", "viewer", "teacher", "student"]
    teacher_id: str | None = Field(None, max_length=32)
    class_id: str | None = Field(None, max_length=32)
    password: str | None = Field(None, max_length=256, description="Temporary password; empty = generate one")


@router.post("/users", status_code=201)
def create_user(req: UserCreate, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    uname = normalize_username(req.username)
    if not USERNAME_RE.match(uname):
        raise _err(422, "bad_username", "ชื่อผู้ใช้ต้องยาว 3–64 ตัว ใช้ได้เฉพาะ a-z 0-9 . _ - @ และขึ้นต้นด้วยตัวอักษรหรือตัวเลข")
    if db.scalar(select(models.UserAccount).where(models.UserAccount.username == uname)):
        raise _err(409, "username_taken", f"ชื่อผู้ใช้ '{uname}' มีอยู่แล้ว")
    if not has_accounts(db) and req.role != "admin":
        raise _err(422, "first_must_be_admin", "บัญชีแรกของระบบต้องเป็น Admin (หลังจากนั้นระบบจะบังคับให้เข้าสู่ระบบ)")
    teacher_id, class_id = _check_link(db, req.role, req.teacher_id, req.class_id)
    generated = not req.password
    password = req.password or generate_password()
    try:
        check_password_policy(password, uname)
    except PasswordError as e:
        raise _err(422, "weak_password", str(e))
    name = "".join(ch for ch in req.display_name if ch.isprintable()).strip()[:200] or uname
    acc = models.UserAccount(username=uname, display_name=name, password_hash=hash_password(password), role=req.role,
                             teacher_id=teacher_id, class_id=class_id, active=True, must_change_password=True,
                             token_version=0, failed_logins=0, created_by=user.name)
    db.add(acc)
    db.flush()
    audit(db, user, "user.create", entity_type="user_account", entity_id=acc.id,
          details={"username": uname, "role": req.role, "teacher_id": teacher_id, "class_id": class_id}, commit=False)
    db.commit()
    # The temporary password is returned once (to the Admin) and must be changed at first login.
    return {"user": _account(acc, db), "temporary_password": password if generated else None}


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(None, min_length=1, max_length=200)
    role: Literal["admin", "viewer", "teacher", "student"] | None = None
    teacher_id: str | None = Field(None, max_length=32)
    class_id: str | None = Field(None, max_length=32)
    active: bool | None = None


def _get(db: Session, uid: int) -> models.UserAccount:
    acc = db.get(models.UserAccount, uid)
    if acc is None:
        raise _err(404, "not_found", f"ไม่พบบัญชี #{uid}")
    return acc


@router.patch("/users/{uid}")
def update_user(uid: int, req: UserUpdate, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    acc = _get(db, uid)
    role = req.role or acc.role
    active = acc.active if req.active is None else req.active
    removing_admin = acc.role == "admin" and acc.active and (role != "admin" or not active)
    if removing_admin and acc.id == user.account_id:
        raise _err(409, "self_lockout", "ไม่สามารถลดสิทธิ์หรือปิดบัญชี Admin ของตัวเองได้")
    if removing_admin and _active_admins(db) <= 1:
        raise _err(409, "last_admin", "ต้องมี Admin ที่ใช้งานได้อย่างน้อย 1 บัญชี")
    link_changed = role != acc.role or req.teacher_id is not None or req.class_id is not None
    if active and not acc.active and acc.approval:
        link_changed = True     # turning on a registered (pending/rejected) account: it must be linked first
    if link_changed:
        acc.teacher_id, acc.class_id = _check_link(db, role, req.teacher_id if req.teacher_id is not None else acc.teacher_id,
                                                   req.class_id if req.class_id is not None else acc.class_id)
    changes = {k: v for k, v in req.model_dump(exclude_none=True).items()}
    if req.display_name is not None:
        acc.display_name = "".join(ch for ch in req.display_name if ch.isprintable()).strip()[:200] or acc.username
    if role != acc.role or active != acc.active:
        acc.token_version = (acc.token_version or 0) + 1  # sign out: permissions changed
    acc.role, acc.active = role, active
    if active:
        acc.approval = None
    audit(db, user, "user.update", entity_type="user_account", entity_id=acc.id,
          details={"username": acc.username, **changes}, commit=False)
    db.commit()
    return _account(acc, db)


class ResetPassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str | None = Field(None, max_length=256, description="New password set by the Admin; empty = generate one")
    must_change: bool = Field(True, description="The user must choose their own password at the next login")


@router.post("/users/{uid}/reset-password")
def reset_password(uid: int, req: ResetPassword | None = None, db: Session = Depends(get_db),
                   user: User = Depends(require_admin)) -> dict[str, Any]:
    """Admin sets a new password for another account: a generated one (shown once) or one the Admin types.
    The old password stops working, every login of that account is signed out and a lock is cleared.
    A generated password is always temporary (must be changed at the next login)."""
    acc = _get(db, uid)
    if acc.id == user.account_id:
        raise _err(409, "own_account", "เปลี่ยนรหัสผ่านของตัวเองที่เมนู \"บัญชีของฉัน\" (ต้องยืนยันรหัสผ่านปัจจุบัน)")
    req = req or ResetPassword()
    generated = not req.password
    password = generate_password() if generated else req.password
    must_change = True if generated else req.must_change
    try:
        set_password(acc, password, must_change=must_change)
    except PasswordError as e:
        raise _err(422, "weak_password", str(e))
    audit(db, user, "user.reset_password", entity_type="user_account", entity_id=acc.id,
          details={"username": acc.username, "generated": generated, "must_change": must_change}, commit=False)
    db.commit()
    return {"user": _account(acc, db), "temporary_password": password if generated else None}


class Approve(BaseModel):
    model_config = ConfigDict(extra="forbid")
    teacher_id: str = Field(..., max_length=32)


@router.post("/users/{uid}/approve")
def approve_user(uid: int, req: Approve, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    """Approve a teacher who registered on the login page: link the account to a teacher in the data and turn it on."""
    acc = _get(db, uid)
    if acc.approval not in ("pending", "rejected") or acc.role != "teacher":
        raise _err(409, "not_pending", "บัญชีนี้ไม่ได้รอการอนุมัติ")
    acc.teacher_id, _ = _check_link(db, "teacher", req.teacher_id, None)
    acc.active, acc.approval = True, None
    audit(db, user, "user.approve", entity_type="user_account", entity_id=acc.id,
          details={"username": acc.username, "teacher_id": acc.teacher_id}, commit=False)
    db.commit()
    return _account(acc, db)


@router.post("/users/{uid}/reject")
def reject_user(uid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    """Turn down a registration. The account stays (accounts are never deleted) but cannot sign in."""
    acc = _get(db, uid)
    if acc.approval != "pending":
        raise _err(409, "not_pending", "บัญชีนี้ไม่ได้รอการอนุมัติ")
    acc.active, acc.approval = False, "rejected"
    audit(db, user, "user.reject", entity_type="user_account", entity_id=acc.id, details={"username": acc.username}, commit=False)
    db.commit()
    return _account(acc, db)


@router.post("/users/{uid}/unlock")
def unlock_user(uid: int, db: Session = Depends(get_db), user: User = Depends(require_admin)) -> dict[str, Any]:
    acc = _get(db, uid)
    acc.failed_logins, acc.locked_until = 0, None
    audit(db, user, "user.unlock", entity_type="user_account", entity_id=acc.id, details={"username": acc.username}, commit=False)
    db.commit()
    return _account(acc, db)
