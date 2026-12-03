"""Generate the small / medium / large sample datasets (a vocational IT college, ปวส.).

The competition rubric asks for sample data in three sizes so the judges can try the system for real.
Each set is a complete, solvable 7-file dataset written to sample_data/sizes/<size>/.

  small  :  3 groups,  9 teachers,  5 rooms,  81 periods/week
  medium : 10 groups, 21 teachers, 10 rooms, 270 periods/week
  large  : 30 groups, 49 teachers, 27 rooms, 810 periods/week
Plus students/students.csv + students/enrollments.csv (individual students, optional) for each size.

Run:  python scripts/generate_size_sets.py      (deterministic: the same files every time)
"""
import csv
import math
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "sample_data" / "sizes"
SIZES = {"small": 3, "medium": 10, "large": 30}
DAYS = ["MON", "TUE", "WED", "THU", "FRI"]
# 10 periods a day, 08:00-18:00; period 5 is lunch -> 45 teaching periods a week
TIMES = [("08:00", "09:00"), ("09:00", "10:00"), ("10:00", "11:00"), ("11:00", "12:00"), ("12:00", "13:00"),
         ("13:00", "14:00"), ("14:00", "15:00"), ("15:00", "16:00"), ("16:00", "17:00"), ("17:00", "18:00")]
DEPTS = {"TH": "ภาษาไทย", "EN": "ภาษาอังกฤษ", "MA": "คณิตศาสตร์", "SO": "สังคมศึกษา", "PE": "พลศึกษา",
         "SC": "วิทยาศาสตร์", "IT": "เทคโนโลยีสารสนเทศ", "AI": "ปัญญาประดิษฐ์"}
# subject_id, name, dept, periods/week, room_type
SUBJECTS = [
    ("20000-1101", "ภาษาไทยเพื่อการสื่อสาร", "TH", 2, "general"),
    ("20000-1201", "ภาษาอังกฤษเพื่อการสื่อสาร", "EN", 3, "general"),
    ("20000-1401", "คณิตศาสตร์ประยุกต์", "MA", 2, "general"),
    ("20000-1501", "หน้าที่พลเมือง", "SO", 1, "general"),
    ("20000-1601", "พลศึกษาเพื่อสุขภาพ", "PE", 2, "gym"),
    ("20000-1301", "ฟิสิกส์พื้นฐาน", "SC", 2, "science_lab"),
    ("30901-2001", "การเขียนโปรแกรมเว็บ", "IT", 4, "computer_lab"),
    ("30901-2002", "ระบบฐานข้อมูล", "IT", 3, "computer_lab"),
    ("30901-2003", "เครือข่ายคอมพิวเตอร์", "IT", 3, "computer_lab"),
    ("31901-2001", "ปัญญาประดิษฐ์เบื้องต้น", "AI", 4, "computer_lab"),
    ("20000-2001", "กิจกรรมโฮมรูม", "SO", 1, "general"),
]
FIRST = ["สมชาย", "สมศรี", "วิไล", "ธนากร", "นภัสสร", "กิตติ", "อรวรรณ", "พิชัย", "ณัฐวุฒิ", "ศิริพร", "ชัยวัฒน์", "ปิยะ",
         "มาลี", "สุนิสา", "รัตนา", "ประภา", "อนุชา", "จันทร์เพ็ญ", "วีระ", "กนกวรรณ"]
LAST = ["ใจดี", "วงศ์ไทย", "แก้วมณี", "บุญมา", "ทองคำ", "รุ่งเรือง", "สายทอง", "แข็งแรง", "งามตา", "เสียงใส"]
MAX_LOAD = 20


