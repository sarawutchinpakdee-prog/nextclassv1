"""Competition-style files as exported by other tools: hour columns named *_hours, P01-style periods, lunch flags and Thai
room types. The adapter must recognise them and convert them (no import happens here)."""
import csv
import io

from app.dataset_adapter import adapt


def _csv(header, rows):
    b = io.StringIO()
    w = csv.writer(b)
    w.writerow(header)
    w.writerows(rows)
    return b.getvalue().encode("utf-8")


FILES = [
    ("teacher.csv", _csv(["teacher_id", "teacher_name", "department"], [["T1", "ครูหนึ่ง", "เทคโนโลยีสารสนเทศ"], ["T2", "ครูสอง", "ครูต่างแผนก"]])),
    ("subject.csv", _csv(["subject_id", "subject_name", "theory_hours", "practice_hours", "credit"],
                         [["S1", "เว็บ", 1, 4, 3], ["S2", "อังกฤษ", 0, 2, 1]])),
    ("room.csv", _csv(["room_id", "room_name", "room_type"],
                      [["R1", "401", "ห้องเรียนทฤษฎี"], ["R2", "542", "ห้องปฏิบัติการคอมพิวเตอร์"], ["R3", "423", "ห้องเรียนภาษาจีน"]])),
    ("student_group.csv", _csv(["group_id", "group_code", "group_name", "advisor_name"], [["G1", "1", "ชทส.1", "ครูหนึ่ง"]])),
    ("timeslot.csv", _csv(["timeslot_id", "day", "day_name", "period", "start_time", "end_time", "is_lunch", "teaching_allowed", "note"],
                          [["MON_P01", "MON", "จันทร์", "P01", "08:00", "09:00", 0, 1, ""],
                           ["MON_P02", "MON", "จันทร์", "P02", "12:00", "13:00", 1, 0, "พักกลางวัน"]])),
    ("teach.csv", _csv(["teacher_id", "subject_id"], [["T1", "S1"], ["T2", "S2"]])),
    ("register.csv", _csv(["group_id", "subject_id", "theory_hours", "practice_hours", "credit"], [["G1", "S1", 1, 4, 3], ["G1", "S2", 0, 2, 1]])),
]


def _out():
    a = adapt(FILES)
    assert a is not None, "the set must be recognised as competition-style"
    return {n: list(csv.DictReader(io.StringIO(d.decode("utf-8-sig")))) for n, d in a.files}, a


def test_hour_columns_and_register_extras_are_recognised():
    out, a = _out()
    assert set(a.used) == {n for n, _ in FILES}
    assign = {r["subject_id"]: r for r in out["teaching_assignments.csv"]}
    assert assign["S1"]["periods_per_week"] == "5" and assign["S1"]["practice_periods"] == "4" and assign["S1"]["teacher_id"] == "T1"
    assert assign["S2"]["periods_per_week"] == "2"


def test_timeslots_get_numeric_periods_and_lunch_is_not_teachable():
    out, _ = _out()
    slots = {r["slot_id"]: r for r in out["timeslots.csv"]}
    assert slots["MON_P01"]["period"] == "1" and slots["MON_P01"]["slot_type"] == "class"
    assert slots["MON_P02"]["period"] == "2" and slots["MON_P02"]["slot_type"] == "lunch"


def test_room_types_teacher_department_and_defaults():
    out, a = _out()
    rooms = {r["room_id"]: r["room_type"] for r in out["rooms.csv"]}
    assert rooms == {"R1": "general", "R2": "computer_lab", "R3": "general"}
    assert {r["teacher_id"]: r["department"] for r in out["teachers.csv"]}["T1"] == "เทคโนโลยีสารสนเทศ"
    assert out["classes.csv"][0]["student_count"] == "40"
    assert any(n.code == "adapter_default" and "40" in n.message for n in a.notes)


def test_teacher_load_above_default_raises_the_limit_and_warns():
    reg = [("register.csv", _csv(["group_id", "subject_id", "theory_hours", "practice_hours", "credit"],
                                 [[f"G{i}", "S1", 1, 12, 3] for i in range(1, 5)]))]
    files = [f for f in FILES if f[0] != "register.csv"] + reg
    a = adapt(files)
    teachers = {r["teacher_id"]: r for r in csv.DictReader(io.StringIO(dict(a.files)["teachers.csv"].decode("utf-8-sig")))}
    assert teachers["T1"]["max_periods_per_week"] == str(4 * 13)
    assert any(n.code == "adapter_teacher_load" and n.severity == "warning" for n in a.notes)


