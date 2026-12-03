"""User accounts: password hashing (bcrypt), login tokens (JWT, HS256, with expiry) and brute-force protection.

* Passwords are stored only as bcrypt hashes. The plain password is never logged, stored or returned
  (except a temporary password the Admin generates, which is shown to the Admin once).
* A login token carries the account id and its `token_version`. Logging out, resetting or changing a password,
  and deactivating an account bump the version, so every older token stops working at once.
  Role and links are always read from the database, never trusted from the token.
* Brute force: after LOGIN_MAX_FAILURES wrong passwords the account is locked for LOGIN_LOCK_MINUTES, and one IP
  address may make at most LOGIN_IP_MAX_FAILURES failed logins per window. Unknown usernames take as long as
  known ones (a dummy hash is checked) so the response time does not reveal which usernames exist.
"""
from __future__ import annotations

import logging
import re
import secrets
import string
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import bcrypt
import jwt
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models
from .config import get_settings

log = logging.getLogger("next_class.accounts")

ROLES = ("admin", "viewer", "teacher", "student")
ROLE_TH = {"admin": "ผู้ดูแลระบบ", "viewer": "ผู้ชม", "teacher": "ครู", "student": "นักเรียน"}
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._@-]{2,63}$")
PASSWORD_MIN = 8
PASSWORD_MAX_BYTES = 72  # bcrypt only uses the first 72 bytes; longer passwords are rejected, not silently cut
ISSUER = "next-class"
_SECRET_FILE = Path(__file__).resolve().parent.parent / ".jwt_secret"


def now() -> datetime:
    return datetime.now(timezone.utc)


def aware(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d


# ------------------------------------------------------------------------------------------- passwords
class PasswordError(ValueError):
    pass


def check_password_policy(password: str, username: str | None = None) -> None:
    if not isinstance(password, str) or len(password) < PASSWORD_MIN:
        raise PasswordError(f"รหัสผ่านต้องยาวอย่างน้อย {PASSWORD_MIN} ตัวอักษร")
    if len(password.encode("utf-8")) > PASSWORD_MAX_BYTES:
        raise PasswordError("รหัสผ่านยาวเกินไป (สูงสุด 72 ไบต์ ≈ 72 ตัวอักษรอังกฤษ หรือ 24 ตัวอักษรไทย)")
    if password.strip() != password or not password.strip():
        raise PasswordError("รหัสผ่านต้องไม่ขึ้นต้นหรือลงท้ายด้วยช่องว่าง")
    if username and password.lower() == username.lower():
        raise PasswordError("รหัสผ่านต้องไม่เหมือนชื่อผู้ใช้")
    if len(set(password)) < 4:
        raise PasswordError("รหัสผ่านเดาง่ายเกินไป (ใช้ตัวอักษรที่หลากหลายกว่านี้)")
    if password.lower() in {"password", "password1", "12345678", "123456789", "1234567890", "qwerty123", "admin123",
                            "admin1234", "abcd1234", "11111111", "00000000", "nextclass", "letmein1"}:
        raise PasswordError("รหัสผ่านนี้เดาง่ายเกินไป")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=get_settings().bcrypt_rounds)).decode("ascii")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:PASSWORD_MAX_BYTES], hashed.encode("ascii"))
    except (ValueError, TypeError):
        return False


_dummy_hash: str | None = None


def _dummy() -> str:
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = hash_password(secrets.token_urlsafe(16))
    return _dummy_hash


def generate_password(length: int = 12) -> str:
    """Readable random temporary password (no 0/O/1/l/I look-alikes), always mixed letters + digits."""
    alphabet = "".join(c for c in string.ascii_letters + string.digits if c not in "0O1lI")
    while True:
        p = "".join(secrets.choice(alphabet) for _ in range(length))
        if any(c.isdigit() for c in p) and any(c.islower() for c in p) and any(c.isupper() for c in p):
            return p


