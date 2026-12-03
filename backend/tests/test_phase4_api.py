"""Phase 4 — API integration: overview, timetable + filters, analytics maths, history / compare / restore / undo,
QR share links + public viewer, CSV / XLSX / PDF exports (files are parsed back, not just checked by extension),
Admin / Viewer permissions. Uses the real solver + independent validator."""
import csv
import re
import io
import shutil
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from app import models
from app.config import get_settings
from app.database import SessionLocal

from . import scheduling_datasets as ds
from .test_schedule_api import load, wait

pytestmark = [pytest.mark.integration, pytest.mark.solver]
ADMIN = {"X-Role": "admin", "X-User": "alice"}
VIEWER = {"X-Role": "viewer", "X-User": "bob"}
FAST = {"time_limit_seconds": 5, "num_workers": 2}


def gen(c, **extra):
    r = c.post("/api/schedules/generate", json={**FAST, **extra}, headers=ADMIN)
    assert r.status_code == 202, r.text
    sid = r.json()["schedule_id"]
    assert wait(c, sid)["schedule_status"] == "ready"
    return sid


@pytest.fixture()
def v1(client):
    load(ds.valid())
    sid = gen(client)
    r = client.post("/api/versions/adopt", json={"run_id": sid}, headers=ADMIN)
    assert r.status_code == 201, r.text
    return client, sid, r.json()["id"]


# ------------------------------------------------------------------ empty states
def test_no_dataset_and_no_schedule_states(client):
    o = client.get("/api/overview", headers=VIEWER).json()
    assert o["has_dataset"] is False and o["schedule"] is None and o["dataset"] is None
    r = client.get("/api/timetable", headers=VIEWER)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "no_schedule"
    assert client.get("/api/analytics", headers=VIEWER).json()["detail"]["code"] == "no_schedule"
    load(ds.valid())
    o = client.get("/api/overview", headers=VIEWER).json()
    assert o["has_dataset"] is True and o["schedule"] is None and o["dataset"]["required_periods"] == 10


# ------------------------------------------------------------------ overview + timetable
def test_overview_counts_come_from_database(v1):
    c, sid, _ = v1
    o = c.get("/api/overview", headers=ADMIN).json()
    assert o["counts"]["teachers"] == 3 and o["counts"]["rooms"] == 4 and o["counts"]["classes"] == 2
    s = o["schedule"]
    assert s["scheduled_periods"] == 10 and s["required_periods"] == 10 and s["completion_pct"] == 100.0
    assert s["version_no"] == 1 and s["run_id"] == sid and s["hard_passed"] is True
    assert sum(s["per_day"].values()) == 10
    assert sum(w["periods"] for w in s["workload"]) == 10
    assert any(a["action"] == "schedule.adopt" for a in o["recent_activity"])
    # viewer: no per-teacher workload (teacher analytics not allowed by default), distribution only
    ov = c.get("/api/overview", headers=VIEWER).json()
    assert ov["schedule"]["workload"] is None and ov["schedule"]["workload_distribution"]
    assert ov["share_links_active"] is None


def test_timetable_entries_are_enriched_real_entries(v1):
    c, sid, _ = v1
    t = c.get("/api/timetable", headers=VIEWER).json()
    with SessionLocal() as db:
        n = db.query(models.ScheduleEntry).filter_by(run_id=sid).count()
    assert t["total"] == n == len(t["entries"]) == 10
    e = t["entries"][0]
    for k in ("subject_name", "teacher_name", "class_name", "room_name", "start_time", "end_time", "course_type"):
        assert e[k]
    assert {o["id"] for o in t["options"]["groups"]} == {"A", "B"}
    assert all(x["room_id"] == "LAB" and x["course_type"] == "practical" for x in t["entries"] if x["subject_id"] == "SCI")
    assert not any(x["slot_id"] == "MON-4" for x in t["entries"])  # lunch unused


