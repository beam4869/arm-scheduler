"""Small hand-checked cases, brute force oracles and regression checks."""

import json
from dataclasses import replace
from itertools import product
from pathlib import Path
from random import Random

import pytest

from planner.model import Outage, Problem, Slot, Task, makespan
from planner.replan import disruption, incident
from planner.scenarios import cases
from planner.solvers import METHODS, solve
from planner.validator import validate

ROOT = Path(__file__).resolve().parents[1]
EXACT = ("MILP", "CP-SAT")


def example():
    def read(name):
        return json.loads((ROOT / "examples" / (name + ".json")).read_text())

    p = Problem.from_dict(read("cell"))
    old = tuple(Slot(**s) for s in read("before")["plan"])
    return p, old, incident(p, old, 4, outage=Outage("Arm A", 4, 7))


@pytest.mark.parametrize("method", METHODS)
def test_cell(method):
    p, old, recovery = example()
    assert not validate(p, old)
    r = solve(recovery, method)
    if method == "Sequential":
        assert not r.valid and r.status == "REJECTED" and "deadline" in r.errors[0]
        return
    assert r.valid and makespan(r.plan) == 10
    assert set(recovery.frozen) <= set(r.plan)
    assert Slot("J01.move", "Arm B", 5, 7) in r.plan
    assert Slot("J02.move", "Arm B", 7, 10) in r.plan
    assert disruption(recovery, old, r.plan) == {
        "eligible": 2,
        "changed": 2,
        "change_pct": 100,
        "swaps": 1,
        "shift_s": 1,
    }
    if method in EXACT:
        assert r.bound == 10 and r.status == "OPTIMAL"


@pytest.mark.parametrize("attr", ["duration", "release", "deadline", "max_wait"])
def test_bad_numbers(attr):
    with pytest.raises(ValueError):
        Problem((replace(Task("a", "a", 2, ("x",)), **{attr: -1}),))


@pytest.mark.parametrize(
    "tasks",
    [
        (Task("a", "1", 2, ()),),
        (Task("a", "1", 2, ("x",), after=("z",)),),
        (
            Task("a", "1", 2, ("x",), after=("b",)),
            Task("b", "1", 2, ("y",), after=("a",)),
        ),
        (Task("a", "1", 2, ("x",)), Task("a", "1", 2, ("y",))),
        (Task("a", "1", 2, ("x",), zone="x"),),
    ],
)
def test_bad_graph(tasks):
    with pytest.raises(ValueError):
        Problem(tasks)


def test_diagnostics():
    p, old, r = example()
    assert "outage" in str(validate(r, old))
    shifted = old[:2] + (replace(old[2], start=7, end=9), old[3])
    errs = str(validate(r, shifted))
    assert "Aisle: overlap" in errs and "deadline" in errs
    for bad, word in [
        (old[:1], "missing"),
        (old + old[:1], "duplicate"),
        (old + (Slot("x", "Arm A", 0, 1),), "unknown"),
    ]:
        assert word in str(validate(p, bad))
    for i, changes, phrase in [
        (0, {"start": 1, "end": 5}, "frozen"),
        (2, {"start": 3, "end": 5}, "past"),
        (2, {"start": 3, "end": 5}, "precedence"),
        (2, {"end": 6.5}, "noninteger"),
        (3, {"start": 5, "end": 8}, "release"),
        (3, {"machine": "Arm A"}, "ineligible"),
        (1, {"end": 3}, "duration"),
        (2, {"machine": "Arm B"}, "Arm B: overlap"),
    ]:
        modified = list(old)
        modified[i] = replace(old[i], **changes)
        assert phrase in str(validate(r, tuple(modified)))
    with pytest.raises(ValueError):
        disruption(r, old, shifted)


def test_delay_and_outage_semantics():
    p, old, _ = example()
    q = incident(p, old, 4, delay=("J02.load", 3))
    assert q.fixed["J02.load"].end == 8
    assert q.by_id["J02.load"].duration == 8 and old[1].end == 5
    with pytest.raises(ValueError):
        incident(p, old, 4, outage=Outage("Arm B", 4, 9))
    with pytest.raises(ValueError):
        incident(p, old, 4, delay=("J01.load", 2))
    with pytest.raises(ValueError):
        incident(p, old, 4, added=(Task("new", "a", 1, ("u",)),))


@pytest.mark.parametrize("m", EXACT)
def test_deadline_and_lag_infeasible(m):
    tasks = (
        Task("a", "J", 3, ("x",), deadline=3),
        Task("b", "J", 1, ("y",), after=("a",), max_wait=1, release=5),
    )
    p = Problem(tasks)
    assert "waited" in str(validate(p, (Slot("a", "x", 0, 3), Slot("b", "y", 5, 6))))
    assert solve(p, m).status == "INFEASIBLE"
    assert (
        solve(Problem((Task("c", "C", 1, ("z",), deadline=0),)), m).status
        == "INFEASIBLE"
    )


@pytest.mark.parametrize("m", EXACT)
def test_join_and_merged_blackout(m):
    p = Problem(
        (
            Task("a", "J", 2, ("x",)),
            Task("b", "J", 4, ("y",)),
            Task("c", "J", 1, ("x", "y"), ("a", "b"), zone="Z"),
        ),
        outages=(Outage("Z", 3, 5), Outage("Z", 4, 7)),
    )
    assert p.calendars == (Outage("Z", 3, 7),)
    r = solve(p, m)
    assert r.valid and makespan(r.plan) == 8


def brute(p):
    """Enumerate all starts and machines through a known feasible horizon, no solver code."""
    axes = [
        [
            Slot(t.id, r, k, k + t.duration)
            for r in t.machines
            for k in range(t.release, 7 - t.duration)
        ]
        for t in p.tasks
    ]
    return min(
        (makespan(v) for v in product(*axes) if not validate(p, v)), default=None
    )


@pytest.mark.parametrize("seed", range(12))
def test_small_optimum_against_enumeration(seed):
    rng = Random(seed)
    tasks = tuple(
        Task(
            k,
            k,
            rng.randint(1, 2),
            rng.choice([("A",), ("B",), ("A", "B")]),
            after=("a",) if k == "c" else (),
            zone="Z" if k != "a" else None,
            deadline=6,
            release=rng.randint(0, 2),
            max_wait=2,
        )
        for k in "abc"
    )
    p = Problem(tasks, outages=(Outage("A", 1, 2),))
    optimum = brute(p)
    for m in EXACT:
        r = solve(p, m)
        if optimum is None:
            assert r.status == "INFEASIBLE"
        else:
            assert r.status == "OPTIMAL" and r.bound == optimum == makespan(r.plan)


@pytest.mark.parametrize("seed", [0, 3, 8])
def test_incidents_repeatable(seed):
    batch = cases(5, seed)
    assert batch == cases(5, seed)
    assert [c.kind for c in batch] == ["base", "outage", "delay", "rush"]
    assert batch[1].reference == batch[2].reference == batch[3].reference
    for case in batch:
        p = case.problem
        assert Problem.from_dict(json.loads(json.dumps(p.to_dict()))) == p
        for m in METHODS:
            r = solve(p, m, 0.15)
            if r.valid:
                assert not validate(p, r.plan)
            elif r.plan:
                assert validate(p, r.plan) and r.status == "REJECTED"
