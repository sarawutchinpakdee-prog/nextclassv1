"""Lucky Challenge LC01–LC16 as structured test scenarios.

Each scenario is pure data: a list of constraint instances understood by the
constraint registry. Nothing here is executed except through the registry.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Scenario:
    id: str
    group: str
    title: str
    constraints: tuple[dict[str, Any], ...]
    expect: str = "feasible"           # feasible | infeasible
    note: str = ""
    tags: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "group": self.group, "title": self.title, "expect": self.expect, "note": self.note,
                "constraints": [dict(c) for c in self.constraints]}


def _c(cid: str, ctype: str, params: dict[str, Any], **kw: Any) -> dict[str, Any]:
    return {"id": cid, "type": ctype, "params": params, "source": "simulation", **kw}


# LC16 is defined as JSON text on purpose: it is a constraint *type* the system supports but that is
# not used by any predefined challenge, created at runtime from structured parameters only.
LC16_JSON = """{"id": "LC16", "type": "room_restriction",
                "params": {"subject_ids": ["S06"], "allowed_rooms": ["R01", "R02", "R03"]},
                "label": "Dynamic: ภาษาอังกฤษ S06 ใช้ได้เฉพาะห้อง R01–R03"}"""

G1, G2, G3, G4 = "GROUP 1 — DAY & TIME", "GROUP 2 — ROOM", "GROUP 3 — SUBJECT", "GROUP 4 — TEACHER & FLEXIBLE"

SCENARIOS: dict[str, Scenario] = {s.id: s for s in [
    Scenario("LC01", G1, "No Friday Classes — ห้ามเรียนวันศุกร์",
             (_c("LC01", "allowed_day_restriction", {"target": "all", "forbidden_days": ["FRI"]}),)),
    Scenario("LC02", G1, "Lunch Break — ห้ามเรียนช่วง 12:00–13:00 น.",
             (_c("LC02", "allowed_period_restriction", {"target": "all", "forbidden_time_from": "12:00",
                                                        "forbidden_time_to": "13:00"}),)),
    Scenario("LC03", G1, "Teacher T03 Unavailable Wednesday",
             (_c("LC03", "teacher_unavailable", {"teacher_id": "T03", "days": ["WED"]}),)),
    Scenario("LC04", G1, "Group G05 Unavailable Tuesday Periods 7–8",
             (_c("LC04", "group_unavailable", {"group_id": "G05", "days": ["TUE"], "periods": [7, 8]}),)),
    Scenario("LC05", G2, "ปิดการใช้ห้อง R09", (_c("LC05", "room_unavailable", {"room_id": "R09"}),)),
    Scenario("LC06", G2, "ปิดห้อง R10 วันพุธ", (_c("LC06", "room_unavailable", {"room_id": "R10", "days": ["WED"]}),)),
    Scenario("LC07", G2, "ปิดห้อง R13 วันศุกร์คาบ 1–4",
             (_c("LC07", "room_unavailable", {"room_id": "R13", "days": ["FRI"], "periods": [1, 2, 3, 4]}),)),
    Scenario("LC08", G2, "ปิดห้อง R11 วันอังคารคาบ 1–2",
             (_c("LC08", "room_unavailable", {"room_id": "R11", "days": ["TUE"], "periods": [1, 2]}),)),
    Scenario("LC09", G3, "วิชาปฏิบัติที่กำหนด (S02, S04P, S05) ต้องจัด 2 คาบต่อเนื่อง",
             (_c("LC09", "practical_consecutive", {"subject_ids": ["S02", "S04P", "S05"], "block_size": 2}),)),
    Scenario("LC10", G3, "S04 ทฤษฎีต้องมาก่อนปฏิบัติ (S04P)",
             (_c("LC10", "theory_before_practical", {"theory_subject_id": "S04", "practical_subject_id": "S04P"}),),
             note="ชุดข้อมูลแยกภาคทฤษฎี (S04) และภาคปฏิบัติ (S04P) ของรายวิชาเดียวกันเป็น 2 รายการ"),
    Scenario("LC11", G3, "วิชาปฏิบัติ S02 จัดได้เฉพาะช่วงบ่าย",
             (_c("LC11", "subject_time_restriction", {"subject_ids": ["S02"], "window": "afternoon"}),)),
    Scenario("LC12", G3, "วิชาปฏิบัติ S05 ห้ามจัดวันศุกร์",
             (_c("LC12", "subject_time_restriction", {"subject_ids": ["S05"], "forbidden_days": ["FRI"]}),)),
    Scenario("LC13", G3, "แต่ละกลุ่มเรียนวิชาปฏิบัติได้ไม่เกิน 1 วิชาต่อวัน",
             (_c("LC13", "max_practical_per_day", {"max_subjects": 1}),)),
    Scenario("LC14", G4, "T07 ไม่สามารถสอนวันพฤหัสบดีคาบ 1–2",
             (_c("LC14", "teacher_unavailable", {"teacher_id": "T07", "days": ["THU"], "periods": [1, 2]}),)),
    Scenario("LC15", G4, "G02 ต้องเรียน S03 กับ T08 เท่านั้น",
             (_c("LC15", "teacher_assignment_restriction", {"group_id": "G02", "subject_id": "S03", "teacher_id": "T08"}),)),
    Scenario("LC16", G4, "Dynamic Constraint — เงื่อนไขใหม่ที่ไม่มี Challenge ID ล่วงหน้า (room_restriction จาก JSON)",
             (json.loads(LC16_JSON) | {"source": "simulation"},),
             note="สร้างจาก JSON ขณะรัน ใช้ประเภท room_restriction ซึ่งไม่ได้ใช้ใน LC01–LC15"),
]}

# Scenarios that must be rejected / proven infeasible (testing only, not LC IDs).
INFEASIBLE_SCENARIOS: dict[str, Scenario] = {s.id: s for s in [
    Scenario("INF-COUNT", "INFEASIBLE", "G01 เรียนได้เฉพาะวันจันทร์ (นับคาบไม่พอ)",
             (_c("INF-COUNT", "allowed_day_restriction", {"target": "group", "target_id": "G01", "allowed_days": ["MON"]}),),
             expect="infeasible", note="ตรวจพบได้ทันทีด้วย Conflict Detection (24 คาบ > 8 คาบ)"),
    Scenario("INF-SOLVER", "INFEASIBLE", "S02 บ่ายเท่านั้น + ปิด R09 + ปิด R10 วันพุธ + ห้ามวันศุกร์",
             (SCENARIOS["LC01"].constraints[0], SCENARIOS["LC05"].constraints[0], SCENARIOS["LC06"].constraints[0],
              SCENARIOS["LC11"].constraints[0]),
             expect="infeasible", note="นับคาบรายวิชาผ่าน แต่ห้องคอมพิวเตอร์ช่วงบ่ายไม่พอ ต้องให้ CP-SAT พิสูจน์"),
]}


def get_scenarios(ids: list[str]) -> list[Scenario]:
    pool = {**SCENARIOS, **INFEASIBLE_SCENARIOS}
    unknown = [i for i in ids if i.upper() not in pool]
    if unknown:
        raise KeyError(f"ไม่พบ Scenario: {', '.join(unknown)} (มี {', '.join(pool)})")
    return [pool[i.upper()] for i in ids]


def scenario_constraints(ids: list[str]) -> list[dict[str, Any]]:
    """Combine several scenarios into one constraint set (ids stay unique)."""
    out: dict[str, dict[str, Any]] = {}
    for s in get_scenarios(ids):
        for c in s.constraints:
            out[c["id"]] = dict(c)
    return list(out.values())