def test_filters_and_search(v1):
    c, *_ = v1
    get = lambda q: c.get(f"/api/timetable?{q}", headers=VIEWER).json()  # noqa: E731
    a = get("group=A")
    assert a["filtered"] and len(a["entries"]) == 5 and {e["class_id"] for e in a["entries"]} == {"A"}
    both = get("group=A,B&subject=MATH")       # OR within a type, AND across types
    assert len(both["entries"]) == 4 and {e["subject_id"] for e in both["entries"]} == {"MATH"}
    assert all(e["day"] == "MON" for e in get("day=MON")["entries"])
    assert {e["teacher_id"] for e in get("q=teacher%20eng")["entries"]} == {"T3"}       # case-insensitive search
    assert all(e["course_type"] == "practical" for e in get("course_type=practical")["entries"])
    assert get("course_type=practical")["entries"]
    assert get("teacher=T3&day=TUE")["entries"] == []                                    # T3 unavailable on Tuesday
    assert len(get("period=1,2")["entries"]) == sum(1 for e in get("")["entries"] if e["period"] in (1, 2))
    assert c.get("/api/timetable?day=XYZ", headers=VIEWER).status_code == 422
    assert c.get("/api/timetable?period=x", headers=VIEWER).status_code == 422


# ------------------------------------------------------------------ analytics
def test_analytics_calculation(v1):
    c, *_ = v1
    a = c.get("/api/analytics", headers=ADMIN).json()
    entries = c.get("/api/timetable", headers=ADMIN).json()["entries"]
    g = {r["id"]: r for r in a["group"]["groups"]}
    assert g["A"]["periods_week"] == 5 and sum(g["A"]["per_day"].values()) == 5
    assert g["A"]["hours_week"] == round(5 * 50 / 60, 1)
    assert g["A"]["free_slots"] == 6 - 5 and a["group"]["capacity_per_week"] == 6
    # gaps recomputed by hand from the entries (teaching periods per day: MON 1,2,3 / TUE 1,2,3)
    for gid in ("A", "B"):
        exp = 0
        for d in ("MON", "TUE"):
            ps = sorted(e["period"] for e in entries if e["class_id"] == gid and e["day"] == d)
            if ps:
                exp += (ps[-1] - ps[0] + 1) - len(ps)
        assert g[gid]["gaps"] == exp
    t = {r["id"]: r for r in a["teacher"]["teachers"]}
    assert t["T1"]["periods_week"] == 4 and t["T3"]["per_day"]["TUE"] == 0
    assert t["T1"]["load_pct"] == round(100 * 4 / 6, 1)
    assert a["teacher"]["summary"]["mean"] == round((4 + 4 + 2) / 3, 1)
    assert sum(d["teachers"] for d in a["teacher"]["distribution"]) == 3
    r = {x["id"]: x for x in a["room"]["rooms"]}
    lab = sum(1 for e in entries if e["room_id"] == "LAB")
    assert lab >= 4 and r["LAB"]["uses"] == lab and r["LAB"]["utilization"] == round(100 * lab / 6, 1)
    assert a["room"]["summary"]["utilization"] == round(100 * 10 / (6 * 4), 1)
    assert sum(sum(v.values()) for v in a["room"]["heatmap"].values()) == 10
    assert a["room"]["most_used"][0]["uses"] >= a["room"]["least_used"][0]["uses"]
    q = a["quality"]
    assert q["hard_passed"] is True and all(h["passed"] for h in q["hard_checks"]) and q["soft_scores"]
    assert q["total_score"] is not None and 0 <= q["compactness"] <= 100


def test_viewer_analytics_sections(v1):
    c, *_ = v1
    a = c.get("/api/analytics", headers=VIEWER).json()
    assert a["teacher"] is None and a["group"] and a["room"] and a["quality"]
    assert c.get("/api/analytics/teacher", headers=VIEWER).status_code == 403
    assert c.get("/api/analytics/room", headers=VIEWER).status_code == 200
    assert c.get("/api/analytics/teacher", headers=ADMIN).status_code == 200


