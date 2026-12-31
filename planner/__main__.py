"""Command line entry points for local experiments and replay."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .audit import audit
from .benchmark import benchmark
from .model import Outage, Problem, Slot
from .replan import disruption, incident
from .solvers import METHODS, solve
from .stability import refine, study
from .validator import validate


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    cli = argparse.ArgumentParser(prog="python -m planner")
    jobs = cli.add_subparsers(dest="command", required=True)
    for command in ("solve", "validate", "replan"):
        sub = jobs.add_parser(command)
        sub.add_argument("problem", type=Path)
        if command != "solve":
            sub.add_argument("plan", type=Path)
        if command == "replan":
            sub.add_argument("event", type=Path)
            sub.add_argument(
                "--stabilize",
                action="store_true",
                help="CP-SAT only. Spend one more search budget minimizing pending changes.",
            )
        if command != "validate":
            sub.add_argument("--method", choices=METHODS, default="CP-SAT")
            sub.add_argument("--seconds", type=float, default=1)
            sub.add_argument("--output", type=Path)
    bench = jobs.add_parser("benchmark")
    bench.add_argument("--sizes", type=int, nargs="+", default=[3, 5, 8, 12])
    bench.add_argument("--seeds", type=int, default=12)
    bench.add_argument("--seconds", type=float, default=1)
    bench.add_argument("--out", type=Path, default=Path("local-results"))
    for cmd in ("report", "audit"):
        parser = jobs.add_parser(cmd)
        parser.add_argument("folder", type=Path, nargs="?", default=Path("results"))
        if cmd == "report":
            parser.add_argument("--lang", choices=["en", "zh"], default="en")
            parser.add_argument(
                "--output", type=Path, default=Path("local-results/index.html")
            )
    args = cli.parse_args()
    if args.command == "benchmark":
        benchmark(args.out, args.sizes, args.seeds, args.seconds)
        study(args.out, args.seconds)
        print(audit(args.out))
        from .report import render

        render(args.out, args.out / "index.html")
        return 0
    if args.command == "audit":
        print(audit(args.folder))
        return 0
    if args.command == "report":
        from .report import render

        render(args.folder, args.output, args.lang)
        return 0
    payload_in = read(args.problem)
    # A JSON exported from the replay bundles the snapshot, reference and results.
    p = Problem.from_dict(payload_in.get("problem", payload_in))
    if args.command == "replan" and args.stabilize and args.method != "CP-SAT":
        cli.error("--stabilize requires --method CP-SAT")
    if args.command in ("validate", "replan"):
        previous = tuple(Slot(**s) for s in read(args.plan)["plan"])
        if args.command == "validate":
            errors = validate(p, previous)
            print(json.dumps({"valid": not errors, "errors": errors}, indent=2))
            return int(bool(errors))
        event = read(args.event)
        added = ()
        if event.get("added"):
            added = Problem.from_dict({"tasks": event["added"]}).tasks
        p = incident(
            p,
            previous,
            event["now"],
            outage=Outage(**event["outage"]) if "outage" in event else None,
            delay=event.get("delay"),
            added=added,
        )
    result = solve(p, args.method, args.seconds)
    response = dict(**asdict(result), valid=result.valid, problem=p.to_dict())
    if args.command == "replan" and result.valid:
        response["disruption"] = disruption(p, previous, result.plan)
        if args.stabilize:
            revised, status, bound = refine(p, previous, result.plan, args.seconds)
            response["stability"] = {
                "status": status,
                "bound_changes": bound,
                "plan": [asdict(s) for s in revised],
                "disruption": disruption(p, previous, revised),
            }
    payload = json.dumps(response, indent=2) + "\n"
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")
    return int(not result.valid)


if __name__ == "__main__":
    raise SystemExit(main())
