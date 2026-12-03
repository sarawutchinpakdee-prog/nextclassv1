/** Update log ("Log อัปเดต"): the single source for the in-app page and for CHANGELOG.md
 *  (regenerate the Markdown with `npm run changelog` after editing this file).
 *
 *  Newest release first. Text may use **bold** and `code`. Items with `admin: true` are shown to Admin / Viewer only
 *  (server settings, how to open the hidden Admin tab, ...); teachers and students never see them. */

import { useSyncExternalStore } from "react";

export type ChangeKind ="new" | "improved" | "fixed" | "security" | "server";

export interface ChangeItem { th: string; en: string; admin?: boolean }
export interface Release {
  version: string;
  date: string;                 // ISO date (YYYY-MM-DD)
  title: { th: string; en: string };
  changes: Partial<Record<ChangeKind, ChangeItem[]>>;
}

export const KIND_LABEL: Record<ChangeKind, { th: string; en: string }> = {
  new: { th: "เพิ่มใหม่", en: "New" },
  improved: { th: "ปรับปรุง", en: "Improved" },
  fixed: { th: "แก้ไข", en: "Fixed" },
  security: { th: "ความปลอดภัยและสิทธิ์", en: "Security & permissions" },
  server: { th: "สำหรับผู้ดูแลเซิร์ฟเวอร์", en: "For server admins" },
};
export const KIND_ORDER: ChangeKind[] = ["new", "improved", "fixed", "security", "server"];