# ------------------------------------------------------------------ history / compare / restore / undo
def test_history_compare_restore_undo(v1):
    c, sid1, vid1 = v1
    sid2 = gen(c, random_seed=7, weights={"S12": 0})
    v2 = c.post("/api/versions/adopt", json={"run_id": sid2}, headers=ADMIN).json()
    h = c.get("/api/history", headers=VIEWER).json()
    assert [v["version_no"] for v in h["versions"]] == [2, 1] and h["current_version_id"] == v2["id"] and h["can_undo"]
    first = h["versions"][1]
    assert first["solver_status"] in ("OPTIMAL", "FEASIBLE") and first["constraint_summary"]["hard_passed"] == first["constraint_summary"]["hard_checks"]
    assert first["created_by"] == "alice" and first["snapshot_available"] and first["entries"] == 10
    d = c.get(f"/api/history/{vid1}", headers=VIEWER).json()
    assert d["snapshot"]["entries"] == 10 and d["hard_checks"] and d["soft_scores"]
    cmp = c.get(f"/api/history/compare?a={vid1}&b={v2['id']}", headers=VIEWER).json()
    s = cmp["diff"]["summary"]
    assert s["lessons_before"] == s["lessons_after"] == 10 and s["unchanged"] + s["changed"] >= 10 - s["changed"]
    for ch in cmp["diff"]["changes"]:
        assert ch["subject_name"] and ch["class_name"]
    # snapshot of v1 viewable through the timetable endpoint
    assert c.get(f"/api/timetable?version_id={vid1}", headers=VIEWER).json()["version_no"] == 1

    # restore: viewer forbidden, confirm required, creates v3 from v1's snapshot, history kept
    assert c.post(f"/api/history/{vid1}/restore", json={"confirm": True}, headers=VIEWER).status_code == 403
    assert c.post(f"/api/history/{vid1}/restore", json={"confirm": False}, headers=ADMIN).status_code == 400
    assert c.post(f"/api/history/{v2['id']}/restore", json={"confirm": True}, headers=ADMIN).status_code == 409  # already current
    r = c.post(f"/api/history/{vid1}/restore", json={"confirm": True}, headers=ADMIN)
    assert r.status_code == 201, r.text
    v3 = r.json()
    assert v3["version_no"] == 3 and v3["source"] == "restore" and v3["run_id"] == sid1 and v3["is_current"]
    h = c.get("/api/history", headers=VIEWER).json()
    assert len(h["versions"]) == 3                           # nothing deleted
    assert c.get("/api/timetable", headers=VIEWER).json()["run_id"] == sid1
    # versioned runs are protected snapshots
    assert c.delete(f"/api/schedules/{sid1}", headers=ADMIN).status_code == 409
    # undo the restore -> v4 with v2's content
    u = c.post("/api/versions/undo", headers=ADMIN)
    assert u.status_code == 200 and u.json()["version_no"] == 4 and u.json()["run_id"] == sid2
    assert c.post("/api/versions/undo", headers=VIEWER).status_code == 403
    with SessionLocal() as db:
        acts = [a.action for a in db.query(models.AuditLog).all()]
    assert "schedule.restore" in acts and "schedule.undo" in acts


# ------------------------------------------------------------------ permissions on Phase 1/2 endpoints
def test_viewer_cannot_change_data_or_generate(v1):
    c, sid, _ = v1
    for method, url, kw in [("post", "/api/schedules/generate", {"json": FAST}), ("delete", f"/api/schedules/{sid}", {}),
                            ("post", "/api/sample/load", {}), ("delete", "/api/data", {}),
                            ("post", "/api/import/commit", {"files": [("files", ("teachers.csv", b"x", "text/csv"))]}),
                            ("post", "/api/share", {"json": {"scope_type": "all"}}), ("get", "/api/share", {}),
                            ("post", "/api/history/1/restore", {"json": {"confirm": True}})]:
        r = getattr(c, method)(url, headers=VIEWER, **kw)
        assert r.status_code == 403, (url, r.status_code)
    for url in ("/api/overview", "/api/timetable", "/api/analytics", "/api/history", "/api/dashboard", "/api/datasets",
                "/api/schedules", "/api/validation"):
        assert c.get(url, headers=VIEWER).status_code == 200, url
    me = c.get("/api/auth/me", headers=VIEWER).json()["permissions"]
    assert me["export_formats"] == ["csv", "pdf"] and not me["restore_version"] and not me["manage_share"]
    assert c.get("/api/auth/me", headers=ADMIN).json()["permissions"]["export_formats"] == ["csv", "xlsx", "pdf"]


