"""Teacher leave + substitute teaching: lessons on the leave day become substitution slots, suggestions only list
teachers who are really free (no own lesson, not unavailable, not on leave, not covering another lesson), the
Admin confirms one, and teachers / students see it on their timetable. Real accounts, solver and validator."""
from datetime import timedelta

import pytest

from .test_change_requests import fast_hashing, world  # noqa: F401  (fixtures)
from .test_accounts import STRONG, bearer, login

pytestmark = [pytest.mark.integration, pytest.mark.solver]


def _next(day_idx: int):
    from app.substitutions import today
    t = today()
    return t + timedelta(days=(day_idx - t.weekday()) % 7 or 7)


def _account(c, adm, username, **body):
    r = c.post("/api/users", json={"username": username, "display_name": username, **body}, headers=adm).json()
    t = login(c, username, r["temporary_password"])["access_token"]
    return bearer(c.post("/api/auth/change-password", json={"current_password": r["temporary_password"], "new_password": STRONG},
                         headers=bearer(t)).json()["access_token"])


def test_leave_suggest_assign_and_show(world):
    c, adm, t1, t3 = world
    monday = _next(0)
    tt = c.get("/api/timetable", headers=adm).json()["entries"]
    t1_mon = [e for e in tt if e["teacher_id"] == "T1" and e["day"] == "MON"]
    r = c.post("/api/substitutions/leaves", json={"teacher_id": "T1", "date": monday.isoformat(), "reason": "ลาป่วย"}, headers=adm)
    assert r.status_code == 201, r.text
    leave = r.json()
    assert leave["day"] == "MON" and len(leave["substitutions"]) == len(t1_mon) and leave["open"] == len(t1_mon)
    if not t1_mon:
        pytest.skip("T1 has no Monday lesson in this solution")
    sub = leave["substitutions"][0]
    # same leave again -> duplicate
    assert c.post("/api/substitutions/leaves", json={"teacher_id": "T1", "date": monday.isoformat()}, headers=adm).status_code == 409

    sug = c.get(f"/api/substitutions/{sub['id']}/suggestions", headers=adm).json()["candidates"]
    busy = {e["teacher_id"] for e in tt if e["slot_id"] == sub["slot_id"]}
    assert all(x["teacher_id"] not in busy and x["teacher_id"] != "T1" for x in sug)
    for t in busy - {"T1"}:   # a teacher with their own lesson then cannot be confirmed
        r = c.post(f"/api/substitutions/{sub['id']}/assign", json={"teacher_id": t}, headers=adm)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "not_free"
    if not sug:
        pytest.skip("nobody free in that period")
    pick = sug[0]["teacher_id"]
    r = c.post(f"/api/substitutions/{sub['id']}/assign", json={"teacher_id": pick, "note": "ฝากสั่งงาน"}, headers=adm)
    assert r.status_code == 200 and r.json()["status"] == "confirmed" and r.json()["substitute_teacher_id"] == pick
    # the same teacher cannot cover two lessons at once (another leave in the same slot)
    other = next((e for e in tt if e["slot_id"] == sub["slot_id"] and e["teacher_id"] not in ("T1", pick)), None)
    if other:
        lv2 = c.post("/api/substitutions/leaves", json={"teacher_id": other["teacher_id"], "date": monday.isoformat()}, headers=adm).json()
        s2 = next(s for s in lv2["substitutions"] if s["slot_id"] == sub["slot_id"])
        assert pick not in [x["teacher_id"] for x in c.get(f"/api/substitutions/{s2['id']}/suggestions", headers=adm).json()["candidates"]]

    # student of that group and the substitute teacher see it on their timetable
    stud = _account(c, adm, "stud.x", role="student", class_id=sub["class_id"])
    shown = c.get("/api/timetable", headers=stud).json()["substitutions"]
    assert any(s["id"] == sub["id"] and s["substitute_teacher_id"] == pick for s in shown)
    subt = _account(c, adm, "sub.teacher", role="teacher", teacher_id=pick)
    assert any(s["id"] == sub["id"] for s in c.get("/api/substitutions/mine", headers=subt).json()["substitutions"])
    assert any(s["id"] == sub["id"] for s in c.get("/api/substitutions/mine", headers=t1).json()["substitutions"])
    # a teacher not involved does not see it
    if pick != "T3" and sub["class_id"] not in {e["class_id"] for e in tt if e["teacher_id"] == "T3"}:
        assert all(s["id"] != sub["id"] for s in c.get("/api/substitutions/mine", headers=t3).json()["substitutions"])

    # unassign, then cancel the whole leave -> nothing shown any more
    assert c.post(f"/api/substitutions/{sub['id']}/unassign", headers=adm).json()["status"] == "open"
    r = c.post(f"/api/substitutions/leaves/{leave['id']}/cancel", headers=adm)
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert all(s["leave_id"] != leave["id"] for s in c.get("/api/timetable", headers=stud).json()["substitutions"])
    assert c.post(f"/api/substitutions/{sub['id']}/assign", json={"teacher_id": pick}, headers=adm).status_code == 409


