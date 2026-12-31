"""Exercise the release pipeline with small, independently checked runs."""

import csv
import json
import sys
from pathlib import Path

import pytest

from planner.__main__ import main
from planner.audit import audit
from planner.benchmark import benchmark
from planner.model import Problem, Slot, makespan
from planner.replan import disruption
from planner.report import render
from planner.scenarios import cases
from planner.solvers import solve
from planner.solvers.common import Result
from planner.stability import refine, study
from planner.validator import validate

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def cli(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["planner", *map(str, args)])
    return main()


def test_replan_cli(monkeypatch, tmp_path):
    dest = tmp_path / "solution.json"
    assert (
        cli(
            monkeypatch,
            "replan",
            EXAMPLES / "cell.json",
            EXAMPLES / "before.json",
            EXAMPLES / "failure.json",
            "--stabilize",
            "--output",
            dest,
        )
        == 0
    )
    payload = json.loads(dest.read_text())
    p = Problem.from_dict(payload["problem"])
    assert payload["valid"] and payload["status"] == "OPTIMAL"
    for source in [payload, payload["stability"]]:
        slots = tuple(Slot(**x) for x in source["plan"])
        assert not validate(p, slots)
        assert makespan(slots) == 10
        assert source["disruption"]["changed"] == 2
    assert cli(monkeypatch, "validate", dest, dest) == 0


def test_lexicographic_objective():
    # Different optimal primary schedules may be returned on different builds.
    case = cases(5, 3)[1]
    p, original = case.problem, case.reference
    first = solve(p, "CP-SAT")
    assert first.status == "OPTIMAL"
    second, status, bound = refine(p, original, first.plan)
    assert status == "OPTIMAL"
    assert not validate(p, second)
    assert makespan(second) == makespan(first.plan)
    assert disruption(p, original, second)["changed"] == bound == 1
    assert bound <= disruption(p, original, first.plan)["changed"]


def test_refinement_handles_timeout(monkeypatch):
    c = cases(3, 0)[2]
    first = solve(c.problem, "CP-SAT")
    assert first.valid
    monkeypatch.setattr("planner.stability.solve_cp", lambda *a, **k: Result("NO_PLAN"))
    plan, status, _ = refine(c.problem, c.reference, first.plan)
    assert plan == first.plan and status == "FALLBACK"


def test_round_trip_benchmark_and_export(monkeypatch, tmp_path):
    assert (
        cli(monkeypatch, "benchmark", "--seeds", 1, "--sizes", 3, "--out", tmp_path)
        == 0
    )
    counts = audit(tmp_path)
    assert counts["cases"] == 4 and counts["attempts"] == 16
    assert counts["second_pass"] > 0
    assert (tmp_path / "index.html").is_file()
    path = tmp_path / "replay-zh.html"
    render(tmp_path, path, "zh")
    text = path.read_text(encoding="utf-8")
    assert '<html lang="zh">' in text and "03-000-outage" in text
    assert "@@DATA@@" not in text and "<script src=" not in text
    # The UI exports the whole case. The CLI reads its embedded problem.
    data = json.loads((tmp_path / "plans.json").read_text())
    chosen = next(c for c in data["cases"] if c["kind"] == "base")
    (tmp_path / "case.json").write_text(json.dumps(chosen))
    assert (
        cli(
            monkeypatch,
            "solve",
            tmp_path / "case.json",
            "--output",
            tmp_path / "plan.json",
        )
        == 0
    )
    assert (
        cli(monkeypatch, "validate", tmp_path / "case.json", tmp_path / "plan.json")
        == 0
    )
    with (tmp_path / "runs.csv").open() as f:
        assert len(list(csv.DictReader(f))) == 16
    (tmp_path / "runs.csv").write_text("stale")
    with pytest.raises(ValueError, match="runs.csv is stale"):
        audit(tmp_path)


def test_missing_cp_incumbents(monkeypatch, tmp_path):
    def no_cp(p, method, seconds):
        if method == "CP-SAT":
            return Result("NO_PLAN")
        return solve(p, method, seconds)

    monkeypatch.setattr("planner.benchmark.solve", no_cp)
    benchmark(tmp_path, [3], 1)
    assert study(tmp_path) == []
    assert audit(tmp_path)["second_pass"] == 0
    with (tmp_path / "stability.csv").open() as f:
        assert "changed" in next(csv.reader(f))


def test_audit_rejects_tampered_plan(tmp_path):
    bundle = benchmark(tmp_path, [3], 1)
    base = next(c for c in bundle["cases"] if c["kind"] == "base")
    base["results"]["CP-SAT"]["plan"][0]["end"] += 1
    (tmp_path / "plans.json").write_text(json.dumps(bundle))
    with pytest.raises(ValueError, match="validator mismatch"):
        audit(tmp_path)
