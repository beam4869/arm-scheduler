"""Optional tie-break. Evaluate separately so the four-way comparison stays fair."""

import json
from dataclasses import asdict
from pathlib import Path
from time import perf_counter_ns

from .benchmark import dump_csv
from .model import Problem, Slot, makespan
from .replan import disruption
from .solvers.cpsat import solve_cp
from .validator import validate


def refine(p, old, first, seconds=1.0):
    before = disruption(p, old, first)
    r = solve_cp(p, seconds, preserve=(old, first))
    if r.status == "INFEASIBLE":
        raise RuntimeError("Phase-one solution contradicts infeasibility")
    if r.plan and validate(p, r.plan):
        raise RuntimeError("Invalid tie-break candidate")
    candidate = r.plan or first
    after = disruption(p, old, candidate)
    if makespan(candidate) > makespan(first):
        raise RuntimeError("Makespan cap violated")
    if after["changed"] > before["changed"] or not r.plan:
        return first, "FALLBACK", r.bound
    return candidate, r.status, r.bound


def study(folder, seconds=1.0):
    folder = Path(folder)
    dataset = json.loads((folder / "plans.json").read_text())
    rows = []
    records = {}
    for c in dataset["cases"]:
        primary = c["results"]["CP-SAT"]
        row = primary["row"]
        if c["kind"] == "base" or not row["valid"]:
            continue
        p = Problem.from_dict(c["problem"])
        old = tuple(Slot(**s) for s in c["reference"])
        first = tuple(Slot(**s) for s in primary["plan"])
        start = perf_counter_ns()
        plan, status, bound = refine(p, old, first, seconds)
        ms = round((perf_counter_ns() - start) / 1e6, 6)
        d = disruption(p, old, plan)
        rec = dict(
            case=c["id"],
            event=c["kind"],
            size=c["size"],
            status=status,
            primary_status=row["status"],
            additional_ms=ms,
            total_ms=round(ms + row["ms"], 6),
            old_span_s=row["span_s"],
            span_s=makespan(plan),
            prior_changed=row["changed"],
            prior_change_pct=row["change_pct"],
            bound_changes=bound,
            **d,
        )
        rows.append(rec)
        records[c["id"]] = {"row": rec, "plan": [asdict(s) for s in plan]}
    write_stability_csv(folder / "stability.csv", rows)
    (folder / "stability.json").write_text(
        json.dumps({"seconds": seconds, "cases": records}, separators=(",", ":")) + "\n"
    )
    return rows


def write_stability_csv(path, rows):
    """A short search may produce zero incumbents. Preserve a readable schema."""
    if rows:
        dump_csv(path, rows)
    else:
        path.write_text(
            "case,event,size,status,primary_status,additional_ms,total_ms,old_span_s,"
            "span_s,prior_changed,prior_change_pct,bound_changes,eligible,changed,"
            "swaps,change_pct,shift_s\n",
            encoding="utf-8",
        )
