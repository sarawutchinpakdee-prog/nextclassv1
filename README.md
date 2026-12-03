# Next Class — Smart Academic Timetable System
**Smart Scheduling. Better Learning.**

ระบบจัดตารางเรียนอัตโนมัติ: นำเข้า CSV 7 ไฟล์ → Smart Validator → Optimization Engine (OR-Tools CP-SAT) → Independent Validator
→ Timetable / Analytics / Version History / QR / Export และ AI Copilot ที่ทุกการเปลี่ยนแปลงต้องผ่าน Solver + Validator + Admin ยืนยัน

**สถานะ:** Phase 1–5 เสร็จ (Phase 5 = Testing, Deployment & Competition Readiness — ดู [PHASE5_REPORT.md](PHASE5_REPORT.md))

| ส่วน | เทคโนโลยี |
|---|---|
| Frontend | React 18 + Vite + TypeScript, Tailwind CSS, Framer Motion, Lucide React |
| Backend | Python 3.11+ (ทดสอบ 3.12), FastAPI, Pydantic v2, SQLAlchemy 2, OR-Tools CP-SAT |
| Database | SQLite (local) · PostgreSQL (production, `DATABASE_URL`) |
| AI | Google Gemini (เมื่อมี `GEMINI_API_KEY`) หรือตัวแปลคำสั่งแบบกฎ (rule-based) |

## เอกสาร
| เอกสาร | |
|---|---|
| [Installation Guide](docs/INSTALLATION.md) | ติดตั้ง / เริ่มระบบ (คลิกเดียว, นักพัฒนา, local production) |
| [Configuration Guide](docs/CONFIGURATION.md) | ตัวแปร environment ทั้งหมด |
| [User Manual](docs/USER_MANUAL.md) · [Admin Manual](docs/ADMIN_MANUAL.md) | การใช้งานตามบทบาท |
| [CSV Import Guide](docs/CSV_IMPORT_GUIDE.md) · [CSV Schema](docs/CSV_SCHEMA.md) | การนำเข้าข้อมูล / สเปกคอลัมน์ |
| [Solver Constraints](docs/SOLVER_CONSTRAINTS.md) | H01–H10, S11–S20, สถานะ Solver |
| [AI Copilot Guide](docs/AI_COPILOT.md) · [Challenge Simulation Guide](docs/CHALLENGE_SIMULATION.md) | AI และ LC01–LC16 |
| [API Documentation](docs/API.md) | ทุก endpoint + สิทธิ์ |
| [Deployment Guide](docs/DEPLOYMENT.md) · [Backup & Restore](docs/BACKUP_RESTORE.md) · [Troubleshooting](docs/TROUBLESHOOTING.md) | การนำขึ้นระบบและดูแล |
| [Demo Script](docs/DEMO_SCRIPT.md) · [Competition Checklist](docs/COMPETITION_CHECKLIST.md) · [Presentation](docs/PRESENTATION.md) | เตรียมแข่งขัน |

## เริ่มใช้งาน

