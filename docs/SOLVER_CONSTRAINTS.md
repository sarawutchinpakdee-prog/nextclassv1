# Solver Constraints Documentation — Next Class

## หลักการ
* **Solver** = Google OR-Tools **CP-SAT** (Constraint Programming) — ตัดสินใจว่าแต่ละคาบของแต่ละการมอบหมายการสอนไปอยู่ *วัน/คาบ/ห้อง* ไหน
* **Hard Constraint (H01–H10 + เงื่อนไขแบบ hard)** = ห้ามละเมิดเด็ดขาด ใส่เป็นข้อบังคับของโมเดล
* **Soft Constraint (S11–S20 + SC)** = เป้าหมายคุณภาพ Solver ลด *ผลรวมถ่วงน้ำหนักของ penalty* ภายใต้เงื่อนไขว่า hard ต้องผ่าน
* **Independent Validator** (`app/engine/schedule_validator.py`) ตรวจผลซ้ำจาก *ข้อมูล + ตารางที่ได้* เท่านั้น ไม่เชื่อคำตอบของ Solver
  ถ้าพบการละเมิด hard แม้ 1 รายการ ตารางจะถูกติดสถานะ `rejected` และใช้งานไม่ได้
* คะแนน S11–S20 คำนวณใหม่ด้วย Python แยกจาก Solver (`app/engine/metrics.py`) แล้วเทียบกับ penalty ของ Solver เป็นการตรวจความสอดคล้องอีกชั้น

## Hard Constraints
| ID | ชื่อ | ความหมาย |
|---|---|---|
| H01 | Teacher Collision | ครูสอนได้ครั้งละ 1 กลุ่มต่อคาบ |
| H02 | Room Collision | ห้องหนึ่งใช้ได้ครั้งละ 1 คาบเรียน |
| H03 | Group Collision | กลุ่มเรียนเรียนได้ครั้งละ 1 วิชา |
| H04 | Group Subject Eligibility | กลุ่มเรียนเฉพาะวิชาที่ได้รับมอบหมาย |
| H05 | Teacher Assignment | ใช้ครูที่ได้รับมอบหมายเท่านั้น |
| H06 | Course Hours Fulfillment | จำนวนคาบครบตาม `periods_per_week` |
| H07 | Allowed Days and Periods | จัดเฉพาะคาบประเภท `class` (ไม่ลงพัก/กลางวัน/กิจกรรม) และวัน/คาบที่อนุญาต |
| H08 | Teacher Availability | เคารพเวลาที่ครูไม่ว่าง (`constraints.csv` + เงื่อนไขเพิ่ม) |
| H09 | Group Availability | เคารพเวลาที่กลุ่มเรียนไม่ว่าง และเรียนติดกันไม่เกิน `max_consecutive_periods` คาบ (ถ้าตั้งไว้) |
| H10 | Room Capacity & Type | ห้องจุนักเรียนพอ และเป็นประเภทที่วิชาต้องการ |

## Soft Constraints (น้ำหนักเริ่มต้น ปรับได้ด้วย `SOLVER_WEIGHT_Sxx`)
| ID | เป้าหมาย | วิธีคิด penalty | น้ำหนัก |
|---|---|---|---|
| S11 | กระจายชั่วโมงเรียนของกลุ่มตลอดสัปดาห์ | ช่วงห่างคาบรายวันที่เกินค่าต่ำสุด + วิชาทฤษฎีซ้ำวันเดียวกัน | 10 |
| S12 | ลดคาบว่างของนักเรียน | คาบว่างระหว่างคาบแรก–สุดท้ายของวัน | 10 |
| S13 | ลดคาบว่างของครู | เช่นเดียวกันต่อครู | 6 |
| S14 | กระจายภาระครูรายวัน | ช่วงห่างภาระรายวันที่เกินค่าต่ำสุด | 5 |
| S15 | ไม่เรียนทฤษฎีติดกันนานเกิน | ช่วงทฤษฎีติดกันเกิน `SOLVER_MAX_CONSECUTIVE_THEORY` (3) | 5 |
| S16 | วิชาปฏิบัติเป็นบล็อกต่อเนื่อง | บล็อก 2 คาบติดที่ขาดไป | 6 |
| S17 | ลดการเปลี่ยนห้องระหว่างคาบติดกัน | จำนวนครั้งที่เปลี่ยนห้อง | 4 |
| S18 | ห้องเหมาะกับวิชาและขนาดกลุ่ม | ห้องต่างประเภท +3, ที่นั่งเหลือทุก 15 ที่ +1 | 3 |
| S19 | วิชากลุ่มสาระเดียวกันไม่กระจุกวันเดียว | คาบที่เกินค่าเฉลี่ยรายวัน | 3 |
| S20 | วันเรียนไม่ยาวเกินจำเป็น | ความยาววันที่เกินค่าเฉลี่ย | 6 |
| SC | เงื่อนไข `soft` จาก constraints.csv | preferred ที่ไม่ได้, unavailable ที่ละเมิด ฯลฯ | 8 |

