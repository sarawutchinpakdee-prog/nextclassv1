# Next Class — Phase 2 Completion Report
**Scheduling Engine & Optimization (Google OR-Tools CP-SAT)** · 27 พ.ย. 2026

## 1. Architecture ของ Solver
```
FastAPI  ──POST /api/schedules/generate──►  Dataset gate (Phase 1 Smart Data Validator, 0 errors)
                                              │ 202 Accepted + schedule_id
                                              ▼
                                   Background worker (ThreadPoolExecutor, 1 run ต่อครั้ง)
                                              │
   app/engine  (ไม่ import FastAPI/SQLAlchemy)│
   ├─ problem.py   ── build_problem(records) ─┤  อ่าน Dataset จาก DB → Problem
   ├─ diagnosis.py ── precheck()             ─┤  เงื่อนไขจำเป็นแบบนับจำนวน (certain) + hints
   ├─ solver.py    ── solve()                ─┤  CP-SAT: ตัวแปร → H01–H10 → S11–S20 → objective → solve
   │                  find_conflicts()        │  ถ้า INFEASIBLE: หา conflict core ด้วย assumptions
   ├─ schedule_validator.py ── validate_schedule() ◄── ใช้แค่ Problem + entries (ไม่อ่านตัวแปร Solver)
   └─ metrics.py   ── score_schedule()       ─┘  คำนวณ S11–S20 และ quality metrics ใหม่จาก entries
                                              ▼
                     schedule_runs / schedule_entries  (แยกจากตาราง Dataset ต้นฉบับ)
```
- **ตัวแปร:** `x[a,s]` = การมอบหมาย a (ครู+วิชา+กลุ่ม) สอนในคาบ s, `y[a,s,r]` = ใช้ห้อง r (สร้างเฉพาะห้องที่ผ่าน H10) โดย `Σr y[a,s,r] = x[a,s]`
- ข้อมูลตัวอย่าง: 2,842 x-vars, 25,230 room-vars, ~34.5k ตัวแปรรวม, ~13.5k constraints, สร้างโมเดล ~0.4 วินาที
- **สถานะ:** OPTIMAL · FEASIBLE · INFEASIBLE · UNKNOWN · MODEL_INVALID (map จาก CP-SAT ตรง ๆ + MODEL_INVALID เมื่อไม่มีข้อมูลให้จัด/โมเดลไม่ผ่าน `Validate()`)
- **ตารางที่ใช้งานได้** (`schedule_status = ready`) ต้องผ่าน Independent Validator เท่านั้น ถ้าไม่ผ่าน = `rejected` และ API ไม่ส่ง entries ใน `entries` (ย้ายไป `rejected_entries`) และ `/entries` ตอบ 409

## 2. Module และไฟล์
| ไฟล์ | สถานะ | หน้าที่ |
|---|---|---|
| `backend/app/engine/__init__.py` | ใหม่ | entry point ของ engine |
| `backend/app/engine/config.py` | ใหม่ | `SolverConfig` อ่านจาก env `SOLVER_*` (time limit, workers, seed, weights) |
| `backend/app/engine/problem.py` | ใหม่ | โครงสร้างปัญหา, กฎห้อง H10, แปลง constraints.csv เป็นชุดคาบ, scale ของ soft terms |
| `backend/app/engine/solver.py` | ใหม่ | CP-SAT model + solve + conflict core |
| `backend/app/engine/schedule_validator.py` | ใหม่ | Independent Validator H01–H10 |
| `backend/app/engine/metrics.py` | ใหม่ | คะแนน S11–S20 + quality metrics จากผลจริง |
| `backend/app/engine/diagnosis.py` | ใหม่ | precheck + สรุป diagnostics แยกตามความแน่นอน |
| `backend/app/scheduling.py` | ใหม่ | dataset gate, background run, บันทึกผล, revalidate |
| `backend/app/routers/schedules.py` | ใหม่ | API Phase 2 |
| `backend/app/models.py` | แก้ (เพิ่มท้ายไฟล์) | `ScheduleRun`, `ScheduleEntry` |
| `backend/app/main.py`, `config.py` | แก้เล็กน้อย | ลง router, กู้ run ค้างตอนเริ่มเซิร์ฟเวอร์, เวอร์ชัน 0.2.0 |
| `backend/requirements.txt`, `.env.example` | แก้ | `ortools==9.12.4544`, ตัวแปร `SOLVER_*` |
| `backend/tests/scheduling_datasets.py` | ใหม่ | Dataset ทดสอบ 7 ชุด พร้อม Expected Results |
| `backend/tests/test_engine.py`, `test_schedule_api.py` | ใหม่ | Unit + Integration tests |

