"""Result contract and time bounds shared by both exact formulations."""

from dataclasses import dataclass

from ..model import Plan, Problem


@dataclass(frozen=True)
class Result:
    status: str
    plan: Plan = ()
    bound: float | None = None
    errors: tuple[str, ...] = ()

    @property
    def valid(self):
        return (
            self.status in ("FEASIBLE", "OPTIMAL")
            and bool(self.plan)
            and not self.errors
        )


def windows(p: Problem):
    """Earliest and latest start by precedence, release, deadline and committed work."""
    early = {}
    late = {}
    for k in p.topological:
        t = p.by_id[k]
        early[k] = max(
            [t.release, 0 if k in p.fixed else p.now]
            + [early[j] + p.by_id[j].duration for j in t.after]
        )
        late[k] = (
            min(t.deadline if t.deadline is not None else p.horizon, p.horizon)
            - t.duration
        )
        if k in p.fixed:
            early[k] = max(early[k], p.fixed[k].start)
            late[k] = min(late[k], p.fixed[k].start)
    for k in reversed(p.topological):
        for a in p.by_id[k].after:
            late[a] = min(late[a], late[k] - p.by_id[a].duration)
    return early, late
