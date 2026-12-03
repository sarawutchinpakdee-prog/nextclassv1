"""Room open/closed grid: clicked cells become hard 'unavailable' rows for the room, and the solver avoids them."""
import pytest


def _room(client):
    return client.get("/api/datasets/rooms").json()["rows"][0]["room_id"]


def _rows(client, rid):
    return [r for r in client.get("/api/datasets/constraints", params={"limit": 5000}).json()["rows"]
            if r["constraint_type"] == "unavailable" and r["target_type"] == "room" and r["target_id"] == rid
            and r["priority"] == "hard"]


@pytest.mark.integration
def test_close_and_reopen_room(client):
    client.post("/api/sample/load")
    rid = _room(client)
    g = client.get(f"/api/planning/rooms/{rid}/availability").json()
    assert g["teacher"]["id"] == rid and g["teaching"]
    cells = [{"day": c.split("-")[0], "period": int(c.split("-")[1])} for c in g["teaching"][:3]]
    r = client.put(f"/api/planning/rooms/{rid}/availability", json={"cells": cells})
    assert r.status_code == 200 and r.json()["saved"] == 3
    assert {(x["day"], x["period"]) for x in _rows(client, rid)} == {(c["day"], c["period"]) for c in cells}
    assert client.put(f"/api/planning/rooms/{rid}/availability", json={"cells": []}).json()["saved"] == 0
    assert not _rows(client, rid)


@pytest.mark.integration
def test_unknown_room_and_bad_cell(client):
    client.post("/api/sample/load")
    assert client.get("/api/planning/rooms/NOPE/availability").status_code == 404
    assert client.put("/api/planning/rooms/NOPE/availability", json={"cells": []}).status_code == 404
    rid = _room(client)
    assert client.put(f"/api/planning/rooms/{rid}/availability", json={"cells": [{"day": "XXX", "period": 1}]}).status_code == 422
