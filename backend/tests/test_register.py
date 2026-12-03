"""Self-registration on the login page: a student can sign in at once (linked to the chosen class group),
a teacher waits until an Admin approves the account and links it to a teacher in the data."""
import pytest

from app.accounts import register_limiter
from app.config import get_settings

from . import scheduling_datasets as ds
from .test_accounts import STRONG, anon, bearer, fast_hashing, login, make_admin  # noqa: F401  (fixtures)
from .test_schedule_api import load


@pytest.fixture(autouse=True)
def fresh_register_limiter():
    register_limiter.reset()
    yield
    register_limiter.reset()


def body(**kw):
    b = {"role": "student", "first_name": "สมชาย", "last_name": "ใจดี", "phone": "081-234-5678",
         "email": "Somchai@School.ac.th", "password": STRONG, "class_id": "A"}
    b.update(kw)
    return b


@pytest.mark.integration
def test_registration_closed_until_an_admin_exists(client, anon):
    assert anon.get("/api/auth/register").json() == {"enabled": False, "classes": []}
    r = anon.post("/api/auth/register", json=body())
    assert r.status_code == 403 and r.json()["detail"]["code"] == "registration_closed"


@pytest.mark.integration
def test_student_registers_and_is_signed_in(client, anon):
    make_admin(client, anon)
    load(ds.valid())
    opts = anon.get("/api/auth/register").json()
    assert opts["enabled"] and {c["id"] for c in opts["classes"]} == {"A", "B"}
    r = anon.post("/api/auth/register", json=body())
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["status"] == "active" and out["username"] == "somchai@school.ac.th"
    assert out["me"]["role"] == "student" and out["me"]["scope"]["id"] == "A" and not out["me"]["must_change_password"]
    # the same e-mail and password work on the login page, on the student tab
    assert login(anon, "somchai@school.ac.th", STRONG)["me"]["user"] == "สมชาย ใจดี"
    # the e-mail cannot register twice
    r = anon.post("/api/auth/register", json=body(email="SOMCHAI@school.ac.th"))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "email_taken"


@pytest.mark.integration
def test_registration_validates_every_field(client, anon):
    make_admin(client, anon)
    load(ds.valid())
    for kw, code in (({"first_name": "  "}, "bad_name"), ({"last_name": ""}, "bad_name"),
                     ({"phone": "12ab"}, "bad_phone"), ({"phone": "123"}, "bad_phone"),
                     ({"email": "not-an-email"}, "bad_email"), ({"email": "a+b@x.com"}, "bad_email"),
                     ({"password": "12345678"}, "weak_password"),
                     ({"class_id": None}, "bad_link"), ({"class_id": "NOPE"}, "bad_link")):
        r = anon.post("/api/auth/register", json=body(**kw))
        assert r.status_code in (409, 422) and r.json()["detail"]["code"] == code, (kw, r.text)
    r = anon.post("/api/auth/register", json=body(role="admin"))
    assert r.status_code == 422      # only teacher / student can register themselves


@pytest.mark.integration
def test_teacher_waits_for_admin_approval(client, anon):
    tok = make_admin(client, anon)
    load(ds.valid())
    r = anon.post("/api/auth/register", json=body(role="teacher", email="kru.a@school.ac.th", class_id=None))
    assert r.status_code == 201 and r.json() == {"status": "pending", "username": "kru.a@school.ac.th"}
    r = anon.post("/api/auth/login", json={"username": "kru.a@school.ac.th", "password": STRONG, "login_as": "teacher"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "account_pending"

    users = anon.get("/api/users", headers=bearer(tok)).json()["users"]
    acc = next(u for u in users if u["username"] == "kru.a@school.ac.th")
    assert acc["approval"] == "pending" and not acc["active"] and acc["phone"] == "0812345678"
    assert acc["email"] == "kru.a@school.ac.th" and acc["display_name"] == "สมชาย ใจดี"
    # turning it on without linking a teacher is refused
    r = anon.patch(f"/api/users/{acc['id']}", json={"active": True}, headers=bearer(tok))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_link"
    # only an Admin can approve
    assert anon.post(f"/api/users/{acc['id']}/approve", json={"teacher_id": "T1"}).status_code in (401, 403)
    r = anon.post(f"/api/users/{acc['id']}/approve", json={"teacher_id": "NOPE"}, headers=bearer(tok))
    assert r.json()["detail"]["code"] == "bad_link"
    r = anon.post(f"/api/users/{acc['id']}/approve", json={"teacher_id": "T1"}, headers=bearer(tok))
    assert r.status_code == 200 and r.json()["active"] and r.json()["approval"] is None and r.json()["teacher_id"] == "T1"
    me = login(anon, "kru.a@school.ac.th", STRONG)["me"]
    assert me["role"] == "teacher" and me["scope"]["id"] == "T1"


@pytest.mark.integration
def test_admin_rejects_a_teacher(client, anon):
    tok = make_admin(client, anon)
    load(ds.valid())
    anon.post("/api/auth/register", json=body(role="teacher", email="kru.b@school.ac.th"))
    uid = next(u["id"] for u in anon.get("/api/users", headers=bearer(tok)).json()["users"] if u["username"] == "kru.b@school.ac.th")
    r = anon.post(f"/api/users/{uid}/reject", headers=bearer(tok))
    assert r.status_code == 200 and r.json()["approval"] == "rejected" and not r.json()["active"]
    r = anon.post("/api/auth/login", json={"username": "kru.b@school.ac.th", "password": STRONG})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "account_rejected"
    assert anon.post(f"/api/users/{uid}/reject", headers=bearer(tok)).status_code == 409


@pytest.mark.integration
def test_registration_can_be_turned_off_and_is_rate_limited(client, anon, monkeypatch):
    make_admin(client, anon)
    load(ds.valid())
    monkeypatch.setattr(get_settings(), "allow_registration", False)
    assert anon.get("/api/auth/register").json()["enabled"] is False
    assert anon.post("/api/auth/register", json=body()).json()["detail"]["code"] == "registration_closed"
    monkeypatch.setattr(get_settings(), "allow_registration", True)
    monkeypatch.setattr(get_settings(), "register_ip_max_per_hour", 2)
    codes = [anon.post("/api/auth/register", json=body(email=f"s{i}@school.ac.th")).status_code for i in range(3)]
    assert codes == [201, 201, 429]


def test_registration_is_off_by_default_in_production(client, anon, monkeypatch):
    make_admin(client, anon)
    monkeypatch.setattr(get_settings(), "allow_registration", None)
    assert get_settings().registration_enabled is True            # local development: on
    monkeypatch.setattr(type(get_settings()), "is_production", property(lambda self: True))
    assert get_settings().registration_enabled is False           # production: off unless ALLOW_REGISTRATION=true
    assert anon.get("/api/auth/register").json()["enabled"] is False
    monkeypatch.setattr(get_settings(), "allow_registration", True)
    assert get_settings().registration_enabled is True
