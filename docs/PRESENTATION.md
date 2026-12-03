# Presentation Content (8 สไลด์) — Next Class: Smart Scheduling. Better Learning.

> ตัวเลขทุกตัวในสไลด์มาจากผลทดสอบจริงใน `PHASE5_REPORT.md` — อัปเดตถ้ารันใหม่บนเครื่องที่ใช้แข่ง

## 1. Title — Next Class
* **Next Class — Smart Scheduling. Better Learning.**
* ระบบจัดตารางเรียนอัตโนมัติด้วย Optimization Engine + AI Copilot สำหรับวิทยาลัย/โรงเรียน
* ชื่อทีม · สถานศึกษา · ผู้นำเสนอ

## 2. Problem & Pain Points
* การจัดตารางด้วยมือใช้เวลาหลายวัน และต้องเริ่มใหม่ทุกภาคเรียน
* เงื่อนไขซ้อนกันมาก: ครูหนึ่งคนสอนหลายกลุ่ม, ห้องปฏิบัติการมีจำกัด, ครูไม่ว่างบางเวลา, วิชาปฏิบัติต้องต่อเนื่อง
* แก้ 1 จุด กระทบทั้งตาราง → ครู/ห้อง/กลุ่มชนกันโดยไม่รู้ตัว
* ข้อมูลกระจายหลายไฟล์ พิมพ์ผิดง่าย และไม่มีใครตรวจก่อนใช้
* นักเรียน/ครูเข้าถึงตารางล่าสุดยาก

## 3. Proposed Solution
* นำเข้าข้อมูล CSV 7 ไฟล์ → **Smart Validator** ตรวจ 4 ระดับ บอกแถว/คอลัมน์/วิธีแก้
* **Optimization Engine (CP-SAT)** สร้างตารางที่ผ่านเงื่อนไขบังคับ 100% และให้คุณภาพดีที่สุดในเวลาที่กำหนด
* **Independent Validator** ตรวจผลซ้ำทุกครั้ง
* **AI Copilot** สั่งงานภาษาไทย/อังกฤษ → Preview → Admin ยืนยัน
* Timetable / Analytics / Version History / QR Code / Export CSV-XLSX-PDF

## 4. System Architecture
```
 Browser (React + Vite)  ──HTTPS──▶  FastAPI (Python)
   Dashboard · Timetable              ├─ Validator (CSV 4 ระดับ)
   Analytics · History                ├─ Scheduling Engine: OR-Tools CP-SAT  ──▶ Independent Validator
   AI Copilot · QR Viewer             ├─ AI Copilot: Gemini / rule-based → Schema → Entity → Permission → Proposal
                                       ├─ Versions · Audit Log · QR tokens · Export
                                       └─ SQLAlchemy ─▶ SQLite (local) / PostgreSQL (production)
```
* สิทธิ์ Admin/Viewer ตรวจที่ Backend ทุกคำขอ · API key อยู่ฝั่ง Server เท่านั้น

## 5. Smart Scheduling & Solver
* **Hard Constraints H01–H10** (ห้ามละเมิด): ครู/ห้อง/กลุ่มไม่ชนกัน, ครูตามที่มอบหมาย, คาบครบ, เวลาที่อนุญาต, ครู/กลุ่มว่าง, ห้องจุพอและถูกประเภท
* **Soft Constraints S11–S20** (คุณภาพ): กระจายชั่วโมง, ลดคาบว่างนักเรียน/ครู, ภาระครูสมดุล, ไม่เรียนทฤษฎียาวเกิน, ปฏิบัติต่อเนื่อง, ลดการย้ายห้อง ฯลฯ → คะแนน 0–100
* สถานะตรงไปตรงมา: OPTIMAL / FEASIBLE / INFEASIBLE (+ สาเหตุ) / UNKNOWN (หมดเวลา) — ไม่บอกว่าสำเร็จถ้ายังไม่มีผลจริง
* ผลจริง (Phase 5, PostgreSQL production mode): Demo dataset 144 คาบ จัดได้ FEASIBLE ใน 31.5 วินาที (8 workers), H01–H10 ผ่าน 100%, คะแนนคุณภาพ 84.1/100 → หลังสั่ง AI "ห้ามครู T03 สอนวันพุธ" และ Preview ได้ 87.5

