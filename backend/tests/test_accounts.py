"""User accounts: login (bcrypt + JWT), brute-force lockout, forced password change, Admin user management,
teacher / student timetable scoping, and the end of dev-mode X-Role access once an account exists.
Every permission is checked through the real API (backend), never through the UI."""
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from app import models
from app.accounts import ip_limiter
from app.config import get_settings
from app.database import SessionLocal

from . import scheduling_datasets as ds
from .test_schedule_api import load

ADMIN_DEV = {"X-Role": "admin", "X-User": "dev-admin"}
STRONG = "Gx7-river-Lamp"


@pytest.fixture(autouse=True)
def fast_hashing(monkeypatch):
    monkeypatch.setattr(get_settings(), "bcrypt_rounds", 4)  # keep tests fast; production default is 12
    ip_limiter.reset()
    yield
    ip_limiter.reset()


@pytest.fixture()
def anon(client):
    from app.main import app
    return TestClient(app)


def bearer(tok: str) -> dict:
    return {"Authorization": f"Bearer {tok}"}


def login(c, username, password, status=200):
    r = c.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == status, r.text
    return r.json()


def make_admin(client, anon, username="boss", password=STRONG) -> str:
    """First account via the dev-mode UI path; returns a login token with the password already changed."""
    r = client.post("/api/users", json={"username": username, "display_name": "Boss", "role": "admin"}, headers=ADMIN_DEV)
    assert r.status_code == 201, r.text
    temp = r.json()["temporary_password"]
    tok = login(anon, username, temp)["access_token"]
    r = anon.post("/api/auth/change-password", json={"current_password": temp, "new_password": password}, headers=bearer(tok))
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def related_dataset():
    """T3 teaches only group A, so a T3 teacher account must not see group B."""
    d = ds.valid()
    for a in d["teaching_assignments"]:
        if a["assignment_id"] == "B-ENG":
            a["teacher_id"] = "T1"
    return d


def schedule(client, headers):
    r = client.post("/api/schedules/generate", json={"time_limit_seconds": 5, "num_workers": 2}, headers=headers)
    assert r.status_code == 202, r.text
    sid, t0 = r.json()["schedule_id"], time.time()
    while time.time() - t0 < 120:
        st = client.get(f"/api/schedules/{sid}/status", headers=headers).json()
        if st["state"] not in ("queued", "running"):
            break
        time.sleep(0.2)
    assert st["schedule_status"] == "ready", st


# ======================================================================== unit
@pytest.mark.unit
def test_password_hash_and_policy():
    from app.accounts import PasswordError, check_password_policy, generate_password, hash_password, verify_password
    get_settings().bcrypt_rounds = 4
    h = hash_password(STRONG)
    assert h.startswith("$2") and STRONG not in h and verify_password(STRONG, h) and not verify_password("wrong-pass", h)
    assert hash_password(STRONG) != h  # salted
    for bad in ("short", "12345678", "password", "aaaaaaaaaa", " spaced-out ", "ก" * 30):
        with pytest.raises(PasswordError):
            check_password_policy(bad)
    with pytest.raises(PasswordError):
        check_password_policy("teacher01", "teacher01")
    p = generate_password()
    check_password_policy(p)
    assert len(p) == 12 and p != generate_password()


# ======================================================================== login / tokens
@pytest.mark.integration
def test_first_account_turns_off_dev_mode_and_login_works(client, anon):
    assert anon.get("/api/auth/me").json()["mode"] == "dev"  # no accounts yet: dev mode as before
    r = client.post("/api/users", json={"username": "teach1", "display_name": "x", "role": "teacher", "teacher_id": "T1"}, headers=ADMIN_DEV)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "first_must_be_admin"
    tok = make_admin(client, anon)
    # dev headers no longer grant anything
    assert anon.get("/api/datasets", headers=ADMIN_DEV).status_code == 401
    assert anon.get("/api/auth/me").status_code == 401
    me = anon.get("/api/auth/me", headers=bearer(tok)).json()
    assert me["role"] == "admin" and me["mode"] == "account" and me["username"] == "boss" and me["permissions"]["manage_users"]
    assert anon.get("/api/datasets", headers=bearer(tok)).status_code == 200
    # the stored hash is bcrypt, never the password
    with SessionLocal() as db:
        acc = db.query(models.UserAccount).filter_by(username="boss").one()
        assert acc.password_hash.startswith("$2") and STRONG not in acc.password_hash
    # forged / tampered / expired tokens are rejected
    claims = jwt.decode(tok, options={"verify_signature": False})
    forged = jwt.encode({**claims, "sub": claims["sub"]}, "not-the-secret", algorithm="HS256")
    assert anon.get("/api/auth/me", headers=bearer(forged)).status_code == 401
    from app.accounts import jwt_secret
    expired = jwt.encode({**claims, "exp": int(time.time()) - 5}, jwt_secret(), algorithm="HS256")
    assert anon.get("/api/auth/me", headers=bearer(expired)).status_code == 401
    none_alg = jwt.encode(claims, None, algorithm="none")
    assert anon.get("/api/auth/me", headers=bearer(none_alg)).status_code == 401