export const RELEASES: Release[] = [
  {
    version: "1.3.1",
    date: "2026-12-02",
    title: { th: "แท็บผู้ดูแลระบบกลับมาแสดงในหน้าเข้าสู่ระบบ", en: "The Administrator tab is back on the login page" },
    changes: {
      improved: [
        { th: "หน้าเข้าสู่ระบบแสดงแท็บ **ครู · นักเรียน · ผู้ดูแลระบบ** ครบทั้ง 3 แท็บ ไม่ต้องคลิกโลโก้เพื่อเปิดแท็บผู้ดูแลระบบอีกต่อไป (ยังต้องใช้ชื่อผู้ใช้และรหัสผ่าน Admin ตามปกติ)",
          en: "The login page shows all three tabs — **teacher · student · administrator**; no more clicking the logo to reveal the Administrator tab (an Admin username and password are still required)" },
      ],
    },
  },
  {
    version: "1.3.0",
    date: "2026-12-02",
    title: { th: "หน้าตั้งค่าการจัดตาราง · น้องไทม์ใช้ค่าตั้งเดียวกัน · Export ข้อมูลดิบ (รหัส)",
      en: "Schedule settings page · Copilot follows the same settings · raw ID export" },
    changes: {
      new: [
        { th: "หน้า **ตั้งค่าการจัดตาราง** (เมนู “ข้อมูลเพิ่มเติม”) — ตั้งปีการศึกษา/ภาคเรียน คาบพัก จำนวนคาบเรียนติดกันสูงสุด และสวิตช์เงื่อนไขการจัดคาบ เช่น กระจายวิชาให้ทั่วสัปดาห์ ลดคาบว่างของนักเรียนและครู กระจายภาระครู ตั้งครั้งเดียวใช้ทุกครั้งที่สร้างตาราง พร้อมกล่อง “เงื่อนไขที่ใช้เสมอ” ที่บอกกฎบังคับ",
          en: "**Schedule settings** page (under “More data”) — set the academic year/term, break periods, the maximum back-to-back periods and switches for scheduling rules such as spreading subjects over the week, fewer free periods for students and teachers, and balanced teacher workload. Set once, used every time you create a timetable; a box lists the always-enforced rules", admin: true },
        { th: "**Export ข้อมูลดิบ (รหัส)** เป็น CSV — คอลัมน์ `group_id, timeslot_id, subject_id, teacher_id, room_id` ตามรูปแบบข้อมูลนำเข้า ตรงกับตัวกรองที่เลือก (ที่หน้า “ดูตารางเรียน” → Export)",
          en: "**Raw ID export** as CSV — columns `group_id, timeslot_id, subject_id, teacher_id, room_id` like the imported data, following the active filters (Timetable → Export)", admin: true },
      ],
      improved: [
        { th: "**หน้านำเข้าข้อมูลมี “แนวทางการแก้” และแก้ข้อมูลได้ทุกไฟล์** — ข้อผิดพลาดที่ต้องแก้เองบอกวิธีแก้จากข้อมูลจริง (เช่น ครูคนไหนเกิน ใครยังว่างรับเพิ่ม ควรย้ายวิชาไหน) พร้อมปุ่มกดย้ายให้ และปุ่ม “แก้ไขข้อมูล” เปิดตารางของทุกไฟล์ให้แก้ช่องใดก็ได้หรือลบแถว แล้วตรวจใหม่ทันที (ยังไม่บันทึกจนกว่าจะกด “นำเข้า”)",
          en: "**The import page has “How to fix it” advice and can edit every file** — errors that need a person now say how to fix them from the actual data (which teacher is over, who has room, which subject to move) with one-click moves, and an “Edit data” button opens a table of every file to change any cell or delete a row, re-checked at once (nothing is saved until you press “Import”)", admin: true },
        { th: "**นำเข้าชุดข้อมูลแบบ teacher / subject / room / student_group / timeslot / teach / register ได้มากขึ้น** — รับคอลัมน์ theory_hours / practice_hours, เลขคาบแบบ P01, ช่วงพักกลางวัน (is_lunch / teaching_allowed), ชนิดห้องภาษาไทย และแผนกของครู ถ้าไม่มีจำนวนนักเรียนจะใช้ 40 คน และตั้งภาระสูงสุดของครูตามภาระจริงในไฟล์",
          en: "**Wider support for teacher / subject / room / student_group / timeslot / teach / register datasets** — accepts theory_hours / practice_hours columns, P01-style periods, lunch flags (is_lunch / teaching_allowed), Thai room types and teacher departments; a missing student count defaults to 40 and a teacher's weekly limit follows the load in the file", admin: true },
        { th: "ครูที่มีคาบมากกว่าจำนวนคาบเรียนทั้งสัปดาห์ ยังเป็น **ข้อผิดพลาด** ที่ขวางการนำเข้า (บอกชื่อครูและวิธีแก้) เพราะจัดตารางไม่ได้อยู่ดี และเพิ่มเพดานคาบสอนสูงสุดต่อสัปดาห์เป็น 80",
          en: "A teacher with more periods than the whole week has remains an **error** that blocks the import (the message names the teacher and the fix), because no timetable could be built; the weekly teaching limit ceiling is raised to 80", admin: true },
        { th: "**ลบตารางและเวอร์ชันได้** (หน้า “ยืนยันตาราง/เวอร์ชัน”) — ปุ่ม “ลบ” ที่เวอร์ชัน (ลบตารางของเวอร์ชันนั้นไปด้วย) และ “ลบตารางนี้” ที่ตารางที่ยังไม่ยืนยัน มีหน้าต่างยืนยัน ลบเวอร์ชันปัจจุบันหรือเวอร์ชันที่ลิงก์ QR ใช้งานอยู่ตรึงไว้ไม่ได้ สาย Undo ไม่ขาด และบันทึกการลบในบันทึกการใช้งาน",
          en: "**Delete timetables and versions** (Versions page) — a “Delete” button on a version (its timetable goes with it) and “Delete this timetable” on unconfirmed ones, with a confirmation dialog. The current version, or one an active QR link is pinned to, cannot be deleted; the Undo chain stays intact and the deletion is recorded in the audit log", admin: true },
        { th: "**จัดตารางเร็วขึ้นมาก** — วิธีหลักเปลี่ยนเป็นการจัดแบบ Heuristic ได้ตารางภายในไม่ถึงวินาที (เดิมชุดกลางรอประมาณ 80 วินาที ชุดใหญ่ประมาณ 190 วินาที) ทุกตารางยังต้องผ่านตัวตรวจกฎบังคับ ถ้าจัดไม่ได้หรือมีกฎที่ยังไม่รองรับ ระบบใช้วิธีละเอียด (CP-SAT) แทนให้เอง เลือกโหมด เร็ว / สมดุล / ละเอียด ได้ที่หน้าตั้งค่าการจัดตาราง",
          en: "**Much faster timetables** — the main method is now heuristic scheduling, giving a timetable in under a second (previously about 80 s for the medium sample and 190 s for the large one). Every timetable must still pass the mandatory-rule check; if it cannot be built or a rule is not supported yet, the detailed method (CP-SAT) is used automatically. Choose Fast / Balanced / Detailed on the schedule settings page", admin: true },
        { th: "หน้าตั้งค่าการจัดตารางตั้ง **เวลาคิดของ AI**, **ชื่อโรงเรียนและเวลากิจกรรมหน้าเสาธง** และค่าขั้นสูง (random seed, จำนวนแกนประมวลผล) ได้ในที่เดียว มีลิงก์ไปหน้าครูไม่ว่าง/กิจกรรมคาบตายตัว",
          en: "The settings page also holds the **AI thinking time**, the **school name and assembly time** and advanced options (random seed, CPU cores), with links to teacher availability and fixed-period activities", admin: true },
        { th: "**ต้องบันทึกการตั้งค่าก่อนสร้างตารางครั้งแรก** — ปุ่ม “สร้างตาราง” จะพาไปหน้าตั้งค่าก่อน (ทำครั้งเดียว)",
          en: "**Settings must be saved before the first timetable** — the “Create timetable” button first leads to the settings page (once)", admin: true },
        { th: "**น้องไทม์ใช้การตั้งค่าเดียวกัน** — ข้อเสนอแก้ตารางของน้องไทม์ใช้ค่าจากหน้าตั้งค่าเป็นค่าเริ่มต้น ถ้าคำสั่งระบุเป้าหมายเองจะใช้ตามคำสั่ง",
          en: "**Copilot follows the same settings** — its timetable proposals start from the settings page; what a command asks for explicitly still wins", admin: true },
        { th: "ค่าเริ่มต้นของ **เรียนติดกันสูงสุด** เป็น 4 คาบ และเลือกได้ที่หน้าตั้งค่า (หน้าก่อนสร้างตารางยังปรับเฉพาะครั้งนั้นได้)",
          en: "The default **maximum back-to-back periods** is 4 and is chosen on the settings page (the dialog before creating can still change it for that run)", admin: true },
      ],
    },
  },
  {
    version: "1.2.0",
    date: "2026-12-02",
    title: { th: "นำเข้า Excel/JSON · ยกเลิกการคำนวณ · ชุดข้อมูลเล็ก–กลาง–ใหญ่ · นักเรียนรายบุคคล",
      en: "Excel/JSON import · cancel a solve · small/medium/large samples · individual students" },
    changes: {
      new: [
        { th: "**นำเข้าไฟล์ Excel (.xlsx) และ JSON** ได้โดยตรง — Excel หนึ่งไฟล์หลายชีตนำเข้าครบทุกชุดข้อมูลในครั้งเดียว และดาวน์โหลด **แม่แบบ Excel** ได้ที่หน้านำเข้าข้อมูล",
          en: "**Import Excel (.xlsx) and JSON** directly — one workbook with a sheet per dataset imports everything at once; download the **Excel template** on the Import page", admin: true },
        { th: "**เวลาคิดของ Solver แบบอัตโนมัติ** (ค่าเริ่มต้น) — ระบบเลือกเวลาตามขนาดข้อมูล เช่น 81 คาบ ≈ 40 วินาที · 810 คาบ ≈ 190 วินาที และบอกเหตุผลก่อนเริ่ม",
          en: "**Automatic solver time** (default) — chosen from the size of the data, e.g. 81 periods ≈ 40 s · 810 periods ≈ 190 s, with the reason shown", admin: true },
        { th: "ปุ่ม **ยกเลิกการคำนวณ** ระหว่างจัดตาราง — หยุดได้ทันที ไม่บันทึกอะไร แล้วกดสร้างใหม่ได้",
          en: "**Cancel** button while a timetable is being solved — stops at once, saves nothing, start again any time", admin: true },
        { th: "**ชุดข้อมูลตัวอย่าง 3 ขนาด** (เล็ก 3 กลุ่ม · กลาง 10 กลุ่ม · ใหญ่ 30 กลุ่ม 810 คาบ) ให้ลองนำเข้าและจัดตารางได้จริง",
          en: "**Sample datasets in 3 sizes** (small 3 groups · medium 10 · large 30 groups, 810 periods) to import and solve for real", admin: true },
        { th: "**ภาษาไทยที่อ่านง่ายขึ้น** — เปลี่ยนศัพท์เทคนิค เช่น Hard Constraints → กฎบังคับ, FEASIBLE → ใช้ได้ ไม่ชน, Snapshot → ตารางเวอร์ชันนี้",
          en: "**Plainer wording** — technical terms such as Hard Constraints, FEASIBLE and Snapshot now read in plain Thai" },
        { th: "**เมนูด้านซ้ายเรียงเป็นขั้นตอน 1 → 5** (นำเข้า → ตรวจสอบและสร้างตาราง → ยืนยัน → ดูตาราง → วิเคราะห์) มีเลขกำกับและเส้นเชื่อม แสดงชื่อเมนูเป็นค่าเริ่มต้น จำการย่อ/ขยายไว้ให้",
          en: "**Sidebar is now a numbered flow 1 → 5** (import → validate & create → confirm → view → analyse) with step numbers and connecting lines; labels shown by default and collapse/expand is remembered" },
        { th: "**ปุ่ม “สร้างตาราง” ย้ายมาอยู่ใต้ผลตรวจสอบข้อมูล** — ข้อมูลผ่านแล้วกดต่อได้ทันที ถ้ายังมีข้อผิดพลาดปุ่มจะถูกล็อกพร้อมบอกเหตุผล และมีปุ่มไปยืนยันตารางเมื่อจัดเสร็จ",
          en: "**The “Create timetable” button moved under the data check** — once the data passes you continue right there; with errors it stays locked and says why, and a button leads to confirming the result" },
        { th: "หน้า **นักเรียนรายบุคคล** — นำเข้ารายชื่อนักเรียนและการลงทะเบียนเรียนร่วมกลุ่มอื่น ดูตารางเรียนรายคน ดาวน์โหลด CSV และตรวจว่าใครมีคาบเรียนซ้อนกัน",
          en: "**Students** page — import students and subjects taken with another group, see each student's timetable, download CSV and find students with overlapping lessons" },
      ],
    },
  },
  {
    version: "1.1.0",
    date: "2026-12-01",
    title: { th: "ลงทะเบียนเอง · Export ตารางของตนเอง · ปรับขนาดตาราง", en: "Self-registration · own-timetable export · resizable timetable" },
    changes: {
      new: [
        { th: "**ลงทะเบียนเองจากหน้าเข้าสู่ระบบ** — กรอกชื่อ นามสกุล เบอร์โทร อีเมล รหัสผ่าน และยืนยันรหัสผ่าน (อีเมลใช้เป็นชื่อผู้ใช้ตอนเข้าสู่ระบบ)",
          en: "**Register from the login page** — first name, last name, phone, email, password and confirmation (the email is your username)" },
        { th: "นักเรียนเลือกกลุ่มเรียนของตนเอง แล้วเข้าสู่ระบบได้ทันที · ครูต้องรอผู้ดูแลระบบอนุมัติก่อน",
          en: "Students pick their class group and can sign in right away · teachers wait for an administrator to approve them" },
        { th: "กล่อง **\"ครูรออนุมัติ\"** ที่หน้า ผู้ใช้งาน — เลือกว่าเป็นครูคนไหนในข้อมูล แล้วกด อนุมัติ หรือ ไม่อนุมัติ",
          en: "**\"Teachers awaiting approval\"** on the Users page — link the account to a teacher in the data, then approve or reject", admin: true },
        { th: "**ปรับขนาดตารางเรียนได้** — ลากขอบหัวคอลัมน์เพื่อปรับความกว้างของคาบ หรือลากขอบล่างของชื่อวันเพื่อปรับความสูง ระบบจำขนาดไว้ กด \"คืนขนาดตาราง\" เพื่อกลับเป็นขนาดเดิม",
          en: "**Resizable timetable** — drag a column header edge to widen a period, or the bottom of a day name to change the row height; remembered, with \"Reset table size\"" },
        { th: "หน้า **Log อัปเดต** นี้ — ดูว่าแต่ละเวอร์ชันมีอะไรใหม่ และมีจุดแจ้งเตือนเมื่อมีเวอร์ชันใหม่",
          en: "This **update log** page — see what changed in each version, with a dot when there is a new one" },
      ],
      improved: [
        { th: "ซ่อนแท็บ \"ผู้ดูแลระบบ\" ในหน้าเข้าสู่ระบบ — **คลิกโลโก้ 3 ครั้งติดกัน** แท็บจึงจะปรากฏ (ยังต้องใช้รหัสผ่าน Admin ตามปกติ)",
          en: "The \"Administrator\" tab on the login page is hidden — **click the logo 3 times** to show it (the Admin password is still required)", admin: true },
        { th: "ช่องในหน้าเข้าสู่ระบบเปลี่ยนเป็น \"ชื่อผู้ใช้ / อีเมล\" และข้อความในหน้าตั้งรหัสผ่านใหม่อ่านเข้าใจง่ายขึ้น",
          en: "The login field now says \"Username / email\", and the set-new-password page is clearer" },
        { th: "PDF ตารางสอนของครู ท้ายกระดาษเขียนว่า \"ตารางสอน\"", en: "Teacher timetable PDFs say \"teaching timetable\" in the footer" },
      ],
      fixed: [
        { th: "**Export ของครู** — เลือก \"ตารางสอนของฉัน\" ได้ตารางสอนของตนเองจริง (เดิมได้ตารางของห้อง) และมี \"ตารางของห้องที่สอน\" แยกไว้",
          en: "**Teacher export** — \"My teaching timetable\" is now really your own timetable (it used to be a class timetable), plus \"Timetables of the classes I teach\"" },
        { th: "**Export ของนักเรียน** — ได้เฉพาะตารางเรียนของกลุ่มตนเอง", en: "**Student export** — only your own class timetable" },
        { th: "ชื่อไฟล์ Export บอกว่าเป็นตารางของใคร เช่น `next-class-teacher-T008-...pdf`", en: "Export file names say whose timetable it is, e.g. `next-class-teacher-T008-...pdf`" },
        { th: "เมนูผู้ใช้ / ออกจากระบบ ไม่ถูกแถบเครื่องมือของตารางทับอีก", en: "The user / logout menu is no longer covered by the timetable toolbar" },
        { th: "คำสั่ง `python -m app.create_admin` แสดงภาษาไทยใน terminal ของ Windows ได้",
          en: "`python -m app.create_admin` prints Thai correctly in a Windows terminal", admin: true },
      ],
      security: [
        { th: "**ครูดูตารางของครูคนอื่นไม่ได้** — เห็นตารางสอนของตนเอง และตารางของห้องที่สอนหรือเป็นครูประจำชั้นเท่านั้น (ตรวจที่เซิร์ฟเวอร์ ไม่ใช่แค่ซ่อนปุ่ม) รวมถึงน้องไทม์ AI",
          en: "**Teachers cannot see other teachers' timetables** — only their own and the classes they teach or homeroom (checked on the server, including น้องไทม์ AI)" },
        { th: "นักเรียน Export ตารางรายครูหรือรายห้องไม่ได้", en: "Students cannot export per-teacher or per-room timetables" },
        { th: "การลงทะเบียนเองเปิดเฉพาะเมื่อมีผู้ดูแลระบบแล้ว และจำกัด 100 บัญชีต่อชั่วโมงต่อเครือข่าย",
          en: "Self-registration only opens once an Admin exists and is limited to 100 accounts per hour per network", admin: true },
      ],
      server: [
        { th: "ฐานข้อมูล: เพิ่มคอลัมน์ `phone`, `email`, `approval` ใน `user_accounts` — ระบบเพิ่มให้เองตอนเริ่มทำงาน",
          en: "Database: new `phone`, `email`, `approval` columns in `user_accounts` — added automatically at start-up", admin: true },
        { th: "ค่าตั้งค่าใหม่: `ALLOW_REGISTRATION=true` (ตั้ง `false` เพื่อปิดการลงทะเบียนเอง) และ `REGISTER_IP_MAX_PER_HOUR=100`",
          en: "New settings: `ALLOW_REGISTRATION=true` (`false` turns self-registration off) and `REGISTER_IP_MAX_PER_HOUR=100`", admin: true },
        { th: "API ใหม่: `GET/POST /api/auth/register`, `POST /api/users/{id}/approve`, `POST /api/users/{id}/reject`",
          en: "New API: `GET/POST /api/auth/register`, `POST /api/users/{id}/approve`, `POST /api/users/{id}/reject`", admin: true },
        { th: "API ที่เปลี่ยน: บัญชีครูขอตารางของครูคนอื่นได้ `403 own_teacher_only` · Export ที่ไม่อนุญาตได้ `403 own_timetable_only`",
          en: "Changed API: a teacher asking for another teacher gets `403 own_teacher_only` · a disallowed export gets `403 own_timetable_only`", admin: true },
      ],
    },
  },
  {
    version: "1.0.0",
    date: "2026-11-30",
    title: { th: "เวอร์ชันแรกที่ใช้งานจริง (Phase 5)", en: "First production release (Phase 5)" },
    changes: {
      new: [
        { th: "นำเข้าข้อมูล CSV พร้อมตรวจและแก้ข้อผิดพลาดอัตโนมัติ · จัดตารางอัตโนมัติ (OR-Tools) · แก้ตารางด้วยมือพร้อมตรวจการชน",
          en: "CSV import with automatic checks and fixes · automatic scheduling (OR-Tools) · manual editing with clash checks" },
        { th: "ครูขอเปลี่ยนคาบและจัดครูสอนแทน · Export CSV / Excel / PDF · QR Code สำหรับดูตาราง",
          en: "Teacher change requests and substitute teaching · CSV / Excel / PDF export · QR codes to view timetables" },
        { th: "น้องไทม์ AI · บัญชีผู้ใช้ 4 บทบาท (Admin / Viewer / ครู / นักเรียน)",
          en: "น้องไทม์ AI assistant · user accounts with 4 roles (Admin / Viewer / teacher / student)" },
      ],
    },
  },
];