# ------------------------------------------------------------------------------------------- tokens
_secret_lock = threading.Lock()
_secret_cache: str | None = None


def jwt_secret() -> str:
    s = get_settings().jwt_secret
    if s:
        return s
    global _secret_cache
    with _secret_lock:
        if _secret_cache:
            return _secret_cache
        try:
            _secret_cache = _SECRET_FILE.read_text(encoding="ascii").strip() or None
        except OSError:
            _secret_cache = None
        if not _secret_cache:
            _secret_cache = secrets.token_urlsafe(48)
            try:
                _SECRET_FILE.write_text(_secret_cache, encoding="ascii")
                log.info("JWT_SECRET is not set: generated a local signing key in %s", _SECRET_FILE.name)
            except OSError:
                log.warning("JWT_SECRET is not set and %s is not writable: logins end when the server restarts",
                            _SECRET_FILE.name)
        return _secret_cache


def issue_token(acc: models.UserAccount) -> tuple[str, datetime]:
    exp = now() + timedelta(minutes=max(1, get_settings().jwt_expire_minutes))
    payload = {"sub": str(acc.id), "ver": acc.token_version or 0, "iss": ISSUER, "iat": int(time.time()),
               "exp": int(exp.timestamp()), "jti": secrets.token_hex(8)}
    return jwt.encode(payload, jwt_secret(), algorithm="HS256"), exp


def looks_like_jwt(token: str) -> bool:
    return token.count(".") == 2


def account_from_token(db: Session, token: str) -> models.UserAccount | None:
    """The active account a valid, unexpired, not-revoked token belongs to (None otherwise)."""
    try:
        claims = jwt.decode(token, jwt_secret(), algorithms=["HS256"], issuer=ISSUER,
                            options={"require": ["exp", "sub", "iss"]})
        acc = db.get(models.UserAccount, int(claims["sub"]))
    except (jwt.PyJWTError, ValueError, KeyError, TypeError):
        return None
    if acc is None or not acc.active or int(claims.get("ver", -1)) != (acc.token_version or 0):
        return None
    return acc


def has_accounts(db: Session) -> bool:
    return (db.scalar(select(func.count(models.UserAccount.id))) or 0) > 0


# ------------------------------------------------------------------------------------------- brute force
class _IpLimiter:
    """In-memory failed-login counter per client IP (sliding window). Per-process: fine for one API server."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, list[float]] = {}

    def _window(self) -> float:
        return 60.0 * max(1, get_settings().login_lock_minutes)

    def blocked(self, ip: str) -> bool:
        cutoff = time.monotonic() - self._window()
        with self._lock:
            hits = [t for t in self._hits.get(ip, []) if t > cutoff]
            self._hits[ip] = hits
            return len(hits) >= max(1, get_settings().login_ip_max_failures)

    def fail(self, ip: str) -> None:
        with self._lock:
            self._hits.setdefault(ip, []).append(time.monotonic())
            if len(self._hits) > 10000:  # bounded memory
                cutoff = time.monotonic() - self._window()
                self._hits = {k: v for k, v in self._hits.items() if v and v[-1] > cutoff}

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


ip_limiter = _IpLimiter()


class _RegisterLimiter:
    """In-memory count of self-registrations per client IP over the last hour (stops scripted sign-up floods)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, list[float]] = {}

    def hit(self, ip: str) -> bool:
        """Count one registration attempt; False = this IP has reached the hourly limit."""
        now_ = time.monotonic()
        with self._lock:
            hits = [t for t in self._hits.get(ip, []) if t > now_ - 3600]
            if len(hits) >= max(1, get_settings().register_ip_max_per_hour):
                self._hits[ip] = hits
                return False
            hits.append(now_)
            self._hits[ip] = hits
            if len(self._hits) > 10000:
                self._hits = {k: v for k, v in self._hits.items() if v and v[-1] > now_ - 3600}
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