# ------------------------------------------------------------------ QR share links
def test_share_link_lifecycle(v1):
    c, *_ = v1
    r = c.post("/api/share", json={"scope_type": "group", "scope_id": "A", "label": "ห้อง A"}, headers=ADMIN)
    assert r.status_code == 201, r.text
    link = r.json()
    tok = link["token"]
    assert len(tok) >= 32 and not tok.isdigit() and link["path"] == f"/v/{tok}" and link["state"] == "active"
    other = c.post("/api/share", json={"scope_type": "teacher", "scope_id": "T1"}, headers=ADMIN).json()
    assert other["token"] != tok and tok != str(link["id"])  # Phase 5: random tokens may contain digits by chance
    assert c.post("/api/share", json={"scope_type": "group", "scope_id": "NOPE"}, headers=ADMIN).status_code == 422

    # public viewer: no headers at all, scope-limited, filterable, read-only
    import httpx  # noqa: F401
    pub = c.get(f"/api/public/{tok}", headers={"X-Role": "viewer"}).json()
    assert pub["read_only"] and pub["total"] == 5 and {e["class_id"] for e in pub["entries"]} == {"A"}
    assert pub["link"]["scope_name"] == "Class A"
    assert all(e["day"] == "MON" for e in c.get(f"/api/public/{tok}?day=MON").json()["entries"])
    tpub = c.get(f"/api/public/{other['token']}").json()
    assert {e["teacher_id"] for e in tpub["entries"]} == {"T1"} and tpub["total"] == 4
    assert c.get(f"/api/public/{tok}/export/pdf").status_code == 403          # export not allowed on this link
    assert c.get("/api/public/" + "x" * 32).status_code == 404
    assert c.get("/api/public/1").status_code == 404                           # sequential ids are not tokens
    lst = c.get("/api/share", headers=ADMIN).json()
    assert next(x for x in lst if x["id"] == link["id"])["access_count"] >= 2

    # revoke -> 410 immediately
    rv = c.post(f"/api/share/{link['id']}/revoke", headers=ADMIN).json()
    assert rv["state"] == "revoked"
    assert c.get(f"/api/public/{tok}").status_code == 410
    assert c.get(f"/api/public/{other['token']}").status_code == 200         # other links unaffected
    # expiry
    with SessionLocal() as db:
        s = db.get(models.ShareLink, other["id"])
        s.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    assert c.get(f"/api/public/{other['token']}").status_code == 410


def test_public_export_and_token_isolation(v1, monkeypatch):
    c, *_ = v1
    link = c.post("/api/share", json={"scope_type": "all", "allow_export": True, "never_expires": True}, headers=ADMIN).json()
    assert link["expires_at"] is None
    r = c.get(f"/api/public/{link['token']}/export/csv")
    assert r.status_code == 200 and len(list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))) == 11
    # token mode: the share token is not an API token
    monkeypatch.setenv("ADMIN_TOKEN", "adm-secret")
    monkeypatch.setenv("VIEWER_TOKEN", "view-secret")
    get_settings.cache_clear()
    try:
        bearer = {"Authorization": f"Bearer {link['token']}"}
        for url in ("/api/timetable", "/api/share", "/api/overview", "/api/auth/me"):
            assert c.get(url, headers=bearer).status_code == 401, url
        assert c.post("/api/versions/undo", headers=bearer).status_code == 401
        assert c.get(f"/api/public/{link['token']}").status_code == 200        # public viewer still works without auth
    finally:
        monkeypatch.delenv("ADMIN_TOKEN"), monkeypatch.delenv("VIEWER_TOKEN")
        get_settings.cache_clear()


