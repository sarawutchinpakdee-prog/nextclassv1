"""AI command pipeline.

  User input -> AI interpretation -> structured command -> schema validation -> entity validation
  -> permission -> constraint validation -> impact analysis -> [draft proposal]
  (solver, independent validator, preview, admin confirmation, apply and audit continue in proposals.py)

The AI never touches the database, the solver or the schedule. Whatever it returns is parsed by Pydantic and
then checked against the real dataset and the constraint registry before anything is stored.
"""
from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models
from ..auth import User
from ..engine import SolverConfig
from ..engine.constraints import REGISTRY, ConstraintError, ConstraintInstance, compile_instance
from ..engine.problem import build_problem
from ..proposals import audit, create_draft, current_run, proposal_dict, run_entries
from ..scheduling import active_constraints, build, load_records, make_config
from . import analysis
from .files import FileError, read_attachment
from .howto import answer_howto
from .scope import _INJECTION, REFUSAL_EN, REFUSAL_TH, check_scope
from .providers import Provider, ProviderError, RuleBasedProvider, anonymise, get_provider, is_thai
from .schemas import MUTATING_INTENTS, OBJECTIVES, CommandError, parse_command

log = logging.getLogger("next_class.copilot")
MAX_PROMPT = 1000

OBJECTIVE_TH = {
    "minimize_student_gaps": "ลดคาบว่างของนักเรียน", "minimize_teacher_gaps": "ลดคาบว่างของครู",
    "balance_teacher_load": "กระจายภาระงานครูให้สมดุล", "minimize_room_changes": "ลดการเปลี่ยนห้องระหว่างคาบติดกัน",
    "compact_school_day": "ทำให้วันเรียนกระชับขึ้น", "spread_lessons_evenly": "กระจายคาบเรียนให้สม่ำเสมอทั้งสัปดาห์",
    "group_practical_blocks": "จัดวิชาปฏิบัติเป็นบล็อกต่อเนื่อง"}
TYPE_LABEL = {"teacher_unavailable": "Teacher Availability", "group_unavailable": "Group Availability",
              "room_unavailable": "Room Availability", "subject_time_restriction": "Subject Time Restriction",
              "room_restriction": "Room Restriction", "teacher_assignment_restriction": "Teacher Assignment",
              "practical_consecutive": "Practical Consecutive Period", "theory_before_practical": "Theory Before Practical",
              "max_practical_per_day": "Maximum Practical Per Day", "allowed_day_restriction": "Allowed Day Restriction",
              "allowed_period_restriction": "Allowed Period Restriction"}


def build_context(db: Session) -> dict[str, Any]:
    r = load_records(db)
    p = build_problem(r)
    return {"teachers": [t["teacher_id"] for t in r["teachers"]], "groups": [c["class_id"] for c in r["classes"]],
            "rooms": [x["room_id"] for x in r["rooms"]],
            "room_types": {x["room_id"]: x["room_type"] for x in r["rooms"]},
            "subjects": [{"id": s["subject_id"], "practical": p.subjects[s["subject_id"]].practical} for s in r["subjects"]],
            "days": p.days, "periods": sorted({s.period for s in p.slots}),
            "active_constraints": [{"id": c["id"], "type": c["type"]} for c in active_constraints(db)],
            "constraint_types": [t.meta() for t in REGISTRY.values()]}


def entity_names(db: Session) -> dict[str, str]:
    """Real name -> ID for every teacher, group, room and subject (used to anonymise text sent to an external AI)."""
    r = load_records(db)
    out: dict[str, str] = {}
    for key, idf in (("subjects", "subject_id"), ("rooms", "room_id"), ("classes", "class_id"), ("teachers", "teacher_id")):
        for x in r.get(key, []):
            if x.get("name"):
                out[str(x["name"]).strip()] = str(x[idf])
    return out


class Stages:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []

    def ok(self, stage: str, detail: Any = None) -> None:
        self.items.append({"stage": stage, "status": "ok", "detail": detail})

    def fail(self, stage: str, detail: Any = None) -> None:
        self.items.append({"stage": stage, "status": "failed", "detail": detail})

    def skip(self, stage: str, detail: Any = None) -> None:
        self.items.append({"stage": stage, "status": "skipped", "detail": detail})


STAGE_ORDER = ["interpretation", "schema", "entity", "permission", "constraint", "impact", "preview"]


