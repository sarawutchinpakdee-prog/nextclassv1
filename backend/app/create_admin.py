r"""Create the first Admin account (or reset an Admin's password) from the command line.

    cd backend
    .venv\Scripts\python.exe -m app.create_admin --username admin --name "ผู้ดูแลระบบ"

You are asked for the password twice (it is not shown while typing and never stored in plain text).
Use --generate to print a random temporary password instead; it must then be changed at the first login.
Use --reset to set a new password for an existing account (it is also unlocked and re-activated as Admin);
this is the recovery path if every Admin is locked out.
The command runs against DATABASE_URL (backend/.env), so run it on the server that holds the database.
"""
from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy import select


def ensure_initial_admin(db, settings) -> bool:
    """Create the first Admin from INITIAL_ADMIN_USERNAME / INITIAL_ADMIN_PASSWORD when no account exists yet.

    For hosts without a shell. Does nothing once any account exists, so the values are harmless after the first
    login (remove them anyway). The account must change its password at the first login. Never logs the password.
    """
    import logging

    from . import models
    from .accounts import USERNAME_RE, PasswordError, check_password_policy, has_accounts, hash_password, normalize_username

    log = logging.getLogger("next_class")
    if not (settings.initial_admin_username and settings.initial_admin_password) or has_accounts(db):
        return False
    uname = normalize_username(settings.initial_admin_username)
    if not USERNAME_RE.match(uname):
        log.error("INITIAL_ADMIN_USERNAME ใช้ไม่ได้ (3-64 ตัว a-z 0-9 . _ - @) — ไม่ได้สร้าง Admin")
        return False
    try:
        check_password_policy(settings.initial_admin_password, uname)
    except PasswordError as e:
        log.error("INITIAL_ADMIN_PASSWORD ใช้ไม่ได้: %s — ไม่ได้สร้าง Admin", e)
        return False
    db.add(models.UserAccount(username=uname, display_name=uname, password_hash=hash_password(settings.initial_admin_password),
                              role="admin", active=True, must_change_password=True, token_version=0, failed_logins=0,
                              created_by="INITIAL_ADMIN (env)"))
    db.add(models.AuditLog(user="INITIAL_ADMIN (env)", role="admin", action="user.create", entity_type="user_account",
                           entity_id=uname, outcome="ok", details={"username": uname}))
    db.commit()
    log.warning("สร้าง Admin '%s' จาก INITIAL_ADMIN_* แล้ว — เข้าสู่ระบบ เปลี่ยนรหัสผ่าน แล้วลบค่าทั้งสองออก", uname)
    return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.create_admin", description="Create or reset a Next Class Admin account")
    ap.add_argument("--username", required=True)
    ap.add_argument("--name", default=None, help="display name (default: the username)")
    ap.add_argument("--generate", action="store_true", help="generate a temporary password (must be changed at first login)")
    ap.add_argument("--reset", action="store_true", help="reset the password of an existing account")
    ap.add_argument("--password-stdin", action="store_true", help="read the password from standard input (for scripts)")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # Thai messages on a Windows console (cp1252/cp874) would crash print()
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass

    from . import models
    from .accounts import USERNAME_RE, PasswordError, check_password_policy, generate_password, hash_password, normalize_username, set_password
    from .database import SessionLocal, init_db

    uname = normalize_username(a.username)
    if not USERNAME_RE.match(uname):
        print("ชื่อผู้ใช้ต้องยาว 3–64 ตัว ใช้ได้เฉพาะ a-z 0-9 . _ - @", file=sys.stderr)
        return 2
    init_db()
    with SessionLocal() as db:
        acc = db.scalar(select(models.UserAccount).where(models.UserAccount.username == uname))
        if acc is not None and not a.reset:
            print(f"มีบัญชี '{uname}' อยู่แล้ว — ใช้ --reset เพื่อตั้งรหัสผ่านใหม่", file=sys.stderr)
            return 1
        if acc is None and a.reset:
            print(f"ไม่พบบัญชี '{uname}'", file=sys.stderr)
            return 1
        if a.generate:
            password, must_change = generate_password(), True
        elif a.password_stdin:
            password, must_change = sys.stdin.readline().rstrip("\r\n"), False
        else:
            password = getpass.getpass("รหัสผ่านใหม่ (อย่างน้อย 8 ตัว): ")
            if getpass.getpass("พิมพ์รหัสผ่านอีกครั้ง: ") != password:
                print("รหัสผ่านสองครั้งไม่ตรงกัน", file=sys.stderr)
                return 1
            must_change = False
        try:
            check_password_policy(password, uname)
        except PasswordError as e:
            print(f"รหัสผ่านใช้ไม่ได้: {e}", file=sys.stderr)
            return 1
        if acc is None:
            acc = models.UserAccount(username=uname, display_name=a.name or uname, password_hash=hash_password(password),
                                     role="admin", active=True, must_change_password=must_change, token_version=0,
                                     failed_logins=0, created_by="create_admin (CLI)")
            db.add(acc)
            what = "สร้างบัญชี Admin"
        else:
            set_password(acc, password, must_change=must_change)
            acc.role, acc.active = "admin", True
            if a.name:
                acc.display_name = a.name
            what = "ตั้งรหัสผ่านใหม่ให้"
        db.add(models.AuditLog(user="create_admin (CLI)", role="admin", action="user.create" if what.startswith("สร้าง") else "user.reset_password",
                               entity_type="user_account", entity_id=uname, outcome="ok", details={"username": uname}))
        db.commit()
    print(f"{what} '{uname}' เรียบร้อย")
    if a.generate:
        print(f"รหัสผ่านชั่วคราว: {password}\n(ต้องเปลี่ยนเมื่อเข้าสู่ระบบครั้งแรก — ไม่ถูกบันทึกเป็นข้อความธรรมดาที่ใดเลย)")
    print("ตั้งแต่นี้ระบบจะบังคับให้เข้าสู่ระบบ (โหมดเลือกบทบาทสำหรับพัฒนาจะปิดเอง)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