### 1. Backend (พอร์ต 8000)
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
```
API docs (Swagger): http://localhost:8000/docs

### 2. Frontend (พอร์ต 5173)
```bash
cd frontend
npm install
npm run dev
```
เปิด http://localhost:5173 แล้วกด **โหลดข้อมูลตัวอย่าง** บนแดชบอร์ด
(Vite proxy ส่ง `/api` ไปที่ backend ให้อัตโนมัติ)

### ผู้ใช้และการเข้าสู่ระบบ (Admin / ครู / นักเรียน / Viewer)
1. เปิดเว็บครั้งแรก (ยังไม่มีบัญชีใดเลย) จะเจอหน้า **สร้างบัญชี Admin คนแรก** ตั้งชื่อผู้ใช้และรหัสผ่าน (อย่างน้อย 8 ตัว ห้ามเดาง่าย) แล้วระบบจะเข้าสู่ระบบให้ทันที
   หน้านี้ใช้ได้ครั้งเดียวและปิดบนเซิร์ฟเวอร์จริง (`ENVIRONMENT=production`) ซึ่งต้องใช้คำสั่งแทน:
   ```bash
   cd backend
   .venv\Scripts\python.exe -m app.create_admin --username admin --name "ผู้ดูแลระบบ"
   ```
   ใช้ `--generate` ให้ระบบสุ่มรหัสชั่วคราว (ต้องเปลี่ยนตอนเข้าครั้งแรก) · ลืมรหัส/ถูกล็อก: เพิ่ม `--reset`
2. จากนั้นทุกคนที่เปิดเว็บจะเจอหน้า **เข้าสู่ระบบ** ก่อนเสมอ (ยกเว้นลิงก์ QR `/v/...` ที่ดูตารางได้โดยไม่ต้องเข้าสู่ระบบ)
3. Admin ไปที่เมนู **ผู้ใช้งาน** สร้างบัญชีครู (ผูกรหัสครู) หรือนักเรียน (ผูกกลุ่มเรียน) ระบบสร้างรหัสชั่วคราวให้ ผู้ใช้ต้องเปลี่ยนรหัสเมื่อเข้าครั้งแรก

| บทบาท | เห็น/ทำอะไรได้ |
|---|---|
| Admin | ทุกอย่าง รวมถึงจัดการบัญชีผู้ใช้ |
| Viewer | ดูข้อมูลทั้งหมดแบบอ่านอย่างเดียว (เหมือนเดิม) |
| ครู | ตารางสอนของตัวเอง + ตารางเต็มของกลุ่มที่ตัวเองสอน/เป็นครูประจำชั้น, Export ตามสิทธิ์ Viewer |
| นักเรียน | ตารางของกลุ่มเรียนตัวเองเท่านั้น |

รหัสผ่านเก็บเป็น bcrypt · เข้าสู่ระบบได้ด้วย JWT อายุ 8 ชม. · ใส่รหัสผิด 5 ครั้งล็อก 15 นาที · ทุก endpoint ตรวจสิทธิ์ที่ backend
(บัญชีครู/นักเรียนถูกปฏิเสธทุก endpoint ยกเว้นตารางของตัวเอง) · บัญชีไม่ถูกลบ ใช้ "ปิดใช้งาน" แทน · ลิงก์ QR ใช้ได้โดยไม่ต้องเข้าสู่ระบบเหมือนเดิม
ADMIN_TOKEN/VIEWER_TOKEN แบบเดิมยังใช้กับสคริปต์ได้ · production ต้องตั้ง `JWT_SECRET` (≥ 32 ตัว) — ดู `backend/.env.example`

### 3. ทดสอบ
```bash
cd backend && python -m pytest -q     # ทุกเทสต์ (Solver จริง, ใช้ CPU มาก ~10 นาที — รันตอนเครื่องว่าง)
cd backend && python -m pytest -q tests/test_phase5.py   # Phase 5: security, CSV, AI commands, S11–S20
cd frontend && npm run build          # type-check + production build
python backend/scripts/e2e_check.py --dev --base http://127.0.0.1:8000   # E2E Workflow A–E กับเซิร์ฟเวอร์ที่รันอยู่ (แทนที่ข้อมูล!)
```

## หน้าจอ
- **แดชบอร์ด** — Bento grid: คะแนนคุณภาพข้อมูล, ความพร้อม 7 ชุดข้อมูล, โครงสร้างคาบเวลา, ภาระสอนครู, ความต้องการห้องตามประเภท, คาบของแต่ละชั้น, ประวัติการนำเข้า
- **นำเข้าข้อมูล** — ลากวางไฟล์ CSV (ทีละไฟล์หรือครบ 7), ตรวจสอบแบบ dry-run, นำเข้าแบบ all-or-nothing, ดาวน์โหลด Template, ปุ่มทดสอบด้วยไฟล์ตัวอย่างที่มีข้อผิดพลาด
- **จัดการข้อมูล** — ดูตาราง 7 ชุด ค้นหา ส่งออก CSV และดูสเปกคอลัมน์
- **ตรวจสอบข้อมูล** — รัน Smart Data Validator กับข้อมูลในระบบ กรองตามระดับความรุนแรง/ชุดข้อมูล

## ไฟล์ CSV 7 ชุด

> **สมมติฐาน:** โจทย์ยังไม่ได้ระบุสเปก 7 ไฟล์ จึงออกแบบชุดนี้ขึ้น หากโจทย์กำหนดต่างไป
> แก้ที่ `backend/app/csv_specs.py` (และ `models.py`) ที่เดียว ระบบ validator / template / API จะตามอัตโนมัติ

| ไฟล์ | คอลัมน์ (★ = จำเป็น) |
|---|---|
| `teachers.csv` | ★teacher_id, ★name, ★department, ★max_periods_per_week, email |
| `subjects.csv` | ★subject_id, ★name, ★department, ★periods_per_week, ★room_type, credits |
| `rooms.csv` | ★room_id, ★name, ★room_type, ★capacity, building |
| `classes.csv` | ★class_id, ★name, ★grade_level, ★student_count, homeroom_teacher_id → teachers |
| `timeslots.csv` | ★slot_id, ★day, ★period, ★start_time, ★end_time, slot_type (class/break/lunch/activity) |
| `teaching_assignments.csv` | ★assignment_id, ★teacher_id, ★subject_id, ★class_id, ★periods_per_week |
| `constraints.csv` | ★constraint_id, ★constraint_type, ★target_type, ★target_id, day, period, value, priority, note |

`room_type`: general, science_lab, computer_lab, music, art, gym, library
`constraint_type`: unavailable, preferred, max_periods_per_day, no_consecutive, fixed_slot

ข้อมูลตัวอย่าง (โรงเรียนมัธยมต้น ม.1–ม.3, 6 ห้อง, ครู 17 คน, 42 วิชา, 84 การมอบหมาย, 40 คาบ/สัปดาห์)
อยู่ที่ `backend/sample_data/` และฉบับที่จงใจใส่ข้อผิดพลาดอยู่ที่ `backend/sample_data/with_errors/`
สร้างใหม่ได้ด้วย `python scripts/generate_sample_data.py`

## Smart Data Validator (4 ระดับ)
1. **ไฟล์** — ตรวจ encoding (UTF-8 / Windows-874 จาก Excel ภาษาไทย), ตัวคั่น `,` `;` tab, ไฟล์ว่าง
2. **โครงสร้าง** — คอลัมน์ขาด/เกิน/ซ้ำ, ชื่อคอลัมน์สะกดผิดจะจับคู่ให้อัตโนมัติ (เช่น `departmnt` → `department`)
3. **แถว** — ค่าว่าง ชนิดข้อมูล ช่วงค่า enum และแก้ไขอัตโนมัติ: เลขไทย ๒๐ → 20, `จันทร์` → `MON`, `9.20` → `09:20`, `Science Lab` → `science_lab`
4. **ความสัมพันธ์/ความเป็นไปได้** — รหัสซ้ำ, รหัสอ้างอิงไม่พบพร้อมคำแนะนำ “หมายถึง T001 หรือไม่?”, ครูภาระเกิน, ชั้นเรียนมีคาบเกินเวลาที่มี, ไม่มีห้องประเภทที่วิชาต้องใช้, ห้องเล็กกว่าจำนวนนักเรียน, ห้องประเภทเดียวกันรองรับไม่พอ, คาบเวลาซ้อน/เวลาจบก่อนเริ่ม, เงื่อนไขอ้างถึงเป้าหมายที่ไม่มี, ครูไม่ว่างจนสอนไม่ครบ

ระดับ: **error** (บล็อกการนำเข้า) · **warning** (ควรตรวจ) · **info** (สิ่งที่ระบบแก้ให้/ข้อสังเกต)
การอัปโหลดบางไฟล์จะตรวจร่วมกับข้อมูลเดิมในฐานข้อมูลเสมอ และบันทึกแบบ transaction เดียว

## API หลัก
| Method | Path | หน้าที่ |
|---|---|---|
| GET | `/api/health` | สถานะระบบ |
| GET | `/api/dashboard` | ข้อมูลสรุปสำหรับแดชบอร์ด |
| GET | `/api/datasets` | สเปก + จำนวนแถวของ 7 ชุด |
| GET | `/api/datasets/{key}?q=` | ข้อมูลในชุด (ค้นหาได้) |
| GET | `/api/datasets/{key}/template` · `/export` | ดาวน์โหลด Template / ส่งออก CSV |
| POST | `/api/import/validate` | ตรวจไฟล์ (ไม่บันทึก) |
| POST | `/api/import/commit` | ตรวจและบันทึก (all-or-nothing) |
| POST | `/api/sample/load` | โหลดข้อมูลตัวอย่าง |
| GET | `/api/sample/files/{clean\|with_errors}/{key}` | ดาวน์โหลดไฟล์ตัวอย่าง |
| GET | `/api/validation` | ตรวจข้อมูลในระบบ |
| GET | `/api/import/history` | ประวัติการนำเข้า |
| DELETE | `/api/data` | ล้างข้อมูลทั้งหมด |

## PostgreSQL
```bash
pip install "psycopg[binary]"
# backend/.env
DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/next_class
```
ใช้เฉพาะชนิดข้อมูลมาตรฐานของ SQLAlchemy จึงไม่ต้องแก้โค้ด (Phase ถัดไปแนะนำเพิ่ม Alembic สำหรับ migration)

## โครงสร้างโปรเจกต์
```
next-class/
├── backend/
│   ├── app/
│   │   ├── main.py          FastAPI app + CORS
│   │   ├── config.py        Settings (.env)
│   │   ├── database.py      Engine/Session (SQLite ↔ PostgreSQL)
│   │   ├── models.py        SQLAlchemy models (7 ตาราง + import_logs)
│   │   ├── schemas.py       Pydantic response models
│   │   ├── csv_specs.py     สเปก 7 ไฟล์ CSV
│   │   ├── validator.py     Smart Data Validator
│   │   ├── services.py      Import pipeline
│   │   └── routers/         system, datasets, imports, dashboard
│   ├── sample_data/         ไฟล์ตัวอย่าง + with_errors/
│   ├── scripts/             generate_sample_data.py
│   └── tests/               pytest
└── frontend/
    └── src/
        ├── components/      Layout, ReportView, ui
        ├── pages/           Dashboard, Import, Data, Validator
        └── lib/             api client, types, helpers
