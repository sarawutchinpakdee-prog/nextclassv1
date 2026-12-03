"""Hard / Soft Constraint Registry for the built-in (core) constraints.

H01–H10 are always enabled: they define what a valid timetable is and cannot be
switched off by users or the AI. S11–S20 and SC are enabled when their weight > 0
(weights come from SolverConfig / SOLVER_WEIGHT_* and per-run overrides).
Dynamic constraint types live in REGISTRY (see base.py).
"""
from __future__ import annotations

from typing import Any

from ..config import SOFT_IDS, SOFT_LABELS, SolverConfig
from ..schedule_validator import HARD_LABELS
from .base import CATEGORIES, REGISTRY

_HARD_CAT = {"H01": "teacher", "H02": "room", "H03": "time", "H04": "subject", "H05": "teacher", "H06": "subject",
             "H07": "time", "H08": "teacher", "H09": "time", "H10": "room"}
_SOFT_CAT = {"S11": "time", "S12": "time", "S13": "teacher", "S14": "teacher", "S15": "subject", "S16": "subject",
             "S17": "room", "S18": "room", "S19": "subject", "S20": "time", "SC": "time"}

CORE_HARD = [{"id": k, "name": v, "category": _HARD_CAT[k], "kind": "hard", "enabled": True, "locked": True,
              "solver": "engine/solver.py _Builder.hard()", "validator": "engine/schedule_validator.py"}
             for k, v in HARD_LABELS.items()]
CORE_SOFT = [{"id": k, "name": SOFT_LABELS[k], "category": _SOFT_CAT[k], "kind": "soft",
              "solver": "engine/solver.py _Builder.soft()", "validator": "engine/metrics.py"} for k in SOFT_IDS]


def registry_overview(cfg: SolverConfig | None = None) -> dict[str, Any]:
    cfg = cfg or SolverConfig()
    w = cfg.weights()
    return {
        "hard": [{**c, "category_th": CATEGORIES[c["category"]]} for c in CORE_HARD],
        "soft": [{**c, "category_th": CATEGORIES[c["category"]], "weight": w[c["id"]], "enabled": w[c["id"]] > 0}
                 for c in CORE_SOFT],
        "dynamic_types": [t.meta() for t in sorted(REGISTRY.values(), key=lambda t: (t.category, t.type))],
    }
