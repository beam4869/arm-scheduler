"""Two deterministic baselines. There is no backtracking or schedule repair."""

from collections import defaultdict

from ..model import Problem, Slot, makespan
from .common import Result, windows


def first_gap(ready, duration, busy):
    for left, right in sorted(busy):
        if ready + duration <= left:
            break
        ready = max(ready, right)
    return ready


def dispatch(p: Problem, serial: bool) -> Result:
    booked = defaultdict(list)

    def reserve(s):
        booked[s.machine].append((s.start, s.end))
        z = p.by_id[s.task].zone
        if z:
            booked[z].append((s.start, s.end))

    for o in p.outages:
        booked[o.machine].append((o.start, o.end))
    done = dict(p.fixed)
    for s in p.frozen:
        reserve(s)
    cursor = max(p.now, makespan(p.frozen)) if serial else p.now
    pending = [t for t in p.tasks if t.id not in done]
    _, latest = windows(p)
    while pending:
        candidates = []
        for i, t in enumerate(pending):
            if any(k not in done for k in t.after):
                continue
            ends = [done[k].end for k in t.after]
            ready = max([cursor, t.release] + ends)
            limit = latest[t.id]
            if t.max_wait is not None and ends:
                limit = min(limit, min(ends) + t.max_wait)
            for r in t.machines[:1] if serial else t.machines:
                start = first_gap(ready, t.duration, booked[r] + booked.get(t.zone, []))
                candidates.append((start, limit - start, -t.duration, i, r))
            if serial:
                break
        start, _, _, i, r = min(candidates)
        t = pending.pop(i)
        s = Slot(t.id, r, start, start + t.duration)
        reserve(s)
        done[t.id] = s
        if serial:
            cursor = s.end
    return Result("FEASIBLE", tuple(done.values()))