@pytest.mark.integration
def test_wrong_password_same_message_and_lockout(client, anon, monkeypatch):
    tok = make_admin(client, anon)
    a = login(anon, "boss", "wrong-password-1", 401)
    b = login(anon, "nobody-here", "wrong-password-1", 401)
    assert a["detail"]["message"] == b["detail"]["message"]  # no username enumeration
    assert anon.post("/api/auth/login").status_code == 401  # empty body
    for _ in range(get_settings().login_max_failures - 1):
        login(anon, "boss", "wrong-password-1", 401)
    r = anon.post("/api/auth/login", json={"username": "boss", "password": STRONG})
    assert r.status_code == 423 and r.json()["detail"]["code"] == "account_locked"  # even the right password
    # a second admin can unlock it
    r = anon.post("/api/users", json={"username": "boss2", "display_name": "B2", "role": "admin", "password": "Other-pass-77"},
                  headers=bearer(tok))
    assert r.status_code == 201 and r.json()["temporary_password"] is None
    boss_id = next(u["id"] for u in anon.get("/api/users", headers=bearer(tok)).json()["users"] if u["username"] == "boss")
    assert anon.get("/api/users", headers=bearer(tok)).json()["users"][0]["locked"] in (True, False)
    assert anon.post(f"/api/users/{boss_id}/unlock", headers=bearer(tok)).json()["locked"] is False
    login(anon, "boss", STRONG)


@pytest.mark.integration
def test_ip_rate_limit(client, anon, monkeypatch):
    make_admin(client, anon)
    monkeypatch.setattr(get_settings(), "login_ip_max_failures", 3)
    for i in range(3):
        login(anon, f"ghost{i}", "wrong-password-1", 401)
    r = anon.post("/api/auth/login", json={"username": "boss", "password": STRONG})
    assert r.status_code == 429 and "Retry-After" in r.headers


@pytest.mark.integration
def test_forced_password_change_and_logout_revokes(client, anon):
    tok = make_admin(client, anon)
    r = anon.post("/api/users", json={"username": "viewer1", "display_name": "V", "role": "viewer"}, headers=bearer(tok)).json()
    temp = r["temporary_password"]
    assert temp and r["user"]["must_change_password"] is True
    vtok = login(anon, "viewer1", temp)["access_token"]
    me = anon.get("/api/auth/me", headers=bearer(vtok)).json()
    assert me["must_change_password"] is True
    r = anon.get("/api/datasets", headers=bearer(vtok))
    assert r.status_code == 403 and r.json()["detail"]["code"] == "password_change_required"
    bad = anon.post("/api/auth/change-password", json={"current_password": temp, "new_password": "12345678"}, headers=bearer(vtok))
    assert bad.status_code == 422
    wrong = anon.post("/api/auth/change-password", json={"current_password": "nope-nope", "new_password": STRONG}, headers=bearer(vtok))
    assert wrong.status_code == 400
    r = anon.post("/api/auth/change-password", json={"current_password": temp, "new_password": STRONG}, headers=bearer(vtok))
    new = r.json()["access_token"]
    assert anon.get("/api/datasets", headers=bearer(vtok)).status_code == 401  # old token revoked
    assert anon.get("/api/datasets", headers=bearer(new)).status_code == 200
    assert anon.delete("/api/data", headers=bearer(new)).status_code == 403  # viewer is still read-only
    assert anon.post("/api/auth/logout", headers=bearer(new)).status_code == 200
    assert anon.get("/api/datasets", headers=bearer(new)).status_code == 401


