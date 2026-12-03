"""น้องไทม์ AI for teacher / student accounts: answers ONLY from the asker's own part of the timetable.

Privacy is enforced here, on the server, not by a prompt:
* The data is cut down FIRST, with the same `personal_scope` the /timetable endpoint uses (student -> own group;
  teacher -> own lessons + the groups they teach / are homeroom teacher of). Nothing outside that cut is ever loaded
  into the answer, so there is nothing to leak.
* Any teacher or group named in the question (by ID or name) that is not inside the asker's scope is refused.
* Answers are built from templates over those facts. No external AI service is called for personal questions, so
  no personal data leaves the server and no AI tokens are spent.
* Read-only: personal accounts can never create proposals or change the timetable.
"""
from __future__ import annotations

import re
import time
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..auth import User
from ..proposals import current_run
from ..timetable import enrich, load_lookups
from .analysis import DAY_TH
from .pipeline import MAX_PROMPT, STAGE_ORDER, Stages, respond
from .howto import answer_howto, howto_suggestions
from .scope import _INJECTION, _OFF, check_scope

PROVIDER = "personal"
DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
BKK = timezone(timedelta(hours=7))

_DAY_WORDS = [("MON", r"จันทร์|\bmon(?:day)?\b"), ("TUE", r"อังคาร|\btue(?:s|sday)?\b"), ("WED", r"พุธ|\bwed(?:nesday)?\b"),
              ("THU", r"พฤหัส|\bthu(?:rs|rsday)?\b"), ("FRI", r"ศุกร์|\bfri(?:day)?\b"), ("SAT", r"เสาร์|\bsat(?:urday)?\b"),
              ("SUN", r"อาทิตย์(?!หน้า)|\bsun(?:day)?\b")]
_TODAY = re.compile(r"วันนี้|today", re.I)
_TOMORROW = re.compile(r"พรุ่งนี้|tomorrow", re.I)
_PERIOD = re.compile(r"คาบ(?:ที่)?\s*(\d{1,2})|period\s*(\d{1,2})", re.I)
_FREE = re.compile(r"ว่าง|free|gap", re.I)
_SUMMARY = re.compile(r"กี่คาบ|ทั้งหมด|สรุป|ภาพรวม|ทั้งสัปดาห์|สัปดาห์|how many|summary|total|week", re.I)
_SUBJECTS = re.compile(r"(?:มี|เรียน|สอน)?วิชา(?:อะไร|ไหน)|รายวิชา|subjects?\b", re.I)
# personal-timetable wording that check_scope alone may not recognise ("พรุ่งนี้มีอะไร")
_PERSONAL = re.compile(r"วันนี้|พรุ่งนี้|มะรืน|ของฉัน|ของผม|ของหนู|ของเรา|ของครู|ของดิฉัน|เข้าเรียน|เลิก|กี่โมง|today|tomorrow|my\b", re.I)

HELP = {
    "student": ("สวัสดีครับ น้องไทม์ AI ช่วยดูตารางเรียนของกลุ่มคุณได้ เช่น \"วันนี้เรียนอะไร\", \"พรุ่งนี้เรียนห้องไหน\", "
                "\"วันพุธมีคาบว่างไหม\", \"สัปดาห์นี้เรียนกี่คาบ\" หรือ \"มีวิชาอะไรบ้าง\" "
                "น้องไทม์ตอบได้เฉพาะตารางของคุณเอง ดูข้อมูลของคนอื่นไม่ได้"),
    "teacher": ("สวัสดีครับ น้องไทม์ AI ช่วยดูตารางสอนของคุณครูได้ เช่น \"วันนี้สอนอะไร\", \"พรุ่งนี้สอนห้องไหน\", "
                "\"วันพุธว่างคาบไหน\", \"สัปดาห์นี้สอนกี่คาบ\" หรือถามตารางของกลุ่มที่ครูสอน เช่น \"กลุ่ม G01 เรียนอะไรวันจันทร์\" "
                "น้องไทม์ตอบได้เฉพาะข้อมูลที่เกี่ยวกับคุณครูเอง ดูตารางของครูหรือกลุ่มอื่นไม่ได้"),
}
NOT_YOURS = "ขออภัยครับ น้องไทม์ AI ตอบได้เฉพาะข้อมูลตารางของคุณเอง ไม่สามารถดูข้อมูลของ{what}ได้"
OFF_TOPIC = ("ขออภัยครับ น้องไทม์ AI ตอบได้เฉพาะเรื่องตาราง{kind}ของคุณในระบบ Next Class เท่านั้น ลองถาม เช่น "
             "\"วันนี้{verb}อะไร\" หรือ \"วันพุธมีคาบว่างไหม\"")

