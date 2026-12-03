# Backup & Restore Guide — Next Class

สคริปต์: `backend/scripts/db_backup.py` — รูปแบบ JSON ที่ใช้ได้ทั้ง SQLite และ PostgreSQL (ใช้ย้ายฐานข้อมูลข้ามชนิดได้)
สำรอง **ทุกตาราง**: ข้อมูล 7 ชุด, ประวัติการนำเข้า, ผลการจัดตาราง+คาบทั้งหมด, เวอร์ชัน, Proposal, เงื่อนไขเพิ่ม, ประวัติ AI, Audit Log, ลิงก์ QR

```bash
cd backend            # ใช้ DATABASE_URL จาก env หรือ backend/.env
python scripts/db_backup.py backup                               # -> backups/next-class-YYYYmmdd-HHMMSS.json
python scripts/db_backup.py backup --out D:/usb/next-class.json  # เก็บลง USB
python scripts/db_backup.py verify backups/<file>.json           # เทียบจำนวนแถวทุกตารางกับฐานข้อมูล
python scripts/db_backup.py restore backups/<file>.json          # ถามยืนยัน (พิมพ์ YES)
python scripts/db_backup.py restore backups/<file>.json --yes    # ไม่ถาม (ใช้ในสคริปต์)
```

## พฤติกรรมของ Restore
* **แทนที่** ข้อมูลทุกตารางด้วยไฟล์ backup ใน *transaction เดียว* — ล้มกลางทาง = ไม่มีอะไรเปลี่ยน
* หลัง restore จะรัน `verify` ให้อัตโนมัติ
* หยุด API ก่อน restore (กันคำขอที่เขียนข้อมูลระหว่างนั้น) แล้วเริ่มใหม่
* PostgreSQL: ปรับ sequence ของ id ให้ต่อจากค่าสูงสุดให้อัตโนมัติ

## SQLite แบบง่ายที่สุด
ปิด API แล้วคัดลอกไฟล์ `backend/next_class.db` (เป็นไฟล์เดียว) — คืนค่าด้วยการคัดลอกกลับ

## ในระบบ (ไม่ใช่ backup ฐานข้อมูล)
* **เวอร์ชันตาราง**: Restore ใน `/history` = สร้างเวอร์ชันใหม่จาก snapshot เดิม ไม่ลบประวัติ
* **Export**: CSV/XLSX/PDF ของตารางปัจจุบัน และ CSV ของข้อมูลแต่ละชุด (`/api/datasets/{key}/export`) — นำเข้ากลับได้

## ก่อนวันแข่ง
1. Backup ฐานข้อมูลที่มีตาราง Demo พร้อมแล้ว → เก็บ 2 ที่ (เครื่อง + USB/Cloud)
2. Export ตาราง Demo เป็น XLSX + PDF เก็บไว้ (ตารางสำรองแบบไฟล์)
3. ทดลอง restore บนเครื่องสำรองหนึ่งครั้ง