# ======================================================================== user management
@pytest.mark.integration
def test_user_management_is_admin_only_and_safe(client, anon):
    tok = make_admin(client, anon)
    load(ds.valid())
    users = anon.get("/api/users", headers=bearer(tok)).json()
    assert {t["id"] for t in users["teachers"]} == {"T1", "T2", "T3"} and {c["id"] for c in users["classes"]} == {"A", "B"}
    assert all("hash" not in k for u in users["users"] for k in u) and "$2" not in str(users)
    for body, code in (({"username": "xx1", "display_name": "x", "role": "teacher", "teacher_id": "NOPE"}, "bad_link"),
                       ({"username": "xx2", "display_name": "x", "role": "student"}, "bad_link"),
                       ({"username": "Bad Name!", "display_name": "x", "role": "viewer"}, "bad_username"),
                       ({"username": "boss", "display_name": "x", "role": "viewer"}, "username_taken"),
                       ({"username": "xx3", "display_name": "x", "role": "viewer", "password": "password"}, "weak_password")):
        r = anon.post("/api/users", json=body, headers=bearer(tok))
        assert r.json()["detail"]["code"] == code, (body, r.text)
    t = anon.post("/api/users", json={"username": "Teacher.T1", "display_name": "ครู 1", "role": "teacher", "teacher_id": "T1"},
                  headers=bearer(tok)).json()
    assert t["user"]["username"] == "teacher.t1" and t["user"]["scope"]["name"] == "Teacher Math"
    ttemp = t["temporary_password"]
    ttok = login(anon, "teacher.t1", ttemp)["access_token"]
    ttok = anon.post("/api/auth/change-password", json={"current_password": ttemp, "new_password": STRONG},
                     headers=bearer(ttok)).json()["access_token"]
    # a teacher can never manage users
    assert anon.get("/api/users", headers=bearer(ttok)).status_code == 403
    assert anon.post("/api/users", json={"username": "hack", "display_name": "h", "role": "admin"}, headers=bearer(ttok)).status_code == 403
    # the last / own admin cannot be removed
    me_id = anon.get("/api/auth/me", headers=bearer(tok)).json()["account_id"]
    r = anon.patch(f"/api/users/{me_id}", json={"active": False}, headers=bearer(tok))
    assert r.status_code == 409
    # deactivating signs the account out immediately and blocks login
    uid = t["user"]["id"]
    assert anon.patch(f"/api/users/{uid}", json={"active": False}, headers=bearer(tok)).json()["active"] is False
    assert anon.get("/api/timetable", headers=bearer(ttok)).status_code == 401
    assert anon.post("/api/auth/login", json={"username": "teacher.t1", "password": STRONG}).status_code == 403
    # reset password -> temporary password, must change again; accounts are never deleted
    assert anon.patch(f"/api/users/{uid}", json={"active": True}, headers=bearer(tok)).status_code == 200
    r = anon.post(f"/api/users/{uid}/reset-password", json={}, headers=bearer(tok)).json()
    assert r["temporary_password"] and r["user"]["must_change_password"] is True
    assert anon.delete(f"/api/users/{uid}", headers=bearer(tok)).status_code == 405
    # role change re-validates the link
    r = anon.patch(f"/api/users/{uid}", json={"role": "student"}, headers=bearer(tok))
    assert r.status_code == 422
    assert anon.patch(f"/api/users/{uid}", json={"role": "student", "class_id": "B"}, headers=bearer(tok)).json()["scope"]["id"] == "B"
    # the audit log records account actions without passwords
    log = anon.get("/api/audit", headers=bearer(tok)).json()
    actions = {a["action"] for a in log}
    assert {"user.create", "user.update", "user.reset_password", "auth.login"} <= actions
    assert STRONG not in str(log) and ttemp not in str(log)