def _interp_add(cmd, spec, params) -> dict[str, Any]:
    items = [{"label": "ประเภท", "value": TYPE_LABEL.get(cmd.constraint_type, spec.name)},
             {"label": "ความหมาย", "value": spec.describe(params)},
             {"label": "ระดับ", "value": "Hard (ต้องผ่านเสมอ)" if cmd.hard else f"Soft (น้ำหนัก {cmd.weight})"}]
    for k, v in params.model_dump(exclude_none=True).items():
        items.append({"label": k, "value": ", ".join(map(str, v)) if isinstance(v, list) else str(v)})
    return {"title": "เพิ่มเงื่อนไข", "items": items}


def respond(db: Session, user: User, conv: str, prompt: str, *, provider_name: str, model: str | None, raw: str | None,
            status: str, stages: Stages, started: float, message: str, command: dict | None = None, intent: str | None = None,
            extra: dict[str, Any] | None = None, error: dict | None = None, proposal_id: int | None = None) -> dict[str, Any]:
    resp: dict[str, Any] = {"conversation_id": conv, "status": status, "message": message, "intent": intent, "command": command,
                            "provider": {"name": provider_name, "model": model}, "stages": stages.items, "error": error,
                            **(extra or {})}
    row = models.AIInteraction(conversation_id=conv, user=user.name, role=user.role, prompt=prompt[:MAX_PROMPT], provider=provider_name,
                               model=model, raw_response=(raw or "")[:4000] or None, intent=intent, command=command,
                               status=status, stages=stages.items,
                               response=jsonable_encoder({k: v for k, v in resp.items() if k not in ("stages",)}),
                               proposal_id=proposal_id, latency_ms=int((time.perf_counter() - started) * 1000))
    db.add(row)
    db.flush()
    resp["interaction_id"] = row.id
    audit(db, user, "ai.command", entity_type="ai_interaction", entity_id=row.id, ai_interaction_id=row.id, proposal_id=proposal_id,
          outcome="ok" if status in ("answered", "proposal_draft", "clarify") else status,
          details={"prompt": prompt[:300], "provider": provider_name, "intent": intent, "command": command,
                   "error": error, "stages": [f"{s['stage']}:{s['status']}" for s in stages.items]}, commit=False)
    db.commit()
    return resp


