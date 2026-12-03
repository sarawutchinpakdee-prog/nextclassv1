"""Excel/JSON import, cancelling a solve, small/medium/large sample sets, individual students."""
import io
import json
import time
from pathlib import Path

from openpyxl import Workbook

from .conftest import files_from

SIZES = Path(__file__).resolve().parent.parent / "sample_data" / "sizes"


def _wait(client, run_id, timeout=90):
    end = time.time() + timeout
    while time.time() < end:
        s = client.get(f"/api/schedules/{run_id}/status").json()
        if s["state"] not in ("queued", "running"):
            return s
        time.sleep(0.3)
    raise AssertionError("solver did not finish")


def _load_small(client):
    r = client.post("/api/import/commit", files=files_from(SIZES / "small"))
    assert r.status_code == 200 and r.json()["committed"], r.text


def test_size_sets_are_valid():
    from app.services import sample_files_from  # noqa: F401  (import check)
    for size in ("small", "medium", "large"):
        assert len(list((SIZES / size).glob("*.csv"))) == 7
        assert len(list((SIZES / size / "students").glob("*.csv"))) == 2


def test_import_excel_workbook_with_sheets(client):
    wb = Workbook()
    wb.remove(wb.active)
    for p in sorted((SIZES / "small").glob("*.csv")):
        ws = wb.create_sheet(p.stem)
        import csv
        for row in csv.reader(p.read_text(encoding="utf-8-sig").splitlines()):
            ws.append([int(c) if c.isdigit() and len(c) < 4 else c for c in row])  # numbers stored as numbers, like Excel
    buf = io.BytesIO()
    wb.save(buf)
    files = [("files", ("college.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))]
    conv = client.post("/api/import/convert", files=files).json()["files"]
    assert {f["filename"] for f in conv} >= {"teachers.csv", "timeslots.csv"}
    r = client.post("/api/import/validate", files=files).json()
    assert r["summary"]["errors"] == 0, r


def test_import_json(client):
    import csv
    data = {p.stem: list(csv.DictReader(p.read_text(encoding="utf-8-sig").splitlines()))
            for p in (SIZES / "small").glob("*.csv")}
    files = [("files", ("college.json", json.dumps(data, ensure_ascii=False).encode(), "application/json"))]
    r = client.post("/api/import/validate", files=files).json()
    assert r["summary"]["errors"] == 0, r
    bad = client.post("/api/import/validate", files=[("files", ("x.json", b"{oops", "application/json"))])
    assert bad.status_code == 415


def test_template_workbook(client):
    r = client.get("/api/sample/workbook/template")
    assert r.status_code == 200 and r.content[:2] == b"PK"


def test_cancel_running_solve(client):
    _load_small(client)
    run = client.post("/api/schedules/generate", json={"time_limit_seconds": 60, "num_workers": 1, "method": "thorough"}).json()
    time.sleep(1.5)
    r = client.post(f"/api/schedules/{run['schedule_id']}/cancel")
    assert r.status_code == 200, r.text
    s = _wait(client, run["schedule_id"], timeout=20)
    assert s["state"] == "cancelled" and s["schedule_status"] == "cancelled"
    assert client.post(f"/api/schedules/{run['schedule_id']}/cancel").status_code == 409


def test_students_timetable_and_clashes(client):
    _load_small(client)
    run = client.post("/api/schedules/generate", json={"time_limit_seconds": 15, "num_workers": 2}).json()
    s = _wait(client, run["schedule_id"])
    assert s["schedule_status"] == "ready", s
    assert client.post("/api/versions/adopt", json={"run_id": run["schedule_id"]}).status_code in (200, 201)

    files = [("files", (n, (SIZES / "small" / "students" / n).read_bytes(), "text/csv")) for n in ("students.csv", "enrollments.csv")]
    chk = client.post("/api/students/check", files=files).json()
    assert chk["ok"] and chk["students"] == 36 and chk["enrollments"] == 6
    imp = client.post("/api/students/import", files=files).json()
    assert imp["committed"]

    lst = client.get("/api/students").json()
    assert lst["total"] == 36 and lst["with_enrollments"] == 6
    t = client.get("/api/students/601001/timetable").json()
    assert any(e["source"] == "enrolled" for e in t["entries"]) and any(e["source"] == "group" for e in t["entries"])
    assert isinstance(t["clashes"], list)
    assert client.get("/api/students/601001/timetable.csv").status_code == 200

    bad = [("files", ("enrollments.csv", "student_id,subject_id,section_class_id\n601001,NOPE,G02\n999,30901-2001,G02\n".encode(), "text/csv"))]
    r = client.post("/api/students/check", files=bad).json()
    assert r["errors"] == 2 and not r["ok"]


def test_auto_time_limit_follows_data_size(client):
    from app.engine.problem import Assignment, Problem  # noqa: F401
    from app.scheduling import recommended_time

    class P:  # minimal stand-in: only assignments/dynamic are read
        def __init__(self, periods):
            self.assignments = [type("A", (), {"periods": 1, "group_id": f"G{i % 3}"})() for i in range(periods)]
            self.dynamic = []
    small, large = recommended_time(P(81))["seconds"], recommended_time(P(810))["seconds"]
    assert 30 <= small < large <= 600
    _load_small(client)
    rec = client.get("/api/schedules/recommended-time").json()
    assert rec["periods"] == 81 and rec["seconds"] >= 30 and "81" in rec["reason"]
    r = client.post("/api/schedules/generate", json={"auto_time": True}).json()
    assert r["time_limit_seconds"] == rec["seconds"] and r["time_reason"]
    client.post(f"/api/schedules/{r['schedule_id']}/cancel")
    _wait(client, r["schedule_id"], timeout=20)
