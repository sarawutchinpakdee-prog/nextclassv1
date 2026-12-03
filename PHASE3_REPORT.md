# Next Class — รายงาน Phase 3 (Challenge-Ready Framework & AI Copilot)

## 1. Architecture
```
User ──► Copilot UI ──► /api/copilot/chat ──► [AI provider: Gemini | rule-based]  (แปลคำสั่งเป็น JSON เท่านั้น)
                                   │
        Pydantic Schema ► Entity ► Permission ► Constraint/Conflict ► Impact ► Draft Proposal   (ยังไม่มี Solver)
                                   │  Admin กด Preview Changes
                                   ▼
        Solver (CP-SAT จริง, warm start จากตารางปัจจุบัน) ► Independent Validator ► Preview ก่อน/หลัง
                                   │  Admin กด Confirm & Apply (ตรวจ Validator ซ้ำ + ตรวจ stale)
                                   ▼
        Schedule Version ใหม่ + Dynamic Constraints ► Audit Log          (Undo ได้)
```
แยกส่วน: Core Engine (`engine/solver.py`) · Hard/Soft Registry (`constraints/core.py`) · Constraint Interface/Registry/Adapter (`constraints/base.py`) · ประเภทเงื่อนไข (`time_rules.py`, `structure_rules.py`) · Constraint Validator (`compile_instance`) · Independent Validator (`schedule_validator.py` + `check()` ของแต่ละประเภท) · Scoring (`metrics.py`). จุดเชื่อมต่อ Core กับเงื่อนไข Dynamic มีที่เดียว คือ `engine_hooks.py` (Core ไม่รู้จักเงื่อนไขใดโดยเฉพาะ)

## 2. Constraint Registry
ทุกประเภทมี: id, name, description, category, Parameters (Pydantic, ห้ามฟิลด์เกิน), validate (ตรวจ Entity กับ Dataset), post (Solver ผ่าน SolverAdapter), check (Independent Validation), enabled, weight (soft) · ดูได้ที่ `GET /api/constraints/registry` (Hard H01–H10 ล็อกเปิดเสมอ, Soft S11–S20+SC ปรับน้ำหนักได้, Dynamic 11 ประเภท)
**เพิ่มประเภทใหม่:** เพิ่มไฟล์ใน `engine/constraints/` พร้อม `@register` — มีเทสต์พิสูจน์ว่าไม่ต้องแก้ solver/เงื่อนไขเดิม

## 3. Dynamic Constraint Support
11 ประเภท: teacher_unavailable, group_unavailable, room_unavailable, subject_time_restriction, room_restriction, teacher_assignment_restriction, practical_consecutive, theory_before_practical, max_practical_per_day, allowed_day_restriction, allowed_period_restriction. รับ Parameters แบบมีโครงสร้างเท่านั้น (วัน ไทย/อังกฤษ, `day`/`days`, คาบ, ช่วงเวลา HH:MM) ไม่รันโค้ดที่ส่งมา · ประเภทที่ไม่รองรับ → `unsupported_constraint` · รองรับ Hard และ Soft (บางประเภท hard-only) · มี Conflict Detection (นับคาบพิสูจน์ได้) และ CP-SAT assumption core

## 4. LC01–LC16 Simulation Test Status
**ผ่านครบ 16/16** ด้วย CP-SAT จริงบนชุดข้อมูล `sample_data/challenge` (6 กลุ่ม 10 ครู 14 ห้อง 144 คาบ): ทุกข้อได้ FEASIBLE, Independent Validator ผ่าน, ตรวจกฎซ้ำโดยตรงในเทสต์ (ไม่ผ่าน registry), มี Score ก่อน/หลัง · LC16 สร้างจาก JSON ขณะรัน (room_restriction ซึ่งไม่ถูกใช้ใน LC อื่น) · ผ่านเพิ่ม: รวม 7 Scenario พร้อมกัน, ชุดที่ขัดแย้ง (ตรวจพบ+CP-SAT พิสูจน์ INFEASIBLE), Infeasible 2 แบบ (พิสูจน์ด้วย CP-SAT ภายใน 40 วินาที), unsupported/invalid entity, ไม่แก้ข้อมูลต้นฉบับ
หมายเหตุ: LC10 ใช้วิชา S04 (ทฤษฎี) กับ S04P (ปฏิบัติ) ที่ผมแยกเป็น 2 รายการในชุดข้อมูล Challenge เพราะโจทย์ไม่ได้ระบุโครงสร้างข้อมูล — ถ้าข้อมูลจริงต่างจากนี้ต้องปรับชุดข้อมูล/พารามิเตอร์

