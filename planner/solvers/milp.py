"""SCIP disjunctive MILP with pair-specific relaxations and precedence pruning."""

from collections import defaultdict
from itertools import combinations

from ortools.linear_solver import pywraplp as lp

from ..model import Problem, Slot
from .common import Result, windows


def solve_mip(p: Problem, seconds: float) -> Result:
    lo, hi = windows(p)
    if any(lo[k] > hi[k] for k in lo):
        return Result("INFEASIBLE")
    model = lp.Solver.CreateSolver("SCIP")
    if model is None:
        raise RuntimeError("This OR-Tools build lacks SCIP")
    model.SetNumThreads(1)
    model.SetTimeLimit(max(1, round(seconds * 1000)))
    x = {k: model.IntVar(lo[k], hi[k], k) for k in lo}
    use = {}
    lanes = defaultdict(list)
    ancestors = {}
    span = model.IntVar(0, p.horizon, "makespan")
    for i in p.topological:
        t = p.by_id[i]
        ancestors[i] = set(t.after)
        model.Add(span >= x[i] + t.duration)
        for j in t.after:
            ancestors[i].update(ancestors[j])
            wait = x[i] - x[j] - p.by_id[j].duration
            model.Add(wait >= 0)
            if t.max_wait is not None:
                model.Add(wait <= t.max_wait)
        for r in t.machines:
            use[i, r] = model.BoolVar(f"{i}@{r}")
            lanes[r].append((i, use[i, r]))
        model.Add(sum(use[i, r] for r in t.machines) == 1)
        if i in p.fixed:
            model.Add(use[i, p.fixed[i].machine] == 1)
        if t.zone:
            lanes[t.zone].append((i, 1))

    for r, items in lanes.items():
        for (i, yi), (j, yj) in combinations(items, 2):
            if i in ancestors[j] or j in ancestors[i]:
                continue
            a, b = p.by_id[i].duration, p.by_id[j].duration
            if hi[i] + a <= lo[j] or hi[j] + b <= lo[i]:
                continue
            # One side of the disjunction is active iff both tasks choose r.
            before = model.BoolVar("")
            model.Add(x[i] + a - x[j] <= (hi[i] + a - lo[j]) * (3 - yi - yj - before))
            model.Add(x[j] + b - x[i] <= (hi[j] + b - lo[i]) * (2 - yi - yj + before))
        for o in p.calendars:
            if o.machine != r:
                continue
            for i, yi in items:
                a = p.by_id[i].duration
                if hi[i] + a <= o.start or lo[i] >= o.end:
                    continue
                before = model.BoolVar("")
                model.Add(
                    x[i] + a - o.start <= (hi[i] + a - o.start) * (2 - yi - before)
                )
                model.Add(o.end - x[i] <= (o.end - lo[i]) * (1 - yi + before))
    model.Minimize(span)
    status = model.Solve()
    if status == lp.Solver.INFEASIBLE:
        return Result("INFEASIBLE")
    if status == lp.Solver.NOT_SOLVED:
        return Result("NO_PLAN")
    if status not in (lp.Solver.FEASIBLE, lp.Solver.OPTIMAL):
        raise RuntimeError(f"Unexpected SCIP status {status}")
    plan = []
    for t in p.tasks:
        r = next(r for r in t.machines if use[t.id, r].solution_value() > 0.5)
        start = round(x[t.id].solution_value())
        plan.append(Slot(t.id, r, start, start + t.duration))
    return Result(
        "OPTIMAL" if status == lp.Solver.OPTIMAL else "FEASIBLE",
        tuple(plan),
        model.Objective().BestBound(),
    )