register_limiter = _RegisterLimiter()


class LoginError(Exception):
    def __init__(self, status: int, code: str, message: str, retry_after: int | None = None, reason: str | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.retry_after = status, code, message, retry_after
        self.reason = reason or code  # for the audit log only; never sent to the client


BAD_LOGIN = "ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง"


def normalize_username(u: str | None) -> str:
    return (u or "").strip().lower()


def _failed(db: Session, acc: models.UserAccount, ip: str, reason: str) -> LoginError:
    """Count one failed login (IP window + the account's lock counter) and return the generic error."""
    s = get_settings()
    ip_limiter.fail(ip)
    acc.failed_logins = (acc.failed_logins or 0) + 1
    if acc.failed_logins >= max(1, s.login_max_failures):
        acc.locked_until = now() + timedelta(minutes=s.login_lock_minutes)
        acc.failed_logins = 0
    db.commit()
    return LoginError(401, "bad_credentials", BAD_LOGIN, reason=reason)


def authenticate(db: Session, username: str, password: str, ip: str,
                 roles: tuple[str, ...] | None = None) -> models.UserAccount:
    """Check a username + password. Raises LoginError (always the same message for unknown user / wrong password).

    `roles`: the account types the login page's tab accepts. A right password on the wrong tab is answered and counted
    exactly like a wrong password, so the login page never confirms that a password is correct."""
    s = get_settings()
    if ip_limiter.blocked(ip):
        raise LoginError(429, "too_many_attempts", "พยายามเข้าสู่ระบบผิดหลายครั้งเกินไป กรุณารอสักครู่แล้วลองใหม่",
                         retry_after=60 * s.login_lock_minutes)
    uname = normalize_username(username)
    acc = db.scalar(select(models.UserAccount).where(models.UserAccount.username == uname)) if uname else None
    if acc is None:
        verify_password(password or "", _dummy())  # same cost as a real check
        ip_limiter.fail(ip)
        raise LoginError(401, "bad_credentials", BAD_LOGIN)
    locked = aware(acc.locked_until)
    if locked and locked > now():
        verify_password(password or "", _dummy())
        ip_limiter.fail(ip)
        mins = max(1, int((locked - now()).total_seconds() // 60) + 1)
        raise LoginError(423, "account_locked", f"บัญชีถูกล็อกชั่วคราวเพราะใส่รหัสผ่านผิดหลายครั้ง ลองใหม่ในอีก {mins} นาที "
                                                "หรือให้ผู้ดูแลระบบปลดล็อก", retry_after=mins * 60)
    if not verify_password(password or "", acc.password_hash):
        raise _failed(db, acc, ip, "bad_credentials")
    if roles is not None and acc.role not in roles:
        raise _failed(db, acc, ip, "wrong_role")
    if not acc.active:
        if acc.approval == "pending":
            raise LoginError(403, "account_pending", "บัญชีนี้กำลังรอผู้ดูแลระบบอนุมัติ เข้าสู่ระบบได้หลังได้รับการอนุมัติ")
        if acc.approval == "rejected":
            raise LoginError(403, "account_rejected", "คำขอลงทะเบียนนี้ไม่ได้รับการอนุมัติ กรุณาติดต่อผู้ดูแลระบบ")
        raise LoginError(403, "account_disabled", "บัญชีนี้ถูกปิดใช้งาน กรุณาติดต่อผู้ดูแลระบบ")
    acc.failed_logins, acc.locked_until, acc.last_login_at = 0, None, now()
    db.commit()
    return acc


def set_password(acc: models.UserAccount, password: str, *, must_change: bool) -> None:
    check_password_policy(password, acc.username)
    acc.password_hash = hash_password(password)
    acc.must_change_password = must_change
    acc.password_changed_at = now()
    acc.token_version = (acc.token_version or 0) + 1
    acc.failed_logins, acc.locked_until = 0, None