## 5. Solver Integration
Solver เดิมของ Phase 2 ไม่ถูกเขียนใหม่ เพิ่มเพียง: `post_dynamic()` 1 จุด, warm start (`hint`), และเทอม Stability (ปิดโดยค่าเริ่มต้น; Proposal ใช้ 15 เพื่อให้ย้ายคาบน้อยที่สุด — ตัวอย่าง: ปิดห้องแล้วเปลี่ยนเพียง 31 จาก 144 คาบ แทนที่จะ 141) · การรัน Production `/generate` รวมเงื่อนไข Dynamic ที่ใช้อยู่และบันทึก snapshot กับ run · Phase 2 ยังได้ FEASIBLE/OPTIMAL ผ่าน H01–H10 ตามเดิม

## 6. AI Copilot Architecture
`copilot/schemas.py` (Intent ที่อนุญาต 7 แบบ: add_constraint, remove_constraint, analyze_schedule, optimize_schedule, reschedule_schedule, explain_schedule, clarify) · `providers.py` (Gemini, rule-based) · `pipeline.py` (ลำดับขั้นตอน + บันทึกทุกขั้น) · `analysis.py` (ตัวเลขทั้งหมดคำนวณจากตารางจริง AI แค่เรียบเรียง) · AI ไม่มีเครื่องมือ ไม่เห็น DB ไม่เรียก Solver; ส่งให้ Gemini เฉพาะรหัส (ID) ไม่ส่งชื่อครู

## 7. Gemini Integration Status
**เขียนและทดสอบกับ Mock Transport เท่านั้น — ยังไม่เคยเรียก Gemini API จริง** (ไม่มี API key ในสภาพแวดล้อมนี้ จึงไม่รายงานว่าทดสอบจริง) · อ่านคีย์จาก `GEMINI_API_KEY` ใน env เท่านั้น ส่งทาง header `x-goog-api-key` (ไม่อยู่ใน URL/Log/DB; มีเทสต์ตรวจ) · ชื่อโมเดลตั้งค่าได้ (`GEMINI_MODEL`, ค่าเริ่มต้น `gemini-2.5-flash` ยังไม่ได้ยืนยันกับบัญชีจริง) · ถ้า Gemini ล้มเหลว (429/timeout/auth) ระบบสลับไปใช้ rule-based พร้อมแจ้งเตือนในคำตอบ · `GET /api/copilot/status?probe=true` ทดสอบการเชื่อมต่อจริงเมื่อคุณใส่ key

## 8. Thai Command Support
ตัวแปล rule-based (ใช้เมื่อไม่มี key และในเทสต์) รองรับทุกตัวอย่างในโจทย์ทั้งไทย/อังกฤษ: ห้ามครู T03 สอนวันพุธ, ปิดห้อง R09 แล้วจัดตารางใหม่, ห้ามกลุ่ม G05 เรียนวันอังคารคาบ 7-8, ย้ายวิชาปฏิบัติไปช่วงบ่าย, ลดช่วงเวลาว่างของ G01, กระจายภาระครู, เปลี่ยนห้องให้น้อยที่สุด, วิเคราะห์คาบสอนติดกัน, ห้องที่ใช้น้อยที่สุด ฯลฯ (29 ประโยคในเทสต์) · นี่ไม่ใช่โมเดล AI: ประโยคนอกรูปแบบจะตอบขอให้ชี้แจง; ความเข้าใจภาษาอิสระต้องใช้ Gemini ซึ่งยังไม่ได้ทดสอบจริง
ข้อสังเกต: “ลดช่วงเวลาว่างของ G01” ปรับน้ำหนักกับทุกกลุ่ม (ยังไม่มี Objective รายกลุ่ม) และ “เปลี่ยนห้องให้น้อยที่สุด” ตีความเป็นลดการเปลี่ยนห้องระหว่างคาบติดกัน (S17) — UI แจ้งหมายเหตุนี้

## 9. Structured Command Pipeline
Schema (Pydantic, ปฏิเสธ extra field/intent แปลก/JSON เสีย) → Entity (Teacher/Group/Room/Subject/Day/Period กับ Dataset, แนะนำ ID ใกล้เคียง เช่น T03 ↔ T003 แต่ไม่แทนที่ให้เอง) → Permission → Constraint (พารามิเตอร์/ความเข้ากันได้/Conflict ที่พิสูจน์ได้) → Impact (นับคาบของตารางปัจจุบันที่ฝ่าฝืนเงื่อนไขใหม่) → Draft → Solver → Validator → Preview → Confirm → Apply → Audit

