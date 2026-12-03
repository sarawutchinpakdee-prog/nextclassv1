"""Developer CLI: run Lucky Challenge scenarios with the real CP-SAT solver.

  python scripts/run_challenges.py                 # LC01–LC16 one by one on the challenge dataset
  python scripts/run_challenges.py LC01 LC05 --combine
  python scripts/run_challenges.py --infeasible    # the infeasible test scenarios
  python scripts/run_challenges.py --time 10 --workers 8

Reads sample_data/challenge/*.csv; never touches the database.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.engine import SolverConfig  # noqa: E402
from app.services import CHALLENGE_DIR, records_from_folder  # noqa: E402
from app.simulation import INFEASIBLE_SCENARIOS, SCENARIOS, run_scenarios  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--combine", action="store_true")
    ap.add_argument("--infeasible", action="store_true")
    ap.add_argument("--time", type=float, default=20)  # Phase 5: the challenge dataset needs ~12-15 s
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    ids = a.ids or (list(INFEASIBLE_SCENARIOS) if a.infeasible else list(SCENARIOS))
    cfg = SolverConfig(time_limit_seconds=a.time, num_workers=a.workers, diagnosis_time_limit_seconds=a.time)
    recs = records_from_folder(CHALLENGE_DIR)
    print(f"{'scenario':<28}{'solver':<12}{'hard':<7}{'before':>8}{'after':>8}{'time':>8}  expect/ok")
    for r in run_scenarios(recs, ids, cfg, combine=a.combine):
        ok = r.get("passed_expectation")
        print(f"{r['label']:<28}{str(r.get('solver_status')):<12}{str(r.get('hard_passed')):<7}"
              f"{str(r.get('score_before')):>8}{str(r.get('score_after')):>8}{str(r.get('runtime_seconds')):>8}  "
              f"{r.get('expect')}/{'PASS' if ok else ('-' if ok is None else 'FAIL')}")
        for f in r.get("conflict_detection") or []:
            print("    conflict:", f["message"])
        for c in (r.get("diagnostics") or {}).get("proven_conflicts", []):
            print("    proven  :", c["message"])
        if r.get("error"):
            print("    rejected:", r["error"])


if __name__ == "__main__":
    main()