def process_message(db: Session, user: User, text: str, conversation_id: str | None = None,
                    provider: Provider | None = None) -> dict[str, Any]:
    started = time.perf_counter()
    conv = conversation_id or uuid.uuid4().hex[:16]
    stages = Stages()
    text = (text or "").strip()
    th = is_thai(text)
    if not text:
        stages.fail("interpretation", "ข้อความว่าง")
        return respond(db, user, conv, "(empty)", provider_name="none", model=None, raw=None, status="rejected", stages=stages,
                       started=started, message="กรุณาพิมพ์คำสั่ง", error={"code": "empty_prompt", "message": "ข้อความว่าง", "details": []})
    if len(text) > MAX_PROMPT:
        stages.fail("interpretation", "ข้อความยาวเกินกำหนด")
        return respond(db, user, conv, text, provider_name="none", model=None, raw=None, status="rejected", stages=stages,
                       started=started, message=f"คำสั่งยาวเกิน {MAX_PROMPT} ตัวอักษร",
                       error={"code": "prompt_too_long", "message": "ข้อความยาวเกิน", "details": []})
    # ---- 0a. "how do I use the website?" -> prepared answer for this role (no AI call)
    howto = None if _INJECTION.search(text) else answer_howto(text, user.role)
    if howto:
        stages.ok("interpretation", "howto")
        for s in STAGE_ORDER[1:]:
            stages.skip(s)
        return respond(db, user, conv, text, provider_name="howto", model=None, raw=None, status="answered", stages=stages,
                       started=started, message=howto, extra={"explanation_by": "template", "howto": True})
    ctx = build_context(db)
    # ---- 0. scope guard: off-topic / role-change messages never reach an AI provider (saves the token budget)
    ids = {*ctx["teachers"], *ctx["groups"], *ctx["rooms"], *(s["id"] for s in ctx["subjects"])}
    scope = check_scope(text, ids, set(entity_names(db)))
    if not scope.allowed:
        stages.fail("interpretation", f"scope_guard: {scope.kind}") if scope.kind != "help" else stages.ok("interpretation", "scope_guard: help")
        for s in STAGE_ORDER[1:]:
            stages.skip(s, "นอกขอบเขต" if scope.kind != "help" else None)
        return respond(db, user, conv, text, provider_name="scope_guard", model=None, raw=None,
                       status="clarify" if scope.kind == "help" else "out_of_scope", stages=stages, started=started,
                       message=scope.message, intent=None,
                       error=None if scope.kind == "help" else {"code": scope.kind, "message": scope.message, "details": []})
    history = [r for r in db.scalars(select(models.AIInteraction.prompt).where(models.AIInteraction.conversation_id == conv,
                                                                              models.AIInteraction.user == user.name)
                                     .order_by(models.AIInteraction.id.desc()).limit(3)).all()][::-1]
    # ---- 1. AI interpretation (raw, untrusted text)
    note = None
    try:
        prov = provider or get_provider()
    except ProviderError as exc:
        prov, note = RuleBasedProvider(), exc.message
    raw: str | None = None
    try:
        if prov.name == "rule_based":
            raw = prov.interpret(text, ctx, history)
        else:  # external service: send IDs only, never real names
            names = entity_names(db)
            raw = prov.interpret(anonymise(text, names), ctx, anonymise(history, names))
    except ProviderError as exc:
        if prov.name == "rule_based":
            stages.fail("interpretation", exc.message)
            return respond(db, user, conv, text, provider_name=prov.name, model=prov.model, raw=None, status="error", stages=stages,
                           started=started, message=exc.message, error={"code": exc.code, "message": exc.message, "details": []})
        note = f"{exc.message} — ใช้ตัวแปลคำสั่งแบบกฎ (rule-based) แทนชั่วคราว"
        stages.fail("interpretation", f"{prov.name}: {exc.message}")
        prov = RuleBasedProvider()
        raw = prov.interpret(text, ctx, history)
    stages.ok("interpretation", {"provider": prov.name, "note": note})
    pname, pmodel = prov.name, prov.model

    def reject(stage: str, code: str, msg: str, details: list[str] | None = None, cmd: dict | None = None,
               intent: str | None = None, extra: dict | None = None) -> dict[str, Any]:
        stages.fail(stage, msg)
        for s in STAGE_ORDER[STAGE_ORDER.index(stage) + 1:]:
            stages.skip(s)
        return respond(db, user, conv, text, provider_name=pname, model=pmodel, raw=raw, status="rejected", stages=stages,
                       started=started, message=msg + (" — " + "; ".join(details[:3]) if details else ""), command=cmd, intent=intent,
                       error={"code": code, "message": msg, "details": details or []}, extra={"provider_note": note, **(extra or {})})

    # ---- 2. schema validation
    try:
        cmd = parse_command(raw)
    except CommandError as exc:
        return reject("schema", exc.code, exc.message, exc.details)
    stages.ok("schema", cmd.intent)
    command = cmd.model_dump()
    intent = cmd.intent
    if intent == "out_of_scope":
        for s in STAGE_ORDER[2:]:
            stages.skip(s, "นอกขอบเขต")
        msg = REFUSAL_TH if th else REFUSAL_EN  # fixed text: never relay free-form AI prose for a refusal
        return respond(db, user, conv, text, provider_name=pname, model=pmodel, raw=raw, status="out_of_scope", stages=stages,
                       started=started, message=msg, command=command, intent=intent,
                       error={"code": "off_topic", "message": msg, "details": []}, extra={"provider_note": note})
    if intent == "clarify":
        for s in STAGE_ORDER[2:]:
            stages.skip(s)
        return respond(db, user, conv, text, provider_name=pname, model=pmodel, raw=raw, status="clarify", stages=stages, started=started,
                       message=cmd.question, command=command, intent=intent, extra={"provider_note": note})

    # ---- 3. entity validation (constraint type, parameters, every referenced ID/day/period against the dataset)
    p0 = build(db, SolverConfig())
    compiled = None
    if intent == "add_constraint":
        inst = ConstraintInstance(id="PREVIEW", type=cmd.constraint_type, params=cmd.parameters, hard=cmd.hard, weight=cmd.weight,
                                  source="ai", label=None)
        try:
            compiled = compile_instance(inst, p0)
        except ConstraintError as exc:
            return reject("entity", exc.code, exc.message, exc.details, command, intent)
        stages.ok("entity", "Teacher/Group/Room/Subject/Day/Period ตรวจกับ Dataset แล้ว")
    elif intent == "remove_constraint":
        if cmd.constraint_id not in {c["id"] for c in active_constraints(db)}:
            return reject("entity", "unknown_constraint", f"ไม่พบเงื่อนไข {cmd.constraint_id} ในระบบ",
                          ["เงื่อนไขที่ใช้อยู่: " + (", ".join(c["id"] for c in active_constraints(db)) or "(ไม่มี)")], command, intent)
        stages.ok("entity", f"พบเงื่อนไข {cmd.constraint_id}")
    elif intent in ("analyze_schedule", "explain_schedule"):
        errs = _entity_params(cmd.parameters, p0)
        if errs:
            return reject("entity", "invalid_entity", "อ้างถึงข้อมูลที่ไม่มีใน Dataset", errs, command, intent)
        stages.ok("entity", "ตรวจพารามิเตอร์แล้ว")
    else:
        errs = _entity_params(cmd.parameters, p0)
        if errs:
            return reject("entity", "invalid_entity", "อ้างถึงข้อมูลที่ไม่มีใน Dataset", errs, command, intent)
        stages.ok("entity", "ตรวจพารามิเตอร์แล้ว")

    # ---- 4. permission (checked here at the backend, independent of the UI)
    if intent in MUTATING_INTENTS and not user.is_admin:
        return reject("permission", "permission_denied",
                      "Viewer ไม่มีสิทธิ์เพิ่มเงื่อนไขหรือสั่งจัดตารางใหม่ (ขอให้ Admin ดำเนินการ)", cmd=command, intent=intent)
    stages.ok("permission", f"role={user.role}")

    # ---- read-only branches
    if intent in ("analyze_schedule", "explain_schedule"):
        for s in ("constraint", "impact", "preview"):
            stages.skip(s, "คำสั่งอ่านอย่างเดียว")
        return _answer(db, user, conv, text, cmd, command, intent, prov, raw, stages, started, th, note)

    # ---- 5. constraint validation + 6. impact analysis (no solver yet) -> draft proposal
    config_overrides: dict[str, Any] = {}
    add: list[dict[str, Any]] = []
    remove: list[str] = []
    if intent == "add_constraint":
        add = [{"type": cmd.constraint_type, "params": compiled.params.model_dump(exclude_none=True), "hard": cmd.hard,
                "weight": cmd.weight, "source": "ai"}]
        summary = compiled.describe()
        interp = _interp_add(cmd, compiled.spec, compiled.params)
    elif intent == "remove_constraint":
        remove = [cmd.constraint_id]
        summary = f"ลบเงื่อนไข {cmd.constraint_id}"
        interp = {"title": "ลบเงื่อนไข", "items": [{"label": "รหัสเงื่อนไข", "value": cmd.constraint_id}]}
    elif intent == "optimize_schedule":
        config_overrides = {"weights": dict(OBJECTIVES[cmd.objective])}
        summary = f"ปรับเป้าหมาย: {OBJECTIVE_TH[cmd.objective]}"
        items = [{"label": "เป้าหมาย", "value": OBJECTIVE_TH[cmd.objective]},
                 {"label": "น้ำหนักที่เพิ่ม", "value": ", ".join(f"{k}={v}" for k, v in OBJECTIVES[cmd.objective].items())}]
        if cmd.parameters.get("group_id"):
            items.append({"label": "หมายเหตุ", "value": f"ระบุ {cmd.parameters['group_id']} แต่การเพิ่มน้ำหนักมีผลกับทุกกลุ่ม (ยังไม่มี Objective ราย กลุ่ม)"})
        interp = {"title": "ปรับปรุงคุณภาพตาราง", "items": items}
    else:
        summary = "จัดตารางใหม่ด้วยเงื่อนไขปัจจุบัน"
        interp = {"title": "จัดตารางใหม่", "items": [{"label": "การดำเนินการ", "value": "รัน Solver ใหม่ด้วยเงื่อนไขที่ใช้อยู่"}]}
    try:
        prop = create_draft(db, user, source="ai", summary=summary, add=add, remove_ids=remove, config_overrides=config_overrides,
                            command=command)
    except ConstraintError as exc:
        return reject("constraint", exc.code, exc.message, exc.details, command, intent)
    stages.ok("constraint", "เงื่อนไขเข้ากันได้ ไม่พบความขัดแย้งที่พิสูจน์ได้")
    stages.ok("impact", prop.impact["text"])
    stages.skip("preview", "รอผู้ใช้กด Preview Changes")
    d = proposal_dict(prop)
    interp["impact"] = prop.impact["text"]
    interp["actions"] = ["ตรวจสอบเงื่อนไข ✓", "ทดลองจัดตารางด้วย Solver (เมื่อกด Preview Changes)", "ตรวจด้วย Independent Validator",
                         "แสดง Preview ก่อน-หลัง ให้ Admin ยืนยัน"]
    msg = (cmd.reply or "") if cmd.reply else ""
    msg = (msg + " " if msg else "") + (f"เข้าใจคำสั่งแล้ว: {summary}. {prop.impact['text']} กด Preview Changes เพื่อทดลองจัดตาราง (ยังไม่มีการเปลี่ยนแปลงตารางจริง)")
    out = respond(db, user, conv, text, provider_name=pname, model=pmodel, raw=raw, status="proposal_draft", stages=stages, started=started,
                  message=msg, command=command, intent=intent, proposal_id=prop.id,
                  extra={"provider_note": note, "interpretation": interp, "proposal": d})
    prop.ai_interaction_id = out["interaction_id"]
    db.commit()
    out["proposal"]["ai_interaction_id"] = out["interaction_id"]
    return out


