"""Constraint registry package (Phase 3).

Every module in this package is imported automatically, so a new constraint
type is added by dropping a module here that defines a class decorated with
@register. No change to the core solver, the validator or other types.
"""
from __future__ import annotations

import importlib
import pkgutil

from .base import (REGISTRY, Check, Compiled, ConstraintError, ConstraintInstance, ConstraintType, SolverAdapter,
                   compile_instance, get_type, register)

for _m in pkgutil.iter_modules(__path__):
    if _m.name not in ("base", "engine_hooks", "core", "conflicts"):
        importlib.import_module(f"{__name__}.{_m.name}")

from .conflicts import detect_conflicts  # noqa: E402
from .core import CORE_HARD, CORE_SOFT, registry_overview  # noqa: E402
from .engine_hooks import apply_transforms, attach, compile_set, post_dynamic, score_dynamic, validate_dynamic  # noqa: E402

__all__ = ["REGISTRY", "Check", "Compiled", "ConstraintError", "ConstraintInstance", "ConstraintType", "SolverAdapter",
           "compile_instance", "get_type", "register", "detect_conflicts", "CORE_HARD", "CORE_SOFT", "registry_overview",
           "apply_transforms", "attach", "compile_set", "post_dynamic", "score_dynamic", "validate_dynamic"]
