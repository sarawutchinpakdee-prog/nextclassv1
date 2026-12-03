"""Structured command schema. The only things an AI response can become.

Anything else (extra fields, unknown intents, wrong types) fails validation and is rejected.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

ANALYSIS_TYPES = ("summary", "teacher_workload", "student_gaps", "teacher_gaps", "room_utilization",
                  "consecutive_teaching", "free_periods")
OBJECTIVES = {
    "minimize_student_gaps": {"S12": 40, "S20": 20},
    "minimize_teacher_gaps": {"S13": 40},
    "balance_teacher_load": {"S14": 40},
    "minimize_room_changes": {"S17": 40, "S18": 10},
    "compact_school_day": {"S20": 40, "S12": 20},
    "spread_lessons_evenly": {"S11": 40, "S19": 10},
    "group_practical_blocks": {"S16": 40},
}
ALLOWED_INTENTS = ("add_constraint", "remove_constraint", "analyze_schedule", "optimize_schedule", "reschedule_schedule",
                   "explain_schedule", "clarify", "out_of_scope")
MUTATING_INTENTS = {"add_constraint", "remove_constraint", "optimize_schedule", "reschedule_schedule"}


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AddConstraint(_Base):
    intent: Literal["add_constraint"]
    constraint_type: str = Field(..., max_length=64)
    parameters: dict[str, Any] = Field(default_factory=dict)
    hard: bool = True
    weight: int = Field(20, ge=0, le=100)
    target: Literal["current_schedule"] = "current_schedule"
    requires_reschedule: bool = True
    reply: str | None = Field(None, max_length=1000)


class RemoveConstraint(_Base):
    intent: Literal["remove_constraint"]
    constraint_id: str = Field(..., max_length=64)
    target: Literal["current_schedule"] = "current_schedule"
    requires_reschedule: bool = True
    reply: str | None = Field(None, max_length=1000)


class AnalyzeSchedule(_Base):
    intent: Literal["analyze_schedule"]
    analysis_type: Literal[ANALYSIS_TYPES]  # type: ignore[valid-type]
    parameters: dict[str, Any] = Field(default_factory=dict)
    reply: str | None = Field(None, max_length=1000)


class OptimizeSchedule(_Base):
    intent: Literal["optimize_schedule"]
    objective: Literal[tuple(OBJECTIVES)]  # type: ignore[valid-type]
    parameters: dict[str, Any] = Field(default_factory=dict)
    requires_reschedule: bool = True
    reply: str | None = Field(None, max_length=1000)


class RescheduleSchedule(_Base):
    intent: Literal["reschedule_schedule"]
    parameters: dict[str, Any] = Field(default_factory=dict)
    requires_reschedule: bool = True
    reply: str | None = Field(None, max_length=1000)


class ExplainSchedule(_Base):
    intent: Literal["explain_schedule"]
    topic: Literal["solver_result", "assignment"] = "solver_result"
    parameters: dict[str, Any] = Field(default_factory=dict)
    reply: str | None = Field(None, max_length=1000)


class Clarify(_Base):
    intent: Literal["clarify"]
    question: str = Field(..., max_length=500)
    reply: str | None = Field(None, max_length=1000)


class OutOfScope(_Base):
    """The AI's own refusal of a message that is not about this system (second layer after scope.py)."""
    intent: Literal["out_of_scope"]
    reply: str | None = Field(None, max_length=1000)


Command = Annotated[AddConstraint | RemoveConstraint | AnalyzeSchedule | OptimizeSchedule | RescheduleSchedule
                    | ExplainSchedule | Clarify | OutOfScope, Field(discriminator="intent")]
_adapter: TypeAdapter = TypeAdapter(Command)


class CommandError(Exception):
    def __init__(self, code: str, message: str, details: list[str] | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.details = code, message, details or []


def parse_command(raw: str | dict[str, Any]) -> BaseModel:
    """Raw AI output (JSON text or dict) -> validated command, or CommandError."""
    import json

    obj: Any = raw
    if isinstance(raw, str):
        txt = raw.strip()
        if txt.startswith("```"):  # tolerate a fenced block, nothing more
            txt = txt.strip("`")
            txt = txt[4:] if txt[:4].lower() == "json" else txt
        try:
            obj = json.loads(txt)
        except (json.JSONDecodeError, ValueError):
            raise CommandError("malformed_response", "AI ตอบกลับในรูปแบบที่อ่านไม่ได้ (ไม่ใช่ JSON)") from None
    if not isinstance(obj, dict):
        raise CommandError("malformed_response", "AI ต้องตอบเป็นออบเจ็กต์ JSON หนึ่งชุด")
    intent = obj.get("intent")
    if intent not in ALLOWED_INTENTS:
        raise CommandError("unsupported_intent", f"ระบบไม่รองรับคำสั่งประเภท '{intent}'",
                           [f"intent ที่รองรับ: {', '.join(ALLOWED_INTENTS)}"])
    try:
        return _adapter.validate_python(obj)
    except Exception as exc:  # pydantic.ValidationError
        errs = getattr(exc, "errors", lambda: [])()
        details = [f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in errs][:10] or [str(exc)[:300]]
        raise CommandError("invalid_schema", "คำสั่งจาก AI ไม่ตรงตาม Schema ที่อนุญาต", details) from None