def write(folder: Path, name: str, header: list[str], rows: list[list]) -> None:
    with open(folder / name, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def build(size: str, n_groups: int) -> None:
    folder = OUT / size
    folder.mkdir(parents=True, exist_ok=True)
    groups = [(f"G{g + 1:02d}", f"ปวส.{1 + g % 2}/{g // 2 + 1}-IT", f"ปวส.{1 + g % 2}") for g in range(n_groups)]

    # teachers: enough per department for every group's hours, each at most MAX_LOAD periods
    need = {}
    for sid, _, dept, per, _ in SUBJECTS:
        need[dept] = need.get(dept, 0) + per * n_groups
    teachers, by_dept = [], {}
    for dept, hours in need.items():
        for i in range(max(1, math.ceil(hours / (MAX_LOAD - 2)))):
            tid = f"T{len(teachers) + 1:03d}"
            k = len(teachers)
            teachers.append([tid, f"ครู{FIRST[k % len(FIRST)]} {LAST[(k // len(FIRST) + k) % len(LAST)]}", DEPTS[dept], MAX_LOAD,
                             f"{tid.lower()}@college.ac.th"])
            by_dept.setdefault(dept, []).append(tid)

    # assignments: each group studies every subject; teachers of a department take groups in turn
    load = {t[0]: 0 for t in teachers}
    assigns = []
    for gid, _, _ in groups:
        for sid, _, dept, per, _ in SUBJECTS:
            tid = min(by_dept[dept], key=lambda t: (load[t], t))
            load[tid] += per
            assigns.append([f"A{len(assigns) + 1:04d}", tid, sid, gid, per])
    homeroom = {a[3]: a[1] for a in assigns if a[2] == "20000-2001"}

    # rooms: per type, the weekly periods needed / 45 slots, with 40% slack
    periods_by_type = {}
    for sid, _, _, per, rtype in SUBJECTS:
        periods_by_type[rtype] = periods_by_type.get(rtype, 0) + per * n_groups
    rooms = []
    labels = {"general": ("ห้องเรียน", "อาคาร 1"), "computer_lab": ("ห้องปฏิบัติการคอมพิวเตอร์", "อาคาร IT"),
              "science_lab": ("ห้องปฏิบัติการวิทยาศาสตร์", "อาคาร 2"), "gym": ("โรงยิม", "โรงยิม")}
    for rtype, per in periods_by_type.items():
        for i in range(max(1, math.ceil(per / 45 * 1.4))):
            name, bld = labels[rtype]
            rooms.append([f"{rtype[:2].upper()}{i + 1:02d}", f"{name} {i + 1}", rtype, 45 if rtype != "gym" else 80, bld])

    slots = []
    for d in DAYS:
        for p, (a, b) in enumerate(TIMES, 1):
            slots.append([f"{d}-{p}", d, p, a, b, "lunch" if p == 5 else "class"])

    # a few realistic rules: meetings, a teacher's day limit, homeroom fixed on Monday morning (soft)
    cons, c = [], 1
    for i, t in enumerate(teachers[:: max(1, len(teachers) // 4)]):
        cons.append([f"C{c:03d}", "unavailable", "teacher", t[0], DAYS[i % 5], 9 + i % 2, "", "hard", "ประชุม/ภารกิจ"])
        c += 1
    cons.append([f"C{c:03d}", "max_periods_per_day", "teacher", teachers[0][0], "", "", 6, "hard", "สอนไม่เกิน 6 คาบต่อวัน"])
    c += 1
    cons.append([f"C{c:03d}", "unavailable", "class", groups[0][0], "WED", 10, "", "soft", "กิจกรรมชมรมเย็นวันพุธ"])

    write(folder, "teachers.csv", ["teacher_id", "name", "department", "max_periods_per_week", "email"], teachers)
    write(folder, "subjects.csv", ["subject_id", "name", "department", "periods_per_week", "room_type", "credits"],
          [[s, n, DEPTS[d], p, r, f"{p / 2:g}"] for s, n, d, p, r in SUBJECTS])
    write(folder, "rooms.csv", ["room_id", "name", "room_type", "capacity", "building"], rooms)
    write(folder, "classes.csv", ["class_id", "name", "grade_level", "student_count", "homeroom_teacher_id"],
          [[g, n, lv, 32 + (i * 3) % 9, homeroom[g]] for i, (g, n, lv) in enumerate(groups)])
    write(folder, "timeslots.csv", ["slot_id", "day", "period", "start_time", "end_time", "slot_type"], slots)
    write(folder, "teaching_assignments.csv", ["assignment_id", "teacher_id", "subject_id", "class_id", "periods_per_week"], assigns)
    write(folder, "constraints.csv", ["constraint_id", "constraint_type", "target_type", "target_id", "day", "period", "value",
                                      "priority", "note"], cons)
    print(f"{size:6s}: {len(groups)} groups, {len(teachers)} teachers, {len(rooms)} rooms, "
          f"{sum(a[4] for a in assigns)} periods/week")


if __name__ == "__main__":
    for s, n in SIZES.items():
        build(s, n)


def students(size: str, n_groups: int, per_group: int = 12) -> None:
    """students.csv + enrollments.csv: a few students take one subject again with another group (เรียนซ้ำ)."""
    folder = OUT / size / "students"   # kept apart, so dropping the size folder imports just the 7 core files
    folder.mkdir(parents=True, exist_ok=True)
    rows, enrol = [], []
    for g in range(n_groups):
        gid = f"G{g + 1:02d}"
        for i in range(per_group):
            sid = f"6{g + 1:02d}{i + 1:03d}"
            k = g * per_group + i
            rows.append([sid, f"{FIRST[k % len(FIRST)]} {LAST[(k * 7) % len(LAST)]}", gid])
            if n_groups > 1 and i < 2:          # two students per group repeat a subject with the next group
                other = f"G{(g + 1) % n_groups + 1:02d}"
                enrol.append([sid, SUBJECTS[6 + i][0], other])
    write(folder, "students.csv", ["student_id", "name", "class_id"], rows)
    write(folder, "enrollments.csv", ["student_id", "subject_id", "section_class_id"], enrol)


if __name__ == "__main__":
    for s, n in SIZES.items():
        students(s, n)
