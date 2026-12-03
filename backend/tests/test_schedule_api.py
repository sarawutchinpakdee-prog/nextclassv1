"""Integration tests: FastAPI + database + background worker + real CP-SAT solver."""
import time

from app.database import SessionLocal
from app import models

from . import scheduling_datasets as ds


def wait(client, sid, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = client.get(f"/api/schedules/{sid}/status").json()
        if st["state"] not in ("queued", "running"):
            return st
        time.sleep(0.3)
    raise AssertionError("solver run did not finish")


def load(records):
    """Write a test dataset straight into the database (bypassing CSV import)."""
    from app.services import MODEL_MAP, reset
    from app.csv_specs import IMPORT_ORDER
    with SessionLocal() as db:
        reset(db)
        for k in IMPORT_ORDER:
            for r in records[k]:
                db.add(MODEL_MAP[k](**r))
            db.flush()
        db.commit()


def test_generate_on_sample_data_returns_validated_schedule(client):
    client.post("/api/sample/load")
    r = client.post("/api/schedules/generate", json={"time_limit_seconds": 15, "num_workers": 4})
    assert r.status_code == 202
    sid = r.json()["schedule_id"]
    st = wait(client, sid)
    assert st["state"] == "completed"
    assert st["solver_status"] in ("OPTIMAL", "FEASIBLE")
    res = client.get(f"/api/schedules/{sid}").json()
    assert res["schedule_status"] == "ready"
    assert res["hard_constraint_validation"]["passed"] is True
    assert [c["constraint_id"] for c in res["hard_constraint_validation"]["checks"]] == [f"H{i:02d}" for i in range(1, 11)]
    assert len(res["entries"]) == 156 and res["rejected_entries"] == []
    assert res["dataset_id"] and res["runtime_seconds"] > 0 and res["objective_value"] is not None
    assert 0 < res["total_score"] <= 100
    for t in res["soft_constraint_scores"]:
        # slack variables are only tight at OPTIMAL; a FEASIBLE (time-limited) solution may carry slack, never less than the true penalty
        if st["solver_status"] == "OPTIMAL":
            assert t["solver_penalty"] == t["penalty"], t["constraint_id"]
        else:
            assert t["solver_penalty"] >= t["penalty"], t["constraint_id"]
    # timetable grid view
    g = client.get(f"/api/schedules/{sid}/entries", params={"view": "class", "key": "M1-1"}).json()
    assert len(g["grids"]["M1-1"]) == 26
    assert client.get(f"/api/schedules/{sid}/scores").json()["hard_passed"] is True
    assert client.get(f"/api/schedules/{sid}/validation").json()["passed"] is True
    rv = client.get(f"/api/schedules/{sid}/validation", params={"recheck": True}).json()
    assert rv["passed"] is True and rv["dataset_changed"] is False
    d = client.get(f"/api/schedules/{sid}/diagnostics").json()
    assert d["status"] == st["solver_status"] and d["status_explanation"]
    with SessionLocal() as db:   # stored separately from the source data
        assert db.query(models.ScheduleEntry).filter_by(run_id=sid).count() == 156


def test_generate_infeasible_dataset_reports_diagnostics(client):
    load(ds.infeasible_rule_conflict())
    sid = client.post("/api/schedules/generate", json={"time_limit_seconds": 10}).json()["schedule_id"]
    st = wait(client, sid)
    assert st["solver_status"] == "INFEASIBLE" and st["schedule_status"] == "no_solution"
    res = client.get(f"/api/schedules/{sid}").json()
    assert res["entries"] == [] and res["total_score"] is None
    d = res["diagnostics"]
    assert "พิสูจน์แล้ว" in d["status_explanation"]
    assert {"C1", "C3"} <= {c["rule"] for c in d["proven_conflicts"]}
    assert client.get(f"/api/schedules/{sid}/entries").status_code == 409


def test_counting_infeasible_is_stopped_by_dataset_gate(client):
    """Teacher T1 needs 4 periods but is free for 3: the Phase 1 validator already flags this
    (teacher_no_room), so the API refuses to send it to the solver."""
    load(ds.infeasible_teacher_time())
    r = client.post("/api/schedules/generate", json={"time_limit_seconds": 10})
    assert r.status_code == 422
    assert any(e["code"] == "teacher_no_room" for e in r.json()["detail"]["errors"])


def test_dataset_gate_blocks_invalid_data(client):
    client.post("/api/sample/load")
    with SessionLocal() as db:   # overload a teacher behind the importer's back
        for i in range(10):
            db.add(models.TeachingAssignment(assignment_id=f"X{i}", teacher_id="T001", subject_id="ท21101",
                                             class_id="M1-1", periods_per_week=3))
        db.commit()
    r = client.post("/api/schedules/generate", json={})
    assert r.status_code == 422
    assert "Smart Data Validator" in r.json()["detail"]["message"]
    assert client.get("/api/schedules").json() == []


def test_generate_without_data(client):
    r = client.post("/api/schedules/generate")
    assert r.status_code == 422


def test_precheck_and_config_endpoints(client):
    load(ds.infeasible_hours())
    pc = client.post("/api/schedules/precheck").json()
    assert pc["dataset_ok"] is False          # class A overload is a Phase 1 error too
    assert any(f["category"] == "demand_exceeds_slots" and f["certainty"] == "certain" for f in pc["findings"])
    cfg = client.get("/api/schedules/config").json()
    assert len(cfg["hard_constraints"]) == 10 and len(cfg["soft_constraints"]) == 11


def test_status_list_and_delete(client):
    load(ds.valid())
    sid = client.post("/api/schedules/generate", json={"time_limit_seconds": 5, "weights": {"S18": 0}, "method": "thorough"}).json()["schedule_id"]
    st = wait(client, sid)
    assert st["solver_status"] == "OPTIMAL" and st["schedule_status"] == "ready"
    res = client.get(f"/api/schedules/{sid}").json()
    assert res["config"]["weight_s18"] == 0
    assert [r["schedule_id"] for r in client.get("/api/schedules").json()] == [sid]
    assert client.delete(f"/api/schedules/{sid}").json() == {"deleted": sid}
    assert client.get(f"/api/schedules/{sid}/status").status_code == 404


def test_invalid_config_rejected(client):
    load(ds.valid())
    assert client.post("/api/schedules/generate", json={"time_limit_seconds": -1}).status_code == 422
    assert client.post("/api/schedules/generate", json={"weights": {"S12": 999}}).status_code == 422
