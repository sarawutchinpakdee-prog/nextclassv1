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