## 10. Preview & Confirmation
ปุ่ม Apply ปรากฏเฉพาะเมื่อ proposal เป็น `ready` (Solver + Validator ผ่านแล้ว) · Preview แสดง: ตารางก่อน/หลังราย กลุ่ม (ไฮไลต์ช่องที่เปลี่ยน), รายการที่เปลี่ยน (วัน/คาบ/ห้อง/ครู), Hard Status (รวมเงื่อนไข Dynamic), คะแนน Soft ก่อน/หลัง (ตารางเดิมถูกให้คะแนนใหม่ด้วยน้ำหนักเดียวกัน เพื่อเทียบได้), Solver status/runtime · Solver ล้มเหลว → proposal `failed` ตารางปัจจุบันไม่ถูกแตะ · Apply ตรวจซ้ำ: ตารางปัจจุบัน/Dataset/เงื่อนไขเปลี่ยนหรือไม่ (stale) และรัน Independent Validator กับ DB ปัจจุบันอีกครั้ง · Undo = สร้างเวอร์ชันใหม่ที่คืนตารางและชุดเงื่อนไขของเวอร์ชันก่อนหน้า (สลับไปมาได้)

## 11. Permission
Admin: ใช้ Copilot สั่งงาน, สร้าง Constraint, Re-schedule, Preview, Apply, Undo, ดู Audit · Viewer: ดูข้อมูล/Analytics, ถามและอ่านคำอธิบาย ห้ามเพิ่ม Constraint/Re-schedule/Apply (คำสั่งแก้ไขจาก Viewer ถูกปฏิเสธที่ขั้น Permission แม้ AI ตีความได้) · ตรวจที่ Backend ทุก endpoint ของ Phase 3 (`auth.py`); โหมด Token (`ADMIN_TOKEN`/`VIEWER_TOKEN`) หรือโหมดพัฒนา (header `X-Role` ค่าเริ่มต้น **viewer**)
**ข้อจำกัด:** endpoint ของ Phase 1/2 (นำเข้าข้อมูล, `/schedules/generate` ฯลฯ) ยังเปิดโดยไม่ตรวจสิทธิ์ เพื่อไม่ให้พฤติกรรมเดิมเปลี่ยน — ควรล็อกก่อนใช้งานจริง

## 12. Audit
ตาราง `audit_logs` (user, role, action, timestamp, entity, outcome, รายละเอียด, ลิงก์ไป ai_interaction/proposal/schedule_version) บันทึก: ทุกคำสั่ง AI (prompt, intent, พารามิเตอร์, ผลทุกขั้น, rejected), สร้าง/Preview/Apply/Reject proposal (เงื่อนไขที่เพิ่ม/ลบ, Solver status, คะแนนก่อน/หลัง, ผล Validation), adopt/undo, simulation · AI History (`ai_interactions`) แยกจาก Schedule History (`schedule_versions`) แต่เชื่อมด้วย proposal_id · ไม่เก็บ API key/token (มี scrub และเทสต์ตรวจ)

## 13. API Endpoints (ใหม่)
`GET /auth/me` · `GET /constraints/registry|dynamic` · `POST /constraints/validate` (dry run) · `POST /constraints/propose` (admin) · `POST /copilot/chat` · `GET /copilot/status|suggestions|history` · `GET /proposals`, `GET /proposals/{id}`, `POST /proposals/{id}/preview|apply|reject` (admin), `GET /proposals/{id}/entries` · `GET /versions`, `POST /versions/adopt|undo` (admin) · `GET /audit` (admin) · `GET /simulation/scenarios`, `POST /simulation/run` (admin), `GET /simulation/jobs/{id}`, `POST /simulation/propose` (admin) · `POST /sample/load?variant=challenge`
ผลจำลองเก็บในหน่วยความจำชั่วคราว ไม่ลง DB; จะ Apply ได้ต้องผ่าน `/simulation/propose` → Preview → Admin Confirm

## 14. Database Changes
ตารางใหม่: `dynamic_constraints`, `schedule_proposals`, `schedule_versions`, `ai_interactions`, `audit_logs` · `schedule_runs` เพิ่มคอลัมน์ `purpose` (production|preview), `constraint_set` (JSON) — ฐานข้อมูล Phase 2 เดิมถูกอัปเกรดอัตโนมัติด้วย `migrate()` (ALTER TABLE ADD COLUMN, ทดสอบแล้ว) · Preview run ถูกซ่อนจากรายการ `/schedules` · ตารางข้อมูลหลัก 7 ตารางไม่เปลี่ยน
Frontend: หน้า `/copilot`, `ProposalPreview`, `UserMenu` (เลือกบทบาท/ใส่ token)

