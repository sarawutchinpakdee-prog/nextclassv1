"""Infeasibility diagnosis.

Two kinds of findings, never mixed up:
  certainty = "certain"  a counting argument that alone rules out any timetable
                         (e.g. a group needs 40 periods but only 34 exist)
  certainty = "hint"     a risk signal (tight capacity, heavy restrictions);
                         it does NOT prove the cause
The solver's own proof (a conflicting set of rules returned by CP-SAT
assumptions) is reported separately as "proven_by_solver".
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from .problem import FLEX_ROOM_TYPES, Problem

STATUS_EXPLANATION = {
    "OPTIMAL": "พบตารางและ Solver พิสูจน์แล้วว่าเป็นคำตอบที่ดีที่สุดตาม Objective ที่ตั้งไว้",
    "FEASIBLE": "พบตารางที่ใช้ได้ แต่ Solver ยังไม่ได้พิสูจน์ว่าเป็นคำตอบที่ดีที่สุดภายในเวลาที่กำหนด (อาจมีตารางที่คะแนนดีกว่า)",
    "INFEASIBLE": "Solver พิสูจน์แล้ว (proof) ว่าไม่มีตารางใดที่ผ่าน Hard Constraints ทั้งหมดได้กับข้อมูลชุดนี้",
    "UNKNOWN": "Solver ยังหาคำตอบไม่ได้ภายในเวลาที่กำหนด และยังไม่ได้พิสูจน์ว่าไม่มีคำตอบ — ไม่ได้แปลว่าจัดไม่ได้ ลองเพิ่มเวลา",
    "MODEL_INVALID": "โมเดลที่สร้างจากข้อมูลไม่ถูกต้อง (ปัญหาฝั่งข้อมูลหรือการสร้างโมเดล) Solver จึงไม่ได้เริ่มค้นหา",
}

CATEGORY_TH = {
    "demand_exceeds_slots": "จำนวนคาบมากกว่าช่วงเวลาที่จัดได้",
    "teacher_overloaded": "ครูมีภาระสอนเกินเวลาที่พร้อม",
    "rooms_insufficient": "ห้องไม่เพียงพอ",
    "no_teacher": "ไม่มีครูที่สอนวิชานั้นได้",
    "subject_overconstrained": "วิชามีข้อจำกัดมากเกินไป",
    "group_time_limited": "กลุ่มเรียนมีช่วงเวลาจำกัด",
    "conflicting_rules": "เงื่อนไขขัดแย้งกัน",
    "data": "ข้อมูลไม่สมบูรณ์",
}


def _f(category: str, certainty: str, message: str, **entities: Any) -> dict[str, Any]:
    return {"category": category, "category_th": CATEGORY_TH[category], "certainty": certainty,
            "message": message, "entities": entities}


def joint_findings(p: Problem) -> list[dict[str, Any]]:
    """Certain problems of joint lessons (เรียนรวม): no room holds everyone, or the groups/teacher share too few free periods."""
    out: list[dict[str, Any]] = []
    slot_ids = {s.id for s in p.slots}
    for key, members in p.joint_sets().items():
        lead = members[0]
        names = " + ".join(p.groups[m.group_id].name for m in members if m.group_id in p.groups)
        label = f"เรียนรวม {lead.subject_id} ({names})"
        if not p.eligible_rooms(lead):
            biggest = max((r.capacity for r in p.rooms.values() if p.room_type_ok(lead, r)), default=0)
            out.append(_f("rooms_insufficient", "certain",
                          f"{label}: นักเรียนรวม {p.students_of(lead)} คน แต่ห้องที่ใช้ได้จุมากสุด {biggest} คน — ไม่มีห้องรองรับ",
                          assignment=lead.id, students=p.students_of(lead), biggest_room=biggest))
        av = set(slot_ids)
        av &= set().union(*(slot_ids - set(p.blocked("teacher", t)) for t in lead.teacher_options))
        av &= slot_ids - set(p.blocked("subject", lead.subject_id))
        for m in members:
            av &= slot_ids - set(p.blocked("class", m.group_id))
        if lead.periods > len(av):
            out.append(_f("subject_overconstrained", "certain",
                          f"{label}: ต้องการ {lead.periods} คาบ แต่ช่วงที่ครูและทุกกลุ่มว่างตรงกันมีเพียง {len(av)} คาบ",
                          assignment=lead.id, required=lead.periods, available=len(av)))
    return out


def precheck(p: Problem) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    slot_ids = {s.id for s in p.slots}
    n = len(slot_ids)
    if not p.slots:
        out.append(_f("demand_exceeds_slots", "certain", "ไม่มีคาบเรียน (slot_type=class) ให้จัดเลย"))
        return out
    for i in p.data_issues:
        out.append(_f("data", "hint", i["message"], rule=i.get("rule")))

    def avail(target_type: str, tid: str) -> set[str]:
        return slot_ids - set(p.blocked(target_type, tid))

    # groups
    for g, al in p.by_group().items():
        need = sum(a.periods for a in al)
        av = avail("class", g)
        grp = p.groups.get(g)
        name = grp.name if grp else g
        if need > len(av):
            out.append(_f("demand_exceeds_slots" if len(av) == n else "group_time_limited", "certain",
                          f"{name} ต้องเรียน {need} คาบ แต่มีคาบที่เรียนได้เพียง {len(av)} คาบ", group=g, required=need, available=len(av)))
        elif len(av) < n and need > 0.95 * len(av):
            out.append(_f("group_time_limited", "hint", f"{name} ใช้ {need}/{len(av)} คาบที่ว่าง (แน่นมาก)",
                          group=g, required=need, available=len(av)))
    # teachers
    for t, al in p.by_teacher().items():
        teacher = p.teachers.get(t)
        if teacher is None:
            out.append(_f("no_teacher", "certain", f"การมอบหมาย {', '.join(a.id for a in al)} อ้างถึงครู {t} ที่ไม่มีในระบบ", teacher=t))
            continue
        need = sum(a.periods for a in al)
        av = avail("teacher", t)
        if need > teacher.max_per_week:
            out.append(_f("teacher_overloaded", "certain", f"{teacher.name} ต้องสอน {need} คาบ เกินภาระสูงสุด {teacher.max_per_week} คาบ",
                          teacher=t, required=need, max=teacher.max_per_week))
        if need > len(av):
            out.append(_f("teacher_overloaded", "certain", f"{teacher.name} ต้องสอน {need} คาบ แต่ว่างเพียง {len(av)} คาบ",
                          teacher=t, required=need, available=len(av)))
        elif need > 0.9 * len(av):
            out.append(_f("teacher_overloaded", "hint", f"{teacher.name} สอน {need}/{len(av)} คาบที่ว่าง (แน่นมาก)",
                          teacher=t, required=need, available=len(av)))
    # rooms per assignment and per type
    demand_type: Counter[str] = Counter()
    for a in p.assignments:
        subj = p.subjects.get(a.subject_id)
        if subj is None or a.group_id not in p.groups:
            out.append(_f("data", "certain", f"{a.id} อ้างถึงวิชา/กลุ่มที่ไม่มีในระบบ", assignment=a.id))
            continue
        rooms = p.eligible_rooms(a)
        if not rooms:
            out.append(_f("rooms_insufficient", "certain",
                          f"ไม่มีห้องที่รองรับ {a.subject_id} ของ {p.groups[a.group_id].name} "
                          f"(ต้องการประเภท {subj.room_type} และจุได้ ≥ {p.students_of(a)} คน)",
                          assignment=a.id, subject=a.subject_id, group=a.group_id, room_type=subj.room_type))
        demand_type[subj.room_type] += a.periods
        # combined availability of teacher, group, subject
        av_t = set().union(*(avail("teacher", t) for t in a.teacher_options))   # flexible: any candidate free
        av = av_t & avail("class", a.group_id) & avail("subject", a.subject_id)
        if a.periods > len(av):
            out.append(_f("subject_overconstrained", "certain",
                          f"{a.id} ({a.subject_id}) ต้องการ {a.periods} คาบ แต่ช่วงที่ครู กลุ่ม และวิชาว่างตรงกันมีเพียง {len(av)} คาบ",
                          assignment=a.id, required=a.periods, available=len(av)))
    room_types = Counter(r.type for r in p.rooms.values())
    for rt, need in demand_type.items():
        if rt == "general":
            pool = [r for r in p.rooms.values() if r.type == "general" or (p.allow_general_in_special_rooms and r.type in FLEX_ROOM_TYPES)]
        else:
            pool = [r for r in p.rooms.values() if r.type == rt]
        cap = sum(len(slot_ids - set(p.blocked("room", r.id))) for r in pool)
        if need > cap:
            out.append(_f("rooms_insufficient", "certain", f"วิชาที่ใช้ห้อง '{rt}' ต้องใช้ {need} คาบ แต่ห้องที่ใช้ได้รองรับรวม {cap} คาบ",
                          room_type=rt, required=need, capacity=cap))
        elif cap and need > 0.9 * cap:
            out.append(_f("rooms_insufficient", "hint", f"ห้อง '{rt}' ถูกใช้ {need}/{cap} คาบ (แน่นมาก) อาจชนกันกับคาบที่ครูและกลุ่มว่าง",
                          room_type=rt, required=need, capacity=cap))
    out.extend(joint_findings(p))
    # hard rule interactions
    fixed: dict[tuple[str, str], list[str]] = defaultdict(list)
    for r in p.hard_rules("fixed_slot"):
        for sid in r.slots:
            fixed[(r.target_id, sid)].append(r.id)
        if r.target_type == "class" and r.value and not any(a.group_id == r.target_id and a.subject_id == r.value for a in p.assignments):
            out.append(_f("conflicting_rules", "certain", f"{r.id} กำหนดให้ {r.target_id} เรียน {r.value} แต่ไม่มีการมอบหมายวิชานี้", rule=r.id))
        if not r.slots:
            out.append(_f("conflicting_rules", "certain", f"{r.id} (fixed_slot) ไม่ตรงกับคาบเรียนใด", rule=r.id))
        for sid in r.slots:
            if sid in p.blocked(r.target_type, r.target_id):
                out.append(_f("conflicting_rules", "certain", f"{r.id} บังคับคาบ {sid} แต่ {r.target_id} ไม่พร้อมในคาบนั้น ({p.blocked(r.target_type, r.target_id)[sid]})",
                              rule=r.id, slot=sid))
            if r.target_type == "class" and r.value:
                for a in p.assignments:
                    if a.group_id == r.target_id and a.subject_id == r.value and not a.flexible and sid in p.blocked("teacher", a.teacher_id):
                        out.append(_f("conflicting_rules", "certain",
                                      f"{r.id} บังคับคาบ {sid} แต่ครู {a.teacher_id} ไม่พร้อม ({p.blocked('teacher', a.teacher_id)[sid]})",
                                      rule=r.id, slot=sid, teacher=a.teacher_id))
    for (tid, sid), ids in fixed.items():
        if len(ids) > 1:
            out.append(_f("conflicting_rules", "hint", f"{', '.join(ids)} บังคับ {tid} ในคาบ {sid} ซ้ำกัน", rules=ids, slot=sid))
    for r in p.hard_rules("max_periods_per_day"):
        if r.value and str(r.value).isdigit():
            need = sum(a.periods for a in p.assignments_of_target(r.target_type, r.target_id))
            if need > int(r.value) * len(p.days):
                out.append(_f("conflicting_rules", "certain",
                              f"{r.id}: {r.target_id} ต้องมี {need} คาบ แต่จำกัด {r.value} คาบ/วัน × {len(p.days)} วัน = {int(r.value) * len(p.days)}",
                              rule=r.id, required=need))
    for r in p.hard_rules("no_consecutive"):
        for a in p.assignments_of_target(r.target_type, r.target_id):
            cap = sum((len(p.day_slots(d)) + 1) // 2 for d in p.days)
            if a.periods > cap:
                out.append(_f("subject_overconstrained", "certain", f"{r.id}: {a.id} ต้องการ {a.periods} คาบที่ไม่ติดกัน แต่จัดได้สูงสุด {cap}",
                              rule=r.id, assignment=a.id))
    subjects_used = {a.subject_id for a in p.assignments}
    for s in p.subjects.values():
        if s.id not in subjects_used:
            out.append(_f("no_teacher", "hint", f"วิชา {s.id} ({s.name}) ยังไม่มีครู/กลุ่มที่ได้รับมอบหมาย จึงไม่ถูกจัดในตาราง", subject=s.id))
    return out


def summarize(status: str, precheck_findings: list[dict], conflict_core: list[dict], message: str) -> dict[str, Any]:
    certain = [f for f in precheck_findings if f["certainty"] == "certain"]
    hints = [f for f in precheck_findings if f["certainty"] == "hint"]
    proven = [{**c, "certainty": "proven_by_solver",
               "message": f"{c['constraint_id']} {c.get('rule') or ''} — {c['kind']} ({c['target']}) {c.get('detail') or ''}".strip()}
              for c in conflict_core if c.get("kind") != "timeout"]
    notes = []
    if status == "INFEASIBLE":
        if proven:
            notes.append("CP-SAT พิสูจน์ว่าเงื่อนไขในรายการ 'proven_conflicts' เมื่อใช้ร่วมกับข้อกำหนดหลัก "
                         "(คาบครบ, ไม่ชนกัน, ห้องตรงประเภท) ทำให้ไม่มีคำตอบ การผ่อนเงื่อนไขข้อใดข้อหนึ่งในชุดนี้อาจแก้ได้")
        elif not certain:
            notes.append("ไม่มีเงื่อนไขจาก constraints.csv ที่เป็นต้นเหตุ ข้อกำหนดหลัก (จำนวนคาบ ครู ห้อง และคาบเวลา) "
                         "ขัดกันเอง ดู diagnostic hints เพื่อหาจุดที่แน่นที่สุด")
    if status == "UNKNOWN":
        notes.append("ยังไม่มีข้อสรุปเรื่องสาเหตุ รายการด้านล่างเป็นเพียง diagnostic hints")
    if any(c.get("kind") == "timeout" for c in conflict_core):
        notes.append("การหาชุดเงื่อนไขที่ขัดแย้งใช้เวลาเกินกำหนด (SOLVER_DIAGNOSIS_TIME_LIMIT_SECONDS)")
    return {
        "status": status,
        "status_explanation": STATUS_EXPLANATION.get(status, ""),
        "solver_message": message,
        "certain_causes": certain,
        "proven_conflicts": proven,
        "hints": hints,
        "notes": notes,
    }
