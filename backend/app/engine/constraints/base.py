"""Constraint Interface, Registry and Solver Adapter (Phase 3).

A *constraint type* is a class registered in REGISTRY. It owns, in one place:
  - metadata        : type id, name, description, category, hard/soft support
  - Parameters      : a Pydantic model (extra fields forbidden) — the only input it accepts
  - validate        : entity checks against the dataset (teacher/group/room/subject/day/period)
  - transform       : optional, rewrites the Problem before solving (e.g. teacher override)
  - post            : Solver Implementation, written ONLY against SolverAdapter
  - check           : Independent Validation, written ONLY against schedule entries
  - forbidden_*     : optional static facts used by conflict detection

A *constraint instance* (ConstraintInstance) is data: {type, params, hard, weight, enabled}.
Instances come from the database, simulation scenarios or the AI Copilot. They are
always parsed by the type's Pydantic model; no code from users or the AI is executed.

Adding a new constraint type = adding one module to this package with a class
decorated by @register. The core solver and the other constraint types are not touched.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

if TYPE_CHECKING:  # pragma: no cover
    from ..problem import Assignment, Problem

# --------------------------------------------------------------------------- vocab
DAY_ALIASES = {
    "MON": "MON", "MONDAY": "MON", "จันทร์": "MON", "วันจันทร์": "MON", "จ": "MON",
    "TUE": "TUE", "TUESDAY": "TUE", "อังคาร": "TUE", "วันอังคาร": "TUE", "อ": "TUE",
    "WED": "WED", "WEDNESDAY": "WED", "พุธ": "WED", "วันพุธ": "WED", "พ": "WED",
    "THU": "THU", "THURSDAY": "THU", "พฤหัส": "THU", "พฤหัสบดี": "THU", "วันพฤหัสบดี": "THU", "วันพฤหัส": "THU", "พฤ": "THU",
    "FRI": "FRI", "FRIDAY": "FRI", "ศุกร์": "FRI", "วันศุกร์": "FRI", "ศ": "FRI",
    "SAT": "SAT", "SATURDAY": "SAT", "เสาร์": "SAT", "วันเสาร์": "SAT",
    "SUN": "SUN", "SUNDAY": "SUN", "อาทิตย์": "SUN", "วันอาทิตย์": "SUN",
}
DAY_TH = {"MON": "จันทร์", "TUE": "อังคาร", "WED": "พุธ", "THU": "พฤหัสบดี", "FRI": "ศุกร์", "SAT": "เสาร์", "SUN": "อาทิตย์"}
TARGET_TH = {"teacher": "ครู", "group": "กลุ่ม", "room": "ห้อง", "subject": "วิชา", "all": "ทุกคาบเรียน"}
CATEGORIES = {"time": "วันและเวลา", "room": "ห้องเรียน", "subject": "รายวิชา", "teacher": "ครูผู้สอน"}


def norm_day(v: Any) -> str:
    if not isinstance(v, str):
        raise ValueError(f"วันต้องเป็นข้อความ ได้ {v!r}")
    d = DAY_ALIASES.get(v.strip().upper()) or DAY_ALIASES.get(v.strip())
    if not d:
        raise ValueError(f"ไม่รู้จักวัน '{v}' (ใช้ MON–SUN, Monday, หรือ จันทร์–อาทิตย์)")
    return d


def norm_days(v: Any) -> list[str] | None:
    if v is None:
        return None
    if isinstance(v, str):
        v = [v]
    out = [norm_day(x) for x in v]
    return list(dict.fromkeys(out))


def norm_time(v: str) -> str:
    v = v.strip().replace(".", ":")
    h, _, m = v.partition(":")
    if not h.isdigit() or (m and not m.isdigit()) or not (0 <= int(h) <= 23) or (m and not (0 <= int(m) <= 59)):
        raise ValueError(f"รูปแบบเวลาไม่ถูกต้อง '{v}' (ใช้ HH:MM)")
    return f"{int(h):02d}:{int(m or 0):02d}"


class Params(BaseModel):
    """Base class for constraint parameters: unknown fields are rejected."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @model_validator(mode="before")
    @classmethod
    def _singular_aliases(cls, data):
        """Accept {"day": "Wednesday"} / {"period": 3} as shorthand for days / periods when the type has them."""
        if isinstance(data, dict):
            data = dict(data)
            for one, many in (("day", "days"), ("period", "periods")):
                if one in data and one not in cls.model_fields and many in cls.model_fields:
                    if many in data and data[many] not in (None, []):
                        raise ValueError(f"ระบุทั้ง {one} และ {many} ไม่ได้")
                    v = data.pop(one)
                    data[many] = None if v is None else (v if isinstance(v, list) else [v])
        return data


