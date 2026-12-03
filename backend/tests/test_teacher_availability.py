"""Teacher availability grid: clicked cells become hard 'unavailable' rows in constraints (read by solver/validator)."""
import pytest


def _teacher(client):
    return client.get("/api/datasets/teachers").json()["rows"][0]["teacher_id"]


def _rows(client, tid):
    return [r for r in client.get("/api/datasets/constraints", params={"limit": 5000}).json()["rows"]
            if r["constraint_type"] == "unavailable" and r["target_type"] == "teacher" and r["target_id"] == tid]


@pytest.mark.integration
def test_grid_shows_teaching_week_and_existing_rows(client):
    client.post("/api/sample/load")
    tid = _teacher(client)
    g = client.get(f"/api/planning/teachers/{tid}/availability").json()
    assert g["teacher"]["id"] == tid and g["days"] and g["periods"] and g["teaching"]
    existing = {(r["day"], r["period"]) for r in _rows(client, tid) if r["priority"] == "hard" and r["period"]}
    assert existing <= {(c["day"], c["period"]) for c in g["unavailable"]}


@pytest.mark.integration
def test_save_replaces_hard_rows_and_keeps_dataset_valid(client):
    client.post("/api/sample/load")
    tid = _teacher(client)
    g = client.get(f"/api/planning/teachers/{tid}/availability").json()
    d = g["days"][0]
    cells = [{"day": d, "period": p} for p in g["periods"][:2] if f"{d}-{p}" in g["teaching"]]
    r = client.put(f"/api/planning/teachers/{tid}/availability", json={"cells": cells})
    assert r.status_code == 200 and r.json()["saved"] == len(cells)
    hard = [x for x in _rows(client, tid) if x["priority"] == "hard"]
    assert {(x["day"], x["period"]) for x in hard} == {(c["day"], c["period"]) for c in cells}
    # the stored dataset still passes the Smart Validator (solver gate)
    from app.database import SessionLocal
    from app.scheduling import dataset_gate
    db = SessionLocal()
    try:
        assert dataset_gate(db)["summary"]["errors"] == 0
    finally:
        db.close()
    # clearing all cells removes the hard rows
    assert client.put(f"/api/planning/teachers/{tid}/availability", json={"cells": []}).json()["saved"] == 0
    assert not [x for x in _rows(client, tid) if x["priority"] == "hard"]


@pytest.mark.integration
def test_save_rejects_non_teaching_cells_and_unknown_teacher(client):
    client.post("/api/sample/load")
    tid = _teacher(client)
    assert client.put(f"/api/planning/teachers/{tid}/availability", json={"cells": [{"day": "SUN", "period": 1}]}).status_code == 422
    assert client.put("/api/planning/teachers/NOPE/availability", json={"cells": []}).status_code == 404


@pytest.mark.integration
@pytest.mark.solver
def test_solver_respects_cells_from_the_grid(client):
    client.post("/api/sample/load")
    tid = _teacher(client)
    g = client.get(f"/api/planning/teachers/{tid}/availability").json()
    d = g["days"][0]
    cells = [{"day": d, "period": p} for p in g["periods"] if f"{d}-{p}" in g["teaching"]]   # the whole first day
    client.put(f"/api/planning/teachers/{tid}/availability", json={"cells": cells})
    from .test_schedule_api import wait
    sid = client.post("/api/schedules/generate", json={"time_limit_seconds": 20, "num_workers": 4}).json()["schedule_id"]
    st = wait(client, sid, timeout=120)
    assert st["schedule_status"] == "ready", st
    grids = client.get(f"/api/schedules/{sid}/entries", params={"view": "teacher"}).json()["grids"]
    entries = [e for g in grids.values() for e in g.values()]
    assert entries and not any(e["teacher_id"] == tid and e["day"] == d for e in entries)
