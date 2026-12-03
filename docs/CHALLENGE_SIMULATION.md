# Challenge Simulation Guide (Lucky Challenge LC01–LC16) — Next Class

Challenge Simulation คือ **การจำลอง** เพื่อทดสอบความสามารถของ Solver กับเงื่อนไขพิเศษ — ไม่ใช่ระบบสุ่มโจทย์ และไม่มีหน้า Dashboard แยก
* ใช้ Solver CP-SAT + Independent Validator **จริง**
* **ไม่แก้ Dataset ต้นฉบับ** และ **ไม่แก้ตารางจริง** — ผลลัพธ์อยู่ในหน่วยความจำเท่านั้น
* ถ้าต้องการนำเงื่อนไขไปใช้จริง ต้องสร้าง Proposal (`POST /api/simulation/propose`) → Preview → Admin Apply เหมือนคำสั่งทั่วไป

## Scenario
| ID | เงื่อนไข |
|---|---|
| LC01 | ห้ามเรียนวันศุกร์ |
| LC02 | ห้ามเรียนช่วง 12:00–13:00 |
| LC03 | ครู T03 ไม่ว่างวันพุธ |
| LC04 | กลุ่ม G05 ไม่ว่างวันอังคารคาบ 7–8 |
| LC05 | ปิดห้อง R09 |
| LC06 | ปิดห้อง R10 วันพุธ |
| LC07 | ปิดห้อง R13 วันศุกร์คาบ 1–4 |
| LC08 | ปิดห้อง R11 วันอังคารคาบ 1–2 |
| LC09 | วิชาปฏิบัติ S02, S04P, S05 ต้องจัด 2 คาบต่อเนื่อง |
| LC10 | S04 ทฤษฎีต้องมาก่อนปฏิบัติ S04P |
| LC11 | S02 จัดได้เฉพาะช่วงบ่าย |
| LC12 | S05 ห้ามจัดวันศุกร์ |
| LC13 | แต่ละกลุ่มเรียนวิชาปฏิบัติไม่เกิน 1 วิชาต่อวัน |
| LC14 | T07 ไม่ว่างวันพฤหัสบดีคาบ 1–2 |
| LC15 | G02 ต้องเรียน S03 กับ T08 เท่านั้น |
| LC16 | เงื่อนไขใหม่จาก JSON (`room_restriction`) — ทดสอบว่าเพิ่มประเภทเงื่อนไขได้โดยไม่มี ID ล่วงหน้า |
| INF-COUNT, INF-SOLVER | สถานการณ์ที่ตั้งใจให้ **ไม่มีคำตอบ** เพื่อทดสอบ Diagnostics |

ชุดข้อมูลที่ใช้: `backend/sample_data/challenge/` (6 กลุ่มเรียน, 144 คาบ/สัปดาห์)

## วิธีที่ 1 — CLI (เหมาะกับการสาธิต)
```bash
cd backend
python scripts/run_challenges.py LC03                 # ทีละข้อ
python scripts/run_challenges.py                      # LC01–LC16 ทีละข้อ
python scripts/run_challenges.py LC03 LC05 LC11 --combine   # หลายเงื่อนไขพร้อมกัน
python scripts/run_challenges.py --infeasible         # กรณีไม่มีคำตอบ + สาเหตุ
python scripts/run_challenges.py LC01 --time 20 --workers 8
```
แสดง: สถานะ Solver, ผ่าน Hard หรือไม่, คะแนนก่อน/หลัง, เวลา, ผลเทียบความคาดหมาย, ความขัดแย้งที่ตรวจพบ, สาเหตุเมื่อไม่มีคำตอบ

## วิธีที่ 2 — API (Admin)
```bash
GET  /api/simulation/scenarios                       # รายการ + เงื่อนไขที่จะใช้
POST /api/simulation/run   {"scenario_ids":["LC03"], "combine":false, "dataset":"challenge", "time_limit_seconds":20, "num_workers":4}
GET  /api/simulation/jobs/{job_id}                   # ผล: solver_status, hard_passed, violations, dynamic_checks, score_before/after, diagnostics
POST /api/simulation/propose {"scenario_ids":["LC03"]}   # (ทางเลือก) สร้าง Proposal บนข้อมูลจริง — ยังต้อง Preview + Apply
```
`dataset: "database"` = ใช้ข้อมูลที่อยู่ในระบบ (ยังคงไม่แก้ข้อมูล)

## เวลาที่ต้องใช้ (วัดจริง Phase 5)
ชุด Challenge ต้องใช้ประมาณ **12–15 วินาที/สถานการณ์** ที่ 4 workers บนเครื่องที่ว่าง (Windows 11, 8 logical cores)
ถ้าเครื่องถูกใช้งานหนักพร้อมกัน Solver อาจหมดเวลาและได้ `UNKNOWN` — ให้เพิ่ม `--time`/`time_limit_seconds` เป็น 20–30 วินาที
ค่าเริ่มต้นของ API เปลี่ยนจาก 10 เป็น **30 วินาที** ใน Phase 5 (10 วินาทีไม่พอสำหรับชุด Challenge)
