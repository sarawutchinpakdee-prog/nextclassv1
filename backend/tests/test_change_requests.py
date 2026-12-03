"""Teacher change requests: conflict check before sending, Admin approve (timetable changes as a new version) /
reject, teacher sees only their own requests and status. Real accounts (JWT), real solver + validator."""
import pytest

from . import scheduling_datasets as ds
from .test_accounts import STRONG, bearer, login, make_admin, schedule
from .test_schedule_api import load

pytestmark = [pytest.mark.integration, pytest.mark.solver]


@pytest.fixture(autouse=True)
def fast_hashing(monkeypatch):
    from app.accounts import ip_limiter
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "bcrypt_rounds", 4)
    ip_limiter.reset()
    yield
    ip_limiter.reset()


@pytest.fixture()
def world(client):
    from fastapi.testclient import TestClient
    from app.main import app
    anon = TestClient(app)
    tok = make_admin(client, anon)
    adm = bearer(tok)
    load(ds.valid())
    schedule(anon, adm)
    runs = anon.get("/api/history", headers=adm).json()["runs"]
    assert anon.post("/api/versions/adopt", json={"run_id": runs[0]["id"]}, headers=adm).status_code == 201

    def account(username, **body):
        r = anon.post("/api/users", json={"username": username, "display_name": username, **body}, headers=adm).json()
        t = login(anon, username, r["temporary_password"])["access_token"]
        return bearer(anon.post("/api/auth/change-password", json={"current_password": r["temporary_password"], "new_password": STRONG},
                                headers=bearer(t)).json()["access_token"])

    return anon, adm, account("teach1", role="teacher", teacher_id="T1"), account("teach3", role="teacher", teacher_id="T3")


def _ok_target(c, h, eid):
    slots = c.get(f"/api/change-requests/options?entry_id={eid}", headers=h).json()["slots"]
    return next((s for s, v in slots.items() if v["status"] == "ok"), None), slots


def test_teacher_request_then_admin_approves(world):
    c, adm, t1, _ = world
    mine = [e for e in c.get("/api/timetable", headers=t1).json()["entries"] if e["teacher_id"] == "T1"]
    target = eid = None
    for e in mine:
        target, _ = _ok_target(c, t1, e["id"])
        if target:
            eid = e["id"]
            break
    assert target, "T1 should have at least one lesson that can move"
    chk = c.post("/api/change-requests/check", json={"entry_id": eid, "to_slot_id": target}, headers=t1).json()
    assert chk["ok"] is True
    # reason is required
    assert c.post("/api/change-requests", json={"entry_id": eid, "to_slot_id": target, "reason": ""}, headers=t1).status_code == 422
    r = c.post("/api/change-requests", json={"entry_id": eid, "to_slot_id": target, "reason": "ติดประชุม"}, headers=t1)
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert r.json()["status"] == "pending"
    # one pending request per lesson
    assert c.post("/api/change-requests", json={"entry_id": eid, "to_slot_id": target, "reason": "ซ้ำ"}, headers=t1).status_code == 409
    # admin sees it, teacher cannot approve
    lst = c.get("/api/change-requests?status=pending", headers=adm).json()
    assert [x["id"] for x in lst["requests"]] == [rid] and lst["counts"]["pending"] == 1 and lst["can_decide"]
    assert c.post(f"/api/change-requests/{rid}/approve", headers=t1).status_code == 403
    versions = len(c.get("/api/history", headers=adm).json()["versions"])
    r = c.post(f"/api/change-requests/{rid}/approve", json={"note": "ok"}, headers=adm)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved" and r.json()["applied_version_id"]
    hist = c.get("/api/history", headers=adm).json()
    assert len(hist["versions"]) == versions + 1 and hist["versions"][0]["source"] == "request"
    aid = eid.split("@")[0]
    assert any(e["assignment_id"] == aid and e["slot_id"] == target for e in c.get("/api/timetable", headers=adm).json()["entries"])
    # the teacher sees the status
    mine = c.get("/api/change-requests", headers=t1).json()["requests"]
    assert mine[0]["id"] == rid and mine[0]["status"] == "approved"
    # decided requests cannot be decided again
    assert c.post(f"/api/change-requests/{rid}/reject", headers=adm).status_code == 409


def test_conflicting_request_cannot_be_sent(world):
    c, adm, _, t3 = world
    eng = next(e for e in c.get("/api/timetable", headers=t3).json()["entries"] if e["teacher_id"] == "T3")
    # T3 is unavailable all Tuesday
    chk = c.post("/api/change-requests/check", json={"entry_id": eng["id"], "to_slot_id": "TUE-1"}, headers=t3).json()
    assert chk["ok"] is False and any(v["constraint_id"] == "H08" for v in chk["violations"])
    r = c.post("/api/change-requests", json={"entry_id": eng["id"], "to_slot_id": "TUE-1", "reason": "ขอย้าย"}, headers=t3)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "conflict"
    assert c.get("/api/change-requests", headers=adm).json()["requests"] == []