def _entity_params(params: dict[str, Any], p) -> list[str]:
    errs = []
    for key, pool, label in (("teacher_id", p.teachers, "ครู"), ("group_id", p.groups, "กลุ่ม"), ("room_id", p.rooms, "ห้อง"),
                             ("subject_id", p.subjects, "วิชา")):
        v = params.get(key)
        if v is not None and v not in pool:
            errs.append(f"ไม่พบ{label} '{v}' ใน Dataset")
    return errs


# ----------------------------------------------------------------------------------------- answers
def _answer(db, user, conv, text, cmd, command, intent, prov, raw, stages, started, th, note) -> dict[str, Any]:
    run = current_run(db)
    if run is None:
        return respond(db, user, conv, text, provider_name=prov.name, model=prov.model, raw=raw, status="no_schedule", stages=stages,
                       started=started, intent=intent, command=command, extra={"provider_note": note},
                       message="ยังไม่มีตารางปัจจุบันให้วิเคราะห์ ให้ Admin สร้างตารางที่ผ่าน Validator ก่อน (POST /api/schedules/generate)")
    p = build(db, SolverConfig(**run.config), run.constraint_set if run.constraint_set is not None else [])
    entries = run_entries(run)
    if intent == "analyze_schedule":
        facts = analysis.run_analysis(cmd.analysis_type, p, entries, cmd.parameters, run)
    elif cmd.topic == "assignment" and cmd.parameters.get("group_id") and cmd.parameters.get("subject_id"):
        facts = analysis.explain_assignment(p, entries, cmd.parameters["group_id"], cmd.parameters["subject_id"])
    else:
        facts = analysis.explain_solver(run, p)
    lang = "th" if th else "en"
    text_out = None
    if prov.name != "rule_based":
        try:
            names = entity_names(db)
            text_out = prov.narrate(anonymise(text, names), anonymise(_shrink(facts), names), lang)
        except ProviderError as exc:
            note = (note + "; " if note else "") + exc.message + " — ใช้คำอธิบายจากแม่แบบแทน"
    explanation_by = prov.name if text_out else "template"
    text_out = text_out or template_answer(facts, lang)
    return respond(db, user, conv, text, provider_name=prov.name, model=prov.model, raw=raw, status="answered", stages=stages,
                   started=started, message=text_out, command=command, intent=intent,
                   extra={"provider_note": note, "analysis": facts, "schedule_run_id": run.id, "explanation_by": explanation_by})