ไม่ได้แก้ส่วน import/validator/UI ของ Phase 1

## 3. Hard Constraints H01–H10
| ID | Solver บังคับอย่างไร | Validator ตรวจอย่างไร | Test |
|---|---|---|---|
| H01 Teacher Collision | `AtMostOne(x)` ต่อครูต่อคาบ | จัดกลุ่ม (ครู, คาบ) > 1 | ✅ `test_h01_teacher_collision` |
| H02 Room Collision | `AtMostOne(y)` ต่อห้องต่อคาบ | (ห้อง, คาบ) > 1 | ✅ `test_h02_room_collision` |
| H03 Group Collision | `AtMostOne(x)` ต่อกลุ่มต่อคาบ | (กลุ่ม, คาบ) > 1 | ✅ `test_h03_group_collision` |
| H04 Group Subject Eligibility | สร้างตัวแปรเฉพาะคู่ (กลุ่ม, วิชา) ใน teaching_assignments | entry ต้องตรงกับการมอบหมาย | ✅ `test_h04_…` |
| H05 Teacher Assignment | ครูผูกกับ assignment | ครูใน entry ต้องเป็นครูที่มอบหมาย | ✅ `test_h05_…` |
| H06 Course Hours | `Σs x[a,s] = periods` | นับคาบต่อ assignment | ✅ `test_h06_course_hours` |
| H07 Allowed Days/Periods | ตัวแปรมีเฉพาะคาบ `slot_type=class`; subject/room unavailable | คาบต้องมีอยู่, เป็นคาบเรียน, วัน/คาบตรง | ✅ `test_h07_…` (ใส่ลงพักกลางวัน) |
| H08 Teacher Availability | ตัดคาบที่ครูไม่ว่าง (hard), ภาระสูงสุด/สัปดาห์, max ต่อวัน/no_consecutive แบบ hard | ตรวจซ้ำทุกข้อ | ✅ `test_h08_…` |
| H09 Group Availability | ตัดคาบที่กลุ่มไม่ว่าง, fixed_slot / max ต่อวันของกลุ่ม | ตรวจซ้ำ | ✅ `test_h09_…` |
| H10 Room Capacity & Type | สร้าง y เฉพาะห้องจุพอและประเภทตรง | ตรวจความจุ + ประเภทใหม่ทั้งหมด | ✅ `test_h10_…` (ห้องเล็ก + ห้องผิดประเภท) |

กฎ H10: วิชาที่ต้องใช้ห้องพิเศษ (lab, gym, art, music) ต้องอยู่ห้องประเภทนั้นเท่านั้น วิชาทั่วไปใช้ห้อง general ได้ และถ้า `SOLVER_ALLOW_GENERAL_IN_SPECIAL_ROOMS=true` ใช้ห้องแล็บหรือห้องสมุดได้ด้วยแต่มีค่าปรับ S18

**ผลจากข้อมูลตัวอย่างจริง (156 คาบ):** H01–H10 ผ่านครบ 10/10 ทุกรอบที่รัน