SUGGESTIONS = {
    "student": ["วันนี้เรียนอะไร", "พรุ่งนี้เรียนห้องไหน", "วันพุธมีคาบว่างไหม", "สัปดาห์นี้เรียนกี่คาบ", "มีวิชาอะไรบ้าง"],
    "teacher": ["วันนี้สอนอะไร", "พรุ่งนี้สอนห้องไหน", "วันพุธว่างคาบไหน", "สัปดาห์นี้สอนกี่คาบ", "สอนวิชาอะไรบ้าง"],
}


def personal_suggestions(user: User) -> list[dict[str, Any]]:
    return [{"label": s, "mutates": False} for s in SUGGESTIONS.get(user.role, [])] + howto_suggestions(user.role)


def _days_in(text: str, available: list[str], now: datetime | None = None) -> list[str]:
    now = now or datetime.now(BKK)
    out: list[str] = []
    if _TODAY.search(text):
        out.append(DAYS[now.weekday()])
    if _TOMORROW.search(text):
        out.append(DAYS[(now.weekday() + 1) % 7])
    for code, pat in _DAY_WORDS:
        if re.search(pat, text, re.I) and code not in out:
            out.append(code)
    return out


def _teacher(name: str) -> str:
    return name if name.startswith(("ครู", "อ.", "อาจารย์", "Mr", "Ms", "Mrs", "Dr")) else f"ครู {name}"


def _line(e: dict[str, Any], teacher: bool, show_day: bool) -> str:
    who = f"กลุ่ม {e['class_name']}" if teacher else _teacher(e["teacher_name"])
    when = (f"วัน{DAY_TH.get(e['day'], e['day'])} " if show_day else "") + f"คาบ {e['period']}"
    if e.get("start_time"):
        when += f" ({e['start_time']}-{e['end_time']})"
    return f"• {when}: {e['subject_name']} · {who} · ห้อง {e['room_name']}"