## 15. Tests ที่รันจริง (รันทั้งชุด: **194 passed**, 0 failed, ~7 นาที)
| ชุด | จำนวน | ลักษณะ |
|---|---|---|
| Phase 1+2 เดิม | 46 | Solver จริง |
| `test_constraints.py` | 37 | Registry, Parameters, Validation, ทุกประเภทกับ CP-SAT จริง + Independent Validator, Conflict, Soft score, เพิ่มประเภทใหม่โดยไม่แก้ Core |
| `test_challenges.py` | 25 | LC01–LC16, รวมหลายข้อ, Infeasible (CP-SAT จริง, Integration) |
| `test_ai_unit.py` | 69 | **AI เป็น Mock/Scripted** (Thai/English, Schema, Malformed, Unsupported intent, Entity ไม่ถูกต้อง, Permission, Gemini ผ่าน MockTransport, ความลับ key) |
| `test_phase3_api.py` | 17 | Integration: Permission, Token mode, Preview, Confirm, Apply, Undo, Stale, Failed solver, Audit, Simulation API, Migration (Solver จริง, AI = rule-based) |
Marker แยกใน `pytest.ini`: unit / solver / mock_ai / integration / slow · `npm run build` (tsc + vite) และ eslint ผ่าน (มี warning เดิม 2 ข้อ) · **ไม่ได้ทดสอบ Gemini API จริง** และไม่ได้ทดสอบ UI ด้วยเบราว์เซอร์ (ตรวจแค่ type-check/build)
แก้เทสต์ Phase 2 หนึ่งข้อ: `test_generate_on_sample_data…` เคยล้มเป็นบางครั้งเมื่อ CPU ถูกแย่ง เพราะ solver_penalty เท่ากับ penalty จริงเฉพาะเมื่อ OPTIMAL (เมื่อ FEASIBLE อาจมี slack) จึงเปลี่ยนเป็น `>=` เมื่อไม่ใช่ OPTIMAL

## 16. ตัวอย่างคำสั่ง AI ที่สำเร็จ (ผ่าน API จริงในเทสต์ ด้วย rule-based)
- “ห้ามครู T03 สอนวันพุธ” → teacher_unavailable → กระทบ 2 คาบ → Preview (ย้าย 31/144 คาบ) → Apply เป็นเวอร์ชัน 2 → Undo
- “ปิดห้อง G1” → room_unavailable → Preview ไม่มีคาบใช้ G1 → Apply → `/generate` ครั้งถัดไปไม่ใช้ G1
- “ช่วยลดช่วงเวลาว่างของ A” → optimize (S12 ↑) → คะแนน S12 หลัง ≥ ก่อน
- “มีห้องไหนใช้งานน้อยที่สุด”, “วิเคราะห์ภาระงานครู”, “ทำไม Solver จัดตารางแบบนี้” (Viewer ใช้ได้)
- ที่ปฏิเสธอย่างถูกต้อง: ครู T99 ที่ไม่มี, วันพุธที่ไม่มีใน Dataset, “ห้ามกลุ่ม A เรียนวันจันทร์คาบ 1-2” (พิสูจน์ได้ว่าเป็นไปไม่ได้ ไม่ส่งให้ Solver), ปิดห้อง LAB วันอังคาร (Solver พิสูจน์ INFEASIBLE → proposal ล้มเหลว ตารางไม่เปลี่ยน), Viewer สั่งแก้ตาราง

## 17. ปัญหาที่ยังเหลือ
1. **ยังไม่ได้ทดสอบ Gemini จริง** (ต้องใส่ `GEMINI_API_KEY` แล้วเรียก `/copilot/status?probe=true` และลองคำสั่งจริง; ชื่อโมเดลและรูปแบบ response ยืนยันจากเอกสารเท่านั้น)
2. ยังไม่ได้เปิด UI ในเบราว์เซอร์จริง/ถ่าย Screenshot
3. Endpoint Phase 1/2 ยังไม่ตรวจสิทธิ์ (ดูข้อ 11); โหมดพัฒนาเชื่อ header `X-Role`
4. เวลาจริงของ Solver: ชุด Challenge ได้ FEASIBLE (ไม่พิสูจน์ OPTIMAL) ในเวลา 6–15 วินาที; เครื่องที่ CPU น้อยกว่านี้ควรเพิ่มเวลา
5. “ลดช่วงว่างของกลุ่มเดียว” ยังเป็น Objective ระดับทั้งระบบ
6. LC ใช้ ID แบบ T03/G05/R09 ของชุด Challenge; ชุดตัวอย่างเดิม (T003 ฯลฯ) จะแจ้ง “ไม่พบ T03 (หมายถึง T003?)”
7. ผลจำลองเก็บในหน่วยความจำ หายเมื่อรีสตาร์ท (ตั้งใจ)
8. มีที่ไม่ได้เขียนเทสต์ UI อัตโนมัติ

หยุดที่ Phase 3 ตามคำสั่ง ไม่ได้เริ่ม Phase 4/5