def test_teacher_on_leave_or_unavailable_is_never_suggested(world):
    c, adm, _, _ = world
    monday, tuesday = _next(0), _next(1)
    # T2 away the whole Monday -> never a Monday substitute
    c.post("/api/substitutions/leaves", json={"teacher_id": "T2", "date": monday.isoformat()}, headers=adm)
    lv = c.post("/api/substitutions/leaves", json={"teacher_id": "T1", "date": monday.isoformat()}, headers=adm).json()
    for s in lv["substitutions"]:
        cands = [x["teacher_id"] for x in c.get(f"/api/substitutions/{s['id']}/suggestions", headers=adm).json()["candidates"]]
        assert "T2" not in cands and "T1" not in cands
        assert c.post(f"/api/substitutions/{s['id']}/assign", json={"teacher_id": "T2"}, headers=adm).status_code == 409
    # T3 is unavailable on Tuesday (hard rule C1) -> never a Tuesday substitute
    lv = c.post("/api/substitutions/leaves", json={"teacher_id": "T1", "date": tuesday.isoformat()}, headers=adm).json()
    for s in lv["substitutions"]:
        cands = [x["teacher_id"] for x in c.get(f"/api/substitutions/{s['id']}/suggestions", headers=adm).json()["candidates"]]
        assert "T3" not in cands


def test_leave_validation_and_permissions(world):
    c, adm, t1, _ = world
    monday = _next(0)
    assert c.post("/api/substitutions/leaves", json={"teacher_id": "NOPE", "date": monday.isoformat()}, headers=adm).status_code == 422
    assert c.post("/api/substitutions/leaves", json={"teacher_id": "T1", "date": monday.isoformat(), "periods": [9]},
                  headers=adm).status_code == 422
    r = c.post("/api/substitutions/leaves", json={"teacher_id": "T1", "date": monday.isoformat(), "periods": [1]}, headers=adm)
    assert r.status_code == 201 and all(s["period"] == 1 for s in r.json()["substitutions"])
    # a different period the same day is fine, the same period is a duplicate
    assert c.post("/api/substitutions/leaves", json={"teacher_id": "T1", "date": monday.isoformat(), "periods": [2]},
                  headers=adm).status_code == 201
    assert c.post("/api/substitutions/leaves", json={"teacher_id": "T1", "date": monday.isoformat(), "periods": [1, 3]},
                  headers=adm).status_code == 409
    assert c.get("/api/substitutions/leaves", headers=t1).status_code == 403
    assert c.post("/api/substitutions/leaves", json={"teacher_id": "T1", "date": monday.isoformat()}, headers=t1).status_code == 403
    lst = c.get("/api/substitutions/leaves", headers=adm).json()
    assert len(lst["leaves"]) == 2 and {t["id"] for t in lst["teachers"]} == {"T1", "T2", "T3"}


# ---------------------------------------------------------------- timetable changes after substitutions exist
def _move(c, adm, e):
    """Move lesson e to any conflict-free period (move or swap) with a manual edit. Returns the new slot or None."""
    tt = c.get("/api/timetable", headers=adm).json()
    t = c.post("/api/manual-edit/targets", json={"entry_id": e["id"]}, headers=adm).json()["slots"]
    for sid, info in t.items():
        if info.get("status") != "ok":
            continue
        pl = [{"entry_id": e["id"], "slot_id": sid, "room_id": info["room_id"]}]
        if info["mode"] == "swap":
            partner = next(x for x in tt["entries"] if x["id"] == info["partner"])
            pl.append({"entry_id": partner["id"], "slot_id": e["slot_id"]})
        r = c.post("/api/manual-edit/apply", json={"placements": pl, "base_version_id": tt["version_id"]}, headers=adm)
        assert r.status_code == 201, r.text
        return sid
    return None


