"""Manual timetable edits (drag & drop / swap): immediate conflict check with the independent validator,
saved as a new version in History. Uses the real solver for the starting timetable."""
import pytest

from . import scheduling_datasets as ds
from .test_phase4_api import ADMIN, VIEWER, gen
from .test_schedule_api import load

pytestmark = [pytest.mark.integration, pytest.mark.solver]


@pytest.fixture()
def cur(client):
    load(ds.valid())
    sid = gen(client)
    r = client.post("/api/versions/adopt", json={"run_id": sid}, headers=ADMIN)
    assert r.status_code == 201, r.text
    tt = client.get("/api/timetable", headers=ADMIN).json()
    return client, tt


def _entry(tt, assignment):
    return next(e for e in tt["entries"] if e["assignment_id"] == assignment)


def test_targets_mark_conflicts_and_allowed_moves(cur):
    c, tt = cur
    eng = _entry(tt, "A-ENG")            # T3 is unavailable all Tuesday (hard rule C1)
    r = c.post("/api/manual-edit/targets", json={"entry_id": eng["id"], "placements": []}, headers=ADMIN)
    assert r.status_code == 200, r.text
    slots = r.json()["slots"]
    assert slots[eng["slot_id"]]["status"] == "current"
    for sid in ("TUE-1", "TUE-2", "TUE-3"):
        assert slots[sid]["status"] == "conflict"
        assert any(x["constraint_id"] == "H08" for x in slots[sid]["reasons"])
    assert "MON-4" not in slots                       # lunch is never a target


def test_check_reports_teacher_unavailable(cur):
    c, tt = cur
    eng = _entry(tt, "A-ENG")
    r = c.post("/api/manual-edit/check", json={"placements": [{"entry_id": eng["id"], "slot_id": "TUE-1"}]}, headers=ADMIN)
    body = r.json()
    assert r.status_code == 200 and body["ok"] is False
    assert any(v["constraint_id"] == "H08" for v in body["violations"])
    # the offending lesson is named by its id in the current timetable (what the UI shows)
    assert any(eng["id"] in v["entry_ids"] for v in body["violations"])
    assert body["diff"]["summary"]["moved_slot"] == 1


def test_move_ok_then_apply_creates_manual_version(cur):
    c, tt = cur
    before_versions = len(c.get("/api/history", headers=ADMIN).json()["versions"])
    # find any lesson with an allowed move
    pick = None
    for e in tt["entries"]:
        t = c.post("/api/manual-edit/targets", json={"entry_id": e["id"]}, headers=ADMIN).json()["slots"]
        ok = [sid for sid, v in t.items() if v["status"] == "ok"]
        if ok:
            pick = (e, ok[0], t[ok[0]])
            break
    assert pick, "the test dataset should allow at least one conflict-free move"
    e, slot, info = pick
    pl = [{"entry_id": e["id"], "slot_id": slot, "room_id": info["room_id"]}]
    if info["mode"] == "swap":
        partner = next(x for x in tt["entries"] if x["id"] == info["partner"])
        pl.append({"entry_id": partner["id"], "slot_id": e["slot_id"]})
    chk = c.post("/api/manual-edit/check", json={"placements": pl}, headers=ADMIN).json()
    assert chk["ok"] is True and chk["hard_violation_count"] == 0
    r = c.post("/api/manual-edit/apply", json={"placements": pl, "base_version_id": tt["version_id"], "note": "ย้ายคาบทดสอบ"},
               headers=ADMIN)
    assert r.status_code == 201, r.text
    hist = c.get("/api/history", headers=ADMIN).json()
    assert len(hist["versions"]) == before_versions + 1
    top = hist["versions"][0]
    assert top["source"] == "manual" and top["id"] == hist["current_version_id"]
    new_tt = c.get("/api/timetable", headers=ADMIN).json()
    assert any(x["assignment_id"] == e["assignment_id"] and x["slot_id"] == slot for x in new_tt["entries"])
    assert len(new_tt["entries"]) == len(tt["entries"])
    # Undo goes back to the solver version
    assert c.post("/api/versions/undo", headers=ADMIN).status_code in (200, 201)


def test_swap_two_lessons_of_a_group(cur):
    c, tt = cur
    a = [e for e in tt["entries"] if e["class_id"] == "A"]
    x, y = a[0], next(e for e in a[1:] if e["slot_id"] != a[0]["slot_id"])
    t = c.post("/api/manual-edit/targets", json={"entry_id": x["id"]}, headers=ADMIN).json()["slots"][y["slot_id"]]
    assert t["mode"] == "swap" and t["partner"] == y["id"]


def test_apply_with_conflict_is_blocked_and_nothing_saved(cur):
    c, tt = cur
    eng = _entry(tt, "A-ENG")
    n = len(c.get("/api/history", headers=ADMIN).json()["versions"])
    r = c.post("/api/manual-edit/apply", json={"placements": [{"entry_id": eng["id"], "slot_id": "TUE-1"}]}, headers=ADMIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "conflict"
    assert len(c.get("/api/history", headers=ADMIN).json()["versions"]) == n


def test_stale_base_version_and_bad_ids(cur):
    c, tt = cur
    e = tt["entries"][0]
    r = c.post("/api/manual-edit/check", json={"placements": [], "base_version_id": 99999}, headers=ADMIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "stale"
    r = c.post("/api/manual-edit/check", json={"placements": [{"entry_id": "NOPE@MON-1", "slot_id": "MON-2"}]}, headers=ADMIN)
    assert r.status_code == 409
    r = c.post("/api/manual-edit/check", json={"placements": [{"entry_id": e["id"], "slot_id": "MON-4"}]}, headers=ADMIN)
    assert r.status_code == 422                        # lunch is not a teaching slot
    r = c.post("/api/manual-edit/apply", json={"placements": []}, headers=ADMIN)
    assert r.status_code == 422


def test_viewer_cannot_edit(cur):
    c, tt = cur
    e = tt["entries"][0]
    for path in ("check", "apply"):
        r = c.post(f"/api/manual-edit/{path}", json={"placements": [{"entry_id": e["id"], "slot_id": "MON-2"}]}, headers=VIEWER)
        assert r.status_code == 403


def test_suggest_resolves_conflicts_without_touching_other_lessons(cur):
    """"แก้ไขที่แนะนำ": a move that conflicts is changed to a free room / nearest free period / back, then valid."""
    c, tt = cur
    eng = _entry(tt, "A-ENG")            # T3 cannot teach on Tuesday -> conflict
    pl = [{"entry_id": eng["id"], "slot_id": "TUE-1"}]
    r = c.post("/api/manual-edit/suggest", json={"placements": pl}, headers=ADMIN)
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["ok"] is True and len(s["changes"]) == 1
    ch = s["changes"][0]
    assert ch["entry_id"] == eng["id"] and ch["from"]["slot_id"] == "TUE-1" and ch["to"]["day"] != "TUE"
    assert ch["how"] in ("move", "revert")
    # the suggested placements pass the check, and only the moved lesson is in them
    new = [{"entry_id": p["entry_id"], "slot_id": p["slot_id"], "room_id": p["room_id"]} for p in s["placements"]]
    assert all(p["entry_id"] == eng["id"] for p in new)
    assert c.post("/api/manual-edit/check", json={"placements": new}, headers=ADMIN).json()["ok"] is True
    assert c.post("/api/manual-edit/suggest", json={"placements": pl}, headers=VIEWER).status_code == 403