class DaysMixin(BaseModel):
    @field_validator("days", "allowed_days", "forbidden_days", mode="before", check_fields=False)
    @classmethod
    def _days(cls, v):
        return norm_days(v)


class ConstraintInstance(BaseModel):
    """A concrete constraint as data. Never contains code."""
    model_config = ConfigDict(extra="forbid")
    id: str = Field("", max_length=64)
    type: str = Field(..., max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)
    hard: bool = True
    weight: int = Field(20, ge=0, le=100)
    enabled: bool = True
    label: str | None = Field(None, max_length=300)
    source: str = Field("manual", max_length=20)   # manual | ai | simulation


class ConstraintError(Exception):
    """Raised when an instance cannot be accepted. `code` is machine readable."""

    def __init__(self, code: str, message: str, details: list[str] | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.details = code, message, details or []

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}


@dataclass
class Check:
    """One violation found by a type's independent check."""
    description: str
    entities: dict[str, Any] = field(default_factory=dict)
    entries: list[dict[str, Any]] = field(default_factory=list)
    day: str | None = None
    period: int | None = None
    units: int = 1


# --------------------------------------------------------------------------- interface
class ConstraintType:
    type: ClassVar[str]
    name: ClassVar[str]
    description: ClassVar[str]
    category: ClassVar[str]
    Params: ClassVar[type[Params]]
    supports_soft: ClassVar[bool] = False
    example: ClassVar[dict[str, Any]] = {}

    # ---- parameters
    def parse(self, raw: dict[str, Any]) -> Params:
        try:
            return self.Params.model_validate(raw or {})
        except ValidationError as exc:
            msgs = [f"{'.'.join(str(x) for x in e['loc']) or 'params'}: {e['msg']}" for e in exc.errors()]
            raise ConstraintError("invalid_parameters", f"พารามิเตอร์ของ {self.type} ไม่ถูกต้อง", msgs) from None

    def validate(self, params: Params, p: "Problem") -> list[str]:
        """Entity validation against the dataset. Return error messages (empty = ok)."""
        return []

    def describe(self, params: Params) -> str:
        return f"{self.name}: {params.model_dump(exclude_none=True)}"

    # ---- engine hooks
    def transform(self, params: Params, p: "Problem") -> None:
        """Optionally rewrite the Problem before solving/validation."""

    def post(self, params: Params, ad: "SolverAdapter") -> None:  # pragma: no cover - abstract
        raise NotImplementedError

    def check(self, params: Params, p: "Problem", entries: list[dict[str, Any]]) -> list[Check]:  # pragma: no cover
        raise NotImplementedError

    def scope_lessons(self, params: Params, p: "Problem") -> int:
        """Number of lessons this constraint can affect (normalises the soft score)."""
        return max(1, sum(a.periods for a in p.assignments))

    # ---- static facts for conflict detection (hard instances only)
    def forbidden_slots(self, params: Params, p: "Problem") -> dict[str, set[str]]:
        """assignment_id -> slot ids this constraint forbids."""
        return {}

    def forbidden_room_slots(self, params: Params, p: "Problem") -> dict[str, set[str]]:
        """room_id -> slot ids in which the room may not be used (or set of all slots)."""
        return {}

    def static_conflicts(self, params: Params, p: "Problem") -> list[str]:
        """Certain conflicts provable without solving."""
        return []

    def meta(self) -> dict[str, Any]:
        schema = self.Params.model_json_schema()
        return {"type": self.type, "name": self.name, "description": self.description, "category": self.category,
                "category_th": CATEGORIES.get(self.category, self.category), "supports_soft": self.supports_soft,
                "parameters": schema.get("properties", {}), "required": schema.get("required", []),
                "example": self.example}


REGISTRY: dict[str, ConstraintType] = {}


