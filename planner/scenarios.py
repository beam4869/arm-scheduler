"""Seeded, synthetic work orders for an inspection cell. No physical robot interface."""

from dataclasses import dataclass, replace
from random import Random

from .model import Outage, Plan, Problem, Task, makespan
from .replan import incident
from .solvers import solve


@dataclass(frozen=True)
class Case:
    id: str
    size: int
    seed: int
    kind: str
    detail: dict
    problem: Problem
    reference: Plan = ()
    source: str = ""


def order(rng, job, release, index):
    def arms():
        if rng.random() < 0.22:
            return (rng.choice(("Arm A", "Arm B")),)
        return ("Arm A", "Arm B")

    load = Task(job + ".load", job, rng.randint(2, 4), arms(), release=release)
    cut = Task(
        job + ".cut",
        job,
        rng.randint(5, 10),
        ("Mill " + str(1 + index % 2),),
        (load.id,),
    )
    move = Task(
        job + ".move",
        job,
        rng.randint(2, 4),
        arms(),
        (cut.id,),
        zone="Aisle",
        max_wait=rng.randint(4, 9),
    )
    check = Task(job + ".check", job, rng.randint(2, 5), ("Gauge",), (move.id,))
    return tuple(replace(t, release=release) for t in (load, cut, move, check))


def cases(n: int, seed: int) -> list[Case]:
    if n < 2:
        raise ValueError("Benchmark requires at least two orders")
    rng = Random(seed * 1009 + n)
    tasks = []
    for i in range(n):
        tasks.extend(
            order(rng, f"J{i + 1:02d}", 0 if not i else rng.randint(0, 2 * n), i)
        )
    base = Problem(tuple(tasks))
    prefix = f"{n:02d}-{seed:03d}"
    out = [Case(prefix + "-base", n, seed, "base", {}, base)]
    source = "Greedy"
    result = solve(base, source)
    if not result.valid:
        source = "Sequential"
        result = solve(base, source)
    if not result.valid:
        raise RuntimeError("Missing reference schedule")
    old = tuple(sorted(result.plan, key=lambda s: (s.start, s.task)))
    span = makespan(old)
    target = max(1, round(span * rng.uniform(0.25, 0.55)))

    def add(kind, detail, p):
        out.append(Case(prefix + "-" + kind, n, seed, kind, detail, p, old, source))

    # A failure is announced just before a pending move starts on an idle arm.
    move = min(
        (s for s in old if s.task.endswith(".move")),
        key=lambda s: abs(s.start - target),
    )
    length = (6, 12, 20)[seed % 3]
    off = Outage(move.machine, move.start, move.start + length)
    add(
        "outage",
        {"resource": move.machine, "seconds": length},
        incident(base, old, move.start, outage=off),
    )

    running = min(
        (s for s in old if s.task.endswith(".cut")),
        key=lambda s: abs((s.start + s.end) / 2 - target),
    )
    now = (running.start + running.end) // 2
    overrun = (3, 7, 13)[seed % 3]
    add(
        "delay",
        {"task": running.task, "seconds": overrun},
        incident(base, old, now, delay=(running.task, overrun)),
    )

    rush = order(rng, "R01", target, n)
    deadline = target + sum(t.duration for t in rush) + (7, 4, 2)[seed % 3]
    rush = rush[:-1] + (replace(rush[-1], deadline=deadline),)
    add(
        "rush",
        {"job": "R01", "deadline": deadline},
        incident(base, old, target, added=rush),
    )
    return out
