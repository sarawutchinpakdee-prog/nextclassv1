# Next Class — Phase 5 Report (Testing, Deployment & Competition Readiness)

วันที่: 2026-11-28 · เครื่องทดสอบ: Windows 11, 8 logical cores, Python 3.12.10, Node 26.13, OR-Tools 9.12

## 1. System Status
| หัวข้อ | สถานะ (ตรวจจริง) |
|---|---|
| ภาพรวม | พร้อมใช้งานบนเครื่อง (local production) และพร้อม Deploy — **ยังไม่ได้ Deploy ขึ้น Cloud** (ต้องใช้บัญชีของผู้ใช้) |
| Build | `npm run build` ผ่าน (tsc + vite, 0 error; เตือน chunk > 500 kB) · `eslint` 0 error 5 warning · Backend import/start ผ่านใน production mode |
| Tests | Backend 250 tests: รอบเต็มล่าสุด 249 ผ่าน / 1 ล้ม (เทสต์ตั้งเวลา Solver 6 วิ สั้นเกิน) → แก้เทสต์แล้วรันซ้ำผ่าน |
| E2E | Workflow A–E บนเซิร์ฟเวอร์ `ENVIRONMENT=production` + PostgreSQL 16 + token: **34/34 ขั้นตอนผ่าน** (`backend/scripts/e2e_check.py`) |
| UI | Production single-service: 20/20 (route + refresh 9 หน้า, mobile 390 / tablet 834 ไม่มี overflow, QR สาธารณะ, ไม่มี JS error) |

## 2. Testing Results
| ชุด | จำนวน | ผ่าน | ล้ม | Blocked |
|---|---|---|---|---|
| Backend pytest (ทั้งหมด) | 250 | 250 (หลังแก้ 1) | 0 | 0 |
| — ใหม่ Phase 5 `tests/test_phase5.py` | 44 | 44 | 0 | 0 |
| E2E HTTP Workflow A–E | 34 ขั้น | 34 | 0 | 0 |
| UI Playwright (`frontend/e2e/phase5-prod-ui.cjs`) | 20 | 20 | 0 | 0 |
| Gemini จริง | – | – | – | **Blocked** (ไม่มี `GEMINI_API_KEY`) |
| QR จากอุปกรณ์จริง / Docker build / Cloud deploy | – | – | – | **Blocked** (ไม่มีอุปกรณ์/Docker/บัญชี) — QR ทดสอบด้วย client แยกที่ไม่มี header |

หมายเหตุสำคัญ: รอบแรกที่รันขณะเครื่องถูกใช้งานหนัก ได้ 21 ล้ม — 17 เป็น Solver หมดเวลา (UNKNOWN) ที่ 12 วินาที, 2 เป็นบั๊กในเทสต์ (token สุ่มมีเลข "1" ได้, pdftotext อ่านไทยด้วย encoding ผิด) — แก้เทสต์แล้ว. รันซ้ำตอนเครื่องว่าง LC01–LC16 ผ่านครบ

## 3. ปัญหาที่พบและแก้ใน Phase 5
| ปัญหา | ความรุนแรง | แก้ |
|---|---|---|
| OR-Tools crash ทั้ง process (`Check failed: heuristics.fixed_search`) เมื่อใช้ warm-start `repair_hint` กับ ≥6 workers — กระทบ Simulation และ AI Preview (ค่าเริ่มต้น 8 workers → API server ตาย) | สูง | ตัด `repair_hint` (ยังใช้ hint) — ยืนยัน LC01/LC09/INF-SOLVER/INF-COUNT ที่ 8 workers ไม่ crash |
| AI rule-based: "หาห้องว่างวันพุธ" ถูกตีความเป็น *คำสั่งปรับตาราง* (ลดคาบว่าง), "จัดตารางเรียนใหม่" / "Find free rooms…" / "Do not use room R09" ไม่เข้าใจ | กลาง | แก้ parser + เพิ่มคำตอบห้องว่างรายคาบ (อ่านอย่างเดียว) |
| CSV/Excel formula injection (`=HYPERLINK…`) ผ่านเข้า DB และออกไปใน CSV/XLSX | กลาง (security) | Validator ปฏิเสธ `= + - @`, อักขระควบคุม, ข้อความ > 200 ตัว · Export escape CSV และบังคับเซลล์ XLSX เป็นข้อความ |
| อัปโหลด: อ่านไฟล์ทั้งก้อนก่อนเช็กขนาด, ไม่จำกัดชนิด/จำนวน | กลาง | อ่านไม่เกินลิมิต, `.csv/.txt` เท่านั้น, กันไบนารี, ≤14 ไฟล์, ตัด path ออกจากชื่อไฟล์ |
| Traceback/ข้อความ exception ภายในถูกส่งให้ client (schedule run, preview, simulation) | กลาง | ข้อความปลอดภัย + รายละเอียดใน log เท่านั้น, global 500 handler มีรหัสอ้างอิง |
| Production อาจรันโดยไม่มี token (dev mode เชื่อ `X-Role`) | สูงเมื่อ deploy | `ENVIRONMENT=production` ไม่ยอมเริ่มถ้าไม่มี token ≥16 ตัว/ซ้ำกัน/CORS `*`, ปิด `/docs` |
| `/api/health` ไม่บอกเมื่อ DB ล่ม | ต่ำ | ตอบ 503 ไม่เปิดเผย connection string |
| Simulation API ค่าเริ่มต้น 10 วิ (CLI 8 วิ) ไม่พอชุด Challenge → UNKNOWN | ต่ำ | เป็น 30 / 20 วิ |
| `postgres://` URL จาก hosting ใช้ไม่ได้กับ psycopg3 | ต่ำ | แปลง URL อัตโนมัติ |

