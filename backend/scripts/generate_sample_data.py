"""Generate the bundled sample data (a Thai lower-secondary school, ม.1–ม.3).

Writes clean files to sample_data/ and a deliberately messy copy to
sample_data/with_errors/ for demonstrating the Smart Data Validator.
Run:  python scripts/generate_sample_data.py
"""
import csv
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "sample_data"
MESSY = ROOT / "with_errors"

DEPTS = {
    "TH": "ภาษาไทย", "MA": "คณิตศาสตร์", "SC": "วิทยาศาสตร์และเทคโนโลยี", "SO": "สังคมศึกษา ศาสนาและวัฒนธรรม",
    "PE": "สุขศึกษาและพลศึกษา", "AR": "ศิลปะ", "CA": "การงานอาชีพ", "EN": "ภาษาต่างประเทศ", "GU": "กิจกรรมพัฒนาผู้เรียน",
}
TEACHERS = [
    ("T001", "ครูสมศรี วงศ์ไทย", "TH", 20), ("T002", "ครูประภา ศรีสุข", "TH", 20),
    ("T003", "ครูสมชาย ใจดี", "MA", 18), ("T004", "ครูวิไลวรรณ แก้วมณี", "MA", 18),
    ("T005", "ครูธนากร บุญมา", "MA", 18), ("T006", "ครูนภัสสร ทองคำ", "SC", 20),
    ("T007", "ครูกิตติพงษ์ รุ่งเรือง", "SC", 20), ("T008", "ครูอรวรรณ จันทร์เพ็ญ", "SO", 20),
    ("T009", "ครูพิชัย สายทอง", "SO", 18), ("T010", "ครูณัฐวุฒิ แข็งแรง", "PE", 18),
    ("T011", "ครูศิริพร งามตา", "AR", 18), ("T012", "ครูชัยวัฒน์ เสียงใส", "AR", 18),
    ("T013", "ครูปิยะ ดิจิทัล", "SC", 20), ("T014", "ครูมาลี ขยันงาน", "CA", 18),
    ("T015", "Mr. John Carter", "EN", 20), ("T016", "ครูสุนิสา ภาษาดี", "EN", 20),
    ("T017", "ครูรัตนา ใจกว้าง", "GU", 18),
]
# (code-suffix, Thai prefix, name, dept, periods, room_type, credits)
SUBJECT_TEMPLATE = [
    ("101", "ท", "ภาษาไทย", "TH", 3, "general", "1.5"),
    ("101", "ค", "คณิตศาสตร์พื้นฐาน", "MA", 3, "general", "1.5"),
    ("201", "ค", "คณิตศาสตร์เพิ่มเติม", "MA", 2, "general", "1.0"),
    ("101", "ว", "วิทยาศาสตร์", "SC", 3, "science_lab", "1.5"),
    ("104", "ว", "วิทยาการคำนวณ", "SC", 2, "computer_lab", "1.0"),
    ("101", "ส", "สังคมศึกษา", "SO", 3, "general", "1.5"),
    ("102", "ส", "ประวัติศาสตร์", "SO", 1, "general", "0.5"),
    ("101", "พ", "สุขศึกษา", "PE", 1, "general", "0.5"),
    ("102", "พ", "พลศึกษา", "PE", 1, "gym", "0.5"),
    ("101", "ศ", "ทัศนศิลป์", "AR", 1, "art", "0.5"),
    ("102", "ศ", "ดนตรี-นาฏศิลป์", "AR", 1, "music", "0.5"),
    ("101", "ง", "การงานอาชีพ", "CA", 1, "general", "0.5"),
    ("101", "อ", "ภาษาอังกฤษ", "EN", 3, "general", "1.5"),
    ("901", "ก", "แนะแนว", "GU", 1, "general", ""),
]
CLASSES = [("M1-1", "ม.1/1", "ม.1", 40, "T001"), ("M1-2", "ม.1/2", "ม.1", 38, "T003"),
           ("M2-1", "ม.2/1", "ม.2", 41, "T006"), ("M2-2", "ม.2/2", "ม.2", 37, "T008"),
           ("M3-1", "ม.3/1", "ม.3", 39, "T015"), ("M3-2", "ม.3/2", "ม.3", 36, "T011")]
ROOMS = [*[(f"R10{i}", f"ห้อง 10{i}", "general", 45, "อาคาร 1") for i in range(1, 9)],
         ("SCI1", "ห้องปฏิบัติการวิทยาศาสตร์ 1", "science_lab", 45, "อาคาร 2"),
         ("SCI2", "ห้องปฏิบัติการวิทยาศาสตร์ 2", "science_lab", 45, "อาคาร 2"),
         ("COM1", "ห้องคอมพิวเตอร์ 1", "computer_lab", 45, "อาคาร 3"),
         ("COM2", "ห้องคอมพิวเตอร์ 2", "computer_lab", 42, "อาคาร 3"),
         ("MUS1", "ห้องดนตรี", "music", 45, "อาคาร 4"), ("ART1", "ห้องศิลปะ", "art", 45, "อาคาร 4"),
         ("GYM1", "โรงยิม", "gym", 120, "อาคารกีฬา"), ("LIB1", "ห้องสมุด", "library", 60, "อาคาร 1")]
TIMES = [("08:30", "09:20"), ("09:20", "10:10"), ("10:20", "11:10"), ("11:10", "12:00"),
         ("12:00", "13:00"), ("13:00", "13:50"), ("13:50", "14:40"), ("14:40", "15:30")]
DAYS = ["MON", "TUE", "WED", "THU", "FRI"]


