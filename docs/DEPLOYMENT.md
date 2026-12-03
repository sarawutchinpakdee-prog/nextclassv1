# Deployment Guide — Next Class

> **แบบที่ใช้อยู่ตอนนี้ (ฟรี): Vercel + Render + Supabase** — ทำตามทีละขั้นที่ [DEPLOY_VERCEL_RENDER_SUPABASE.md](DEPLOY_VERCEL_RENDER_SUPABASE.md)
> (`render.yaml` ที่ root = API อย่างเดียว · แบบ single-service เดิมย้ายไปที่ `deploy/render-single-service.yaml`)

## สถาปัตยกรรมทางเลือก: Single-service
API (FastAPI) เสิร์ฟทั้ง `/api/*` และเว็บที่ build แล้ว (`FRONTEND_DIST`) จาก process เดียว
* origin เดียว → ไม่ต้องตั้ง CORS, Refresh หน้าไหนก็ได้ (SPA fallback), ลิงก์ QR ใช้ URL สาธารณะเดียวกัน
* HTTPS มาจากผู้ให้บริการ hosting (Render/Railway/Fly ให้ใบรับรองอัตโนมัติ)
* ฐานข้อมูล: PostgreSQL ใน production, SQLite สำหรับเครื่อง local/Demo สำรอง

## ทางเลือก A — Render single-service (คัดลอก `deploy/render-single-service.yaml` ไปเป็น `render.yaml` ก่อน)
สิ่งที่ผู้ใช้ต้องทำเอง (ต้องใช้บัญชีของคุณ):
1. Push โค้ดขึ้น GitHub (repo ส่วนตัวได้) — ตรวจว่า `.env` และ `*.db` ไม่ถูก commit (`.gitignore` กันไว้แล้ว)
2. เข้า https://dashboard.render.com → **New → Blueprint** → เลือก repo → Render อ่าน `render.yaml` แล้วสร้าง
   * PostgreSQL `next-class-db` (free)
   * Web service `next-class` (Python 3.12 + Node 20 build) พร้อม `ENVIRONMENT=production`, `ADMIN_TOKEN`/`VIEWER_TOKEN` สุ่มให้อัตโนมัติ
3. ใส่ `GEMINI_API_KEY` ในหน้า Environment ของ service (ถ้าต้องการ Gemini — ไม่ใส่ = rule-based)
4. รอ Deploy เสร็จ → เปิด `https://<ชื่อ>.onrender.com/api/health` ต้องได้ `"status":"ok","database":"postgresql"`
5. คัดลอก `ADMIN_TOKEN` / `VIEWER_TOKEN` จากหน้า Environment ไปใช้ login (ปุ่มบทบาท → API token)
6. ตรวจหลัง Deploy (ข้อ "ตรวจสอบหลัง Deploy" ด้านล่าง)

ข้อควรรู้ของ Render free: เครื่องหลับเมื่อไม่มีผู้ใช้ 15 นาที (เปิดครั้งแรกช้า ~1 นาที), CPU น้อยมาก → Solver ช้ากว่าเครื่อง local มาก
ตั้ง `SOLVER_TIME_LIMIT_SECONDS` 60+ และใช้ plan ที่มี CPU มากขึ้นถ้าจะ Demo บน Cloud · หน่วยความจำ: วัดจริงสูงสุด ~785 MB ที่ 8 workers (free plan มี 512 MB) จึงตั้ง `SOLVER_NUM_WORKERS=2` ไว้ใน render.yaml · ฐานข้อมูล free มีอายุจำกัด — ทำ Backup ก่อนวันแข่ง

## ทางเลือก B — Docker (Railway / Fly.io / Google Cloud Run / VPS)
```bash
docker build -t next-class .
docker run -p 8000:8000 -e ADMIN_TOKEN=... -e VIEWER_TOKEN=... \
  -e DATABASE_URL=postgresql://USER:PASS@HOST:5432/next_class -e GEMINI_API_KEY=... next-class
```
ไม่ใส่ `DATABASE_URL` = SQLite ที่ `/data/next_class.db` (mount volume ที่ `/data` เพื่อไม่ให้ข้อมูลหาย)
> Dockerfile ถูกเขียนและตรวจด้วยตา แต่ **ยังไม่ได้ build จริง** ใน Phase 5 (เครื่องพัฒนาไม่มี Docker)

## ทางเลือก C — เว็บแยกจาก API (Vercel/Netlify + Render/Railway)
* เว็บ: `cd frontend && npm run build` ตั้ง `VITE_API_URL=https://<api-host>` ตอน build · SPA fallback: `frontend/vercel.json` / `frontend/public/_redirects`
* API: ตั้ง `CORS_ORIGINS=https://<web-host>` (ห้าม `*`)

## ทางเลือก D — Local production (สำรองวันแข่ง ไม่ต้องใช้อินเทอร์เน็ต)
ดู [Installation Guide วิธีที่ 3](INSTALLATION.md) — เปิดจากมือถือในวง LAN/Hotspot ด้วย `http://<IP-เครื่อง>:8000`

## Database Migration
* ตารางถูกสร้างอัตโนมัติตอนเริ่มระบบ (`create_all`) + คอลัมน์ที่เพิ่มภายหลังถูก `ALTER TABLE ADD COLUMN` อัตโนมัติ (`app/database.py: migrate`) — ใช้ได้ทั้ง SQLite และ PostgreSQL
* ย้ายข้อมูล SQLite → PostgreSQL:
  ```bash
  cd backend
  python scripts/db_backup.py backup --out backups/move.json                 # DATABASE_URL = sqlite (ค่าเดิม)
  set DATABASE_URL=postgresql://USER:PASS@HOST:5432/next_class               # macOS/Linux: export DATABASE_URL=...
  python scripts/db_backup.py restore backups/move.json --yes                # สร้างตาราง + นำเข้า + verify จำนวนแถว
  ```

## ตรวจสอบหลัง Deploy
| ตรวจ | วิธี | ผลที่ต้องได้ |
|---|---|---|
| Backend + DB | `GET /api/health` | 200, `database` ถูกชนิด |
| Frontend + route | เปิด `/timetable` แล้วกด Refresh | หน้าแสดงได้ ไม่ 404 |
| Auth | เรียก `/api/datasets` ไม่ใส่ token | 401 |
| Import | Admin → นำเข้า 7 ไฟล์ (หรือโหลดข้อมูลตัวอย่าง) | committed |
| Solver | สร้างตาราง | `completed` + `ready` |
| AI | `GET /api/copilot/status?probe=true` | `connected: true` (เมื่อมี key) |
| QR | สร้าง QR → สแกนจากมือถือ (เน็ตมือถือ ไม่ใช่ Wi-Fi เดียวกัน) | เปิดตารางได้ |
| Export | CSV/XLSX/PDF | ไฟล์เปิดได้ ข้อมูลตรงตาราง |
| Docs ปิด | `GET /openapi.json` | ไม่ใช่ JSON ของ API (single-service ได้หน้าเว็บแทน, แยกโฮสต์ได้ 404) |