**คะแนน:** แต่ละหัวข้อ = `round(100 × (1 − penalty / scale))` (0–100) · **คะแนนรวม** = ค่าเฉลี่ยถ่วงน้ำหนัก (หัวข้อที่น้ำหนัก 0 ไม่นับ)
ดูได้ที่ `GET /api/schedules/{id}/scores` และหน้า Analytics → Schedule Quality

## เงื่อนไขเพิ่มเติม (Dynamic Constraint Registry) — ใช้กับ AI Copilot / Simulation / Proposal
`teacher_unavailable`, `group_unavailable`, `room_unavailable`, `subject_time_restriction`, `allowed_day_restriction`, `allowed_period_restriction`,
`room_restriction`, `teacher_assignment_restriction`, `practical_consecutive`, `theory_before_practical`, `max_practical_per_day`
— รายละเอียดพารามิเตอร์: `GET /api/constraints/registry` · แต่ละประเภทมีทั้งตัวสร้างข้อบังคับใน Solver และตัวตรวจใน Independent Validator

## สถานะของ Solver
| สถานะ | ความหมาย | ระบบทำอะไร |
|---|---|---|
| `OPTIMAL` | พบคำตอบที่ดีที่สุด (พิสูจน์แล้ว) | ส่งให้ Validator → `ready` |
| `FEASIBLE` | พบคำตอบที่ใช้ได้ หมดเวลาก่อนพิสูจน์ว่าดีที่สุด (`stats.timed_out=true`) | ส่งให้ Validator → `ready` |
| `INFEASIBLE` | พิสูจน์แล้วว่าไม่มีตารางที่ผ่าน hard ทั้งหมด | `no_solution` + Diagnostics (เงื่อนไขที่ขัดกัน) |
| `UNKNOWN` | หมดเวลาก่อนพบคำตอบ (Timeout, `stats.timed_out=true`) — ยังไม่ได้พิสูจน์ว่าไม่มีคำตอบ | `no_solution` + คำแนะนำให้เพิ่มเวลา |
| `MODEL_INVALID` | ข้อมูลไม่พอสร้างโมเดล (เช่น ไม่มีการมอบหมาย/ไม่มีคาบเรียน) | `no_solution` + ข้อความสาเหตุ |
| `failed` (state) | เกิดข้อผิดพลาดภายใน | ข้อความปลอดภัย + รายละเอียดใน log เซิร์ฟเวอร์ |

ระบบไม่แสดง "สำเร็จ" จนกว่าจะได้สถานะ `completed` และ `schedule_status=ready` จริง
รันค้างตอนเซิร์ฟเวอร์รีสตาร์ต → ถูกตั้งเป็น `failed` อัตโนมัติ ("ถูกยกเลิกเพราะเซิร์ฟเวอร์รีสตาร์ต")

## เวลาพักและการเรียนติดกัน (ถามก่อนสร้างตารางทุกครั้ง)
กด **สร้างตาราง** (หน้า ประวัติและเวอร์ชัน) ระบบจะถามก่อน 2 ข้อ:
1. **พักกี่โมง** — เลือกคาบที่เป็นเวลาพัก (ทุกวัน) ระบบบันทึกลง `timeslots.slot_type` (`lunch` ถ้าเริ่ม 11:00–13:00, นอกนั้น `break`) จึงไม่มีวิชาลงช่วงนั้น (H07) และแสดงเป็นช่องพักในตาราง/PDF · API: `GET /api/schedules/breaks`, ส่ง `breaks: {"5": true}` ไปกับ `POST /api/schedules/generate` · บันทึกใน audit log (`timeslots.breaks`)
2. **เรียนติดกันได้สูงสุดกี่คาบ** — `max_consecutive_periods` (hard) กลุ่มเรียนเรียนครบ k คาบติดกันแล้วต้องมีคาบว่าง/พักก่อน ค่านี้เก็บไว้กับแต่ละ run และ Independent Validator ตรวจซ้ำใน H09
