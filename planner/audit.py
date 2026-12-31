"""Re-check committed outputs without re-solving any optimization problem."""

import json
import math
import tempfile
from pathlib import Path

from .benchmark import write_results
from .model import Problem, Slot, makespan
from .replan import disruption
from .scenarios import cases
from .solvers import METHODS
from .validator import validate


def audit(folder):
    folder = Path(folder)
    data = json.loads((folder / "plans.json").read_text())
    meta = data["meta"]
    expected = {
        c.id: c
        for size in meta["sizes"]
        for seed in range(meta["seeds"])
        for c in cases(size, seed)
    }
    counts = {"cases": 0, "attempts": 0, "valid": 0, "rejected": 0, "no_schedule": 0}
    for c in data["cases"]:
        key = c["id"]
        ref = expected.pop(key)
        p = Problem.from_dict(c["problem"])
        previous = tuple(Slot(**s) for s in c["reference"])

        def require(cond, message, key=key):
            if not cond:
                raise ValueError(f"{key}: {message}")

        require(
            p == ref.problem
            and previous == ref.reference
            and c["source"] == ref.source,
            "snapshot mismatch",
        )
        require(
            c["kind"] == ref.kind and c["detail"] == ref.detail, "incident mismatch"
        )
        require(set(c["results"]) == set(METHODS), "missing method")
        counts["cases"] += 1
        proven = set()
        lower = []
        good = []
        impossible = False
        for method, out in c["results"].items():
            r = out["row"]
            counts["attempts"] += 1
            require(
                r["case"] == key
                and r["method"] == method
                and r["tasks"] == len(p.tasks)
                and r["size"] == c["size"] == ref.size
                and r["seed"] == c["seed"] == ref.seed
                and r["event"] == ref.kind,
                "metadata mismatch",
            )
            require(math.isfinite(r["ms"]) and r["ms"] > 0, "missing timing")
            slots = tuple(Slot(**s) for s in out["plan"])
            state = r["status"]
            if not slots:
                require(
                    state in ("INFEASIBLE", "NO_PLAN") and method in ("MILP", "CP-SAT"),
                    "empty plan",
                )
                require(not r["valid"] and r["span_s"] is None, "empty plan counted")
                impossible |= state == "INFEASIBLE"
                counts["no_schedule"] += 1
                continue
            errors = validate(p, slots)
            require(
                r["valid"] == (not errors) and r["errors"] == " | ".join(errors),
                "validator mismatch",
            )
            if errors:
                require(state == "REJECTED" and r["span_s"] is None, "invalid release")
                counts["rejected"] += 1
                continue
            counts["valid"] += 1
            span = makespan(slots)
            good.append(span)
            require(
                state in ("OPTIMAL", "FEASIBLE")
                and r["span_s"] == span
                and r["remaining_s"] == span - p.now,
                "wrong makespan",
            )
            if previous:
                for k, v in disruption(p, previous, slots).items():
                    require(r[k] == v, "wrong disruption")
            if r["bound_s"] is not None:
                lower.append(r["bound_s"])
            if state == "OPTIMAL":
                require(abs(r["bound_s"] - span) < 1e-4, "invalid optimal bound")
                proven.add(span)
        require(not (impossible and good), "infeasibility contradicted by a schedule")
        require(
            len(proven) <= 1
            and (not good or max(lower, default=0) <= min(good) + 1e-4),
            "bounds disagree",
        )
    if expected:
        raise ValueError("Missing scenarios")
    with tempfile.TemporaryDirectory() as tmp:
        write_results(tmp, data)
        for name in ("runs.csv", "summary.csv"):
            if (Path(tmp) / name).read_text() != (folder / name).read_text():
                raise ValueError(f"{name} is stale")
    if (folder / "stability.json").exists() != (folder / "stability.csv").exists():
        raise ValueError("Incomplete second pass files")
    if (folder / "stability.json").exists():
        check_stability(folder, data, counts)
    return counts


def check_stability(folder, data, counts):
    from .stability import write_stability_csv

    aux = json.loads((folder / "stability.json").read_text())["cases"]
    eligible = {
        c["id"]: c
        for c in data["cases"]
        if c["kind"] != "base" and c["results"]["CP-SAT"]["row"]["valid"]
    }
    if set(eligible) != set(aux):
        raise ValueError("Missing or stale second pass")
    for key, out in aux.items():
        c = eligible[key]
        primary = c["results"]["CP-SAT"]["row"]
        row = out["row"]
        problem = Problem.from_dict(c["problem"])
        plan = tuple(Slot(**s) for s in out["plan"])
        old = tuple(Slot(**s) for s in c["reference"])
        metrics = disruption(problem, old, plan)
        if any(row[k] != v for k, v in metrics.items()):
            raise ValueError(f"{key}: changed count")
        if (
            row["case"] != key
            or row["size"] != c["size"]
            or row["event"] != c["kind"]
            or row["old_span_s"] != primary["span_s"]
            or row["prior_changed"] != primary["changed"]
            or row["prior_change_pct"] != primary["change_pct"]
            or row["primary_status"] != primary["status"]
            or row["span_s"] != makespan(plan)
            or row["span_s"] > primary["span_s"]
            or (primary["status"] == "OPTIMAL" and row["span_s"] != primary["span_s"])
            or row["changed"] > primary["changed"]
            or row["additional_ms"] < 0
            or abs(row["total_ms"] - row["additional_ms"] - primary["ms"]) > 1e-5
            or row["status"] not in ("OPTIMAL", "FEASIBLE", "FALLBACK")
            or (
                row["status"] == "OPTIMAL"
                and abs(row["changed"] - row["bound_changes"]) > 1e-5
            )
        ):
            raise ValueError(f"{key}: invalid stability metrics")
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "stability.csv"
        write_stability_csv(copy, [out["row"] for out in aux.values()])
        if copy.read_text() != (folder / "stability.csv").read_text():
            raise ValueError("stability.csv is stale")
    counts["second_pass"] = len(aux)
