"""Immutable specifications. Intervals are [start, end) in integer seconds."""

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from functools import cached_property
from graphlib import TopologicalSorter


@dataclass(frozen=True)
class Task:
    id: str
    job: str
    duration: int
    machines: tuple[str, ...]
    after: tuple[str, ...] = ()
    zone: str | None = None
    release: int = 0
    deadline: int | None = None
    max_wait: int | None = None


@dataclass(frozen=True)
class Slot:
    task: str
    machine: str
    start: int
    end: int


@dataclass(frozen=True)
class Outage:
    machine: str
    start: int
    end: int


Plan = tuple[Slot, ...]


def makespan(plan: Iterable[Slot]) -> int:
    return max((s.end for s in plan), default=0)


def natural(n) -> bool:
    return type(n) is int and n >= 0


@dataclass(frozen=True)
class Problem:
    tasks: tuple[Task, ...]
    now: int = 0
    frozen: Plan = ()
    outages: tuple[Outage, ...] = ()

    def __post_init__(self):
        if (
            not self.tasks
            or len(self.tasks) != len(self.by_id)
            or not natural(self.now)
        ):
            raise ValueError("Expected nonempty unique tasks and nonnegative time")
        zones = set()
        machines = set()
        for t in self.tasks:
            names = (t.id, t.job, *t.machines, *t.after) + (
                () if t.zone is None else (t.zone,)
            )
            if not all(isinstance(i, str) and i.strip() for i in names):
                raise ValueError("Identifiers must be nonempty strings")
            if not t.machines or len(set(t.machines)) != len(t.machines):
                raise ValueError(f"Invalid machines for {t.id}")
            if len(set(t.after)) != len(t.after) or any(
                j not in self.by_id for j in t.after
            ):
                raise ValueError(f"Unknown or duplicate predecessor for {t.id}")
            if not natural(t.duration) or not t.duration or not natural(t.release):
                raise ValueError(f"Invalid duration or release for {t.id}")
            if any(v is not None and not natural(v) for v in (t.deadline, t.max_wait)):
                raise ValueError(f"Invalid time window for {t.id}")
            if t.zone:
                zones.add(t.zone)
            machines.update(t.machines)
        if machines & zones:
            raise ValueError("Give machines and zones disjoint names")
        if len(self.topological) != len(self.tasks):
            raise ValueError("Invalid precedence graph")
        if len(self.fixed) != len(self.frozen):
            raise ValueError("Duplicate frozen operation")
        for s in self.frozen:
            t = self.by_id.get(s.task)
            if (
                t is None
                or s.machine not in t.machines
                or not natural(s.start)
                or not natural(s.end)
                or s.start >= self.now
                or s.end - s.start != t.duration
                or s.start < t.release
                or not set(t.after) <= self.fixed.keys()
            ):
                raise ValueError(f"Invalid frozen operation {s.task}")
        for o in self.outages:
            if (
                o.machine not in machines | zones
                or not natural(o.start)
                or not natural(o.end)
                or o.start >= o.end
            ):
                raise ValueError(f"Invalid outage {o}")

    @cached_property
    def by_id(self):
        return {t.id: t for t in self.tasks}

    @cached_property
    def fixed(self):
        return {s.task: s for s in self.frozen}

    @cached_property
    def topological(self):
        return tuple(
            TopologicalSorter({t.id: t.after for t in self.tasks}).static_order()
        )

    @cached_property
    def horizon(self):
        # After all external events a feasible schedule never needs inserted idle time.
        return max(
            self.now,
            makespan(self.frozen),
            *(t.release for t in self.tasks),
            *(o.end for o in self.outages),
        ) + sum(t.duration for t in self.tasks if t.id not in self.fixed)

    @cached_property
    def calendars(self):
        """Merge overlapping outages on the same resource."""
        result = []
        for o in sorted(self.outages, key=lambda o: (o.machine, o.start)):
            if result and result[-1].machine == o.machine and result[-1].end >= o.start:
                last = result.pop()
                o = Outage(o.machine, last.start, max(last.end, o.end))
            result.append(o)
        return tuple(result)

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        def task(row):
            return Task(
                **{
                    **row,
                    "machines": tuple(row["machines"]),
                    "after": tuple(row.get("after", ())),
                }
            )

        return cls(
            tuple(map(task, data["tasks"])),
            data.get("now", 0),
            tuple(Slot(**r) for r in data.get("frozen", ())),
            tuple(Outage(**r) for r in data.get("outages", ())),
        )