@pytest.mark.integration
def test_admin_sets_a_users_password(client, anon):
    """Admin can type a new password for another account (not only generate one), choose whether it must be
    changed at the next login, and cannot use this to bypass their own current-password check."""
    tok = make_admin(client, anon)
    adm = bearer(tok)
    r = anon.post("/api/users", json={"username": "office1", "display_name": "ธุรการ", "role": "viewer"}, headers=adm).json()
    uid, temp = r["user"]["id"], r["temporary_password"]
    old = login(anon, "office1", temp)["access_token"]
    chosen = "Mango-desk-42"

    # typed password, user may keep it -> no forced change, old login token revoked, lock cleared
    r = anon.post(f"/api/users/{uid}/reset-password", json={"password": chosen, "must_change": False}, headers=adm)
    assert r.status_code == 200, r.text
    assert r.json()["temporary_password"] is None and r.json()["user"]["must_change_password"] is False
    assert anon.get("/api/auth/me", headers=bearer(old)).status_code == 401
    login(anon, "office1", temp, status=401)
    me = login(anon, "office1", chosen)["me"]
    assert me["must_change_password"] is False

    # typed password that must be changed at the next login
    r = anon.post(f"/api/users/{uid}/reset-password", json={"password": "Pear-chair-77", "must_change": True}, headers=adm).json()
    assert r["user"]["must_change_password"] is True
    # a generated password is always temporary, even if must_change=False is sent
    r = anon.post(f"/api/users/{uid}/reset-password", json={"must_change": False}, headers=adm).json()
    assert r["temporary_password"] and r["user"]["must_change_password"] is True

    # weak password refused, own account refused (use change-password with the current password instead)
    bad = anon.post(f"/api/users/{uid}/reset-password", json={"password": "12345678"}, headers=adm)
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "weak_password"
    me_id = anon.get("/api/auth/me", headers=adm).json()["account_id"]
    own = anon.post(f"/api/users/{me_id}/reset-password", json={"password": chosen}, headers=adm)
    assert own.status_code == 409 and own.json()["detail"]["code"] == "own_account"

    # not an Admin -> refused; the audit log never contains the passwords
    vtok = login(anon, "office1", r["temporary_password"])["access_token"]
    assert anon.post(f"/api/users/{me_id}/reset-password", json={}, headers=bearer(vtok)).status_code == 403
    log = str(anon.get("/api/audit", headers=adm).json())
    assert "user.reset_password" in log and chosen not in log and "Pear-chair-77" not in log


# ======================================================================== teacher / student scope
@pytest.mark.integration
@pytest.mark.solver
def test_teacher_and_student_see_only_their_timetable(client, anon):
    tok = make_admin(client, anon)
    load(related_dataset())
    schedule(anon, bearer(tok))

    def account(username, **body):
        r = anon.post("/api/users", json={"username": username, "display_name": username, **body}, headers=bearer(tok)).json()
        t = login(anon, username, r["temporary_password"])["access_token"]
        return anon.post("/api/auth/change-password", json={"current_password": r["temporary_password"], "new_password": STRONG},
                         headers=bearer(t)).json()["access_token"]

    t3 = bearer(account("teacher3", role="teacher", teacher_id="T3"))
    sb = bearer(account("student.b", role="student", class_id="B"))
    full = anon.get("/api/timetable", headers=bearer(tok)).json()
    assert {e["class_id"] for e in full["entries"]} == {"A", "B"}

    tt = anon.get("/api/timetable", headers=t3).json()
    assert tt["scope"]["type"] == "teacher" and tt["scope"]["related_groups"] == ["A"]
    assert tt["entries"] and all(e["teacher_id"] == "T3" or e["class_id"] == "A" for e in tt["entries"])
    assert not any(e["class_id"] == "B" for e in tt["entries"])
    # filters cannot widen the scope
    assert anon.get("/api/timetable?group=B", headers=t3).json()["entries"] == []
    # a teacher never picks another teacher's timetable (class timetables of their groups stay visible)
    r = anon.get("/api/timetable?teacher=T1", headers=t3)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "own_teacher_only"
    assert [t["id"] for t in tt["options"]["teachers"]] == ["T3"]
    assert anon.get("/api/timetable?teacher=T3", headers=t3).status_code == 200

    st = anon.get("/api/timetable", headers=sb).json()
    assert st["scope"] == {"type": "group", "id": "B", "name": "Class B", "found": True, "related_groups": []}
    assert st["entries"] and all(e["class_id"] == "B" for e in st["entries"])
    assert anon.get("/api/timetable?group=A", headers=sb).json()["entries"] == []

    # exports are scoped the same way
    r = anon.get("/api/export/csv?view=full", headers=sb)
    assert r.status_code == 200 and int(r.headers["X-Export-Rows"]) == len(st["entries"])
    assert anon.get("/api/export/xlsx", headers=sb).status_code == 403  # format not allowed for non-admin
    # everything else is closed to teacher / student accounts (deny by default)
    for path in ("/api/overview", "/api/datasets", "/api/analytics", "/api/history", "/api/schedules", "/api/versions",
                 "/api/copilot/status", "/api/audit", "/api/share", "/api/dashboard", "/api/validation"):
        for h in (t3, sb):
            assert anon.get(path, headers=h).status_code == 403, path
    # น้องไทม์ AI is open to them, but read-only and own-data only (see test_copilot_personal.py)
    assert anon.post("/api/copilot/chat", json={"message": "hi"}, headers=sb).json()["status"] == "clarify"
    assert anon.delete("/api/data", headers=t3).status_code == 403
    fv = full.get("version_id") or 1
    assert anon.get(f"/api/timetable?version_id={fv}", headers=sb).status_code == 403
    # QR / public viewer links still work without any login
    link = anon.post("/api/share", json={"scope_type": "group", "scope_id": "A"}, headers=bearer(tok)).json()
    pub = anon.get(f"/api/public/{link['token']}")
    assert pub.status_code == 200 and all(e["class_id"] == "A" for e in pub.json()["entries"])


