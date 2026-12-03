"""Generate the Challenge-Ready test dataset (competition-style IDs).

Used by the Lucky Challenge simulation scenarios LC01–LC16, whose IDs
(T03, G05, R09, S02, ...) follow the competition naming. It is a normal
dataset: it can be imported through the UI/API (POST /api/sample/load?variant=challenge).

Shape: 5 days x 8 periods (period 5 = 12:00–13:00 is a teaching slot so the
lunch-break challenge LC02 is meaningful), 6 groups, 10 teachers, 14 rooms,
10 subjects (S04 theory + S04P practical part of the same course).
Run:  python scripts/generate_challenge_data.py
"""
import csv
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "sample_data" / "challenge"
DAYS = ["MON", "TUE", "WED", "THU", "FRI"]
TIMES = [("08:00", "09:00"), ("09:00", "10:00"), ("10:00", "11:00"), ("11:00", "12:00"),
         ("12:00", "13:00"), ("13:00", "14:00"), ("14:00", "15:00"), ("15:00", "16:00")]
TEACHERS = [("T01", "ครูอนุชา ภาษาดี", "ภาษาไทย", 24), ("T02", "ครูกมล คอมพิวเตอร์", "คอมพิวเตอร์", 24),
            ("T03", "ครูสมชาย คณิตกิจ", "คณิตศาสตร์", 24), ("T04", "ครูวีระ ไฟฟ้า", "อิเล็กทรอนิกส์", 24),
            ("T05", "ครูปรีชา วงจร", "อิเล็กทรอนิกส์", 24), ("T06", "ครูนภา วิทยา", "วิทยาศาสตร์", 24),
            ("T07", "Ms. Emily Stone", "ภาษาอังกฤษ", 24), ("T08", "ครูอรุณ เลขา", "คณิตศาสตร์", 24),
            ("T09", "ครูชาตรี กีฬา", "พลศึกษา", 24), ("T10", "ครูสุดา สังคม", "สังคมศึกษา", 24)]
SUBJECTS = [("S01", "ภาษาไทยเพื่ออาชีพ", "ภาษาไทย", 3, "general"),
            ("S02", "ปฏิบัติคอมพิวเตอร์", "คอมพิวเตอร์", 2, "computer_lab"),
            ("S03", "คณิตศาสตร์ช่าง", "คณิตศาสตร์", 4, "general"),
            ("S04", "อิเล็กทรอนิกส์เบื้องต้น (ทฤษฎี)", "อิเล็กทรอนิกส์", 2, "general"),
            ("S04P", "อิเล็กทรอนิกส์เบื้องต้น (ปฏิบัติ)", "อิเล็กทรอนิกส์", 2, "science_lab"),
            ("S05", "ปฏิบัติวิทยาศาสตร์", "วิทยาศาสตร์", 2, "science_lab"),
            ("S06", "ภาษาอังกฤษในงานอาชีพ", "ภาษาอังกฤษ", 3, "general"),
            ("S07", "พลศึกษา", "พลศึกษา", 2, "gym"),
            ("S08", "หน้าที่พลเมือง", "สังคมศึกษา", 2, "general"),
            ("S09", "กิจกรรมแนะแนว", "สังคมศึกษา", 2, "general")]
GROUPS = [("G01", "ปวช.1/1", "ปวช.1", 34), ("G02", "ปวช.1/2", "ปวช.1", 32), ("G03", "ปวช.1/3", "ปวช.1", 30),
          ("G04", "ปวช.2/1", "ปวช.2", 35), ("G05", "ปวช.2/2", "ปวช.2", 33), ("G06", "ปวช.2/3", "ปวช.2", 31)]
ROOMS = [*[(f"R0{i}", f"ห้องเรียน {i}", "general", 40, "อาคาร 1") for i in range(1, 9)],
         ("R09", "ห้องคอมพิวเตอร์ 1", "computer_lab", 40, "อาคาร 2"),
         ("R10", "ห้องคอมพิวเตอร์ 2", "computer_lab", 40, "อาคาร 2"),
         ("R11", "ห้องปฏิบัติการ 1", "science_lab", 40, "อาคาร 3"),
         ("R12", "ห้องปฏิบัติการ 2", "science_lab", 40, "อาคาร 3"),
         ("R13", "โรงยิม", "gym", 120, "อาคารกีฬา"),
         ("R14", "ห้องสมุด", "library", 60, "อาคาร 1")]
FIRST, SECOND = ["G01", "G02", "G03"], ["G04", "G05", "G06"]
TEACH = {  # subject -> {group: teacher}
    "S01": {g: "T01" for g in FIRST + SECOND},
    "S02": {g: "T02" for g in FIRST + SECOND},
    "S03": {**{g: "T03" for g in FIRST}, **{g: "T08" for g in SECOND}},
    "S04": {**{g: "T04" for g in FIRST}, **{g: "T05" for g in SECOND}},
    "S04P": {**{g: "T04" for g in FIRST}, **{g: "T05" for g in SECOND}},
    "S05": {g: "T06" for g in FIRST + SECOND},
    "S06": {g: "T07" for g in FIRST + SECOND},
    "S07": {g: "T09" for g in FIRST + SECOND},
    "S08": {g: "T10" for g in FIRST + SECOND},
    "S09": {**{g: "T02" for g in FIRST}, **{g: "T10" for g in SECOND}},
}


def write(name, header, rows):
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    write("teachers.csv", ["teacher_id", "name", "department", "max_periods_per_week", "email"],
          [(t, n, d, m, "") for t, n, d, m in TEACHERS])
    write("subjects.csv", ["subject_id", "name", "department", "periods_per_week", "room_type", "credits"],
          [(s, n, d, p, r, "") for s, n, d, p, r in SUBJECTS])
    write("rooms.csv", ["room_id", "name", "room_type", "capacity", "building"], ROOMS)
    write("classes.csv", ["class_id", "name", "grade_level", "student_count", "homeroom_teacher_id"],
          [(g, n, lv, c, "") for g, n, lv, c in GROUPS])
    write("timeslots.csv", ["slot_id", "day", "period", "start_time", "end_time", "slot_type"],
          [(f"{d}-{i}", d, i, a, b, "class") for d in DAYS for i, (a, b) in enumerate(TIMES, 1)])
    periods = {s: p for s, _, _, p, _ in SUBJECTS}
    rows, n = [], 0
    for g, *_ in GROUPS:
        for s, _, _, _, _ in SUBJECTS:
            n += 1
            rows.append((f"A{n:03d}", TEACH[s][g], s, g, periods[s]))
    write("teaching_assignments.csv", ["assignment_id", "teacher_id", "subject_id", "class_id", "periods_per_week"], rows)
    write("constraints.csv", ["constraint_id", "constraint_type", "target_type", "target_id", "day", "period", "value", "priority", "note"], [])
    print(f"wrote {OUT}: {len(rows)} assignments, {sum(r[4] for r in rows)} lessons")


if __name__ == "__main__":
    main()
