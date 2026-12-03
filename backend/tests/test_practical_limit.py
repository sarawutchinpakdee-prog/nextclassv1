"""Practical-subjects-per-day limit set per class group before generating (stored as an active dynamic constraint)."""
import pytest


@pytest.mark.integration
def test_add_list_remove_limit(client):
    client.post("/api/sample/load")
    r = client.put("/api/planning/practical-limits", json={"group_id": None, "day": "MON", "max_subjects": 1})
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    lim = client.get("/api/planning/practical-limits").json()["limits"]
    assert [(x["group_id"], x["day"], x["max_subjects"]) for x in lim if x["id"] == cid] == [(None, "MON", 1)]
    # it is an ordinary active dynamic constraint
    assert any(x["id"] == cid for x in client.get("/api/constraints/dynamic").json())
    # same key updates instead of duplicating
    client.put("/api/planning/practical-limits", json={"group_id": None, "day": "MON", "max_subjects": 2})
    assert [x["max_subjects"] for x in client.get("/api/planning/practical-limits").json()["limits"] if x["id"] == cid] == [2]
    assert client.delete(f"/api/planning/practical-limits/{cid}").status_code == 200
    assert client.delete(f"/api/planning/practical-limits/{cid}").status_code == 404


@pytest.mark.integration
def test_rejects_bad_day_and_unknown_group(client):
    client.post("/api/sample/load")
    assert client.put("/api/planning/practical-limits", json={"day": "XXX"}).status_code == 422
    assert client.put("/api/planning/practical-limits", json={"group_id": "NOPE"}).status_code == 422


@pytest.mark.integration
def test_joint_lessons_api_roundtrip(client):
    client.post("/api/sample/load")
    v = client.get("/api/planning/joint-lessons").json()
    assert v["sets"] == []
    # make two groups share a subject + teacher + periods through the data API's own rows
    rows = client.get("/api/datasets/teaching_assignments", params={"limit": 500}).json()["rows"]
    seen = {}
    for r in rows:
        seen.setdefault((r["subject_id"], r["teacher_id"], r["periods_per_week"]), []).append(r["assignment_id"])
    pair = next((ids for ids in seen.values() if len(ids) >= 2), None)
    if pair is None:
        pytest.skip("sample data has no subject taught by one teacher to two groups")
    # the sample rooms are too small for both groups together: refused, with the reason shown on the candidate
    bad = client.put("/api/planning/joint-lessons", json={"sets": [pair[:2]]})
    assert bad.status_code == 422 and "เรียนรวมไม่ได้" in bad.text
    assert client.get("/api/planning/joint-lessons").json()["sets"] == []
    assert any(c["problems"] for c in client.get("/api/planning/joint-lessons").json()["candidates"])
    from app.database import SessionLocal
    from app import models
    with SessionLocal() as db:                       # make every room big enough, then it works
        for room in db.query(models.Room).all():
            room.capacity = 500
        db.commit()
    r = client.put("/api/planning/joint-lessons", json={"sets": [pair[:2]]})
    assert r.status_code == 200, r.text
    key = r.json()["created"][0]
    assert any(s["key"] == key for s in r.json()["sets"])
    assert client.put("/api/planning/joint-lessons", json={"sets": [pair[:2]]}).status_code == 422   # already joint
    assert client.delete(f"/api/planning/joint-lessons/{key}").status_code == 200
    assert client.get("/api/planning/joint-lessons").json()["sets"] == []