## 6. AI Copilot & Challenge Simulation
* **AI ≠ Optimization Engine:** AI แปลภาษาคนเป็นคำสั่งที่มีโครงสร้าง / Solver คำนวณตาราง / Validator ตรวจ / Admin ตัดสินใจ
* AI แก้ตารางเองไม่ได้: JSON ที่ผิด, รหัสที่ไม่มี, คำสั่งแปลก ๆ (เช่น DROP TABLE) ถูกปฏิเสธ
* ตัวอย่าง: "ห้ามครู T03 สอนวันพุธ" → Preview (Solver จริง) → คะแนนก่อน/หลัง → Apply → เวอร์ชันใหม่ + Audit Log
* **Challenge Simulation LC01–LC16**: ทดสอบเงื่อนไขพิเศษกับ Solver จริง ไม่แตะข้อมูลจริง, รวมหลายเงื่อนไขได้, กรณีไม่มีคำตอบแสดงสาเหตุ

## 7. Results, Benefits & Demo
* ผลทดสอบจริง: Backend 250 tests (รอบเต็ม 249 ผ่าน + 1 แก้แล้วรันซ้ำผ่าน), LC01–LC16 ผ่าน 16/16, E2E Workflow A–E 34/34 ขั้นตอน, UI 20/20
* **วิทยาลัย:** ลดเวลาจัดตารางจากหลายวันเหลือไม่กี่นาที, ตรวจสอบย้อนหลังได้ (เวอร์ชัน + Audit)
* **ครู:** ภาระสมดุล คาบว่างน้อย เคารพเวลาที่ไม่ว่าง
* **นักเรียน:** ตารางไม่ชน เรียนต่อเนื่อง ดูผ่าน QR ได้ทันที
* Live Demo (5 นาที)

## 8. Conclusion & Future Development
* ตารางน่าเชื่อถือเพราะ: เงื่อนไขบังคับอยู่ในโมเดลคณิตศาสตร์ + ตรวจซ้ำอิสระ + ทุกการเปลี่ยนแปลงผ่านการยืนยันและบันทึก
* ต่อยอด: เชื่อมระบบทะเบียน, ระบบสอนแทนเมื่อครูลา, แจ้งเตือนผ่าน LINE, หลายวิทยาเขต, ปรับน้ำหนักคุณภาพตามนโยบายแต่ละสถานศึกษา

## คำถามที่กรรมการน่าจะถาม (เตรียมคำตอบ)
* *AI จะจัดตารางผิดได้ไหม?* — AI ไม่ได้จัดตาราง Solver จัด และ Validator ตรวจซ้ำ; AI แค่แปลคำสั่ง และทุกคำสั่งต้องผ่าน Preview + Admin
* *ถ้าเงื่อนไขเป็นไปไม่ได้?* — Solver พิสูจน์ว่า INFEASIBLE และแสดงเงื่อนไขที่ขัดกัน
* *ข้อมูลปลอดภัยไหม?* — Token แยก Admin/Viewer, ตรวจสิทธิ์ที่ Server, QR สุ่มเดาไม่ได้และเพิกถอนได้, กันสูตร Excel อันตราย, ไม่เปิดเผย error ภายใน
* *ใช้กับโรงเรียนอื่นได้ไหม?* — ใช้ CSV มาตรฐาน 7 ไฟล์ ปรับน้ำหนักคุณภาพผ่านค่า config และเพิ่มชนิดเงื่อนไขใหม่ได้โดยไม่แก้แกนกลาง