# ------------------------------------------------------------------ exports (files parsed back)
def test_exports_open_and_match_filters(v1, tmp_path):
    from openpyxl import load_workbook

    c, *_ = v1
    # CSV: full and filtered
    r = c.get("/api/export/csv?view=full", headers=VIEWER)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.content.startswith(b"\xef\xbb\xbf") and "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows[0][:3] == ["วัน", "คาบ", "เวลา"] and len(rows) == 11
    rows = list(csv.reader(io.StringIO(c.get("/api/export/csv?view=teacher&teacher=T1", headers=VIEWER).content.decode("utf-8-sig"))))
    assert rows[0][0] == "ครู" and len(rows) == 5 and all(x[0] == "Teacher Math" for x in rows[1:])
    rows = list(csv.reader(io.StringIO(c.get("/api/export/csv?view=room&room=LAB", headers=VIEWER).content.decode("utf-8-sig"))))
    assert len(rows) - 1 == len(c.get("/api/timetable?room=LAB", headers=VIEWER).json()["entries"]) and all(x[0] == "Lab" for x in rows[1:])
    rows = list(csv.reader(io.StringIO(c.get("/api/export/csv?view=group&group=B&day=TUE", headers=VIEWER).content.decode("utf-8-sig"))))
    tl = c.get("/api/timetable?group=B&day=TUE", headers=VIEWER).json()["entries"]
    assert len(rows) - 1 == len(tl) and r.headers["x-export-rows"] == "10"

    # raw id CSV: same columns as the imported data, ASCII, no names
    r = c.get("/api/export/csv?view=raw", headers=VIEWER)
    assert r.status_code == 200 and not r.content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8"))))
    assert rows[0] == ["group_id", "timeslot_id", "subject_id", "teacher_id", "room_id"] and len(rows) == 11
    full = c.get("/api/timetable", headers=VIEWER).json()["entries"]
    assert {tuple(x) for x in rows[1:]} == {(e["class_id"], e["slot_id"], e["subject_id"], e["teacher_id"], e["room_id"]) for e in full}
    assert [x[0] for x in rows[1:]] == sorted(x[0] for x in rows[1:])
    assert c.get("/api/export/pdf?view=raw", headers=ADMIN).status_code == 422

    # XLSX: viewer forbidden by default, admin gets a real workbook
    assert c.get("/api/export/xlsx", headers=VIEWER).status_code == 403
    x = c.get("/api/export/xlsx?view=full&group=A", headers=ADMIN)
    assert x.status_code == 200 and x.content[:2] == b"PK"
    p = tmp_path / "t.xlsx"
    p.write_bytes(x.content)
    wb = load_workbook(p)
    assert wb.sheetnames == ["Summary", "รายการทั้งหมด", "รายกลุ่ม", "รายครู", "รายห้อง"]
    assert wb["รายการทั้งหมด"].max_row == 6 and wb["รายการทั้งหมด"]["A1"].value == "วัน"
    assert wb["รายกลุ่ม"]["A1"].value == "Class A"
    assert wb["Summary"]["B5"].value.startswith("กลุ่ม: A")

    # PDF: valid file, one page per group, real text inside
    pdf = c.get("/api/export/pdf?view=group", headers=VIEWER)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and pdf.content.rstrip().endswith(b"%%EOF")
    f = tmp_path / "t.pdf"
    f.write_bytes(pdf.content)
    if shutil.which("pdfinfo"):
        info = subprocess.run(["pdfinfo", str(f)], capture_output=True, text=True).stdout
        assert re.search(r"Pages:\s+2\n", info) and "841.89 x 595.28 pts (A4)" in info   # A4 landscape
        txt = subprocess.run(["pdftotext", "-enc", "UTF-8", str(f), "-"], capture_output=True, encoding="utf-8").stdout
        assert "Class A" in txt and "Class B" in txt and "ตารางเรียน" in txt
    assert c.get("/api/export/pdf?view=teacher&teacher=T9", headers=VIEWER).status_code == 200   # empty filter -> still a valid PDF
    assert c.get("/api/export/doc", headers=ADMIN).status_code == 422


def test_thai_sample_pdf_and_xlsx(client, tmp_path):
    """Real sample data (Thai names): exports render Thai text."""
    from openpyxl import load_workbook

    assert client.post("/api/sample/load", headers=ADMIN).json()["committed"]
    sid = gen(client, time_limit_seconds=20, num_workers=4)
    assert client.post("/api/versions/adopt", json={"run_id": sid}, headers=ADMIN).status_code == 201
    t = client.get("/api/timetable", headers=VIEWER).json()
    g0 = t["options"]["groups"][0]
    pdf = client.get(f"/api/export/pdf?view=group&group={g0['id']}", headers=ADMIN).content
    f = tmp_path / "th.pdf"
    f.write_bytes(pdf)
    if shutil.which("pdftotext"):
        txt = subprocess.run(["pdftotext", "-enc", "UTF-8", str(f), "-"], capture_output=True, encoding="utf-8").stdout
        assert g0["name"] in txt and "จันทร์" in txt
    x = tmp_path / "th.xlsx"
    x.write_bytes(client.get("/api/export/xlsx", headers=ADMIN).content)
    wb = load_workbook(x)
    assert wb["รายการทั้งหมด"].max_row == t["total"] + 1


