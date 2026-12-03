# Admin Manual — Next Class

Admin ทำได้ทุกอย่างของ Viewer และงานด้านล่าง เข้าสู่ระบบด้วย **Admin token** (ปุ่มบทบาทมุมขวาบน → API token)
ทุกการเปลี่ยนแปลงสำคัญถูกบันทึกใน **Audit Log** (ใคร/ทำอะไร/เมื่อไร)

## 1. นำเข้าข้อมูล (`/import`)
1. ลากไฟล์ CSV ทั้ง 7 ไฟล์ (หรือเฉพาะไฟล์ที่ต้องการแทนที่) — ชื่อไฟล์ไม่ต้องตรงเป๊ะ ระบบเดาประเภทจากหัวคอลัมน์และชื่อไฟล์ และเลือกประเภทเองได้ในรายการไฟล์ (ดู [CSV Import Guide](CSV_IMPORT_GUIDE.md))
2. **ตรวจสอบ** (dry-run) — ดูข้อผิดพลาดพร้อม *แถว/คอลัมน์/ค่า/คำแนะนำ*
3. แก้ไฟล์ตามรายงาน แล้วกด **นำเข้า** — บันทึกแบบ all-or-nothing: มี error แม้ 1 รายการ = ไม่มีอะไรถูกเขียน
4. หน้า `/validator` ตรวจข้อมูลที่อยู่ในระบบซ้ำได้ทุกเมื่อ

## 2. สร้างตารางเรียน (`/history` → สร้างตาราง)
1. กด **สร้างตาราง** (ตั้งเวลา Solver ได้ ค่าเริ่มต้น UI 30 วินาที)
2. ระหว่างรอ แสดงสถานะ `queued → running` — ระบบไม่แสดง "สำเร็จ" จนกว่า Solver ส่งผลจริง
3. ผลลัพธ์: สถานะ Solver (`OPTIMAL`/`FEASIBLE`/`INFEASIBLE`/`UNKNOWN`/`MODEL_INVALID`), ผล Independent Validator H01–H10, คะแนน S11–S20
   * `OPTIMAL` = ดีที่สุดพิสูจน์แล้ว · `FEASIBLE` = ใช้ได้ (หมดเวลาก่อนพิสูจน์ว่าดีที่สุด) · `UNKNOWN` = หมดเวลาก่อนพบคำตอบ (เพิ่มเวลา) · `INFEASIBLE` = พิสูจน์ว่าไม่มีคำตอบ + แสดงสาเหตุ · `MODEL_INVALID` = ข้อมูลไม่พอให้สร้างโมเดล
   * ตารางที่ Validator พบการละเมิด Hard Constraint จะถูกติดสถานะ `rejected` และนำไปใช้ไม่ได้
4. กด **ยืนยันเป็นเวอร์ชัน** เพื่อให้เป็นตารางปัจจุบัน (หน้า Timetable/QR/Export ใช้เวอร์ชันนี้)

## 3. เวอร์ชัน
* **เปรียบเทียบ** 2 เวอร์ชัน: คาบที่ย้าย/เพิ่ม/ลบ และคะแนน
* **Restore**: ต้องยืนยัน → สร้าง *เวอร์ชันใหม่* จาก snapshot เดิม (ประวัติไม่ถูกลบ)
* **Undo**: ย้อนเวอร์ชันล่าสุด

## 4. AI Copilot (`/copilot`) — ดู [AI Copilot Usage Guide](AI_COPILOT.md)
คำสั่งเปลี่ยนแปลง → Proposal (ร่าง) → **Preview** (Solver + Validator จริงในรอบแยก) → **Apply** (Admin ยืนยัน) → เวอร์ชันใหม่ + Audit Log
AI ไม่มีทางแก้ตารางจริงโดยตรง

## 5. Challenge Simulation — ดู [Challenge Simulation Guide](CHALLENGE_SIMULATION.md)

## 6. QR Code (`/share`)
เลือกขอบเขต (ทั้งหมด/กลุ่ม/ครู/ห้อง), อายุลิงก์, อนุญาต Export หรือไม่ → สร้าง → ดาวน์โหลด PNG/คัดลอก URL
**Revoke** ได้ทันที (ลิงก์ตอบ 410) · token สุ่ม 192 บิต เดาไม่ได้ · หน้า Public แสดงเฉพาะข้อมูลตารางในขอบเขตนั้น
> สร้าง QR จาก URL ที่เครื่องอื่นเข้าถึงได้ (URL ของ Production หรือ `http://<IP>:5173` ในวง LAN) — QR ที่สร้างจาก `localhost` สแกนจากมือถือไม่ได้

## 7. Audit Log
`GET /api/audit` (Admin) — การนำเข้า, การสร้าง/ยืนยัน/Restore/Undo เวอร์ชัน, Proposal และคำสั่ง AI, QR

## 8. Backup ก่อนเปลี่ยนแปลงใหญ่
`python scripts/db_backup.py backup` — ดู [Backup & Restore Guide](BACKUP_RESTORE.md)