## 4. Soft Constraints S11–S20 และวิธีคิดคะแนน
คะแนนแต่ละข้อ = `round(100 × (1 − penalty / scale))` โดย scale คือขนาดโอกาสเกิดของ penalty ข้อนั้น
| ID | Penalty (หน่วย) | Scale |
|---|---|---|
| S11 กระจายชั่วโมงกลุ่ม | ช่วง max−min คาบรายวันที่เกินค่าต่ำสุดที่เป็นไปได้ + วิชาทฤษฎีเรียนซ้ำวันเดียวกัน | จำนวนกลุ่ม×วัน + คาบทฤษฎี |
| S12 คาบว่างนักเรียน | คาบว่างระหว่างคาบแรก–สุดท้ายของวัน (พักกลางวันไม่นับ) | คาบรวม |
| S13 คาบว่างครู | เหมือน S12 ต่อครู | คาบรวม |
| S14 ภาระครูสมดุล | ช่วง max−min คาบรายวันของครูที่เกินค่าต่ำสุด | คาบรวม |
| S15 ทฤษฎีติดกันนาน | จำนวนช่วงทฤษฎีติดกัน > `SOLVER_MAX_CONSECUTIVE_THEORY` (ค่าเริ่มต้น 3) | จำนวนช่วงที่ตรวจ |
| S16 บล็อกวิชาปฏิบัติ | บล็อก 2 คาบติดที่ขาดจาก floor(คาบ/2) | บล็อกที่ต้องการ |
| S17 เปลี่ยนห้อง | คาบติดกันของกลุ่มที่ใช้ห้องต่างกัน | คาบรวม |
| S18 ห้องเหมาะกับวิชา | +3 ถ้าห้องต่างประเภท, +1 ต่อที่นั่งเหลือทุก 15 ที่ (สูงสุด 3) | คาบรวม×6 |
| S19 วิชาเกี่ยวข้องกัน* | คาบของกลุ่มสาระเดียวกันในวันเดียวที่เกิน ceil(รวม/จำนวนวัน) | คาบของวิชาที่เกี่ยวข้อง |
| S20 วันยาวเกินจำเป็น | ความยาววัน (คาบแรก→สุดท้าย) ที่เกิน ceil(คาบ/สัปดาห์ ÷ วัน) | กลุ่ม×วัน×คาบต่อวัน |
| SC (เสริม) | แถว soft ใน constraints.csv (preferred, unavailable, max/day, no_consecutive, fixed_slot) | คาบของเป้าหมาย |

\* **สมมติฐาน S19:** โจทย์ไม่ได้นิยามคำว่า "เกี่ยวข้อง" ผมจึงใช้ "วิชาในกลุ่มสาระเดียวกันของกลุ่มเรียนเดียวกัน" (เช่น คณิตพื้นฐาน + คณิตเพิ่มเติม) และคิดว่า "ช่วงเวลาที่เหมาะสม" คือการกระจายวิชาเหล่านี้ไปหลายวัน ไม่ให้กองอยู่วันเดียว

**Test:** `test_soft_penalties_known_values`, `test_s20_long_day`, `test_s15_s18_s19_sc_values` ใช้ตารางที่สร้างด้วยมือและตรวจค่า penalty ที่รู้ล่วงหน้า และ `test_solver_penalties_match_independent_scoring` ยืนยันว่าค่าที่ Solver รายงานเท่ากับที่ metrics.py คำนวณใหม่ทุกข้อ

## 5. Optimization Objective
```
minimize  Σ_k  coef_k × penalty_k ,   coef_k = max(1, round(weight_k × 1000 / scale_k))
```
- normalize ด้วย scale ก่อน weight เพื่อไม่ให้ข้อที่มีหน่วยเยอะ (เช่น S18) ครอบงำข้อที่มีหน่วยน้อย (เช่น S16) โดยไม่ตั้งใจ ดังนั้น weight จึงหมายถึงความสำคัญเชิงสัดส่วนจริง ๆ
- Weight เริ่มต้น: S11 10, S12 10, S13 6, S14 5, S15 5, S16 6, S17 4, S18 3, S19 3, S20 6, SC 8 ปรับได้ใน `.env` (`SOLVER_WEIGHT_S11` …) หรือส่งใน body ของ `/generate`
- **Total Score** = ค่าเฉลี่ยถ่วงน้ำหนักของคะแนน S11–S20+SC แต่จะเป็น 0 ถ้าไม่ผ่าน Hard Constraints
- **Quality metrics (คำนวณจาก entries):** Constraint Satisfaction (Hard ผ่าน/10), Teacher Workload Balance (100×(1−ค่าเฉลี่ย CV ของภาระรายวัน)), Student Gap Score, Room Utilization (รวม + แยกประเภท), Schedule Compactness (คาบเรียน/ความยาววัน), Practical Block Quality

