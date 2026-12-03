# Configuration Guide — Next Class

ค่าทั้งหมดอ่านจาก **Environment Variables** หรือไฟล์ `backend/.env` (แม่แบบ: `backend/.env.example`)
ห้าม commit `.env` (อยู่ใน `.gitignore` แล้ว) และห้ามใส่ key/token จริงใน `.env.example`

## Backend (`backend/.env`)
| ตัวแปร | ค่าเริ่มต้น | ความหมาย |
|---|---|---|
| `ENVIRONMENT` | `development` | `production` = ไม่ยอมเริ่มถ้าไม่มี `ADMIN_TOKEN`+`VIEWER_TOKEN` (≥16 ตัว, ห้ามซ้ำกัน) หรือ `CORS_ORIGINS=*`, ปิด `/docs`, ไม่ส่งรายละเอียด error ภายใน |
| `ENABLE_DOCS` | (ตาม ENVIRONMENT) | `true` เพื่อเปิด Swagger `/docs` ใน production |
| `LOG_LEVEL` | `INFO` | ระดับ log (`DEBUG`/`INFO`/`WARNING`) — log ไปที่ stdout |
| `FRONTEND_DIST` | (ว่าง) | path ของ `frontend/dist` เพื่อให้ API เสิร์ฟเว็บด้วย (single-service) |
| `DATABASE_URL` | `sqlite:///./next_class.db` | SQLite (local) หรือ PostgreSQL: `postgresql+psycopg://user:pass@host:5432/db` (`postgres://` ก็ได้ ระบบแปลงให้) |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | origin ของเว็บ คั่นด้วย `,` — ไม่ต้องตั้งในโหมด single-service, ห้าม `*` ใน production |
| `MAX_UPLOAD_MB` | `5` | ขนาดสูงสุดต่อไฟล์ CSV |
| `ADMIN_TOKEN` / `VIEWER_TOKEN` | (ว่าง) | token ของ Admin / Viewer — ว่างทั้งคู่ = โหมดพัฒนา (บทบาทจาก header `X-Role`) ใช้บนเครื่องตัวเองเท่านั้น สร้าง: `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `AI_PROVIDER` | `auto` | `auto` = Gemini เมื่อมี key ไม่งั้น rule-based · `gemini` · `rule_based` |
| `GEMINI_API_KEY` | (ว่าง) | key ของ Google Gemini — อ่านจาก env เท่านั้น ส่งไป Google ผ่าน header จาก backend ไม่ log ไม่เก็บ ไม่ส่งถึง browser |
| `GEMINI_MODEL` | `gemini-2.5-flash` | ชื่อโมเดล |
| `GEMINI_TIMEOUT_SECONDS` | `30` | timeout ต่อคำขอ (หมดเวลา = ตกไปใช้ rule-based พร้อมแจ้ง) |
| `VIEWER_EXPORT_FORMATS` | `csv,pdf` | รูปแบบที่ Viewer export ได้ (`csv,xlsx,pdf`) |
| `VIEWER_ANALYTICS_SECTIONS` | `group,room,quality` | ส่วน Analytics ที่ Viewer ดูได้ (`teacher` = ภาระงานครู) |
| `SHARE_DEFAULT_DAYS` | `120` | อายุเริ่มต้นของลิงก์ QR (วัน) |

### Solver (`SOLVER_*`)
| ตัวแปร | ค่าเริ่มต้น | ความหมาย |
|---|---|---|
| `SOLVER_TIME_LIMIT_SECONDS` | `30` | เวลาสูงสุดต่อการจัดตาราง (Timeout) — หมดเวลาก่อนพบคำตอบ = สถานะ `UNKNOWN` (ไม่ใช่ "สำเร็จ") |
| `SOLVER_NUM_WORKERS` | `8` | จำนวนเธรดของ CP-SAT (ตั้งไม่เกินจำนวนคอร์) |
| `SOLVER_RANDOM_SEED` | `0` | seed (ผลทำซ้ำได้) |
| `SOLVER_DIAGNOSIS_TIME_LIMIT_SECONDS` | `10` | เวลาสำหรับหาสาเหตุเมื่อไม่มีคำตอบ |
| `SOLVER_ALLOW_GENERAL_IN_SPECIAL_ROOMS` | `true` | อนุญาตวิชาทั่วไปใช้ห้องพิเศษ |
| `SOLVER_MAX_CONSECUTIVE_THEORY` | `3` | เกณฑ์ S15 |
| `SOLVER_MAX_CONSECUTIVE_PERIODS` | `0` | ค่าเริ่มต้นของ "เรียนติดกันได้สูงสุดกี่คาบ" (hard, ตรวจใน H09) — 0 = ไม่จำกัด · หน้าสร้างตารางเลือกค่าเองได้ทุกครั้ง |
| `SOLVER_WEIGHT_S11` … `SOLVER_WEIGHT_S20`, `SOLVER_WEIGHT_SC` | ดู `.env.example` | น้ำหนัก Soft Constraint 0–100 |
| `SOLVER_WEIGHT_STABILITY` | `0` | ค่าปรับเมื่อย้ายคาบจากตารางเดิม (Proposal ใช้ 15) |

## Frontend (`frontend/.env`)
| ตัวแปร | ความหมาย |
|---|---|
| `VITE_API_URL` | URL ของ backend เมื่อโฮสต์เว็บแยกจาก API (เช่น `https://next-class-api.onrender.com`) — **เว้นว่าง** เมื่อใช้ Vite dev proxy หรือ single-service |

ค่า `VITE_*` ถูกฝังลงในไฟล์ JavaScript ที่ผู้ใช้ดาวน์โหลดได้ — **ห้ามใส่ API key หรือ token** (Gemini key อยู่ที่ backend เท่านั้น)

## ค่าที่แนะนำ
| สถานการณ์ | ค่า |
|---|---|
| พัฒนาบนเครื่อง | ค่าเริ่มต้นทั้งหมด (โหมดพัฒนา, SQLite) |
| Demo บนเครื่องในวันแข่ง | `ENVIRONMENT=production`, ตั้ง token ทั้งสอง, `FRONTEND_DIST=../frontend/dist`, `SOLVER_TIME_LIMIT_SECONDS=30` |
| Cloud (Render free / 0.1 CPU) | `SOLVER_NUM_WORKERS=2`, `SOLVER_TIME_LIMIT_SECONDS=60`+ (เครื่องช้ากว่ามาก — ดู Deployment Guide) |