def _shrink(facts: dict[str, Any]) -> dict[str, Any]:
    out = dict(facts)
    if isinstance(out.get("rows"), list):
        out["rows"] = out["rows"][:8]
        out["rows_truncated_to"] = 8
    return out


def template_answer(f: dict[str, Any], lang: str) -> str:
    th = lang == "th"
    t = f.get("type")
    if t == "teacher_workload":
        h = f["highlights"]
        if not f["rows"]:
            return "ไม่พบครู" if th else "No teacher found."
        a, b, c = h["heaviest"], h["lightest"], h["most_unbalanced"]
        return (f"ครูที่สอนมากที่สุดคือ {a['teacher_id']} ({a['periods']}/{a['max_per_week']} คาบ, {a['utilization_pct']}%) "
                f"น้อยที่สุดคือ {b['teacher_id']} ({b['periods']} คาบ) และครูที่ภาระรายวันต่างกันมากที่สุดคือ {c['teacher_id']} (ต่าง {c['daily_range']} คาบ)" if th else
                f"Heaviest: {a['teacher_id']} ({a['periods']}/{a['max_per_week']} periods, {a['utilization_pct']}%); lightest: {b['teacher_id']} "
                f"({b['periods']}); most uneven daily load: {c['teacher_id']} (range {c['daily_range']}).")
    if t in ("student_gaps", "teacher_gaps"):
        top = [r for r in f["rows"] if r["total_gaps"]][:3]
        who = ("นักเรียน" if t == "student_gaps" else "ครู") if th else ("students" if t == "student_gaps" else "teachers")
        lst = ", ".join(f"{r['id']} ({r['total_gaps']})" for r in top) or ("ไม่มี" if th else "none")
        return (f"คาบว่างระหว่างวันของ{who}รวม {f['total_gaps']} คาบ ที่มากที่สุด: {lst}" if th else
                f"Total in-day gaps for {who}: {f['total_gaps']}. Highest: {lst}")
    if t == "consecutive_teaching":
        fl = f["flagged"]
        if not fl:
            return (f"ไม่มีครูที่สอนติดกันเกิน {f['threshold']} คาบ" if th else f"No teacher teaches more than {f['threshold']} consecutive periods.")
        lst = ", ".join(f"{r['teacher_id']} (ติดกันสูงสุด {r['longest_run']} คาบ)" if th else f"{r['teacher_id']} ({r['longest_run']} in a row)" for r in fl[:6])
        return (f"ครูที่สอนติดกันเกิน {f['threshold']} คาบ มี {len(fl)} คน: {lst}" if th else f"{len(fl)} teachers exceed {f['threshold']} consecutive periods: {lst}")
    if t == "room_utilization":
        r = f["least_used"]
        un = f["unused"]
        return (f"ห้องที่ใช้งานน้อยที่สุดคือ {r['room_id']} ({r['periods_used']}/{r['available_periods']} คาบ, {r['utilization_pct']}%)"
                + (f" และมีห้องที่ไม่ถูกใช้เลย: {', '.join(un)}" if un else "") if th else
                f"Least used room: {r['room_id']} ({r['periods_used']}/{r['available_periods']} periods, {r['utilization_pct']}%)"
                + (f"; never used: {', '.join(un)}" if un else ""))
    if t == "free_rooms":
        if not f["days"]:
            return "ไม่พบวันที่ระบุในตารางคาบ" if th else "No such day in the timetable."
        parts = []
        for d, per in f["free_by_day"].items():
            some = "; ".join(f"คาบ {p_}: {', '.join(rs[:6])}{'…' if len(rs) > 6 else ''}" if th else
                             f"P{p_}: {', '.join(rs[:6])}{'…' if len(rs) > 6 else ''}" for p_, rs in per.items() if rs)
            parts.append(f"{d} ว่างรวม {f['free_room_periods'][d]} ห้อง-คาบ ({some or 'ไม่มีห้องว่าง'})" if th else
                         f"{d}: {f['free_room_periods'][d]} free room-periods ({some or 'none'})")
        return ("ห้องว่าง — " if th else "Free rooms — ") + " | ".join(parts)
    if t == "free_periods":
        return ("คาบว่างรายวัน: " + "; ".join(f"{d}: {v}" for d, v in f.get("free_by_day", {}).items())) if th else \
            ("Free periods: " + "; ".join(f"{d}: {v}" for d, v in f.get("free_by_day", {}).items()))
    if t == "summary":
        w = ", ".join(f"{x['id']} {x['score']}" for x in f.get("weakest_soft_terms", []))
        return (f"ตารางปัจจุบัน {f['lessons']} คาบ {f['groups']} กลุ่ม {f['teachers']} ครู สถานะ Solver {f.get('solver_status')} "
                f"คะแนนรวม {f.get('total_score')} คาบว่างนักเรียน {f['student_gaps_total']} คาบว่างครู {f['teacher_gaps_total']} "
                f"หัวข้อที่คะแนนต่ำสุด: {w or '-'}" if th else
                f"Current timetable: {f['lessons']} lessons, solver {f.get('solver_status')}, score {f.get('total_score')}, "
                f"student gaps {f['student_gaps_total']}, teacher gaps {f['teacher_gaps_total']}. Weakest: {w or '-'}")
    if t == "solver_result":
        w = ", ".join(f"{x['id']}={x['score']}" for x in f["weakest_terms"])
        return (f"Solver ได้สถานะ {f['solver_status']} ใน {f['runtime_seconds']} วินาที {f['optimality']} ตารางผ่าน Hard Constraint: "
                f"{f['hard_passed']} Solver ลดผลรวมถ่วงน้ำหนักของ penalty (S11–S20) โดยที่ hard ต้องผ่านเสมอ จุดที่คะแนนต่ำสุด: {w}" if th else
                f"Solver status {f['solver_status']} in {f['runtime_seconds']}s. {f['optimality']} Hard constraints passed: {f['hard_passed']}. "
                f"It minimises weighted soft penalties; lowest terms: {w}")
    if t == "assignment":
        if not f.get("found"):
            return "ไม่พบการมอบหมายการสอนที่ระบุ" if th else "No such assignment."
        pl = ", ".join(f"{x['day']} คาบ {x['period']} ({x['room']})" for x in f["placed"])
        return (f"{f['group']}/{f['subject']} สอนโดย {f['teacher']} {f['periods_required']} คาบ จัดที่: {pl} "
                f"ห้องที่ใช้ได้ {len(f['eligible_rooms'])} ห้อง ครูไม่ว่าง {len(f['teacher_unavailable_slots'])} คาบ "
                f"เงื่อนไขเพิ่มเติม: {'; '.join(f['restricting_dynamic_constraints']) or 'ไม่มี'}" if th else
                f"{f['group']}/{f['subject']} taught by {f['teacher']}, {f['periods_required']} periods at: {pl}.")
    return str(f)[:500]