## 6. Independent Validator
- `validate_schedule(problem, entries)` รับแค่ข้อมูลกับรายการตาราง ไม่อ่านตัวแปร สถานะ หรือ objective ของ Solver
- ตรวจ H01–H10, ชั่วโมงครบ, ครู/วิชา/ห้อง/วัน-คาบถูกต้อง, ความพร้อมของครูและกลุ่ม, ความจุห้อง, ภาระสูงสุดต่อสัปดาห์ และกฎ hard จาก constraints.csv
- violation แต่ละรายการมี `constraint_id`, `severity` (critical), `description`, `entities`, `day`, `period`, `entries` (รายการที่ผิด)
- ถ้าพบ violation ระบบจะตั้ง `schedule_status = rejected` และ `total_score = 0` ตารางนี้จะไม่ถูกแสดงเป็นตารางสำเร็จ
- `GET /api/schedules/{id}/validation?recheck=true` ตรวจตารางเดิมซ้ำกับข้อมูลปัจจุบัน และบอก `dataset_changed` ถ้าข้อมูลเปลี่ยนไปแล้ว

## 7. Diagnostics
ผลวินิจฉัยแบ่งตามความแน่นอน 3 ระดับ ไม่ปนกัน:
1. **`certain_causes`** ได้จากการนับ (เงื่อนไขจำเป็นที่ไม่ผ่าน จึงพิสูจน์ได้ทางคณิตศาสตร์) เช่น กลุ่มต้องเรียน 40 คาบแต่มี 34, ครูต้องสอน 4 แต่ว่าง 3, ไม่มีห้องประเภท/ขนาดที่ใช้ได้, ครู+กลุ่ม+วิชาว่างตรงกันไม่พอ, fixed_slot ชนกับเวลาที่ครูไม่ว่าง, max/วัน × วัน < คาบที่ต้องสอน
2. **`proven_conflicts`** มาจาก CP-SAT โดยตรง: กฎใน constraints.csv และภาระสูงสุดของครูแต่ละข้อมี assumption literal ของตัวเอง เมื่อผลเป็น INFEASIBLE ระบบใช้ `SufficientAssumptionsForInfeasibility` เพื่อคืนชุดกฎที่ Solver พิสูจน์แล้วว่าขัดกัน
3. **`hints`** เป็นสัญญาณความเสี่ยงเท่านั้น (เช่น ครูใช้เกิน 90% ของเวลาว่าง หรือห้องประเภทหนึ่งแน่นมาก) ระบบไม่สรุปว่าเป็นสาเหตุ

แต่ละสถานะมี `status_explanation` ของตัวเอง เพื่อแยก INFEASIBLE (พิสูจน์แล้ว), UNKNOWN (ยังไม่รู้ ลองเพิ่มเวลา), MODEL_INVALID (โมเดลหรือข้อมูลผิด) และ FEASIBLE (ยังไม่พิสูจน์ว่าดีที่สุด) ออกจากกัน

## 8. API Endpoints (prefix `/api/schedules`)
| Method | Path | หน้าที่ |
|---|---|---|
| POST | `/generate` | Generate Schedule ตอบกลับ 202 ทันที และงานรันเบื้องหลัง ถ้า Dataset ยังไม่ผ่าน Validator จะตอบ 422 |
| GET | `/{id}/status` | Solver Status (queued/running/completed/failed + สถานะ Solver) |
| GET | `/{id}` | Schedule Result ครบทุกฟิลด์ตามข้อ 9 |
| GET | `/{id}/entries?view=class\|teacher\|room&key=` | ตารางแบบ grid (เฉพาะตารางที่ ready) |
| GET | `/{id}/scores` | Constraint Scores + quality metrics |
| GET | `/{id}/validation[?recheck=true]` | Validation Report |
| GET | `/{id}/diagnostics` | Diagnostics |
| POST | `/precheck` | ตรวจ Dataset + วินิจฉัยล่วงหน้าโดยไม่ solve |
| GET | `/config` | Config ปัจจุบันจาก env |
| GET | `` | รายการรันทั้งหมด |
| DELETE | `/{id}` | ลบผลการรัน |

