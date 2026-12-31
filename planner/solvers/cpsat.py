"""OR-Tools CP-SAT model. Every task occupies exactly one alternative."""

from collections import defaultdict

from ortools.sat.python import cp_model as cp

from ..model import Plan, Problem, Slot, makespan
from .common import Result, windows


def solve_cp(
    p: Problem, seconds: float, *, preserve: tuple[Plan, Plan] | None = None
) -> Result:
    """Primary objective is seconds. In the optional second pass the bound counts changes."""
    lo, hi = windows(p)
    if any(lo[k] > hi[k] for k in lo):
        return Result("INFEASIBLE")
    model = cp.CpModel()
    x = {k: model.new_int_var(lo[k], hi[k], k) for k in lo}
    use = {}
    lanes = defaultdict(list)
    span = model.new_int_var(0, p.horizon, "makespan")
    for t in p.tasks:
        i = t.id
        model.add(span >= x[i] + t.duration)
        for j in t.after:
            wait = x[i] - x[j] - p.by_id[j].duration
            model.add(wait >= 0)
            if t.max_wait is not None:
                model.add(wait <= t.max_wait)
        choices = []
        for r in t.machines:
            y = use[i, r] = model.new_bool_var(f"{i}@{r}")
            choices.append(y)
            lanes[r].append(
                model.new_optional_fixed_size_interval_var(
                    x[i], t.duration, y, f"{i}:{r}"
                )
            )
        model.add_exactly_one(choices)
        if i in p.fixed:
            model.add(use[i, p.fixed[i].machine] == 1)
        if t.zone:
            lanes[t.zone].append(model.new_fixed_size_interval_var(x[i], t.duration, i))
    for o in p.calendars:
        lanes[o.machine].append(
            model.new_fixed_size_interval_var(o.start, o.end - o.start, "outage")
        )
    for intervals in lanes.values():
        model.add_no_overlap(intervals)
    if preserve is None:
        model.minimize(span)
    else:
        previous, incumbent = preserve
        start_plan = {s.task: s for s in incumbent}
        model.add(span <= makespan(incumbent))
        model.add_hint(span, makespan(incumbent))
        for s in incumbent:
            model.add_hint(x[s.task], s.start)
            for machine in p.by_id[s.task].machines:
                model.add_hint(use[s.task, machine], int(s.machine == machine))
        changes = []
        for old in previous:
            i = old.task
            if i in p.fixed:
                continue
            delta = model.new_bool_var("changed_" + i)
            # A zero flag preserves BOTH commitments. Minimization forces a tight flag.
            model.add(x[i] == old.start).only_enforce_if(delta.Not())
            model.add(use[i, old.machine] == 1).only_enforce_if(delta.Not())
            model.add_hint(delta, int(start_plan[i] != old))
            changes.append(delta)
        model.minimize(sum(changes))
    solver = cp.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 17
    status = solver.solve(model)
    if status == cp.INFEASIBLE:
        return Result("INFEASIBLE")
    if status == cp.MODEL_INVALID:
        raise RuntimeError(model.validate())
    if status not in (cp.OPTIMAL, cp.FEASIBLE):
        return Result("NO_PLAN")
    plan = []
    for t in p.tasks:
        r = next(r for r in t.machines if solver.value(use[t.id, r]))
        start = solver.value(x[t.id])
        plan.append(Slot(t.id, r, start, start + t.duration))
    return Result(
        "OPTIMAL" if status == cp.OPTIMAL else "FEASIBLE",
        tuple(plan),
        solver.best_objective_bound,
    )