@pytest.mark.integration
@pytest.mark.solver
def test_teacher_and_student_export_only_their_own_timetable(client, anon):
    tok = make_admin(client, anon)
    load(related_dataset())
    schedule(anon, bearer(tok))

    def account(username, **body):
        r = anon.post("/api/users", json={"username": username, "display_name": username, **body}, headers=bearer(tok)).json()
        t = login(anon, username, r["temporary_password"])["access_token"]
        return anon.post("/api/auth/change-password", json={"current_password": r["temporary_password"], "new_password": STRONG},
                         headers=bearer(t)).json()["access_token"]

    def csv_rows(r):
        import csv
        import io
        return list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))

    t3 = bearer(account("teacher3", role="teacher", teacher_id="T3"))
    sb = bearer(account("student.b", role="student", class_id="B"))
    all_t3 = [e for e in anon.get("/api/timetable", headers=bearer(tok)).json()["entries"] if e["teacher_id"] == "T3"]
    # teacher: "my timetable" = own teaching timetable only (not the class timetable, not other teachers)
    for view in ("full", "teacher"):
        r = anon.get(f"/api/export/csv?view={view}", headers=t3)
        assert r.status_code == 200 and int(r.headers["X-Export-Rows"]) == len(all_t3), view
        rows = csv_rows(r)
        assert rows and len(rows) == len(all_t3)
        assert "next-class-teacher-T3-" in r.headers["content-disposition"]
        assert anon.get(f"/api/export/pdf?view={view}", headers=t3).status_code == 200
    # ... plus the class timetables of the groups they teach
    r = anon.get("/api/export/csv?view=group", headers=t3)
    assert r.status_code == 200 and int(r.headers["X-Export-Rows"]) > len(all_t3)
    assert anon.get("/api/export/csv?view=room", headers=t3).status_code == 403
    assert anon.get("/api/export/pdf?view=full&teacher=T1", headers=t3).status_code == 403
    # student: only the own group's timetable
    for view in ("full", "group"):
        r = anon.get(f"/api/export/pdf?view={view}", headers=sb)
        assert r.status_code == 200 and "next-class-group-B-" in r.headers["content-disposition"], view
    for view in ("teacher", "room"):
        assert anon.get(f"/api/export/csv?view={view}", headers=sb).status_code == 403, view


@pytest.mark.integration
def test_static_api_tokens_still_work_with_accounts(client, anon, monkeypatch):
    make_admin(client, anon)
    monkeypatch.setattr(get_settings(), "admin_token", "A" * 32)
    monkeypatch.setattr(get_settings(), "viewer_token", "V" * 32)
    assert anon.get("/api/datasets", headers=bearer("V" * 32)).status_code == 200
    assert anon.get("/api/users", headers=bearer("A" * 32)).status_code == 200
    tok = login(anon, "boss", STRONG)["access_token"]
    assert anon.get("/api/users", headers=bearer(tok)).status_code == 200


@pytest.mark.unit
def test_production_accepts_jwt_secret_instead_of_tokens():
    from app.config import Settings
    assert Settings(_env_file=None, environment="production", jwt_secret="s" * 40, cors_origins="").production_problems() == []
    assert Settings(_env_file=None, environment="production", jwt_secret="short", cors_origins="").production_problems()
    assert Settings(_env_file=None, environment="production", admin_token="a" * 32, cors_origins="").production_problems()


@pytest.mark.integration
def test_create_admin_cli(client, capsys, monkeypatch):
    import io

    from app.create_admin import main
    monkeypatch.setattr("sys.stdin", io.StringIO("12345678\n"))
    assert main(["--username", "root", "--password-stdin"]) == 1  # weak password refused
    monkeypatch.setattr("sys.stdin", io.StringIO(STRONG + "\n"))
    assert main(["--username", "root", "--password-stdin", "--name", "Root"]) == 0
    assert main(["--username", "root", "--generate"]) == 1  # exists, needs --reset
    assert main(["--username", "root", "--generate", "--reset"]) == 0
    out = capsys.readouterr().out
    assert "รหัสผ่านชั่วคราว" in out
    with SessionLocal() as db:
        acc = db.query(models.UserAccount).filter_by(username="root").one()
        assert acc.role == "admin" and acc.must_change_password is True