```

## Phase 2 — Scheduling Engine
รายละเอียดเต็มอยู่ใน [docs/PHASE2_REPORT.md](docs/PHASE2_REPORT.md)

```bash
# หลังโหลดข้อมูลแล้ว
curl -X POST localhost:8000/api/schedules/generate -H 'content-type: application/json' -d '{"time_limit_seconds": 30}'
curl localhost:8000/api/schedules/1/status
curl localhost:8000/api/schedules/1            # Schedule Result
curl "localhost:8000/api/schedules/1/entries?view=class&key=M1-1"
```
ปรับค่า Solver ได้ด้วยตัวแปร `SOLVER_*` ใน `backend/.env` (ดู `.env.example`)


---

## Phase 3 — Challenge-Ready Framework & AI Copilot

รายละเอียดทั้งหมดอยู่ใน [PHASE3_REPORT.md](PHASE3_REPORT.md)

```
backend/app/engine/constraints/   Constraint Registry (base.py = Interface/Adapter/Registry, *_rules.py = ประเภทเงื่อนไข)
backend/app/simulation/           LC01–LC16 + simulation runner (Solver จริง, ไม่แก้ข้อมูลจริง)
backend/app/copilot/              schemas (Pydantic) · providers (Gemini / rule-based) · pipeline · analysis
backend/app/proposals.py          Proposal → Preview → Admin Confirm → Apply → Undo + Audit
backend/app/auth.py               Admin / Viewer (ตรวจที่ Backend ทุก endpoint)
backend/scripts/run_challenges.py CLI สำหรับ Developer: python scripts/run_challenges.py
```

**เพิ่ม Constraint ใหม่** = เพิ่มไฟล์ใน `app/engine/constraints/` ที่มีคลาสซึ่ง `@register` (พารามิเตอร์เป็น Pydantic model,
`validate`, `post` (Solver ผ่าน `SolverAdapter`), `check` (Independent Validation)) — ไม่ต้องแก้ `solver.py` หรือเงื่อนไขเดิม

**ตั้งค่า AI:** `GEMINI_API_KEY` (env เท่านั้น) · ถ้าไม่ตั้งจะใช้ตัวแปลคำสั่งแบบกฎ (rule-based) ที่แสดงชื่อ provider ชัดเจนในทุกคำตอบ
**ตั้งค่าสิทธิ์:** `ADMIN_TOKEN` / `VIEWER_TOKEN` (ถ้าไม่ตั้ง = โหมดพัฒนา: ใช้ header `X-Role`, ค่าเริ่มต้น viewer)

```bash
cd backend
pytest -m "not slow"                 # unit + mock-AI + integration (ไม่รวม LC01–LC16)  ~1 นาที
pytest tests/test_challenges.py      # LC01–LC16 + infeasible ด้วย CP-SAT จริง ~6 นาที
python scripts/run_challenges.py LC03 LC05 --combine
```
โหลดชุดข้อมูล Challenge เข้าฐานข้อมูล: `POST /api/sample/load?variant=challenge`

## Phase 4 — Frontend, Analytics & System Features

**เปิดใช้งานแบบคลิกเดียว:** ดับเบิลคลิก `start.bat` (Windows) หรือรัน `./start.sh` (macOS/Linux) แล้วเปิด http://localhost:5173
(ครั้งแรกจะติดตั้งแพ็กเกจ Python/Node ให้อัตโนมัติ ต้องมี Python 3.11+ และ Node.js 18+)

| หน้า | เส้นทาง | สิ่งที่ทำได้ |
|---|---|---|
| Dashboard | `/` | KPI จริง, สถานะตาราง/Dataset, Workload, Room Utilization, คาบรายวัน, Recent Activity |
| ตารางเรียน | `/timetable` | รายสัปดาห์/รายวัน/รายการ × มุมมองกลุ่ม/ครู/ห้อง/วิชา, Filter หลายตัว + Search (เก็บใน URL), Sort, Detail popup, Smart Cross-Highlight, Print, Export ตามตัวกรอง |
| Analytics | `/analytics` | Group / Teacher / Room / Schedule Quality คำนวณจากตารางจริง |
| ประวัติ/เวอร์ชัน | `/history` | สร้างตาราง, ยืนยันเป็นเวอร์ชัน, รายละเอียด, เปรียบเทียบ 2 เวอร์ชัน, Restore (ยืนยันก่อน + สร้างเวอร์ชันใหม่), Undo |
| QR Code | `/share` | สร้าง QR (กลุ่ม/ครู/ห้อง/ทั้งโรงเรียน), Preview, Copy URL, PNG, อายุลิงก์, Revoke |
| Public Viewer | `/v/<token>` | อ่านอย่างเดียว, Filter/ดูรายละเอียดได้, ไม่ใช้ Admin API |

API ใหม่: `GET /api/overview`, `GET /api/timetable`, `GET /api/analytics[/{section}]`, `GET /api/history`, `GET /api/history/{id}`,
`GET /api/history/compare?a=&b=`, `POST /api/history/{id}/restore` (`{"confirm": true}`), `GET /api/export/{csv|xlsx|pdf}?view=full|group|teacher|room&<filters>`,
`GET|POST /api/share`, `POST /api/share/{id}/revoke`, `GET /api/public/{token}`, `GET /api/public/{token}/export/{fmt}`.
ตัวกรองใช้ร่วมกันทุก endpoint: `group, teacher, room, subject, day, period, course_type` (คั่นด้วย `,`) และ `q`

**สิทธิ์ (ตรวจที่ Backend ทุกคำขอ):** Admin ทำได้ทุกอย่าง · Viewer ดู Dashboard/ตาราง/Analytics ส่วนที่อนุญาต (`VIEWER_ANALYTICS_SECTIONS`),
Export เฉพาะรูปแบบที่อนุญาต (`VIEWER_EXPORT_FORMATS`, ค่าเริ่มต้น csv,pdf) และห้ามนำเข้า/แก้ข้อมูล, สร้างตาราง, ใช้ AI แก้ตาราง, Restore, จัดการ QR
ตั้งแต่ Phase 4 endpoint ของ Phase 1/2 ที่เปลี่ยนข้อมูล (`/import/commit`, `/sample/load`, `DELETE /data`, `/schedules/generate`, `DELETE /schedules/{id}`) เป็น Admin-only แล้ว

**QR Token:** `secrets.token_urlsafe(24)` (192 บิต, ไม่ใช่เลขลำดับ), มีวันหมดอายุ, Revoke ได้ทันที (410), จำกัดขอบเขตเฉพาะกลุ่ม/ครู/ห้องที่เลือก
และไม่ถูกยอมรับเป็น API token ของ endpoint อื่น · ถ้าจะสแกนจากมือถือ ให้เปิดเว็บด้วย IP ของเครื่องในวง LAN (start ใช้ `--host` ให้แล้ว) ก่อนสร้าง QR

**Export:** CSV (UTF-8 BOM เปิดใน Excel ได้), XLSX (Summary + รายการทั้งหมด + ชีตรายกลุ่ม/รายครู/รายห้อง), PDF (A4 แนวนอน, ฟอนต์ Sarabun + HarfBuzz ให้สระ/วรรณยุกต์ไทยถูกต้อง)
ฟอนต์อยู่ที่ `backend/app/fonts/` (SIL Open Font License)

ทดสอบ: `cd backend && python -m pytest tests/test_phase4_api.py`

## Phase 5 — Testing, Deployment & Competition Readiness
* ผลทดสอบทั้งหมด: [PHASE5_REPORT.md](PHASE5_REPORT.md)
* **Production mode:** `ENVIRONMENT=production` → บังคับ `ADMIN_TOKEN`/`VIEWER_TOKEN`, ปิด `/docs`, ซ่อนรายละเอียด error, security headers
* **Single-service:** `FRONTEND_DIST=../frontend/dist` → API เสิร์ฟเว็บด้วย (Refresh ทุก route ได้, ไม่ต้องตั้ง CORS)
* **Deploy:** `render.yaml` (Render Blueprint + PostgreSQL), `Dockerfile`, `frontend/vercel.json`, `frontend/public/_redirects`
* **Backup/Restore/Migrate:** `backend/scripts/db_backup.py` (SQLite ⇄ PostgreSQL)
* **E2E:** `backend/scripts/e2e_check.py` · **Demo dataset:** `backend/sample_data/demo/`
* **Security:** กัน CSV/Excel formula injection (ทั้งนำเข้าและส่งออก), จำกัดชนิด/ขนาด/จำนวนไฟล์อัปโหลด, health 503 เมื่อ DB ล่ม