def test_teacher_with_more_periods_than_slots_blocks_the_import(client):
    files = [("files", (n, d, "text/csv")) for n, d in FILES]
    rep = client.post("/api/import/validate", files=files).json()
    issue = next(i for i in rep["issues"] if i["code"] == "teacher_exceeds_slots")
    assert issue["severity"] == "error" and "T1" in issue["message"] and "นำเข้าไม่ได้" in issue["message"]
    assert rep["ok"] is False
    # the commit is refused too, and nothing is written
    r = client.post("/api/import/commit", files=files).json()
    assert r["committed"] is False


def _overloaded_files():
    """Two groups both study S1 (6 periods) with T1 -> T1 has 12 periods but the week has only 10 teaching slots."""
    slots = [[f"MON_P{p:02d}", "MON", f"P{p:02d}", f"{7 + p:02d}:00", f"{7 + p:02d}:50", 0, 1, ""] for p in range(1, 11)]
    return [
        ("teacher.csv", _csv(["teacher_id", "teacher_name", "department"], [["T1", "ครูหนึ่ง", "IT"], ["T2", "ครูสอง", "IT"]])),
        ("subject.csv", _csv(["subject_id", "subject_name", "theory_hours", "practice_hours", "credit"], [["S1", "เว็บ", 3, 3, 3], ["S2", "อังกฤษ", 0, 2, 1]])),
        ("room.csv", _csv(["room_id", "room_name", "room_type"], [["R1", "401", "ห้องเรียนทฤษฎี"], ["R2", "402", "ห้องเรียนทฤษฎี"]])),
        ("student_group.csv", _csv(["group_id", "group_name"], [["G1", "ก1"], ["G2", "ก2"]])),
        ("timeslot.csv", _csv(["timeslot_id", "day", "period", "start_time", "end_time", "is_lunch", "teaching_allowed", "note"], slots)),
        ("teach.csv", _csv(["teacher_id", "subject_id"], [["T1", "S1"], ["T2", "S2"]])),
        ("register.csv", _csv(["group_id", "subject_id", "theory_hours", "practice_hours", "credit"],
                              [["G1", "S1", 3, 3, 3], ["G2", "S1", 3, 3, 3], ["G1", "S2", 0, 2, 1]])),
    ]


def test_import_page_gives_how_to_fix_advice_with_one_click_moves(client):
    files = [("files", (n, d, "text/csv")) for n, d in _overloaded_files()]
    d = client.post("/api/import/autofix", files=files).json()
    item = next(m for m in d["manual"] if m["code"] == "teacher_exceeds_slots")
    text = " ".join(item["guidance"])
    assert "T1" in text and "T2" in text and "ย้าย" in text           # who is over, who has room, what to move
    move = next(s for s in item["suggestions"] if "ไปให้ T2" in s["label"])
    assert move["filename"] == "teaching_assignments.csv" and move["set"] == {"teacher_id": "T2"}
    assert any(t["filename"] == "teaching_assignments.csv" and t["rows"] for t in d["tables"])   # every file is editable

    # applying the suggested move through the edit endpoint fixes the error
    canon = [("files", (f["filename"], f["content"].encode("utf-8"), "text/csv")) for f in d["files"]]
    edits = [{"filename": move["filename"], "line": move["line"], "column": "teacher_id", "value": "T2"}]
    r = client.post("/api/import/edit", files=canon, data={"edits": __import__("json").dumps(edits)}).json()
    assert r["report"]["summary"]["errors"] == 0, [i["message"] for i in r["report"]["issues"] if i["severity"] == "error"]


def test_edit_endpoint_converts_a_teach_register_set_first_and_returns_every_table(client):
    files = [("files", (n, d, "text/csv")) for n, d in _overloaded_files()]
    r = client.post("/api/import/edit", files=files, data={"edits": "[]"}).json()
    assert {t["filename"] for t in r["tables"]} >= {"teachers.csv", "subjects.csv", "rooms.csv", "classes.csv", "timeslots.csv", "teaching_assignments.csv"}
    assert {f["filename"] for f in r["files"]} >= {"teaching_assignments.csv"}      # the converted files replace the originals