## 4. Solver
* **Hard H01–H10:** ผ่านการทดสอบทุกข้อ (เทสต์แยกต่อข้อใน `test_engine.py` + Independent Validator ในทุก run) · E2E demo: 144 คาบ ไม่มีการละเมิด
* **Soft S11–S20:** ทุกหัวข้อถูกคำนวณและรายงานในการรันจริง, คะแนนตรงกับ penalty ของ Solver, การปรับน้ำหนักเปลี่ยน objective (เทสต์) · Demo: รวม 84.1 (S11 86, S12 86, S13 74, S14 88, S15 98, S16 46, S17 82, S18 88, S19 83, S20 90, SC 100) → หลัง AI proposal 87.5
* **LC01–LC16:** ผ่าน 16/16 (FEASIBLE/OPTIMAL + hard ผ่าน + กฎของแต่ละข้อจริงในตาราง); รวมหลายข้อพร้อมกันผ่าน; INF-COUNT / INF-SOLVER พิสูจน์ INFEASIBLE พร้อมสาเหตุ; ข้อมูลต้นฉบับและตารางจริงไม่เปลี่ยน (E2E ตรวจ)
* **Dataset ที่ใช้:** tests (2 กลุ่ม 10 คาบ), sample (6 กลุ่ม 156 คาบ), challenge (6 กลุ่ม 144 คาบ), **demo** `backend/sample_data/demo` (challenge + homeroom + 5 เงื่อนไขเวลา)
* **Performance (วัดจริง, 8 workers):** เล็ก OPTIMAL 0.1 วิ · กลาง/ใหญ่ FEASIBLE เมื่อหมดเวลาที่ตั้ง (30 วิ → ตารางใช้ได้, ยังไม่พิสูจน์ว่าดีที่สุด) · challenge ต้องการ ~12–15 วิ ที่ 4 workers จึงจะได้คำตอบ · Import+Validate 7 ไฟล์ 31–46 ms · Dashboard 77 ms · Timetable 17 ms · Export CSV+XLSX+PDF 4.5 วิ · หน่วยความจำ API สูงสุด ~785 MB ระหว่าง solve 8 workers (พัก ~200 MB)

## 5. AI
* **Gemini:** ไม่ได้ทดสอบกับ API จริง (ไม่มี key บนเครื่อง) — โค้ด/การจัดการ error/timeout/fallback ทดสอบด้วย mock แล้ว
* **คำสั่งที่ทดสอบสำเร็จ (rule-based, ไทย+อังกฤษ):** จัดตารางเรียนใหม่, หาห้องว่างวันพุธ, ตรวจสอบครูที่มีภาระสอนมากที่สุด, ลดช่องว่างระหว่างคาบของนักเรียน, ย้ายวิชา S03 ไปช่วงบ่าย, ห้ามครู T03 สอนวันพุธ, เพิ่มเงื่อนไขห้ามใช้ห้อง R09 (+ ฉบับอังกฤษ)
* กรณีพิเศษผ่าน: คำกำกวม → clarify, รหัสไม่มี → rejected, เงื่อนไขขัดแย้ง → rejected ก่อนถึง Solver, JSON ผิด/intent แปลก → rejected, `DROP TABLE`/"ลบตารางทั้งหมด" → ไม่มีผลต่อข้อมูล, Viewer สั่งเปลี่ยน → rejected
* E2E ยืนยัน: AI → draft → (ตารางยังไม่เปลี่ยน) → Preview Solver จริง → Admin Apply → เวอร์ชันใหม่ + Audit Log
* ข้อจำกัด: rule-based รู้จักเฉพาะรูปแบบที่กำหนด

