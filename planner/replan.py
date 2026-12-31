"""Construct a snapshot at the incident time without modifying the reference plan."""

from dataclasses import replace

from .model import Outage, Plan, Problem, Task
from .validator import validate


def incident(
    base: Problem,
    old: Plan,
    now: int,
    *,
    outage: Outage | None = None,
    delay: tuple[str, int] | None = None,
    added: tuple[Task, ...] = (),
) -> Problem:
    """Keep completed and in-flight work fixed. A delay extends its observed end."""
    if validate(base, old) or now < base.now:
        raise ValueError("Need a valid reference plan and a monotone clock")
    tasks = dict(base.by_id)
    fixed = {s.task: s for s in old if s.start < now}
    if delay:
        key, extra = delay
        if (
            key not in fixed
            or fixed[key].end <= now
            or type(extra) is not int
            or extra <= 0
        ):
            raise ValueError("Delay must extend a running operation")
        tasks[key] = replace(tasks[key], duration=tasks[key].duration + extra)
        fixed[key] = replace(fixed[key], end=fixed[key].end + extra)
    if outage:
        if outage.start < now:
            raise ValueError("New outage is in the past")
        for s in fixed.values():
            if (
                outage.machine in (s.machine, tasks[s.task].zone)
                and s.end > outage.start
            ):
                raise ValueError("A running task cannot be interrupted by an outage")
    if any(t.release < now for t in added):
        raise ValueError("New work cannot arrive in the past")
    return Problem(
        tuple(tasks.values()) + added,
        now,
        tuple(fixed.values()),
        base.outages + ((outage,) if outage else ()),
    )


def disruption(p: Problem, old: Plan, new: Plan) -> dict:
    """Compare only original, unstarted operations. Added work has no prior commitment."""
    if validate(p, new):
        raise ValueError("Disruption is undefined for an invalid plan")
    before = {s.task: s for s in old if s.task not in p.fixed}
    pairs = [(before[s.task], s) for s in new if s.task in before]
    n = len(pairs)
    changed = sum((a.start, a.machine) != (b.start, b.machine) for a, b in pairs)
    return {
        "eligible": n,
        "changed": changed,
        "swaps": sum(a.machine != b.machine for a, b in pairs),
        "change_pct": 100 * changed / n if n else None,
        "shift_s": sum(abs(b.start - a.start) for a, b in pairs) / n if n else None,
    }