def write(path: Path, header: list[str], rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def build() -> dict[str, tuple[list[str], list[list]]]:
    teachers = [[t, n, DEPTS[d], m, f"{t.lower()}@nextclass-school.ac.th" if not n.startswith("Mr") else "john.c@nextclass-school.ac.th"]
                for t, n, d, m in TEACHERS]
    subjects, by_grade = [], {}
    for g in (1, 2, 3):
        for suf, pre, name, d, p, rt, cr in SUBJECT_TEMPLATE:
            sid = f"{pre}2{g}{suf}"
            subjects.append([sid, f"{name} {g}", DEPTS[d], p, rt, cr])
            by_grade.setdefault(g, []).append((sid, d, p))
    rooms = [list(r) for r in ROOMS]
    classes = [list(c) for c in CLASSES]
    slots = []
    for day in DAYS:
        for i, (s, e) in enumerate(TIMES, start=1):
            st = "lunch" if i == 5 else ("activity" if day == "WED" and i == 8 else "class")
            slots.append([f"{day}-{i}", day, i, s, e, st])
    load = Counter()
    by_dept = {}
    for t, _, d, m in TEACHERS:
        by_dept.setdefault(d, []).append((t, m))
    assigns, n = [], 1
    for cid, _, grade, _, _ in CLASSES:
        g = int(grade[-1])
        for sid, d, p in by_grade[g]:
            options = sorted(by_dept[d], key=lambda x: (load[x[0]] / x[1], x[0]))
            tid = options[0][0]
            load[tid] += p
            assigns.append([f"A{n:03d}", tid, sid, cid, p])
            n += 1
    constraints = [
        ["C001", "unavailable", "teacher", "T003", "MON", 1, "", "hard", "ประชุมกลุ่มสาระคณิตศาสตร์"],
        ["C002", "unavailable", "teacher", "T006", "TUE", 7, "", "hard", "ดูแลห้องปฏิบัติการ"],
        ["C003", "max_periods_per_day", "teacher", "T015", "", "", "5", "hard", "ครูต่างชาติสอนไม่เกิน 5 คาบ/วัน"],
        ["C004", "preferred", "subject", "พ21102", "THU", 6, "", "soft", "พลศึกษาช่วงบ่าย"],
        ["C005", "no_consecutive", "subject", "ค21101", "", "", "", "soft", "ไม่เรียนคณิตติดกัน"],
        ["C006", "fixed_slot", "class", "M1-1", "FRI", 7, "ก21901", "hard", "แนะแนว ม.1/1"],
        ["C007", "unavailable", "room", "GYM1", "FRI", 6, "", "hard", "ปิดปรับปรุง"],
        ["C008", "max_periods_per_day", "class", "M3-1", "", "", "6", "soft", "นักเรียน ม.3 ไม่ควรเรียนเกิน 6 คาบ/วัน"],
    ]
    return {
        "teachers": (["teacher_id", "name", "department", "max_periods_per_week", "email"], teachers),
        "subjects": (["subject_id", "name", "department", "periods_per_week", "room_type", "credits"], subjects),
        "rooms": (["room_id", "name", "room_type", "capacity", "building"], rooms),
        "classes": (["class_id", "name", "grade_level", "student_count", "homeroom_teacher_id"], classes),
        "timeslots": (["slot_id", "day", "period", "start_time", "end_time", "slot_type"], slots),
        "teaching_assignments": (["assignment_id", "teacher_id", "subject_id", "class_id", "periods_per_week"], assigns),
        "constraints": (["constraint_id", "constraint_type", "target_type", "target_id", "day", "period", "value", "priority", "note"], constraints),
    }


def messy(data):
    """Inject realistic mistakes to demo the validator."""
    import copy
    d = copy.deepcopy(data)
    h, rows = d["teachers"]
    d["teachers"] = (["Teacher ID", "name", "departmnt", "max_periods_per_week", "email"], rows)  # header typos
    rows[2][3] = "๑๘"            # Thai digits -> auto-fix
    rows[4][4] = "not-an-email"  # warning
    rows.append(["T003", "ครูซ้ำ รหัสเดิม", rows[0][2], 20, ""])  # duplicate PK
    _, rows = d["subjects"]
    rows[3][4] = "Science Lab"   # case/space -> auto-fix to science_lab
    rows[5][4] = "sciense_lab"   # typo enum -> error + did-you-mean
    _, rows = d["rooms"]
    rows[0][3] = "สี่สิบ"        # not a number
    _, rows = d["classes"]
    rows[1][4] = "T030"          # FK missing -> did you mean T003
    _, rows = d["timeslots"]
    rows[0][1] = "จันทร์"         # Thai day -> auto-fix
    rows[1][3] = "9.20"          # time format -> auto-fix
    rows[2][4] = "10:00"         # ends before it starts
    _, rows = d["teaching_assignments"]
    rows[0][1] = "t001"          # case mismatch FK
    rows[1][4] = 30              # out of range
    for r in rows[2:14]:
        r[1] = "T004"            # overload T004 (> 18 periods)
    _, rows = d["constraints"]
    rows[0][3] = "T999"          # unknown target
    rows[2][6] = "five"          # value not numeric
    rows[3][4] = ""              # preferred without day
    return d


if __name__ == "__main__":
    data = build()
    for key, (h, rows) in data.items():
        write(ROOT / f"{key}.csv", h, rows)
    for key, (h, rows) in messy(data).items():
        write(MESSY / f"{key}.csv", h, rows)
    print("written", ROOT)
