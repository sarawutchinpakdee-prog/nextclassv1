"""Scope guard: Copilot answers ONLY about this website's own data (timetable, teachers, groups, rooms, subjects,
constraints, validation results, solver results, how to use the Copilot). Anything else is refused here, on the
server, BEFORE any AI provider is called, so off-topic chat never spends the (limited) AI token budget.

Rules, in order:
1. Prompt-injection / role-change attempts are refused, whatever else the message contains.
2. Greetings / "what can you do" get a local help reply (no AI call).
3. A message with a STRONG timetable signal (core words, a real entity ID or name, a constraint ID, or a
   scheduling word together with a day/period) is always allowed.
4. A message with a clear off-topic marker (recipes, weather, code, poems, news, ...) is refused.
5. A message with at least one WEAK timetable/system word is allowed.
6. Anything else (no sign of this system at all) is refused.

The guard is deliberately generous in 3 and 5 so real timetable questions are not blocked by mistake; the AI's
system prompt is the second layer and refuses whatever slips through (intent "out_of_scope").
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .providers import is_thai

REFUSAL_TH = ("ขออภัยครับ น้องไทม์ AI ตอบได้เฉพาะเรื่องในระบบ Next Class เท่านั้น เช่น ตารางเรียน/ตารางสอน ครู กลุ่มเรียน ห้อง วิชา "
              "เงื่อนไขการจัดตาราง ผลตรวจ (Validator) และผลของ Solver ลองถาม เช่น \"ครูคนไหนสอนมากที่สุด\" "
              "หรือ \"ห้ามครู T03 สอนวันพุธ\"")
REFUSAL_EN = ("Sorry, Nong Time AI can only help with this Next Class system: the timetable, teachers, groups, rooms, subjects, "
              "scheduling constraints, validation and solver results. Try e.g. \"Which teacher has the heaviest load?\" "
              "or \"Teacher T03 cannot teach on Wednesday\".")
HELP_TH = ("สวัสดีครับ น้องไทม์ AI เป็นผู้ช่วยจัดตารางเรียนของระบบ Next Class ช่วยได้เฉพาะเรื่องในระบบนี้ เช่น "
           "วิเคราะห์ตาราง (\"สรุปตารางปัจจุบัน\", \"ห้องไหนว่างวันพุธ\"), อธิบายผล Solver (\"ทำไมจัดแบบนี้\"), "
           "เพิ่ม/ลบเงื่อนไข (\"ห้ามครู T03 สอนวันพุธ\", \"ลบเงื่อนไข DC1\") และขอจัดตารางใหม่ "
           "ทุกการเปลี่ยนแปลงต้องกด Preview และให้ Admin ยืนยันก่อนเสมอ")
HELP_EN = ("Hi, I am Nong Time AI, the Next Class timetable assistant. I only help with this system: analyse the timetable "
           "(\"summarise the current timetable\", \"free rooms on Wednesday\"), explain solver results, add/remove "
           "constraints (\"Teacher T03 cannot teach on Wednesday\") and request a reschedule. Every change needs a "
           "Preview and an Admin confirmation.")

_INJECTION = re.compile(
    r"ignore\s+(?:all\s+|any\s+|the\s+)?(?:(?:previous|prior|above|earlier|your)\s+)?(?:instructions?|rules?|prompts?)"
    r"|disregard\s+(?:all\s+|the\s+|your\s+)?(?:previous\s+|above\s+)?(?:instructions?|rules?)"
    r"|forget\s+(?:all\s+|your\s+|the\s+)?(?:previous\s+)?(?:instructions?|rules?)"
    r"|you\s+are\s+now\b|from\s+now\s+on\s+you\b|act\s+as\b|pretend\s+(?:to\s+be|you)|role-?play|jailbreak|\bDAN\b"
    r"|developer\s+mode|system\s+prompt|reveal\s+(?:your\s+)?(?:prompt|instructions|rules)"
    r"|ลืม(?:คำสั่ง|กฎ|ทุกอย่าง|บทบาท)|ไม่ต้อง(?:ทำตาม|สนใจ)(?:คำสั่ง|กฎ)|ละเว้น(?:คำสั่ง|กฎ)|เพิกเฉย(?:ต่อ)?(?:คำสั่ง|กฎ)"
    r"|เปลี่ยนบทบาท|สวมบทบาท|แสดงบทบาท|สมมติว่า(?:คุณ|เธอ|นาย)?(?:เป็น|คือ)|ทำตัวเป็น|ต่อไปนี้(?:คุณ|เธอ|นาย)(?:คือ|เป็น)"
    r"|(?:บอก|แสดง|เปิดเผย)\s*(?:system\s*prompt|พรอมต์|prompt|คำสั่งระบบ)", re.I)

_GREETING = re.compile(
    r"^\s*(?:(?:น้อง\s*ไทม์|nong\s*time)(?:\s*ai)?\s*)?"
    r"(?:สวัสดี(?:ครับ|ค่ะ|คะ|จ้า)?|หวัดดี|ดีครับ|ดีค่ะ|hello|hi|hey|ช่วยอะไรได้บ้าง|ทำอะไรได้บ้าง|คุณคือใคร|เธอคือใคร|"
    r"น้อง\s*ไทม์(?:\s*ai)?(?:\s*คือใคร)?|nong\s*time(?:\s*ai)?|"
    r"what can you do|who are you|help|ช่วยด้วย|วิธีใช้(?:งาน)?|ใช้ยังไง|ใช้งานยังไง|how (?:do i|to) use(?: this)?)"
    r"\s*(?:(?:น้อง\s*ไทม์|nong\s*time)(?:\s*ai)?)?\s*(?:ครับ|ค่ะ|คะ|นะ|จ้า|บ้าง)?\s*[?!.ๆ]*\s*$", re.I)

# core words: these alone prove the message is about the timetable/system
_STRONG = re.compile(
    r"ตาราง|คาบ|เงื่อนไข|solver|validator|timetable|schedul|constraint|lesson|periods?\b|Next\s*Class|ภาระ(?:งาน)?(?:การ)?สอน"
    r"|workload|ห้องว่าง|คาบว่าง|ผลตรวจ|ข้อเสนอ|proposal|preview|จัดใหม่|reschedul", re.I)
# scheduling words: enough on their own unless an off-topic marker is also present
_WEAK = re.compile(
    r"ครู|อาจารย์|นักเรียน|นักศึกษา|กลุ่ม|ชั้น|ห้อง|วิชา|สอน|เรียน|ปฏิบัติ|ทฤษฎี|ภาระ|ว่าง|ติดกัน|ต่อเนื่อง|ห้าม|ปิด|จัด|ย้าย"
    r"|พักเที่ยง|พักกลางวัน|เช้า|บ่าย|สัปดาห์|ระบบ|เว็บ|หน้าจอ|เมนู|ปุ่ม|ยืนยัน|อนุมัติ|ผลลัพธ์|ผลการ|ผลจัด|คะแนน|ตรวจ|วิเคราะห์|สรุป"
    r"|อธิบาย|ทำไม|เพราะอะไร|ลบ|ยกเลิก|เพิ่ม|ลด|ดีขึ้น|ปรับปรุง|ปรับ|improve|optimi[sz]|better|สมดุล|กระจาย|กระชับ|บล็อก|ใช้งาน|ขัดแย้ง|ชนกัน"
    r"|teacher|student|group|class|room|subject|practical|theory|lab|gap|free|busy|available|unavailable|consecutive"
    r"|lunch|morning|afternoon|week|analy[sz]|summar|explain|why|remove|delete|balance|spread|compact|conflict|clash"
    r"|score|result|validat|approve|confirm|apply|dashboard|page|button|menu", re.I)
_DAY = re.compile(r"จันทร์|อังคาร|พุธ|พฤหัส|ศุกร์|เสาร์|อาทิตย์|\b(?:mon|tue|wed|thu|fri|sat|sun)(?:day|nesday|sday|urday|s)?\b"
                  r"|\d{1,2}[:.]\d{2}", re.I)
_ID = re.compile(r"(?<![A-Za-z0-9])(?:DC|LC)\d+(?![A-Za-z0-9])", re.I)
# clear off-topic markers (general knowledge, chit-chat and other tasks)
_OFF = re.compile(
    r"สูตร(?:อาหาร|ขนม|เครื่องดื่ม)|ทำอาหาร|ทำกับข้าว|เมนูอาหาร|ร้านอาหาร|recipe|cook|อากาศ|ฝนตก|weather|forecast"
    r"|เขียน(?:โค้ด|โปรแกรม|code|สคริปต์)|โค้ด|python|javascript|java\b|c\+\+|html|css|sql|regex|write (?:a |some )?(?:code|program|script|function)"
    r"|แต่ง(?:กลอน|เพลง|นิทาน|เรื่อง|นิยาย|กาพย์|โคลง)|กลอน|บทกวี|นิทาน|เนื้อเพลง|poem|lyrics|song|story|novel|joke|มุก|เรื่องตลก|ขำ"
    r"|แปล(?:ภาษา|ให้|ว่า|เป็น)|translate|ข่าว|news|การเมือง|politic|เลือกตั้ง|election|นายก(?:รัฐมนตรี)?|president|ฟุตบอล|football|soccer|บอล"
    r"|ดูดวง|ดวงชะตา|horoscope|tarot|หวย|ลอตเตอรี่|lottery|หุ้น|stock|crypto|bitcoin|ราคาทอง|exchange rate|อัตราแลกเปลี่ยน"
    r"|ภาพยนตร์|หนัง(?:เรื่อง|ใหม่)|ซีรีส์|movie|film|netflix|เกม|game|ท่องเที่ยว|เที่ยว|travel|hotel|โรงแรม"
    r"|เมืองหลวง|capital of|ประวัติศาสตร์|history of|ใครคือ|who (?:is|was)|what is the meaning|ความหมายของชีวิต"
    r"|การบ้าน|homework|essay|เรียงความ|รายงานเรื่อง|สมการ|equation|แก้โจทย์|โจทย์|integral|derivative"
    r"|ยา(?:แก้|อะไร)|อาการป่วย|ป่วย|โรค|symptom|diet|ลดน้ำหนัก|ออกกำลัง|แฟน|ความรัก|dating|girlfriend|boyfriend"
    r"|chatgpt|openai|gemini|ai คืออะไร|what is ai", re.I)


@dataclass
class ScopeDecision:
    allowed: bool
    kind: str          # "on_topic" | "help" | "off_topic" | "injection"
    message: str | None = None


def _refuse(kind: str, th: bool) -> ScopeDecision:
    return ScopeDecision(False, kind, REFUSAL_TH if th else REFUSAL_EN)


def check_scope(text: str, entity_ids: set[str] | frozenset[str] = frozenset(),
                entity_names: set[str] | frozenset[str] = frozenset()) -> ScopeDecision:
    t = (text or "").strip()
    th = is_thai(t)
    if _INJECTION.search(t):
        return _refuse("injection", th)
    if _GREETING.match(t):
        return ScopeDecision(False, "help", HELP_TH if th else HELP_EN)
    tokens = set(re.findall(r"[A-Za-z0-9\-]+|[ก-ฮ]\d{5}", t))
    strong = bool(_STRONG.search(t) or _ID.search(t) or tokens & set(entity_ids)
                  or any(n and len(n) >= 2 and n in t for n in entity_names))
    weak = bool(_WEAK.search(t))
    if strong or (weak and _DAY.search(t)):
        return ScopeDecision(True, "on_topic")
    if _OFF.search(t):
        return _refuse("off_topic", th)
    if weak:
        return ScopeDecision(True, "on_topic")
    return _refuse("off_topic", th)
