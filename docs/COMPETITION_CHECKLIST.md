# Competition Day Checklist — Next Class

ตรวจอัตโนมัติก่อนขึ้นเวที (ใช้กับระบบ Demo/สำรองเท่านั้น — สคริปต์จะแทนที่ข้อมูลด้วย `backend/sample_data/demo/`):
```bash
cd backend
python scripts/e2e_check.py --base http://127.0.0.1:8000 --admin-token <ADMIN> --viewer-token <VIEWER>
```
แล้วโหลด backup ของตาราง Demo กลับ (`python scripts/db_backup.py restore <file> --yes`)

## ระบบ
- [ ] Frontend เปิดได้ (`/` และ Refresh `/timetable` ได้)
- [ ] Backend ทำงาน — `GET /api/health` = `ok`
- [ ] Database เชื่อมต่อ — health แสดง `database` ถูกชนิด (sqlite/postgresql)
- [ ] Solver ทำงาน — สร้างตารางได้ `OPTIMAL/FEASIBLE` + `ready` ภายใน 30 วินาที บนเครื่องที่ใช้จริง
- [ ] AI API พร้อม — `GET /api/copilot/status?probe=true` → `connected: true` (ถ้าใช้ Gemini)
- [ ] API Key ถูกต้อง — อยู่ใน `backend/.env` เท่านั้น ไม่อยู่ในเว็บ/สไลด์/จอที่ฉาย
- [ ] QR Viewer ทำงาน — สแกนจากมือถือด้วยเน็ตมือถือ
- [ ] Export ทำงาน — CSV/XLSX/PDF เปิดได้
- [ ] Admin Login ใช้งานได้ (Admin token)
- [ ] Viewer Login ใช้งานได้ (Viewer token) และถูกจำกัดสิทธิ์
- [ ] ปิดโปรแกรมที่กิน CPU (Solver ต้องใช้หลายคอร์)

## ข้อมูล
- [ ] Dataset Demo พร้อม (`backend/sample_data/demo/` 7 ไฟล์)
- [ ] Dataset ผ่าน Validation (0 error)
- [ ] Solver จัดตารางสำเร็จ
- [ ] ไม่มี Hard Constraint Violations (H01–H10 ผ่าน)
- [ ] มีตารางสำรอง — ยืนยันเวอร์ชันไว้แล้ว + Export XLSX/PDF เก็บไว้
- [ ] มีข้อมูลสำรอง — `db_backup.py backup` เก็บ 2 ที่ (เครื่อง + USB)

## การนำเสนอ
- [ ] Demo Flow พร้อม ([DEMO_SCRIPT.md](DEMO_SCRIPT.md)) ซ้อมจับเวลา ≤ 7 นาที
- [ ] คำสั่ง AI เตรียมไว้ (คัดลอกไว้ใน Notepad): `ห้ามครู T03 สอนวันพุธ`, `หาห้องว่างวันพุธ`, `ตรวจสอบครูที่มีภาระสอนมากที่สุด`
- [ ] Scenario LC01–LC16 พร้อมทดสอบ — `python scripts/run_challenges.py LC05` รันได้ใน Terminal
- [ ] QR Code พร้อม (สร้างจาก URL ที่มือถือเข้าถึงได้)
- [ ] Export File พร้อม
- [ ] Presentation พร้อม ([PRESENTATION.md](PRESENTATION.md))
- [ ] Internet สำรองพร้อม (Hotspot มือถือ)
- [ ] Local Demo สำรองพร้อม (Local production บนโน้ตบุ๊ก ไม่ต้องใช้เน็ต, AI = rule-based)
