"""Solver-independent checks. Reconstruct every occupancy interval from the output."""

from collections import defaultdict

from .model import Plan, Problem


def validate(problem: Problem, plan: Plan) -> list[str]:
    errors = []
    visited = {}
    occupancy = defaultdict(list)
    for s in plan:
        k = s.task
        if k not in problem.by_id:
            errors.append(f"unknown task {k}")
            continue
        if k in visited:
            errors.append(f"duplicate task {k}")
            continue
        if type(s.start) is not int or type(s.end) is not int:
            errors.append(f"{k}: noninteger interval")
            continue
        visited[k] = s
        t = problem.by_id[k]
        if s.machine not in t.machines:
            errors.append(f"{k}: ineligible machine {s.machine}")
        if s.end - s.start != t.duration:
            errors.append(f"{k}: wrong duration")
        if s.start < t.release:
            errors.append(f"{k}: before release")
        if t.deadline is not None and s.end > t.deadline:
            errors.append(
                f"{k}: deadline {t.deadline}s missed by {s.end - t.deadline}s"
            )
        if k in problem.fixed:
            if s != problem.fixed[k]:
                errors.append(f"{k}: frozen task moved")
        elif s.start < problem.now:
            errors.append(f"{k}: starts in the past")
        for r in (s.machine, t.zone):
            if r is None:
                continue
            occupancy[r].append((s.start, s.end, k))
            for o in problem.outages:
                if o.machine == r and s.start < o.end and s.end > o.start:
                    errors.append(f"{k}: overlaps outage on {r}")
    for t in problem.tasks:
        if t.id not in visited:
            errors.append(f"missing task {t.id}")
            continue
        for parent in t.after:
            if parent not in visited:
                continue
            wait = visited[t.id].start - visited[parent].end
            if wait < 0:
                errors.append(f"{t.id}: precedence violation after {parent}")
            if t.max_wait is not None and wait > t.max_wait:
                errors.append(
                    f"{t.id}: waited {wait}s after {parent}, limit {t.max_wait}s"
                )
    for resource, slots in occupancy.items():
        right = -1
        owner = None
        for a, b, k in sorted(slots):
            if a < right:
                errors.append(f"{resource}: overlap between {owner} and {k}")
            if b > right:
                right, owner = b, k
    return errors