# ------------------------------------------------------------------ deleting a version / a draft timetable
def test_delete_version_and_draft_timetable(v1):
    from app import models

    c, sid1, vid1 = v1
    sid2 = gen(c, random_seed=7, weights={"S12": 0})
    v2 = c.post("/api/versions/adopt", json={"run_id": sid2}, headers=ADMIN).json()
    sid3 = gen(c, random_seed=9)
    v3 = c.post("/api/versions/adopt", json={"run_id": sid3}, headers=ADMIN).json()

    # only an Admin; the current version stays
    assert c.delete(f"/api/history/{vid1}", headers=VIEWER).status_code == 403
    r = c.delete(f"/api/history/{v3['id']}", headers=ADMIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "current_version"
    assert c.delete("/api/history/9999", headers=ADMIN).status_code == 404

    # an active QR link pinned to a version blocks its deletion until the link is revoked
    link = c.post("/api/share", json={"scope_type": "all", "pin_current_version": False}, headers=ADMIN)
    assert link.status_code in (200, 201), link.text
    with SessionLocal() as db:
        row = db.get(models.ShareLink, link.json()["id"])
        row.pinned_version_id = v2["id"]
        db.commit()
    r = c.delete(f"/api/history/{v2['id']}", headers=ADMIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "pinned_by_share_link"
    assert c.post(f"/api/share/{link.json()['id']}/revoke", headers=ADMIN).status_code == 200

    # deleting the middle version keeps the undo chain (v3's parent becomes v1) and removes its timetable
    r = c.delete(f"/api/history/{v2['id']}", headers=ADMIN)
    assert r.status_code == 200 and r.json()["run_deleted"] is True
    h = c.get("/api/history", headers=VIEWER).json()
    assert [v["version_no"] for v in h["versions"]] == [3, 1] and h["current_version_id"] == v3["id"]
    with SessionLocal() as db:
        assert db.get(models.ScheduleVersion, v3["id"]).parent_version_id == vid1
        assert db.get(models.ScheduleRun, sid2) is None
        assert db.scalar(models.AuditLog.__table__.select().where(models.AuditLog.action == "schedule.version_delete")) is not None

    # a finished draft timetable (not in any version) can be deleted; the snapshot of a version cannot
    draft = gen(c, random_seed=3)
    assert c.delete(f"/api/schedules/{sid1}", headers=ADMIN).status_code == 409
    assert c.delete(f"/api/schedules/{draft}", headers=VIEWER).status_code == 403
    assert c.delete(f"/api/schedules/{draft}", headers=ADMIN).status_code == 200
    assert all(x["id"] != draft for x in c.get("/api/history", headers=VIEWER).json()["runs"])


# ------------------------------------------------------------------ clear every timetable and version
def test_clear_all_timetables_and_versions(v1):
    from app import models

    c, sid1, vid1 = v1
    sid2 = gen(c, random_seed=7)
    c.post("/api/versions/adopt", json={"run_id": sid2}, headers=ADMIN)
    link = c.post("/api/share", json={"scope_type": "all", "pin_current_version": True}, headers=ADMIN).json()

    # only an Admin, only with the typed phrase
    assert c.get("/api/history/clear-preview", headers=VIEWER).status_code == 403
    assert c.post("/api/history/clear", json={"confirm": "ล้างทั้งหมด"}, headers=VIEWER).status_code == 403
    pre = c.get("/api/history/clear-preview", headers=ADMIN).json()
    assert pre["phrase"] == "ล้างทั้งหมด" and pre["versions"] == 2 and pre["runs"] >= 2 and pre["pinned_links"] == 1 and pre["running"] == 0
    assert c.post("/api/history/clear", json={"confirm": "ลบ"}, headers=ADMIN).status_code == 400

    r = c.post("/api/history/clear", json={"confirm": "ล้างทั้งหมด"}, headers=ADMIN)
    assert r.status_code == 200 and r.json()["cleared"]["versions"] == 2
    h = c.get("/api/history", headers=VIEWER).json()
    assert h["versions"] == [] and h["runs"] == [] and h["current_version_id"] is None
    assert c.get("/api/timetable", headers=VIEWER).json()["detail"]["code"] == "no_schedule"
    with SessionLocal() as db:
        assert db.query(models.ScheduleEntry).count() == 0 and db.query(models.ScheduleRun).count() == 0
        assert db.query(models.Teacher).count() > 0                      # the data itself is kept
        assert db.get(models.ShareLink, link["id"]).revoked_at is not None  # a link pinned to a deleted version is revoked
        assert db.query(models.AuditLog).filter(models.AuditLog.action == "schedule.clear_all").count() == 1
    # a new timetable can be generated and confirmed afterwards
    sid3 = gen(c, random_seed=3)
    assert c.post("/api/versions/adopt", json={"run_id": sid3}, headers=ADMIN).status_code == 201
