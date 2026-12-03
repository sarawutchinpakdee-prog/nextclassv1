"""Next Class scheduling engine (Phase 2).

Pure Python; no FastAPI or SQLAlchemy imports. The backend builds a
`Problem` from the database and calls `solve()`; the result is checked by the
independent `schedule_validator` before it can be marked as ready.
"""
from .config import SolverConfig
from .problem import Problem
from .solver import SolveResult, solve

__all__ = ["Problem", "SolveResult", "SolverConfig", "solve"]