def process_file_message(db: Session, user: User, text: str, filename: str, data: bytes, conversation_id: str | None = None,
                         provider: Provider | None = None) -> dict[str, Any]:
    """A question about an attached file (staff only, read-only): the file is read in memory, anonymised when it is text,
    sent to the AI service with the question, and dropped. Nothing in the timetable is changed."""
    started = time.perf_counter()
    conv = conversation_id or uuid.uuid4().hex[:16]
    stages = Stages()
    text = (text or "").strip()
    prompt = f"[ไฟล์: {filename[:80]}] {text}"[:MAX_PROMPT]

    def fail(code: str, msg: str, provider_name: str = "none", model: str | None = None) -> dict[str, Any]:
        stages.fail("interpretation", msg)
        return respond(db, user, conv, prompt, provider_name=provider_name, model=model, raw=None, status="rejected", stages=stages,
                       started=started, message=msg, error={"code": code, "message": msg, "details": []})

    if len(text) > MAX_PROMPT:
        return fail("prompt_too_long", f"คำถามยาวเกิน {MAX_PROMPT} ตัวอักษร")
    if _INJECTION.search(text):
        return fail("out_of_scope", REFUSAL_TH, "scope_guard")
    try:
        f = read_attachment(filename, data)
    except FileError as exc:
        return fail(exc.code, exc.message)
    try:
        prov = provider or get_provider()
        names = entity_names(db)
        if f.kind == "text":     # real names never leave the server; images cannot be scrubbed, the UI warns about that
            f.text = anonymise(f.text, names)
        answer = prov.ask_file(anonymise(text, names), f)
    except ProviderError as exc:
        return fail(exc.code, exc.message, getattr(locals().get("prov"), "name", "none"))
    stages.ok("interpretation", {"provider": prov.name, "file": f.name, "kind": f.kind})
    for s in STAGE_ORDER[1:]:
        stages.skip(s)
    return respond(db, user, conv, prompt, provider_name=prov.name, model=prov.model, raw=None, status="answered", stages=stages,
                   started=started, message=answer, intent="explain_file", extra={"explanation_by": prov.name, "file": f.name})
