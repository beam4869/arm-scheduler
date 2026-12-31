# Arm Scheduler

Two robot arms share a transfer aisle, two mills and an inspection gauge. When an arm goes offline, which operations can still finish on time? How much of the original plan must change?

This Python project models the workcell, compares four scheduling algorithms, validates every candidate and replans around incidents. A second CP-SAT pass minimizes changes to pending work under the first pass's finish-time limit.

**[Launch the interactive demo](https://beam4869.github.io/arm-scheduler/)** · [Model and experiments](docs/model.md) · [Benchmark results](results/summary.csv)

The demo replays measured runs. Select **中文** for Chinese. For offline use, download [the standalone HTML](docs/index.html) and open it in a browser.

![At second 14 Arm A stops. The repaired cell finishes by second 46 with 12 pending operations changed.](docs/recovery.svg)

## Try the default incident

1. Select **Arm outage**, **8** base orders and seed **10**. Open **Original** to see the schedule before Arm A goes down from second 14 through second 26.
2. Select **Greedy**. Order J02 waits 6 seconds after machining, exceeding its limit of 4. The validator flags the draft and withholds a finish time.
3. Select **CP-SAT**. The new plan finishes at second 46. It moves 21 of the 23 pending operations.
4. Select **Min. changes**. The finish time is still 46 seconds. Only 12 operations change. Click J02 to follow its route, or drag the time slider to inspect the active machines.

For a case with no valid repair, switch to **5** orders and seed **5** under **Arm outage**. Both exact solvers report infeasibility. The original plan and rejected drafts remain available for diagnosis.

## What the experiment found

The suite contains 48 initial order sets and 144 incidents. Each method received the same snapshot for a given incident. Of the 144, **129 admitted a valid repair**. Both exact methods proved the other 15 infeasible under the frozen commitments and hard windows.

| Planner | Valid initial plans / 48 | Mean initial finish (s) | Valid repairs / 144 | Median repair (ms) | P95 repair (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sequential | 48 | 118.89 | 9 | 0.189 | 0.777 |
| Greedy | 47 | 42.60 | 109 | 0.335 | 1.602 |
| MILP · SCIP | 48 | 45.40 | 129 | 28.23 | 1,038.63 |
| OR-Tools CP-SAT | 48 | 41.15 | 129 | 6.46 | 48.38 |

Initial finish times use the same 47 cases where all four plans passed validation. Repair latencies cover **every** incident attempt, even when a draft failed or the model had no solution. They include model construction, search, decoding and validation. Each exact method had one thread and a one-second search limit per pass. End-to-end time can exceed that limit.

- **Recovery.** Greedy was fast, but missed 20 recoverable cases. Rush orders accounted for 16 of those. On the 109 incidents solved by both Greedy and CP-SAT, their mean finish times were 46.67 and 45.92 seconds respectively.
- **Optimality.** CP-SAT proved the shortest finish time for all 177 feasible scenarios. SCIP proved 134 optima and returned 43 feasible incumbents. The 1-second limit matters when comparing the two models.
- **Stability.** Across the 129 feasible incidents, a separate pass reduced changed operations from **1,613 to 1,078** out of 2,097 pending commitments, a **33.2% relative reduction**. It improved 104 schedules and tied on 25, keeping each optimal makespan. The median additional time was **7.55 ms**. The median total for the two passes was **14.29 ms**.

The benchmark uses synthetic orders, integer-second durations and an exclusive shared zone. The runs measure software planning on one machine. Physical motion, geometric collision detection, hardware communication and real-time guarantees are outside this simulation.

## Run locally

Use Python 3.11 or newer with an OR-Tools wheel for your platform. The archived run used Python 3.12. From the repository root, create a virtual environment and activate it.

```bash
python -m venv .venv
source .venv/bin/activate
```

On Windows PowerShell, activate with `.\.venv\Scripts\Activate.ps1`. Then install the package and test dependencies.

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
python -m planner audit results
```

### Solve and repair a small example

```bash
python -m planner solve examples/cell.json --method CP-SAT
python -m planner validate examples/cell.json examples/before.json
python -m planner replan examples/cell.json examples/before.json examples/failure.json --stabilize
```

The example loses Arm A during seconds 4–7. The two started loads stay locked. Arm B performs the first transfer during 5–7 and the next during 7–10. Try `--method Sequential` without `--stabilize` to inspect a deadline violation. The four method names are `Sequential`, `Greedy`, `MILP` and `CP-SAT`.

To rerun a case downloaded from **Export case**, pass the exported JSON directly to `solve`.

```bash
python -m planner solve 08-010-outage.json --method MILP --seconds 2 --output solved.json
python -m planner validate 08-010-outage.json solved.json
```

### Reproduce the experiments

```bash
# Quick run with 16 scenarios and 64 primary attempts
python -m planner benchmark --sizes 3 5 --seeds 2 --out local-results/small

# Full run with 192 scenarios and 768 primary attempts, plus the stability study
python -m planner benchmark --out local-results/full
python -m planner audit local-results/full
python -m planner report local-results/full --lang zh --output local-results/full/zh.html
```

Each benchmark produces CSVs, JSON plans and an interactive `index.html`. The checked-in results remain unchanged. The HTML replays stored plans and filters them instantly. Run Python to generate new ones. Timing, tied optima and time-limited solutions can vary by machine.

## Four modules

| Module | Implementation | Responsibility |
| --- | --- | --- |
| Workcell model | [model](planner/model.py) · [scenarios](planner/scenarios.py) | Validate a precedence DAG, alternative machines, releases, deadlines and shared zones. Generate reproducible order sets. |
| Planning | [dispatch](planner/solvers/dispatch.py) · [MILP](planner/solvers/milp.py) · [CP-SAT](planner/solvers/cpsat.py) | Schedule the same problem with two heuristics and two exact formulations. |
| Validation | [validator](planner/validator.py) · [audit](planner/audit.py) | Check each schedule independently, detect conflicts and reconcile archived plans with the tables. |
| Incident recovery | [replan](planner/replan.py) · [stability](planner/stability.py) | Freeze started work, apply an incident and measure or minimize downstream changes. |

[Model and protocol](docs/model.md) covers constraints and measurement. [Run-level data](results/runs.csv), [summaries](results/summary.csv) and [second-pass changes](results/stability.csv) support the reported numbers. The [test suite](tests) includes small exhaustive searches, incident regressions and an end-to-end report check. The [CI workflow](.github/workflows/ci.yml) runs tests and checks the archived replay.