def _leave(c, adm, lid):
    return next(x for x in c.get("/api/substitutions/leaves", headers=adm).json()["leaves"] if x["id"] == lid)


def test_substitutions_follow_a_timetable_change(world):
    c, adm, _, _ = world
    tt = c.get("/api/timetable", headers=adm).json()["entries"]
    def movable(x):
        t = c.post("/api/manual-edit/targets", json={"entry_id": x["id"]}, headers=adm).json()["slots"]
        return any(v.get("status") == "ok" for v in t.values())
    e = next((x for x in tt if movable(x)), None)
    if e is None:
        pytest.skip("no conflict-free move in this solution")
    teacher = e["teacher_id"]
    day_idx = {"MON": 0, "TUE": 1}[e["day"]]
    on = _next(day_idx)
    lv = c.post("/api/substitutions/leaves", json={"teacher_id": teacher, "date": on.isoformat()}, headers=adm).json()
    sub = next(s for s in lv["substitutions"] if s["entry_id"] == e["id"])
    sug = c.get(f"/api/substitutions/{sub['id']}/suggestions", headers=adm).json()["candidates"]
    if sug:
        assert c.post(f"/api/substitutions/{sub['id']}/assign", json={"teacher_id": sug[0]["teacher_id"]}, headers=adm).status_code == 200
    other_open = [s["id"] for s in lv["substitutions"] if s["id"] != sub["id"]]

    new_slot = _move(c, adm, e)
    if new_slot is None:
        pytest.skip("no conflict-free move for this lesson in this solution")
    after = _leave(c, adm, lv["id"])
    new_tt = c.get("/api/timetable", headers=adm).json()["entries"]
    want = {x["id"] for x in new_tt if x["teacher_id"] == teacher and x["day"] == e["day"]}
    live = [s for s in after["substitutions"] if s["status"] != "cancelled"]
    # every lesson of the teacher on the leave day has a slot (new ones were added) ...
    assert want <= {s["entry_id"] for s in live}
    old = next(s for s in after["substitutions"] if s["id"] == sub["id"])
    if sug:
        # ... a confirmed substitute is never dropped silently: it stays, flagged as a conflict
        assert old["status"] == "confirmed" and old["conflict"] and "ย้าย" in old["conflict"]
        assert after["conflicts"] >= 1
    else:
        assert old["status"] == "cancelled"     # an open slot whose lesson moved away is cancelled
    for s in after["substitutions"]:            # open slots of lessons that did not move are untouched
        if s["id"] in other_open and s["entry_id"] in want:
            assert s["status"] != "cancelled"


def test_teacher_going_on_leave_stops_covering(world):
    c, adm, _, _ = world
    tt = c.get("/api/timetable", headers=adm).json()["entries"]
    for day, idx in (("MON", 0), ("TUE", 1)):
        on = _next(idx)
        lv = c.post("/api/substitutions/leaves", json={"teacher_id": "T1", "date": on.isoformat()}, headers=adm).json()
        for s in lv["substitutions"]:
            sug = c.get(f"/api/substitutions/{s['id']}/suggestions", headers=adm).json()["candidates"]
            if not sug:
                continue
            cover = sug[0]["teacher_id"]
            assert c.post(f"/api/substitutions/{s['id']}/assign", json={"teacher_id": cover}, headers=adm).status_code == 200
            r = c.post("/api/substitutions/leaves", json={"teacher_id": cover, "date": on.isoformat(), "periods": [s["period"]]},
                       headers=adm)
            assert r.status_code == 201, r.text
            assert s["id"] in r.json()["reopened"]
            back = next(x for x in _leave(c, adm, lv["id"])["substitutions"] if x["id"] == s["id"])
            assert back["status"] == "open" and back["substitute_teacher_id"] is None
            return
    pytest.skip("nobody free to cover T1 in this solution")