def test_teacher_only_own_lessons_and_requests(world):
    c, adm, t1, t3 = world
    other = next(e for e in c.get("/api/timetable", headers=adm).json()["entries"] if e["teacher_id"] == "T2")
    r = c.post("/api/change-requests/check", json={"entry_id": other["id"], "to_slot_id": "MON-1"}, headers=t1)
    assert r.status_code == 403
    assert c.get(f"/api/change-requests/options?entry_id={other['id']}", headers=t1).status_code == 403
    # make a request as T1, T3 must not see or cancel it
    e = next(x for x in c.get("/api/timetable", headers=t1).json()["entries"] if x["teacher_id"] == "T1")
    target, _ = _ok_target(c, t1, e["id"])
    if target is None:
        pytest.skip("no free period for T1 in this solution")
    rid = c.post("/api/change-requests", json={"entry_id": e["id"], "to_slot_id": target, "reason": "ไปอบรม"}, headers=t1).json()["id"]
    assert c.get("/api/change-requests", headers=t3).json()["requests"] == []
    assert c.post(f"/api/change-requests/{rid}/cancel", headers=t3).status_code == 404
    r = c.post(f"/api/change-requests/{rid}/cancel", headers=t1)
    assert r.status_code == 200 and r.json()["status"] == "cancelled"


def test_reject_and_stale_approval(world):
    c, adm, t1, _ = world
    e = next(x for x in c.get("/api/timetable", headers=t1).json()["entries"] if x["teacher_id"] == "T1")
    target, slots = _ok_target(c, t1, e["id"])
    if target is None:
        pytest.skip("no free period for T1 in this solution")
    rid = c.post("/api/change-requests", json={"entry_id": e["id"], "to_slot_id": target, "reason": "ไปอบรม"}, headers=t1).json()["id"]
    # admin moves that same lesson by hand first -> approving the old request is refused (stale), nothing changes
    pl = [{"entry_id": e["id"], "slot_id": target, "room_id": slots[target]["room_id"]}]
    if slots[target]["mode"] == "swap":
        pl.append({"entry_id": slots[target]["partner"], "slot_id": e["slot_id"]})
    assert c.post("/api/manual-edit/apply", json={"placements": pl}, headers=adm).status_code == 201
    r = c.post(f"/api/change-requests/{rid}/approve", headers=adm)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "stale"
    r = c.post(f"/api/change-requests/{rid}/reject", json={"note": "ย้ายให้แล้ว"}, headers=adm)
    assert r.status_code == 200 and r.json()["status"] == "rejected" and r.json()["decision_note"] == "ย้ายให้แล้ว"


def test_students_and_viewers_have_no_access(world):
    c, adm, _, _ = world
    from fastapi.testclient import TestClient  # noqa: F401
    r = c.post("/api/users", json={"username": "stud", "display_name": "s", "role": "student", "class_id": "A"}, headers=adm).json()
    t = login(c, "stud", r["temporary_password"])["access_token"]
    s = bearer(c.post("/api/auth/change-password", json={"current_password": r["temporary_password"], "new_password": STRONG},
                      headers=bearer(t)).json()["access_token"])
    assert c.get("/api/change-requests", headers=s).status_code == 403


def test_clash_after_request_can_be_approved_with_the_suggested_fix(world):
    """The data changes after a request is sent, so it now clashes: the Admin gets a suggested fix (free room /
    nearest free period) and can approve with it."""
    from app import models
    from app.database import SessionLocal

    c, adm, t1, _ = world
    x = target = None
    for e in (e for e in c.get("/api/timetable", headers=adm).json()["entries"] if e["teacher_id"] == "T1"):
        target, slots = _ok_target(c, t1, e["id"])
        if target:
            x = e
            break
    if x is None:
        pytest.skip("no free period for T1 in this solution")
    rid = c.post("/api/change-requests", json={"entry_id": x["id"], "to_slot_id": target, "reason": "ไปอบรม"}, headers=t1).json()["id"]
    # meanwhile the requested room became unusable: TINY seats 10, the group has 30 -> room clash (H10)
    with SessionLocal() as db:
        db.get(models.ChangeRequest, rid).to_room_id = "TINY"
        db.commit()
    r = c.post(f"/api/change-requests/{rid}/approve", headers=adm)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "conflict"
    assert c.post(f"/api/change-requests/{rid}/suggest", headers=t1).status_code == 403
    s = c.post(f"/api/change-requests/{rid}/suggest", headers=adm)
    assert s.status_code == 200, s.text
    s = s.json()
    assert s["usable"] and s["changes"][0]["how"] == "room" and s["to"]["slot_id"] == target and s["to"]["room_id"] != "TINY"
    r = c.post(f"/api/change-requests/{rid}/approve", json={"use_suggestion": True}, headers=adm)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "approved" and "แนะนำ" in body["decision_note"] and body["to"]["room_id"] == s["to"]["room_id"]
    aid = x["id"].split("@")[0]
    assert any(e["assignment_id"] == aid and e["slot_id"] == target and e["room_id"] == s["to"]["room_id"]
               for e in c.get("/api/timetable", headers=adm).json()["entries"])
