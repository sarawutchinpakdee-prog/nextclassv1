"""Solver configuration, read from environment variables (prefix SOLVER_).

Every value can also be overridden per run through the API.
"""
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

SOFT_IDS = ["S11", "S12", "S13", "S14", "S15", "S16", "S17", "S18", "S19", "S20", "SC"]

SOFT_LABELS = {
    "S11": "กระจายชั่วโมงเรียนของกลุ่มตลอดสัปดาห์",
    "S12": "ลดคาบว่างระหว่างวันของนักเรียน",
    "S13": "ลดคาบว่างระหว่างวันของครู",
    "S14": "กระจายภาระงานครูให้สมดุลในแต่ละวัน",
    "S15": "ลดการเรียนทฤษฎีติดต่อกันนานเกินไป",
    "S16": "จัดวิชาปฏิบัติเป็นช่วงต่อเนื่อง",
    "S17": "ลดการเปลี่ยนห้องเรียนระหว่างคาบติดกัน",
    "S18": "เลือกห้องให้เหมาะกับประเภทวิชาและขนาดกลุ่ม",
    "S19": "จัดวิชาที่เกี่ยวข้องกัน (กลุ่มสาระเดียวกัน) ไม่ให้กระจุกในวันเดียว",
    "S20": "ลดความยาวของวันเรียนที่เกินจำเป็น",
    "SC": "เงื่อนไขแบบ soft จาก constraints.csv",
}


class SolverConfig(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SOLVER_", env_file=".env", extra="ignore")

    time_limit_seconds: float = Field(30.0, gt=0, le=3600)
    num_workers: int = Field(8, ge=1, le=64)
    random_seed: int = 0
    # CP-SAT stops once it has a valid timetable and the objective has not improved for this many seconds
    # (it would otherwise keep polishing until the time limit). 0 = always use the whole time limit.
    stall_seconds: float = Field(10.0, ge=0, le=600)
    # how the timetable is built: "fast" = heuristic constraint scheduling (default), "balanced" = heuristic then a
    # short CP-SAT polish, "thorough" = CP-SAT only. The heuristic falls back to CP-SAT when it cannot be trusted.
    method: Literal["fast", "balanced", "thorough"] = "fast"
    polish_seconds: float = Field(10.0, gt=0, le=600)    # CP-SAT time used by "balanced" after the heuristic
    log_search: bool = False
    diagnosis_time_limit_seconds: float = Field(10.0, gt=0, le=600)

    # modelling options
    allow_general_in_special_rooms: bool = True  # general subjects may use labs/library (penalised by S18)
    max_consecutive_theory: int = Field(3, ge=1, le=10)  # S15 threshold
    # Block sessions (as in a hand-made timetable): every subject is taught in whole blocks of back-to-back periods
    # (hard rule). Theory = one block; practice longer than 2 periods = two blocks; a block longer than the longest run
    # of teaching periods in a day is cut into the fewest blocks that fit.
    subject_blocks: bool = False
    # Joint lessons: do not require a room to hold ALL member groups together (each group alone must still fit).
    ignore_joint_capacity: bool = False
    # Hard: a group never has a free period between its first and last lesson of a day (lunch is not a free period).
    no_student_gaps: bool = False
    # Same subject + same teacher + same hours in several groups are taught together automatically (joint lessons).
    auto_joint: bool = False
    # Hard: a group never studies more than this many back-to-back periods (a break or free period must follow).
    # Checked again by the Independent Validator under H09. 0 = no limit.
    max_consecutive_periods: int = Field(0, ge=0, le=12)
    # Phase 3: when re-solving from an existing timetable (warm start), penalise lessons placed in a slot
    # the old timetable did not use, so a small change moves few lessons. 0 = off (Phase 2 behaviour).
    weight_stability: int = Field(0, ge=0, le=100)
    # When an assignment lists several candidate teachers (alt_teacher_ids), the solver picks one;
    # this soft weight spreads the weekly load fairly over those teachers. 0 = off.
    weight_teacher_load: int = Field(5, ge=0, le=100)

    # soft-constraint weights (relative importance; each term is normalised first)
    weight_s11: int = Field(10, ge=0, le=100)
    weight_s12: int = Field(10, ge=0, le=100)
    weight_s13: int = Field(6, ge=0, le=100)
    weight_s14: int = Field(5, ge=0, le=100)
    weight_s15: int = Field(5, ge=0, le=100)
    weight_s16: int = Field(6, ge=0, le=100)
    weight_s17: int = Field(4, ge=0, le=100)
    weight_s18: int = Field(3, ge=0, le=100)
    weight_s19: int = Field(3, ge=0, le=100)
    weight_s20: int = Field(6, ge=0, le=100)
    weight_sc: int = Field(8, ge=0, le=100)

    def weights(self) -> dict[str, int]:
        return {k: getattr(self, f"weight_{k.lower()}") for k in SOFT_IDS}