Schedule Result มี `schedule_id`, `dataset_id` (fingerprint ของข้อมูลที่ใช้), `solver_status`, `runtime_seconds`, `objective_value`, `best_bound`, `hard_constraint_validation`, `soft_constraint_scores`, `total_score`, `entries`, `validation_report`, `diagnostics`

## 9. ผลการทดสอบ
`pytest -q` → **46 passed** (~18 วินาที, ใช้ CP-SAT จริงทั้งหมด ไม่มี mock)
- Phase 1 ยังผ่านครบ 13 tests
- Engine 25 tests: H01–H10 แยกข้อละ test, ทดสอบค่า S11–S20 และ SC, Solver penalty ตรงกับ validator, Valid dataset → OPTIMAL, Infeasible 4 แบบ (ชั่วโมงเกิน / ครูไม่ว่าง / ห้องไม่พอ / กฎขัดกันที่ Solver พิสูจน์ได้), MODEL_INVALID 2 แบบ, UNKNOWN (time limit 0.01 วินาที), weight มีผลต่อ objective
- API 8 tests: generate บนข้อมูลตัวอย่างจริงได้ผล ready ผ่าน H01–H10 และได้ครบ 156 คาบ, INFEASIBLE พร้อม proven conflicts, Dataset gate ตอบ 422, config ผิดตอบ 422, endpoint status/list/delete/precheck/config

Dataset ทดสอบและ Expected Results อยู่ใน `backend/tests/scheduling_datasets.py` (docstring ของแต่ละ factory)

## 10. ตัวอย่างตารางจากข้อมูลจริง
รันด้วย config เริ่มต้น (30 วินาที) บนข้อมูลตัวอย่าง 6 ห้อง ครู 17 คน 84 การมอบหมาย 156 คาบ ได้ผลดังนี้
- **FEASIBLE** · Independent Validator ผ่าน H01–H10 · Total Score **92.1**
- S11 97 · S12 96 · S13 85 · S14 95 · S15 100 · S16 67 · S17 87 · S18 91 · S19 89 · S20 100 · SC 97
- Student Gap 96.3 · Compactness 96.3 · Teacher Balance 68.0 · Practical Blocks 66.7 · Room Utilization 28.7%

**ม.1/1** (ชื่อวิชา (ครู, ห้อง))

| วัน | คาบ 1 | คาบ 2 | คาบ 3 | คาบ 4 | คาบ 5 | คาบ 6 | คาบ 7 | คาบ 8 |
|---|---|---|---|---|---|---|---|---|
| จ. | วิทยาศาสตร์ 1 (T006, SCI1) | วิทยาศาสตร์ 1 (T006, SCI1) | ภาษาอังกฤษ 1 (T015, SCI1) | ภาษาไทย 1 (T001, SCI1) | พักกลางวัน | ทัศนศิลป์ 1 (T011, ART1) | คณิตศาสตร์พื้นฐาน 1 (T003, R108) | ว่าง |
| อ. | ว่าง | ภาษาอังกฤษ 1 (T015, R101) | ประวัติศาสตร์ 1 (T009, R101) | คณิตศาสตร์พื้นฐาน 1 (T003, R101) | พักกลางวัน | วิทยาศาสตร์ 1 (T006, SCI2) | ดนตรี-นาฏศิลป์ 1 (T012, MUS1) | ว่าง |
| พ. | สังคมศึกษา 1 (T008, COM2) | สังคมศึกษา 1 (T008, COM2) | คณิตศาสตร์พื้นฐาน 1 (T003, COM2) | วิทยาการคำนวณ 1 (T007, COM2) | พักกลางวัน | ว่าง | พลศึกษา 1 (T010, GYM1) | กิจกรรม |
| พฤ. | คณิตศาสตร์เพิ่มเติม 1 (T004, COM2) | วิทยาการคำนวณ 1 (T007, COM2) | ภาษาอังกฤษ 1 (T015, COM2) | สังคมศึกษา 1 (T008, COM2) | พักกลางวัน | ภาษาไทย 1 (T001, R108) | ว่าง | ว่าง |
| ศ. | ว่าง | การงานอาชีพ 1 (T014, R105) | คณิตศาสตร์เพิ่มเติม 1 (T004, R105) | ภาษาไทย 1 (T001, R105) | พักกลางวัน | สุขศึกษา 1 (T010, R108) | แนะแนว 1 (T017, R108) | ว่าง |