def personal_chat(db: Session, user: User, text: str, conversation_id: str | None = None,
                  now: datetime | None = None) -> dict[str, Any]:
    from ..routers.phase4 import personal_scope  # same scope rule as the /timetable endpoint

    started = time.perf_counter()
    conv = conversation_id or uuid.uuid4().hex[:16]
    stages = Stages()
    text = (text or "").strip()
    teacher = user.role == "teacher"
    kind, verb = ("สอน", "สอน") if teacher else ("เรียน", "เรียน")

    def done(status: str, message: str, *, stage_fail: str | None = None, code: str | None = None,
             extra: dict[str, Any] | None = None) -> dict[str, Any]:
        if stage_fail:
            stages.fail(stage_fail, message)
            for s in STAGE_ORDER[STAGE_ORDER.index(stage_fail) + 1:]:
                stages.skip(s)
        return respond(db, user, conv, text or "(empty)", provider_name=PROVIDER, model=None, raw=None, status=status,
                       stages=stages, started=started, message=message,
                       error={"code": code, "message": message, "details": []} if code else None,
                       extra={"explanation_by": "template", **(extra or {})})

    if not text:
        return done("rejected", "กรุณาพิมพ์คำถาม", stage_fail="interpretation", code="empty_prompt")
    if len(text) > MAX_PROMPT:
        return done("rejected", f"คำถามยาวเกิน {MAX_PROMPT} ตัวอักษร", stage_fail="interpretation", code="prompt_too_long")

    # ---- 0. "how do I use the website?" -> prepared answer for this role (no data, no AI call)
    if not _INJECTION.search(text):
        howto = answer_howto(text, user.role)
        if howto:
            stages.ok("interpretation", "howto")
            return done("answered", howto, extra={"howto": True})

    run = current_run(db)
    lk = load_lookups(db)
    entries, scope = personal_scope(user, db, enrich(run, lk)) if run is not None else ([], None)
    # a teacher may ask about their own timetable and their groups' class timetables, never about another teacher
    in_scope_teachers = ({user.teacher_id} if user.teacher_id else set()) if teacher else {e["teacher_id"] for e in entries}
    in_scope_groups = {e["class_id"] for e in entries} | set((scope or {}).get("related_groups", []))
    if user.class_id:
        in_scope_groups.add(user.class_id)

    # ---- 1. scope guard (prompt injection, greetings, off-topic) — same rules as the staff Copilot
    names = {t.name: tid for tid, t in lk.teachers.items() if t.name} | {c.name: cid for cid, c in lk.classes.items() if c.name}
    decision = check_scope(text, in_scope_teachers | in_scope_groups, {n for n, i in names.items() if i in in_scope_teachers | in_scope_groups})
    if not decision.allowed:
        if decision.kind == "help":
            stages.ok("interpretation", "help")
            return done("clarify", HELP.get(user.role, HELP["student"]))
        if decision.kind == "injection" or not (_PERSONAL.search(text) and not _OFF.search(text)):
            return done("out_of_scope", OFF_TOPIC.format(kind=kind, verb=verb), stage_fail="interpretation",
                        code="injection" if decision.kind == "injection" else "off_topic")
    stages.ok("interpretation", "personal")

    # ---- 2. permission: every person / group named must be inside the asker's own scope
    tokens = {t.upper() for t in re.findall(r"[A-Za-z0-9\-]+", text)}
    for tid, t in lk.teachers.items():
        if (tid.upper() in tokens or (t.name and len(t.name) >= 2 and t.name in text)) and tid not in in_scope_teachers:
            return done("rejected", NOT_YOURS.format(what="ครูท่านอื่น"), stage_fail="permission", code="not_own_data")
    for cid, c in lk.classes.items():
        if (cid.upper() in tokens or (c.name and len(c.name) >= 2 and c.name in text)) and cid not in in_scope_groups:
            return done("rejected", NOT_YOURS.format(what="กลุ่มเรียนอื่น"), stage_fail="permission", code="not_own_data")
    stages.ok("permission", f"{user.role}: own data only")

    if run is None or scope is None or not scope.get("found"):
        msg = ("ยังไม่มีตารางปัจจุบัน รอให้ผู้ดูแลระบบจัดตารางก่อนนะครับ" if run is None
               else "บัญชีนี้ยังไม่ได้ผูกกับรหัสครูหรือกลุ่มเรียน กรุณาติดต่อผู้ดูแลระบบ")
        return done("no_schedule", msg)

    # ---- 3. pick the rows the question is about (all from the already-scoped list)
    rows = entries
    named_group = next((cid for cid, c in lk.classes.items()
                        if cid in in_scope_groups and (cid.upper() in tokens or (c.name and len(c.name) >= 2 and c.name in text))), None)
    if teacher:
        rows = [e for e in entries if e["class_id"] == named_group] if named_group else [e for e in entries if e["teacher_id"] == user.teacher_id]
    named_teacher = next((tid for tid, t in lk.teachers.items() if tid in in_scope_teachers and tid != user.teacher_id
                          and (tid.upper() in tokens or (t.name and len(t.name) >= 2 and t.name in text))), None)
    if named_teacher:
        rows = [e for e in (rows if (named_group or not teacher) else entries) if e["teacher_id"] == named_teacher]
    subj = next((s for s in {(e["subject_id"], e["subject_name"]) for e in rows}
                 if s[0].upper() in tokens or (s[1] and len(s[1]) >= 2 and s[1] in text)), None)
    if subj:
        rows = [e for e in rows if e["subject_id"] == subj[0]]
    days = _days_in(text, lk.days, now)
    periods = {int(a or b) for a, b in _PERIOD.findall(text)}
    sel = [e for e in rows if (not days or e["day"] in days) and (not periods or e["period"] in periods)]
    who = f"กลุ่ม {lk.classes[named_group].name} " if named_group else ("คุณครู" if teacher else "กลุ่มของคุณ")
    if named_teacher:
        who = who.rstrip() + f" (เฉพาะคาบของ{_teacher(lk.teachers[named_teacher].name or named_teacher)}) "
    act = "เรียน" if (not teacher or named_group) else "สอน"
    if teacher and named_teacher and not named_group:
        who = _teacher(lk.teachers[named_teacher].name or named_teacher) + " (เฉพาะกลุ่มที่คุณครูสอน) "
    day_txt = ", ".join("วัน" + DAY_TH.get(d, d) for d in days)
    facts: dict[str, Any] = {"scope": {"role": user.role, "id": scope.get("id")}, "days": days, "periods": sorted(periods),
                             "rows": [{k: e[k] for k in ("day", "period", "subject_id", "class_id", "teacher_id", "room_id")} for e in sel]}

    if _FREE.search(text):
        class_slots = lk.class_slots() or lk.slots
        busy = {(e["day"], e["period"]) for e in rows}
        target = days or sorted({s.day for s in class_slots}, key=DAYS.index)
        lines = []
        for d in target:
            free = sorted({s.period for s in class_slots if s.day == d and (d, s.period) not in busy})
            lines.append(f"• วัน{DAY_TH.get(d, d)}: " + (", ".join(f"คาบ {p}" for p in free) if free else "ไม่มีคาบว่าง"))
        facts["free"] = lines
        return done("answered", f"คาบว่างของ{who}:\n" + "\n".join(lines), extra={"analysis": facts})

    if _SUBJECTS.search(text) and not days:
        cnt = Counter((e["subject_id"], e["subject_name"]) for e in rows)
        teachers_by = defaultdict(set)
        for e in rows:
            teachers_by[e["subject_id"]].add(e["class_name"] if act == "สอน" else _teacher(e["teacher_name"]))
        lines = [f"• {n} ({sid}) {c} คาบ/สัปดาห์ · " + ("กลุ่ม " if act == "สอน" else "") + ", ".join(sorted(teachers_by[sid]))
                 for (sid, n), c in sorted(cnt.items(), key=lambda x: -x[1])]
        return done("answered", f"วิชาที่{who}{act} ({len(cnt)} วิชา):\n" + "\n".join(lines or ["• ไม่มี"]), extra={"analysis": facts})

    if (_SUMMARY.search(text) and not days and not periods) or (not days and not periods and not subj):
        per_day = Counter(e["day"] for e in rows)
        lines = [f"• วัน{DAY_TH.get(d, d)}: {per_day[d]} คาบ" for d in sorted(per_day, key=DAYS.index)]
        head = f"สัปดาห์นี้{who}{act}ทั้งหมด {len(rows)} คาบ" + (f" (วิชา {subj[1]})" if subj else "")
        tip = "\nถามต่อได้ เช่น \"วันจันทร์" + act + "อะไร\" หรือ \"วันพุธมีคาบว่างไหม\""
        return done("answered", head + "\n" + "\n".join(lines) + tip, extra={"analysis": facts})

    if not sel:
        where = day_txt or "ช่วงที่ถาม"
        p_txt = (" คาบ " + ", ".join(map(str, sorted(periods)))) if periods else ""
        return done("answered", f"{where}{p_txt} {who}ไม่มีคาบ{act}" + (f"วิชา {subj[1]}" if subj else "") + " ครับ",
                    extra={"analysis": facts})
    show_day = len({e["day"] for e in sel}) > 1
    head = f"{day_txt or 'ตาราง'}{who}{act} {len(sel)} คาบ" + (f" (วิชา {subj[1]})" if subj else "") + ":"
    return done("answered", head + "\n" + "\n".join(_line(e, teacher and not named_group, show_day) for e in sel),
                extra={"analysis": facts})