export const CURRENT_VERSION = RELEASES[0].version;

/** Items this viewer may see (Admin / Viewer: everything; teacher / student: no admin-only items). */
export function visibleChanges(r: Release, staff: boolean): [ChangeKind, ChangeItem[]][] {
  return KIND_ORDER.map((k) => [k, (r.changes[k] ?? []).filter((i) => staff || !i.admin)] as [ChangeKind, ChangeItem[]])
    .filter(([, items]) => items.length > 0);
}

// ---- "new version" dot: the last version this browser opened the update log for
const SEEN_KEY = "nextclass.changelogSeen";
const seenListeners = new Set<() => void>();
export function lastSeenVersion(): string | null {
  try { return localStorage.getItem(SEEN_KEY); } catch { return null; }
}
export function markChangelogSeen(): void {
  try { localStorage.setItem(SEEN_KEY, CURRENT_VERSION); } catch { /* ignore */ }
  seenListeners.forEach((fn) => fn());
}
export function subscribeChangelogSeen(fn: () => void): () => void {
  seenListeners.add(fn);
  return () => { seenListeners.delete(fn); };
}
export const hasUnseenUpdate = () => lastSeenVersion() !== CURRENT_VERSION;
/** True until this browser has opened the update log of the current version. */
export const useUnseenUpdate = () => useSyncExternalStore(subscribeChangelogSeen, hasUnseenUpdate);