def test_web_setup_creates_first_admin_once(client, anon, monkeypatch):
    assert anon.get("/api/auth/setup").json() == {"needs_setup": True, "allowed": True}
    weak = anon.post("/api/auth/setup", json={"username": "admin", "password": "12345678"})
    assert weak.status_code == 422 and weak.json()["detail"]["code"] == "weak_password"
    r = anon.post("/api/auth/setup", json={"username": "Admin", "display_name": "ฝ่ายวิชาการ", "password": STRONG})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["me"]["role"] == "admin" and body["me"]["mode"] == "account" and not body["me"]["must_change_password"]
    assert anon.get("/api/auth/me", headers=bearer(body["access_token"])).json()["username"] == "admin"
    # Setup closes for good: no second "first admin", dev headers stop working, normal login works.
    assert anon.get("/api/auth/setup").json() == {"needs_setup": False, "allowed": False}
    again = anon.post("/api/auth/setup", json={"username": "other", "password": STRONG})
    assert again.status_code == 409 and again.json()["detail"]["code"] == "already_setup"
    assert anon.get("/api/auth/me", headers=ADMIN_DEV).status_code == 401
    login(anon, "admin", STRONG)


def test_web_setup_disabled_in_production(client, anon, monkeypatch):
    monkeypatch.setattr(type(get_settings()), "is_production", property(lambda self: True))
    assert anon.get("/api/auth/setup").json() == {"needs_setup": True, "allowed": False}
    r = anon.post("/api/auth/setup", json={"username": "admin", "password": STRONG})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "setup_disabled"


def test_login_tab_must_match_account_role(client, anon):
    make_admin(client, anon)
    for tab in ("admin", None):
        body = {"username": "boss", "password": STRONG} | ({"login_as": tab} if tab else {})
        assert anon.post("/api/auth/login", json=body).status_code == 200
    # right password on the wrong tab = exactly the same answer as a wrong password / unknown user (no token)
    answers = []
    for user, pw in (("boss", STRONG), ("boss", "wrong-pass-1"), ("nobody", STRONG)):
        res = anon.post("/api/auth/login", json={"username": user, "password": pw, "login_as": "teacher"})
        assert "access_token" not in res.json()
        answers.append((res.status_code, res.json()))
    assert answers[0] == answers[1] == answers[2]
    assert answers[0][0] == 401 and answers[0][1]["detail"]["code"] == "bad_credentials"


def test_wrong_tab_counts_as_failed_login(client, anon, monkeypatch):
    make_admin(client, anon)
    monkeypatch.setattr(get_settings(), "login_max_failures", 3)
    for _ in range(3):
        r = anon.post("/api/auth/login", json={"username": "boss", "password": STRONG, "login_as": "student"})
        assert r.status_code == 401
    locked = anon.post("/api/auth/login", json={"username": "boss", "password": STRONG, "login_as": "admin"})
    assert locked.status_code == 423
    with SessionLocal() as db:
        reasons = [a.details.get("reason") for a in db.query(models.AuditLog).filter(models.AuditLog.action == "auth.login",
                                                                                     models.AuditLog.outcome == "failed")]
    assert "wrong_role" in reasons


def test_initial_admin_from_env_only_when_no_accounts(client, anon):
    from app.create_admin import ensure_initial_admin
    from app.config import Settings

    s = Settings(_env_file=None, initial_admin_username="Owner", initial_admin_password=STRONG)
    with SessionLocal() as db:
        assert ensure_initial_admin(db, s) is True
        assert ensure_initial_admin(db, s) is False          # an account exists now: never touched again
        acc = db.query(models.UserAccount).filter_by(username="owner").one()
        assert acc.role == "admin" and acc.must_change_password
    body = login(anon, "owner", STRONG)
    assert body["access_token"]
    weak = Settings(_env_file=None, initial_admin_username="x2", initial_admin_password="short")
    with SessionLocal() as db:
        db.query(models.UserAccount).delete()
        db.commit()
        assert ensure_initial_admin(db, weak) is False       # weak password: refused, nothing created
        assert db.query(models.UserAccount).count() == 0