สิ่งที่ตรวจเห็นได้จากตารางนี้: แนะแนวอยู่ ศ. คาบ 7 ตาม fixed_slot ของ C006, วิทยาศาสตร์ได้บล็อก 2 คาบติดใน SCI1, ไม่มีคาบใดชนพักกลางวันหรือกิจกรรมวันพุธ, และ WED คาบ 6 ว่าง 1 คาบซึ่งถูกนับใน S12

## 11. ปัญหาที่เหลือ / ข้อจำกัด
- ข้อมูลตัวอย่างได้ FEASIBLE ภายใน 30 วินาที แต่ Solver ยังพิสูจน์ไม่ได้ว่าเป็น OPTIMAL (bound ยังห่าง) ถ้าเพิ่ม `SOLVER_TIME_LIMIT_SECONDS` คะแนนจะดีขึ้นได้อีก
- เมื่อใช้หลาย worker ผลแต่ละรอบจะไม่เหมือนกันทุกครั้ง ถ้าต้องการผลซ้ำได้ ให้ตั้ง `SOLVER_NUM_WORKERS=1` และกำหนด seed
- บางครั้งวิชาทั่วไปถูกจัดในห้องแล็บ เพราะ S17 (ไม่เปลี่ยนห้อง) ได้คะแนนดีกว่าค่าปรับ S18 ถ้าไม่ต้องการ ให้ตั้ง `SOLVER_ALLOW_GENERAL_IN_SPECIAL_ROOMS=false` หรือเพิ่ม weight S18
- Conflict core ครอบคลุมเฉพาะกฎใน constraints.csv และภาระสูงสุดของครู ถ้าสาเหตุมาจากโครงสร้างหลัก (คาบ/ห้อง/ครูชนกันเอง) ระบบจะชี้ได้ผ่าน certain causes และ hints เท่านั้น
- Infeasible ที่นับได้ง่าย (เช่น ครูภาระเกิน) จะถูก Phase 1 validator กันไว้ก่อนถึง Solver ตาม dataset gate จึงเห็นผลได้ผ่าน `/precheck` ไม่ใช่ผ่านการ solve
- Background worker เป็น thread ใน process เดียว เหมาะกับ dev และการแข่ง ถ้าใช้งาน production ควรเปลี่ยนเป็น task queue (เป็น extension point ที่เตรียมไว้)
- ยังไม่มี UI ของ Phase 2 เพราะขอบเขตงานกำหนดแค่ Backend API (UI เดิมของ Phase 1 ไม่ถูกแก้)
- สมมติฐาน S19 ดูข้อ 4

## 12. Phase 2 Completion Status
✅ **เสร็จสมบูรณ์ตามขอบเขต:** Scheduling Engine, H01–H10, S11–S20, Weighted Optimization, Independent Validator, Diagnostics, Schedule Result ที่บันทึกลง DB, Backend API และ Tests
⛔ ไม่ได้เริ่ม Lucky Challenge, Gemini AI Copilot, QR Viewer, Export, Deployment หรือ Phase 3–5 — **หยุดที่ Phase 2 และรอคำสั่งก่อนเริ่ม Phase 3**
