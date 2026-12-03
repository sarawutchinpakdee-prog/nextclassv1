"""Automatic repair of uploaded CSV files: only fixes with a clear answer, then validated again."""
from pathlib import Path

from app.autofix import day_from_text, number_from_text, same_id, time_from_text
from app.csv_specs import SPECS

ADMIN = {"X-Role": "admin", "X-User": "alice"}
BROKEN = Path(__file__).resolve().parent.parent / "sample_data" / "with_errors"


def test_value_repairs():
    assert number_from_text("สี่สิบ") == 40 and number_from_text("ยี่สิบเอ็ด") == 21 and number_from_text("ร้อยยี่สิบ") == 120
    assert number_from_text("five") == 5 and number_from_text("forty-five") == 45
    assert number_from_text("3 คาบ") == 3 and number_from_text("๑๒") == 12
    assert number_from_text("3-4") is None and number_from_text("abc") is None
    assert time_from_text("8.30 น.") == "08:30" and time_from_text("0830") == "08:30" and time_from_text("13") == "13:00"
    assert time_from_text("25:00") is None
    assert day_from_text("วันจันทร์") == "MON" and day_from_text("Mon.") == "MON" and day_from_text("พฤหัสบด") == "THU"
    assert same_id("t001", {"T001", "T013"}) == "T001" and same_id("T-1", {"T001"}) == "T001"
    assert same_id("T030", {"T001", "T013"}) is None            # only looks similar: never guessed


def test_autofix_endpoint_on_demo_files(client):
    files = [("files", (s.filename, (BROKEN / s.filename).read_bytes(), "text/csv")) for s in SPECS.values()]
    r = client.post("/api/import/autofix", files=files, headers=ADMIN)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["before"]["errors"] == 11 and d["report"]["summary"]["errors"] == 6
    got = {(f["dataset"], f["column"]): (f["before"], f["after"]) for f in d["fixes"]}
    assert got[("subjects", "room_type")] == ("sciense_lab", "science_lab")
    assert got[("rooms", "capacity")] == ("สี่สิบ", "40")
    assert got[("teaching_assignments", "teacher_id")] == ("t001", "T001")
    assert got[("constraints", "value")] == ("five", "5")
    # T030 only looks like T013: left for a person, with the reason
    left = [m for m in d["manual"] if m["code"] == "fk_missing"]
    assert left and left[0]["value"] == "T030" and left[0]["reason"]
    # the repaired files validate to the same result and nothing was saved
    fixed = [("files", (f["filename"], f["content"].encode("utf-8"), "text/csv")) for f in d["files"]]
    again = client.post("/api/import/validate", files=fixed, headers=ADMIN).json()
    assert again["summary"]["errors"] == 6
    assert client.get("/api/datasets", headers=ADMIN).json()[0]["count"] == 0
