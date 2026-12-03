"""Saved timetable-generation preferences (the "ตั้งค่าการจัดตาราง" page).

Stored as one JSON row in AppSetting. They become the defaults of every generation; whatever a request sends
explicitly still wins. A soft rule switched off gets weight 0, which removes it from the solver's objective.
"""
from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from . import models

KEY = "solver_prefs"

# toggle name -> weight keys it controls ("LOAD" = weight_teacher_load)
TOGGLES: dict[str, tuple[str, ...]] = {
    "spread_subjects": ("S11", "S19"),
    "reduce_student_gaps": ("S12",),
    "reduce_teacher_gaps": ("S13",),
    "balance_teacher_day": ("S14",),
    "balance_teacher_load": ("LOAD",),
    "practice_blocks": ("S16",),
    "fewer_room_changes": ("S17",),
    "room_fit": ("S18",),
    "short_days": ("S20",),
}


class SolverPrefs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_consecutive_periods: int = Field(4, ge=0, le=12)      # 0 = no limit (hard rule H09)
    max_consecutive_theory: int = Field(3, ge=1, le=10)
    strict_special_rooms: bool = False                        # True: general subjects never use labs/library
    spread_subjects: bool = True
    reduce_student_gaps: bool = True
    reduce_teacher_gaps: bool = True
    balance_teacher_day: bool = True
    balance_teacher_load: bool = True
    practice_blocks: bool = True
    fewer_room_changes: bool = True
    room_fit: bool = True
    short_days: bool = True
    auto_joint: bool = False                                  # same subject+teacher in several groups -> taught together
    no_student_gaps: bool = False                             # hard: no free periods between a group's lessons in a day
    ignore_joint_capacity: bool = False                       # joint lessons: do not check that the room holds all groups together
    subject_blocks: bool = False                              # teach each subject in whole blocks of back-to-back periods
    # how timetables are built: heuristic (default) / heuristic + short CP-SAT polish / CP-SAT only (engine/heuristic.py)
    method: Literal["fast", "balanced", "thorough"] = "fast"
    # solver time the "สร้างตาราง" card starts from: 0 = automatic from the data size (the UI sends the choice with each run)
    time_limit_seconds: int = Field(0, ge=0, le=3600)
    # advanced; None = leave the server default (SOLVER_* environment) alone
    random_seed: int | None = Field(None, ge=0, le=2_147_483_647)
    num_workers: int | None = Field(None, ge=1, le=64)


def load_prefs(db: Session) -> SolverPrefs:
    row = db.get(models.AppSetting, KEY)
    if row is None:
        return SolverPrefs()
    try:
        return SolverPrefs(**json.loads(row.value))
    except Exception:  # damaged row: fall back to the defaults rather than blocking generation
        return SolverPrefs()


def is_configured(db: Session) -> bool:
    """True once an Admin has saved the settings page at least once (the UI asks for that before the first generation)."""
    return db.get(models.AppSetting, KEY) is not None


def save_prefs(db: Session, prefs: SolverPrefs, user_name: str) -> None:
    """The caller commits."""
    value = json.dumps(prefs.model_dump(), ensure_ascii=False)
    row = db.get(models.AppSetting, KEY)
    if row is None:
        db.add(models.AppSetting(key=KEY, value=value, updated_by=user_name))
    else:
        row.value, row.updated_by = value, user_name


def prefs_overrides(prefs: SolverPrefs) -> dict[str, Any]:
    """Saved preferences as make_config() overrides."""
    out: dict[str, Any] = {
        "max_consecutive_periods": prefs.max_consecutive_periods,
        "max_consecutive_theory": prefs.max_consecutive_theory,
        "allow_general_in_special_rooms": not prefs.strict_special_rooms,
        "method": prefs.method,
        "subject_blocks": prefs.subject_blocks,
        "ignore_joint_capacity": prefs.ignore_joint_capacity,
        "no_student_gaps": prefs.no_student_gaps,
        "auto_joint": prefs.auto_joint,
    }
    if prefs.random_seed is not None:
        out["random_seed"] = prefs.random_seed
    if prefs.num_workers is not None:
        out["num_workers"] = prefs.num_workers
    weights: dict[str, int] = {}
    for name, keys in TOGGLES.items():
        if getattr(prefs, name):
            continue  # on = the solver's default weight
        for k in keys:
            if k == "LOAD":
                out["weight_teacher_load"] = 0
            else:
                weights[k] = 0
    if weights:
        out["weights"] = weights
    return out


def with_prefs(db: Session, explicit: dict[str, Any] | None) -> dict[str, Any]:
    """Saved preferences as the defaults, explicit overrides (non-None) on top; weights merge key by key."""
    explicit = dict(explicit or {})
    merged = prefs_overrides(load_prefs(db))
    weights = {**merged.pop("weights", {}), **(explicit.pop("weights", None) or {})}
    merged.update({k: v for k, v in explicit.items() if v is not None})
    if weights:
        merged["weights"] = weights
    return merged
