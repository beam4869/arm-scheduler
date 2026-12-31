"""Single-process, paired experiments. The timer stops after validation."""

import csv
import json
import math
import platform
import random
import statistics
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import ortools
from ortools.linear_solver import pywraplp

from .model import makespan
from .replan import disruption
from .scenarios import cases
from .solvers import METHODS, solve
from .validator import validate


def timed(problem, method, budget):
    start = time.perf_counter_ns()
    r = solve(problem, method, budget)
    elapsed = (time.perf_counter_ns() - start) / 1e6
    return r, round(elapsed, 6)


def run_case(c, budget):
    # Alternating solver order avoids always handing a cold process to one method.
    order = list(METHODS)
    random.Random(c.id).shuffle(order)
    results = {}
    for method in order:
        r, elapsed = timed(c.problem, method, budget)
        span = makespan(r.plan) if r.valid else None
        metrics = (
            disruption(c.problem, c.reference, r.plan)
            if r.valid and c.reference
            else {}
        )
        row = dict(
            case=c.id,
            size=c.size,
            seed=c.seed,
            event=c.kind,
            tasks=len(c.problem.tasks),
            method=method,
            status=r.status,
            valid=r.valid,
            ms=elapsed,
            span_s=span,
            remaining_s=span - c.problem.now if span is not None else None,
            bound_s=round(r.bound, 6) if r.bound is not None else None,
            gap_pct=round(max(0, 100 * (span - r.bound) / span), 6)
            if r.bound is not None
            else None,
            errors=" | ".join(r.errors),
            **metrics,
        )
        results[method] = {"row": row, "plan": [asdict(s) for s in r.plan]}
    return {
        "id": c.id,
        "kind": c.kind,
        "detail": c.detail,
        "seed": c.seed,
        "size": c.size,
        "reference": [asdict(s) for s in c.reference],
        "source": c.source,
        "problem": c.problem.to_dict(),
        "results": results,
    }


def stats(rows):
    """Return distributions and paired quality on the same instance IDs."""
    common = {r["case"] for r in rows} - {r["case"] for r in rows if not r["valid"]}

    def avg(items, key):
        vs = [r[key] for r in items if r.get(key) is not None]
        return round(statistics.mean(vs), 4) if vs else None

    for method in METHODS:
        a = [r for r in rows if r["method"] == method]
        times = sorted(r["ms"] for r in a)
        good = [r for r in a if r["valid"]]
        paired = [r for r in a if r["case"] in common]
        yield {
            "method": method,
            "attempts": len(a),
            "valid": len(good),
            "optimal": sum(r["status"] == "OPTIMAL" for r in a),
            "infeasible": sum(r["status"] == "INFEASIBLE" for r in a),
            "no_plan": sum(r["status"] == "NO_PLAN" for r in a),
            "rejected": sum(r["status"] == "REJECTED" for r in a),
            "median_ms": round(statistics.median(times), 6),
            "p95_ms": times[math.ceil(0.95 * len(times)) - 1],
            "mean_valid_s": avg(good, "span_s"),
            "paired_n": len(common),
            "paired_mean_s": avg(paired, "span_s"),
            "change_pct": avg(good, "change_pct"),
            "shift_s": avg(good, "shift_s"),
        }


def dump_csv(path, rows):
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def cpu_name():
    path = Path("/proc/cpuinfo")
    if path.is_file():
        for ln in path.read_text().splitlines():
            if ln.startswith("model name"):
                return ln.partition(":")[2].strip()
    return platform.processor() or platform.machine()


def write_results(folder, bundle):
    folder = Path(folder)
    folder.mkdir(exist_ok=True, parents=True)
    (folder / "plans.json").write_text(
        json.dumps(bundle, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    rows = [v["results"][m]["row"] for v in bundle["cases"] for m in METHODS]
    dump_csv(folder / "runs.csv", rows)
    summaries = []
    for size in [0] + bundle["meta"]["sizes"]:
        for event in ("all", "base", "repair", "outage", "delay", "rush"):
            group = [
                r
                for r in rows
                if (not size or r["size"] == size)
                and (
                    event == "all"
                    or event == r["event"]
                    or (event == "repair" and r["event"] != "base")
                )
            ]
            if group:
                for row in stats(group):
                    summaries.append(dict(size=size or "all", event=event, **row))
    dump_csv(folder / "summary.csv", summaries)


def benchmark(folder, sizes=(3, 5, 8, 12), seeds=12, seconds=1.0):
    if len(set(sizes)) != len(sizes) or not sizes or seeds < 1:
        raise ValueError("Provide distinct job counts and at least one seed")
    meta = {
        "sizes": list(sizes),
        "seeds": seeds,
        "seconds": seconds,
        "cpu": cpu_name(),
        "platform": platform.system() + " " + platform.machine(),
        "python": platform.python_version(),
        "ortools": ortools.__version__,
        "mip": pywraplp.Solver.CreateSolver("SCIP").SolverVersion(),
        "threads": 1,
        "date": datetime.now(UTC).date().isoformat(),
    }
    warm = cases(3, 999)[0]
    for m in METHODS:
        timed(warm.problem, m, seconds)
    batch = [
        family for n in sizes for seed in range(seeds) for family in cases(n, seed)
    ]
    random.Random(4869).shuffle(batch)
    records = []
    for i, c in enumerate(batch):
        if c.reference and validate(cases(c.size, c.seed)[0].problem, c.reference):
            raise RuntimeError(f"Bad reference in {c.id}")
        rec = run_case(c, seconds)
        records.append(rec)
        if i % 10 == 9 or i == len(batch) - 1:
            print(f"Validated {i + 1}/{len(batch)} cases", flush=True)
    bundle = {"meta": meta, "cases": sorted(records, key=lambda r: r["id"])}
    write_results(folder, bundle)
    return bundle
