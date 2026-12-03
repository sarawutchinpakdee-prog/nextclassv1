"""Challenge simulation framework (Phase 3). Developer/test tool, not a production feature:
no random draw, no challenge dashboard. Results never touch the source dataset or the current schedule."""
from .runner import run_scenarios, run_constraints
from .scenarios import INFEASIBLE_SCENARIOS, SCENARIOS, Scenario, get_scenarios, scenario_constraints

__all__ = ["run_scenarios", "run_constraints", "SCENARIOS", "INFEASIBLE_SCENARIOS", "Scenario", "get_scenarios",
           "scenario_constraints"]
