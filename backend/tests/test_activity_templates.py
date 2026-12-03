"""Fixed-time activity templates: one click writes an activity subject, assignments and hard fixed_slot rows."""
import pytest

from app import models
from app.database import SessionLocal


def _constraints(client):
    return client.get("/api/datasets/constraints", params={"limit": 5000}).json()["rows"]


def _groups(client):
    return client.get("/api/datasets/classes", params={"limit": 5000}).json()["rows"]


@pytest.mark.integration
def test_templates_list_and_preview(client):
    client.post("/api/sample/load")
    t = client.get("/api/planning/activity-templates").json()["templates"]
    assert {x["key"] for x in t} >= {"PROORG", "HOMEROOM"} and all(x["periods"] for x in t)
    p = client.post("/api/planning/activity-templates/preview", json={"key": "PROORG"}).json()
    assert len(p["groups"]) == len(_groups(client))
    assert {g["status"] for g in p["groups"]} <= {"assign", "reserve"}


@pytest.mark.integration
def test_apply_writes_fixed_slot_rows_and_is_idempotent_and_removable(client):
    client.post("/api/sample/load")
    tpl = next(x for x in client.get("/api/planning/activity-templates").json()["templates"] if x["key"] == "PROORG")
    r = client.post("/api/planning/activity-templates/apply", json={"key": "PROORG"})
    assert r.status_code == 200, r.text
    body = r.json()
    n_groups = len(_groups(client))
    assert body["created"]["fixed_slot"] + body["created"]["reserved"] == n_groups * len(tpl["periods"])
    fx = [c for c in _constraints(client) if c["constraint_id"].startswith("FX-PROORG-")]
    assert len(fx) == body["created"]["fixed_slot"]
    assert all(c["constraint_type"] == "fixed_slot" and c["value"] == "ACT-PROORG" and c["day"] == tpl["day"] for c in fx)
    # applying again replaces instead of duplicating
    again = client.post("/api/planning/activity-templates/apply", json={"key": "PROORG"}).json()
    assert again["created"] == body["created"]
    assert len([c for c in _constraints(client) if c["constraint_id"].startswith(("FX-PROORG-", "RS-PROORG-"))]) \
        == n_groups * len(tpl["periods"])
    assert client.get("/api/planning/activity-templates").json()["templates"][0]["applied"] is True
    # remove
    assert client.delete("/api/planning/activity-templates/PROORG").json()["removed"] > 0
    assert not [c for c in _constraints(client) if c["constraint_id"].startswith(("FX-PROORG-", "RS-PROORG-"))]
    with SessionLocal() as db:
        assert db.get(models.Subject, "ACT-PROORG") is None


@pytest.mark.integration
def test_group_without_homeroom_teacher_gets_the_time_reserved(client):
    client.post("/api/sample/load")
    with SessionLocal() as db:
        g = db.scalars(__import__("sqlalchemy").select(models.ClassGroup)).first()
        g.homeroom_teacher_id = None
        gid = g.class_id
        db.commit()
    p = client.post("/api/planning/activity-templates/preview", json={"key": "PROORG"}).json()
    row = next(x for x in p["groups"] if x["class_id"] == gid)
    assert row["status"] == "reserve" and row["reason"]


@pytest.mark.integration
def test_bad_periods_are_rejected(client):
    client.post("/api/sample/load")
    assert client.post("/api/planning/activity-templates/preview", json={"key": "PROORG", "day": "SUN", "periods": [1]}).status_code == 422
    assert client.post("/api/planning/activity-templates/preview", json={"key": "NOPE"}).status_code == 404


@pytest.mark.integration
@pytest.mark.solver
def test_solver_puts_the_activity_at_the_fixed_time(client):
    from .test_schedule_api import wait
    client.post("/api/sample/load")
    body = client.post("/api/planning/activity-templates/apply", json={"key": "PROORG"}).json()
    assert body["created"]["fixed_slot"] > 0, body
    tpl = next(x for x in client.get("/api/planning/activity-templates").json()["templates"] if x["key"] == "PROORG")
    sid = client.post("/api/schedules/generate", json={"time_limit_seconds": 30, "num_workers": 4}).json()["schedule_id"]
    st = wait(client, sid, timeout=180)
    assert st["schedule_status"] == "ready", st
    grids = client.get(f"/api/schedules/{sid}/entries", params={"view": "class"}).json()["grids"]
    entries = [e for g in grids.values() for e in g.values()]
    act = [e for e in entries if e["subject_id"] == "ACT-PROORG"]
    assigned = [g for g in body["groups"] if g["status"] == "assign"]
    assert len(act) == len(assigned) * len(tpl["periods"])
    assert all(e["day"] == tpl["day"] and e["period"] in tpl["periods"] for e in act)
    reserved = {g["class_id"] for g in body["groups"] if g["status"] == "reserve"}
    assert not any(e["class_id"] in reserved and e["day"] == tpl["day"] and e["period"] in tpl["periods"] for e in entries)