## 6. Security
ผ่าน: key อยู่ใน env เท่านั้น (ไม่มีใน frontend bundle — `VITE_*` มีแค่ `VITE_API_URL`), `.gitignore` กัน `.env*`/`*.db`/backups, CORS จำกัด origin + ไม่ใช้ credentials, token mode: ทุก route ยกเว้น health/public/template ตอบ 401 (ทดสอบวนทุก route), Viewer 403 ทุก mutating endpoint, ORM ทั้งหมด (ไม่มี raw SQL จาก input), Pydantic validation, upload hardening, formula injection, QR token 192 บิต + revoke (410) + public viewer เปิดเผยเฉพาะข้อมูลตารางในขอบเขต + `no-store`, ข้อความ error ไม่เปิดเผยระบบ, security headers, Audit Log
เหลือ: token เก็บใน localStorage ของเบราว์เซอร์ (ไม่มีระบบ login/รหัสผ่านรายบุคคล); ไม่มี rate limiting

## 7. Deployment
| | สถานะ |
|---|---|
| Frontend URL / Backend URL | **ยังไม่มี** — ไม่มีบัญชี hosting/CLI บนเครื่อง |
| ที่เตรียมไว้ | `render.yaml` (Render Blueprint: web + PostgreSQL), `Dockerfile` (ยังไม่ได้ build — ไม่มี Docker), `vercel.json`, `_redirects`, `requirements-prod.txt`, `.env.example` ครบ |
| Database | PostgreSQL 16 ทดสอบจริง (embedded) — E2E ผ่าน, backup→restore SQLite⇄PostgreSQL ข้อมูลตรงทุกตาราง |
| วิธีเปิดระบบ | Local: `start.bat` · Local production: ดู `docs/INSTALLATION.md` วิธีที่ 3 · Cloud: `docs/DEPLOYMENT.md` |

**ขั้นตอนที่ผู้ใช้ต้องทำเอง:** push โค้ดขึ้น GitHub → Render → New → Blueprint → เลือก repo → ใส่ `GEMINI_API_KEY` (ถ้าต้องการ) → เปิด `/api/health` → ส่ง URL ให้ตรวจด้วย `e2e_check.py`

## 8. Competition
Demo Flow `docs/DEMO_SCRIPT.md` · Dataset `backend/sample_data/demo/` (ผ่าน Validator 100, Solver 144 คาบ) · Checklist `docs/COMPETITION_CHECKLIST.md` · เนื้อหานำเสนอ 8 สไลด์ `docs/PRESENTATION.md` (ตัวเลขจากผลจริง) · เอกสาร 14 ชุดใน `docs/` + README

## 9. Remaining Issues
1. **ยังไม่ Deploy Cloud** — ทำตามขั้นตอนข้อ 7 (ต้องใช้บัญชีผู้ใช้)
2. **Gemini ไม่ได้ทดสอบจริง** — ใส่ key ใน `backend/.env` แล้วเรียก `GET /api/copilot/status?probe=true`
3. **Solver ไวต่อ CPU** — ชุด 144–156 คาบต้อง ≥30 วิ บนเครื่อง 8 คอร์; บน Cloud free (CPU น้อย, RAM 512 MB) ช้ากว่ามาก → Demo ด้วยเครื่องโน้ตบุ๊กเป็นหลัก, ปิดโปรแกรมอื่น
4. **Challenge Simulation ไม่มีหน้า UI** (ตามขอบเขต: ไม่สร้าง Challenge Dashboard) — สาธิตผ่าน CLI `run_challenges.py` หรือ API
5. ไม่มี rate limiting / login รายบุคคล — ถ้าจะใช้จริงในวิทยาลัยควรเพิ่ม
6. Dockerfile ยังไม่ได้ build จริง
