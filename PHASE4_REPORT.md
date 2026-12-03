# Next Class — Phase 4 Report (Frontend, Analytics & System Features)

วันที่: 2026-11-27 · ขอบเขต: Phase 4 เท่านั้น (ยังไม่เริ่ม Phase 5)

## ผลการทดสอบที่รันจริง
- Backend pytest ทั้งชุด: **206 passed** (รวม Phase 4 ใหม่ 12 เทสต์ใน `backend/tests/test_phase4_api.py`) — solver จริง + validator จริง
- Frontend: `tsc -b` ผ่าน, `eslint` 0 error (5 warning react-refresh), `npm run build` ผ่าน
- Browser (Playwright/Chromium, `frontend/e2e/phase4-ui.cjs`) กับ backend จริง + ข้อมูลตัวอย่าง:
  Dashboard, Timetable (week/day/list), Cross-Highlight (156 คาบ, เลือก 1 คาบ dim 110 รายการ), Filter หลายตัว + URL, Search + Empty state,
  Export CSV/XLSX/PDF จากปุ่มใน UI (ไฟล์ตรงตัวกรอง 10 แถว เปิดด้วย openpyxl/pdftotext ได้), สร้างตารางจาก UI, ยืนยันเวอร์ชัน, Compare, Restore (มี confirm), Undo,
  สร้าง QR → ถอดรหัส QR ด้วย OpenCV ได้ URL ถูกต้อง → เปิด Public Viewer บนมือถือ → Revoke → ลิงก์ถูกปฏิเสธ,
  Viewer: หน้า QR ถูกล็อก, ไม่มีปุ่ม Restore/สร้างตาราง, Analytics ครูถูกล็อก, XLSX ถูกปิด
- Responsive: 1440 / 1180 / 834 / 390 px ทุกหน้าหลักไม่มี horizontal overflow ของหน้า (ตารางกว้างเลื่อนภายในกรอบ)
- ภาพหน้าจอ: `docs/phase4-screenshots/`

## ข้อจำกัดที่ทราบ
- โหมด dev (ไม่ตั้ง ADMIN_TOKEN/VIEWER_TOKEN) บทบาทมาจาก header X-Role จึงใช้สำหรับทดสอบเท่านั้น — ใช้งานจริงต้องตั้ง token
- Solver เวลา 10 วินาทีไม่พอสำหรับข้อมูลตัวอย่าง (ต้อง ~20 วินาที) บนเครื่องผู้ใช้ 30 วินาทียังไม่พอ จึงตั้งค่าเริ่มต้นใน UI เป็น 120 วินาที
- PDF ใช้ตัดบรรทัดแบบตัวอักษรในช่องแคบ (ภาษาไทยไม่มีเว้นวรรค) อาจตัดกลางคำในบางช่อง
- QR ที่สร้างตอนเปิดเว็บด้วย localhost จะสแกนจากมือถือไม่ได้ ต้องเปิดเว็บด้วย IP เครื่องก่อนสร้าง QR
- Gemini ยังไม่ได้ทดสอบกับ API จริง (เหมือน Phase 3)
