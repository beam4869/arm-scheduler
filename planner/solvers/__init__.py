"""One validated entry point for all four schedulers."""

from math import isfinite

from ..model import Problem
from ..validator import validate
from .common import Result
from .cpsat import solve_cp
from .dispatch import dispatch
from .milp import solve_mip

METHODS = ("Sequential", "Greedy", "MILP", "CP-SAT")


def solve(p: Problem, method: str, seconds: float = 1.0) -> Result:
    if not isfinite(seconds) or seconds <= 0:
        raise ValueError("Positive time limit required")
    if method in ("Sequential", "Greedy"):
        res = dispatch(p, serial=method == "Sequential")
    elif method == "MILP":
        res = solve_mip(p, seconds)
    elif method == "CP-SAT":
        res = solve_cp(p, seconds)
    else:
        raise ValueError(f"Unknown method {method}")
    if not res.plan:
        return res
    errors = validate(p, res.plan)
    if errors and method in ("MILP", "CP-SAT"):
        raise RuntimeError(f"{method} produced a bad solution: {errors}")
    # Rejected drafts are retained for debugging. Never dispatch them.
    if errors:
        return Result("REJECTED", res.plan, errors=tuple(errors))
    return res
