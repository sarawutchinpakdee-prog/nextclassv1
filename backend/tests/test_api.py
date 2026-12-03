from pathlib import Path

from .conftest import files_from

SAMPLE = Path(__file__).resolve().parent.parent / "sample_data"
MESSY = SAMPLE / "with_errors"


def codes(report, severity=None):
    return {i["code"] for i in report["issues"] if severity is None or i["severity"] == severity}


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_datasets_listed(client):
    r = client.get("/api/datasets").json()
    assert [d["key"] for d in r] == ["teachers", "subjects", "rooms", "classes", "timeslots",
                                      "teaching_assignments", "constraints"]
    assert all(d["count"] == 0 for d in r)


def test_load_sample_is_clean(client):
    r = client.post("/api/sample/load").json()
    assert r["committed"] is True
    assert r["report"]["summary"]["errors"] == 0
    assert r["report"]["summary"]["warnings"] == 0
    counts = {d["key"]: d["count"] for d in client.get("/api/datasets").json()}
    assert counts["teachers"] == 17 and counts["teaching_assignments"] == 84 and counts["timeslots"] == 40


def test_upload_all_seven_files(client):
    r = client.post("/api/import/commit", files=files_from(SAMPLE)).json()
    assert r["committed"] is True
    assert len(r["datasets"]) == 7
    assert r["rows_imported"] == 213


def test_messy_files_are_rejected_with_smart_issues(client):
    r = client.post("/api/import/commit", files=files_from(MESSY)).json()
    assert r["committed"] is False
    rep = r["report"]
    errors = codes(rep, "error")
    for code in ["duplicate_key", "invalid_enum", "invalid_int", "fk_missing", "slot_time_order",
                 "teacher_overload", "constraint_target", "constraint_value", "constraint_day"]:
        assert code in errors, code
    assert {"auto_fix", "header_automap", "header_normalized"} <= codes(rep, "info")
    fk = next(i for i in rep["issues"] if i["code"] == "fk_missing" and i["value"] == "t001")
    assert "T001" in fk["suggestion"]
    # nothing was written
    assert all(d["count"] == 0 for d in client.get("/api/datasets").json())


def test_validate_is_dry_run(client):
    r = client.post("/api/import/validate", files=files_from(SAMPLE)).json()
    assert r["ok"] is True
    assert all(d["count"] == 0 for d in client.get("/api/datasets").json())


def test_partial_upload_checks_against_stored_data(client):
    client.post("/api/sample/load")
    bad = "assignment_id,teacher_id,subject_id,class_id,periods_per_week\nA001,T001,ท21101,M9-9,3\n"
    r = client.post("/api/import/commit",
                    files=[("files", ("teaching_assignments.csv", bad.encode(), "text/csv"))]).json()
    assert r["committed"] is False
    assert any(i["code"] == "fk_missing" and i["value"] == "M9-9" for i in r["report"]["issues"])
    good = "assignment_id,teacher_id,subject_id,class_id,periods_per_week\nA001,T001,ท21101,M1-1,3\n"
    r = client.post("/api/import/commit",
                    files=[("files", ("teaching_assignments.csv", good.encode(), "text/csv"))]).json()
    assert r["committed"] is True
    counts = {d["key"]: d["count"] for d in client.get("/api/datasets").json()}
    assert counts["teaching_assignments"] == 1 and counts["teachers"] == 17


def test_thai_encoding_and_semicolon(client):
    text = "teacher_id;name;department;max_periods_per_week\nT1;ครูทดสอบ;ภาษาไทย;๒๐\n"
    r = client.post("/api/import/validate",
                    files=[("files", ("teachers.csv", text.encode("cp874"), "text/csv"))]).json()
    assert "encoding" in codes(r) and "delimiter" in codes(r)
    assert not any(i["severity"] == "error" and i["dataset"] == "teachers" for i in r["issues"])


def test_unknown_file(client):
    r = client.post("/api/import/validate", files=[("files", ("random.csv", b"a,b\n1,2\n", "text/csv"))]).json()
    assert "unknown_file" in codes(r, "error")


def test_rows_search_template_export(client):
    client.post("/api/sample/load")
    r = client.get("/api/datasets/teachers", params={"q": "สมชาย"}).json()
    assert r["total"] == 1 and r["rows"][0]["teacher_id"] == "T003"
    t = client.get("/api/datasets/rooms/template")
    assert t.status_code == 200 and "room_id" in t.text
    e = client.get("/api/datasets/rooms/export")
    assert e.text.count("\n") == 17
    assert client.get("/api/datasets/nope").status_code == 404


def test_dashboard_and_validation(client):
    client.post("/api/sample/load")
    d = client.get("/api/dashboard").json()
    assert d["counts"]["classes"] == 6
    assert d["quality_score"] == 100
    assert all(x["ready"] for x in d["readiness"])
    assert d["totals"]["class_slots"] == 34
    v = client.get("/api/validation").json()
    assert v["ok"] is True
    h = client.get("/api/import/history").json()
    assert h[0]["status"] == "success"


def test_clear(client):
    client.post("/api/sample/load")
    assert client.delete("/api/data").json()["cleared"] is True
    assert client.get("/api/dashboard").json()["quality_score"] == 0


def test_sample_file_download(client):
    r = client.get("/api/sample/files/with_errors/teachers")
    assert r.status_code == 200 and "departmnt" in r.text
    assert client.get("/api/sample/files/clean/nope").status_code == 404
    h = client.post("/api/sample/load")
    assert client.get("/api/import/history").json()[0]["created_at"].endswith("+00:00")
