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


def test_manual_edits_fix_the_rest(client):
    """Each error left over shows the rows to edit; the person's edits are applied and validated again."""
    import json

    files = [("files", (s.filename, (BROKEN / s.filename).read_bytes(), "text/csv")) for s in SPECS.values()]
    d = client.post("/api/import/autofix", files=files, headers=ADMIN).json()
    by = {m["code"]: m for m in d["manual"]}
    assert all(m["rows"] for m in d["manual"])                       # every leftover can be edited here
    assert len(by["duplicate_key"]["rows"]) == 2                     # both copies are shown to choose from
    over = by["teacher_overload"]["rows"]
    assert over[0]["dataset"] == "teachers" and over[0]["focus"] == "max_periods_per_week"

    row = lambda code: by[code]["rows"][-1]  # noqa: E731
    edits = [
        {"filename": row("duplicate_key")["filename"], "line": row("duplicate_key")["line"], "delete": True},
        {"filename": row("invalid_int")["filename"], "line": row("invalid_int")["line"], "column": "periods_per_week", "value": "3"},
        {"filename": row("fk_missing")["filename"], "line": row("fk_missing")["line"], "column": "homeroom_teacher_id", "value": "T013"},
        {"filename": over[0]["filename"], "line": over[0]["line"], "column": "max_periods_per_week", "value": "30"},
        {"filename": row("constraint_target")["filename"], "line": row("constraint_target")["line"], "delete": True},
        {"filename": row("constraint_day")["filename"], "line": row("constraint_day")["line"], "column": "day", "value": "MON"},
    ]
    fixed = [("files", (f["filename"], f["content"].encode("utf-8"), "text/csv")) for f in d["files"]]
    r = client.post("/api/import/edit", files=fixed, data={"edits": json.dumps(edits)}, headers=ADMIN)
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["report"]["summary"]["errors"] == 0, [m["message"] for m in e["manual"]]
    assert len(e["fixes"]) == 6 and all(f["reason"].startswith("แก้เอง") for f in e["fixes"])
    bad = client.post("/api/import/edit", files=fixed, data={"edits": json.dumps([{"filename": "nope.csv", "line": 2, "delete": True}])},
                      headers=ADMIN)
    assert bad.status_code == 422


def test_suggested_values_do_not_clash(client):
    """The "แก้เอง" dialog offers values that clash with nothing: a free period, non-overlapping times, a new id."""
    import json

    from app.autofix import new_id

    assert new_id("T003", {"T001", "T003", "T019"}) == "T020" and new_id("R-101", {"R-101", "R-102"}) == "R-103"
    assert new_id("LAB", {"LAB"}) == "LAB-2"
    csv_text = ("slot_id,day,period,start_time,end_time,slot_type\n"
                "MON-1,MON,1,08:00,09:00,class\n"
                "MON-2,MON,2,08:30,09:30,class\n"        # overlaps period 1
                "MON-3,MON,3,10:00,11:00,class\n"
                "MON-3B,MON,3,11:00,12:00,class\n")      # period 3 twice on Monday
    files = [("files", ("timeslots.csv", csv_text.encode(), "text/csv"))]
    d = client.post("/api/import/autofix", files=files, headers=ADMIN).json()
    sug = {m["code"]: m["suggestions"] for m in d["manual"]}
    over = sug["slot_overlap"][0]
    assert over["set"] == {"start_time": "09:00", "end_time": "10:00"} and over["line"] == 3
    dup = next(s for code, ss in sug.items() if code in ("duplicate_combination", "slot_duplicate_period") for s in ss)
    assert dup["set"] == {"period": "4"}
    # applying the suggestions leaves no timeslot error
    edits = [{"filename": s["filename"], "line": s["line"], "column": k, "value": v} for s in (over, dup) for k, v in s["set"].items()]
    fixed = [("files", (f["filename"], f["content"].encode("utf-8"), "text/csv")) for f in d["files"]]
    e = client.post("/api/import/edit", files=fixed, data={"edits": json.dumps(edits)}, headers=ADMIN).json()
    assert not [m for m in e["manual"] if m["dataset"] == "timeslots"], [m["message"] for m in e["manual"]]