def register(cls: type[ConstraintType]) -> type[ConstraintType]:
    if cls.type in REGISTRY:
        raise RuntimeError(f"constraint type {cls.type} registered twice")
    REGISTRY[cls.type] = cls()
    return cls


def get_type(type_id: str) -> ConstraintType:
    t = REGISTRY.get(type_id)
    if t is None:
        raise ConstraintError("unsupported_constraint", f"ระบบยังไม่รองรับเงื่อนไขประเภท '{type_id}'",
                              [f"ประเภทที่รองรับ: {', '.join(sorted(REGISTRY))}"])
    return t


@dataclass
class Compiled:
    """A validated instance ready for the engine."""
    inst: ConstraintInstance
    spec: ConstraintType
    params: Params

    @property
    def key(self) -> str:
        return f"DC:{self.inst.id}"

    def describe(self) -> str:
        return self.inst.label or self.spec.describe(self.params)


def compile_instance(inst: ConstraintInstance, p: "Problem") -> Compiled:
    """Constraint Validator: type known, parameters valid, entities exist, soft allowed."""
    spec = get_type(inst.type)
    params = spec.parse(inst.params)
    if not inst.hard and not spec.supports_soft:
        raise ConstraintError("soft_not_supported", f"{inst.type} รองรับเฉพาะแบบ Hard Constraint")
    errs = spec.validate(params, p)
    if errs:
        raise ConstraintError("invalid_entity", f"{inst.type}: อ้างถึงข้อมูลที่ไม่มีใน Dataset หรือไม่สอดคล้อง", errs)
    return Compiled(inst, spec, params)


# --------------------------------------------------------------------------- solver adapter
class SolverAdapter:
    """The only API constraint types use to talk to the CP-SAT model.

    Hard instance  -> forbid()/at_most()/require() post model constraints
                      (guarded by an assumption literal in diagnosis mode).
    Soft instance  -> forbid()/at_most() become weighted penalty units.
    """

    def __init__(self, builder: Any, compiled: Compiled, enforce: Any = None) -> None:
        self._b = builder
        self.c = compiled
        self.p: "Problem" = builder.p
        self.model = builder.m
        self.hard = compiled.inst.hard
        self._enforce = enforce
        self.units: list[Any] = []

    # ---- variable access
    def x(self, assignment_id: str, slot_id: str):
        return self._b.x.get((assignment_id, slot_id))

    def xs(self, a: "Assignment", slot_ids) -> list:
        return [v for s in slot_ids if (v := self._b.x.get((a.id, s))) is not None]

    def room_vars(self, room_id: str, slot_ids=None, assignment_ids=None) -> list:
        out = []
        for (aid, sid, rid), v in self._b.y.items():
            if rid == room_id and (slot_ids is None or sid in slot_ids) and (assignment_ids is None or aid in assignment_ids):
                out.append(v)
        return out

    def assignment_room_vars(self, a: "Assignment") -> dict[str, list]:
        out: dict[str, list] = {}
        for (aid, sid, rid), v in self._b.y.items():
            if aid == a.id:
                out.setdefault(rid, []).append(v)
        return out

    def new_bool(self, name: str):
        return self.model.NewBoolVar(f"dc_{self.c.inst.id}_{name}")

    def new_int(self, lo: int, hi: int, name: str):
        return self.model.NewIntVar(lo, hi, f"dc_{self.c.inst.id}_{name}")

    # ---- constraint posting
    def require(self, ct) -> None:
        """A hard-only model constraint (types with supports_soft=False)."""
        c = self.model.Add(ct)
        if self._enforce is not None:
            c.OnlyEnforceIf(self._enforce)

    def forbid(self, variables: list) -> None:
        if not variables:
            return
        if self.hard:
            for v in variables:
                self.require(v == 0)
        else:
            self.units.extend(variables)

    def at_most(self, expr, k: int, ub: int, name: str) -> None:
        if self.hard:
            self.require(expr <= k)
        else:
            ex = self.new_int(0, max(0, ub), name)
            self.model.Add(ex >= expr - k)
            self.units.append(ex)


def entry_key(target: str) -> str:
    return {"teacher": "teacher_id", "group": "class_id", "room": "room_id", "subject": "subject_id"}[target]
