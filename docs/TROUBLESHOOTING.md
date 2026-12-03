# Troubleshooting Guide — Next Class

| อาการ | สาเหตุที่พบบ่อย | วิธีแก้ |
|---|---|---|
| เว็บขึ้น "ไม่ได้เข้าสู่ระบบ" / API ตอบ 401 | ระบบอยู่ใน Token mode แต่ยังไม่ใส่ token หรือ token ผิด | ปุ่มบทบาทมุมขวาบน → วาง Admin/Viewer token ใหม่ |
| ปุ่มนำเข้า/สร้างตารางไม่มี หรือ 403 | ใช้บทบาท Viewer | เข้าด้วย Admin token |
| API ไม่ยอมเริ่ม: "ENVIRONMENT=production แต่การตั้งค่าไม่ปลอดภัย" | production แต่ไม่ได้ตั้ง token / token สั้นกว่า 16 / ซ้ำกัน / `CORS_ORIGINS=*` | ตั้งค่าตามข้อความ (ดู Configuration Guide) |
| สร้างตารางแล้วได้ `UNKNOWN` | Solver หมดเวลาก่อนพบคำตอบ — เครื่องช้า/ถูกใช้งานหนัก หรือเวลาน้อยไป | เพิ่มเวลา (UI หรือ `SOLVER_TIME_LIMIT_SECONDS`) เป็น 30–60 วิ, ปิดโปรแกรมที่กิน CPU, ตั้ง `SOLVER_NUM_WORKERS` = จำนวนคอร์ |
| ได้ `INFEASIBLE` | เงื่อนไขขัดกันจริง (พิสูจน์แล้ว) | ดู Diagnostics: รายการเงื่อนไขที่ขัดกัน → ลบ/ผ่อนเงื่อนไขนั้น |
| ได้ `MODEL_INVALID` | ไม่มีการมอบหมายการสอนหรือไม่มีคาบประเภท `class` | นำเข้า `teaching_assignments.csv` / `timeslots.csv` ให้ครบ |
| ตารางสถานะ `rejected` | Independent Validator พบการละเมิด hard | ดู `GET /api/schedules/{id}/validation` (ไม่ควรเกิด — แจ้งผู้พัฒนา) |
| นำเข้าแล้วไม่มีอะไรถูกบันทึก | มี error อย่างน้อย 1 รายการ (all-or-nothing) | แก้ตามรายงาน แถว/คอลัมน์ แล้วนำเข้าใหม่ |
| อัปโหลดได้ 413 / 415 / 400 | ไฟล์ใหญ่เกิน 5 MB / ไม่ใช่ CSV / เกิน 14 ไฟล์ | แยกไฟล์ บันทึกเป็น CSV UTF-8 |
| ภาษาไทยเพี้ยนใน Excel | เปิด CSV ที่ไม่มี BOM | ไฟล์ Export ของระบบมี BOM แล้ว; ไฟล์นำเข้า TIS-620 ระบบอ่านได้ |
| AI ตอบ "rule_based" ทั้งที่ใส่ key | key ผิด/หมดโควตา/เครือข่ายถูกบล็อก (ระบบตกไปใช้ rule-based พร้อมเหตุผล) | `GET /api/copilot/status?probe=true` ดู `error_code`; ตรวจ key ที่ backend `.env` แล้วรีสตาร์ต |
| AI ไม่เข้าใจคำสั่ง | rule-based รู้จักเฉพาะรูปแบบที่กำหนด | ใช้รูปแบบใน AI Copilot Guide หรือใส่ Gemini key |
| สแกน QR จากมือถือไม่ได้ | QR สร้างตอนเปิดเว็บด้วย `localhost` | เปิดเว็บด้วย URL ที่มือถือเข้าถึงได้ (Production หรือ `http://<IP>:5173`/`:8000`) แล้วสร้าง QR ใหม่ |
| ลิงก์ QR ตอบ 410 | ถูก Revoke หรือหมดอายุ | สร้างลิงก์ใหม่ |
| Refresh หน้า `/timetable` แล้ว 404 (production) | โฮสต์เว็บแยกและไม่มี SPA fallback | ใช้ single-service (`FRONTEND_DIST`) หรือ `vercel.json`/`_redirects` ที่เตรียมไว้ |
| `/api/health` ตอบ 503 | เชื่อมต่อฐานข้อมูลไม่ได้ | ตรวจ `DATABASE_URL`, สถานะ PostgreSQL, firewall — รายละเอียดอยู่ใน log เซิร์ฟเวอร์ |
| ข้อความ "เกิดข้อผิดพลาดภายในระบบ (รหัสอ้างอิง xxxx)" | ข้อผิดพลาดที่ไม่คาดคิด | ค้นรหัสอ้างอิงใน log เซิร์ฟเวอร์ (`unhandled error ref=xxxx`) |
| ตารางที่กำลังจัดหายไปหลังรีสตาร์ต | รันค้างถูกยกเลิกอัตโนมัติ | สั่งสร้างตารางใหม่ |
| `pytest` ล้มเฉพาะ LC01–LC16 ด้วย `UNKNOWN` | เครื่องถูกใช้งานหนักพร้อมกัน (เทสต์ตั้ง 12 วินาที) | รันตอนเครื่องว่าง: `python -m pytest tests/test_challenges.py` |
| พอร์ต 8000/5173 ถูกใช้ | มีระบบรันอยู่แล้ว | ปิดหน้าต่างเดิม หรือใช้ `--port` อื่น |
