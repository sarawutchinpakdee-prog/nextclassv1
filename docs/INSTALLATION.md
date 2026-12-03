# Installation Guide — Next Class

## ความต้องการของเครื่อง
| ส่วน | เวอร์ชันที่ทดสอบแล้ว (Phase 5) |
|---|---|
| Python | 3.12.10 (รองรับ 3.11+) |
| Node.js | 26.13 (ต้องการ 18+; render.yaml ใช้ 20) |
| ระบบปฏิบัติการ | Windows 11 (ทดสอบจริง) · macOS/Linux ใช้ `start.sh` |
| CPU | Solver ใช้หลายคอร์ (`SOLVER_NUM_WORKERS`, ค่าเริ่มต้น 8) — เครื่อง 4 คอร์ขึ้นไปแนะนำสำหรับ Demo |

## วิธีที่ 1 — คลิกเดียว (แนะนำสำหรับ Demo บนเครื่อง)
* Windows: ดับเบิลคลิก `start.bat`
* macOS/Linux: `./start.sh`

สคริปต์จะสร้าง `backend/.venv`, ติดตั้งแพ็กเกจ Python และ Node (ครั้งแรกเท่านั้น) แล้วเปิด
API ที่ `http://127.0.0.1:8000` และเว็บที่ `http://localhost:5173` (เปิดเบราว์เซอร์ให้อัตโนมัติ)
ปิดระบบ: ปิดหน้าต่าง "Next Class API" และ "Next Class Web"

## วิธีที่ 2 — ติดตั้งเอง (นักพัฒนา)
```bash
# Backend
cd backend
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env            # macOS/Linux: cp .env.example .env  (แก้ค่าตาม Configuration Guide)
uvicorn app.main:app --reload --port 8000

# Frontend (อีกหน้าต่าง)
cd frontend
npm install
npm run dev                       # http://localhost:5173  (Vite proxy /api -> :8000)
```

## วิธีที่ 3 — Production บนเครื่องเดียว (Single-service)
ใช้เมื่อต้องการรันแบบ production บนเครื่อง Demo/Server เดียว โดยไม่ต้องใช้ Vite dev server:
```bash
cd frontend && npm ci && npm run build          # สร้าง frontend/dist
cd ../backend
# ตั้งใน backend/.env: ENVIRONMENT=production, ADMIN_TOKEN, VIEWER_TOKEN, FRONTEND_DIST=../frontend/dist
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
เปิด `http://<ip-เครื่อง>:8000` — เว็บและ API อยู่ที่เดียวกัน (Refresh หน้าไหนก็ได้, QR ใช้ URL เดียวกัน)

## ตรวจว่าติดตั้งสำเร็จ
```bash
curl http://127.0.0.1:8000/api/health        # {"status":"ok", ... "database":"sqlite"}
cd backend && python -m pytest -q            # ชุดทดสอบทั้งหมด (ใช้ CPU มาก ~10 นาที)
cd frontend && npm run build                 # type-check + production build
```

## ข้อมูลตัวอย่าง
หน้าแดชบอร์ด → **โหลดข้อมูลตัวอย่าง** (ต้องเป็น Admin) หรือ `POST /api/sample/load` (`?variant=challenge` = ชุดข้อมูล Demo/Challenge)
ไฟล์ CSV อยู่ใน `backend/sample_data/` (ชุดปกติ), `sample_data/challenge/` (ชุด Demo/LC) และ `sample_data/with_errors/` (ชุดที่จงใจใส่ข้อผิดพลาดไว้สาธิต Validator)
