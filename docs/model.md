# Planning model and benchmark protocol

[Project overview](../README.md) · [Run summary](../results/summary.csv) · [Second-pass data](../results/stability.csv)

## 1. What the planner knows

The input is an acyclic graph of nonpreemptive operations. Identifiers are unique across jobs. Time is an integer number of seconds from the start of the order set. The interval $[s,e)$ includes $s$ and excludes $e$, so back-to-back operations are legal.

| Input field | Meaning |
| --- | --- |
| `tasks[].id`, `job` | Unique operation and parent order. An order label alone implies no precedence. |
| `duration`, `machines` | A positive processing time and one or more eligible primary resources. |
| `after`, `max_wait` | Optional predecessor list and maximum delay after each predecessor finishes. |
| `zone` | Optional secondary resource reserved for the entire operation. Its name must differ from every machine name. |
| `release`, `deadline` | Earliest start and optional latest finish. Both are inclusive. |
| `now`, `frozen` | Current time and committed slots, including completed operations. |
| `outages` | Half-open unavailability windows on a machine or zone. |

See [cell.json](../examples/cell.json) and [before.json](../examples/before.json) for input and plan formats. The [failure event](../examples/failure.json) advances the clock and introduces an outage. An event may also include `"delay": ["J01.cut", 3]` to extend a running operation in a problem containing J01.cut, or `added` with complete task records released at or after the event time.

### Hard constraints

Let $s_i$ denote the start of task $i$, $p_i$ its duration and $x_{ir}$ a binary choice among eligible machines $R_i$. The end time is $e_i=s_i+p_i$.

$$
\min C_{\max} \qquad
C_{\max}\ge e_i,\quad \sum_{r\in R_i}x_{ir}=1,\quad
s_i\ge a_i,\quad e_i\le d_i.
$$

The release time $a_i$ defaults to zero. The deadline $d_i$ applies only when supplied. Every edge $j\to i$ requires $e_j\le s_i$. When a maximum wait $w_i$ exists, $s_i-e_j\le w_i$ also holds for **each** predecessor. Waiting too long invalidates a plan even if every deadline is met.

All intervals assigned to the same machine are disjoint. A transfer also occupies the shared aisle, so simultaneous transfers on different arms conflict. Outage intervals are merged per resource and block that resource. Occupancy is modeled directly. Position, orientation, motion paths and variable travel times are outside the model.

### Frozen prefix

For an event at $\tau$, keep the machine and start of every operation with $s_i<\tau$. An overrun extends the observed finish of an in-flight task. All unstarted tasks must satisfy $s_i\ge\tau$. Operations exactly at $\tau$ can still be reassigned. The planner rejects an outage that would interrupt a running operation. This prototype assumes a failure at an operation boundary.

The horizon is the latest release, outage end, frozen finish or current time, plus the sum of the remaining durations. Earliest and latest starts are tightened in two topological sweeps. An empty start domain proves infeasibility.

## 2. Four planners

| Method | Decision rule |
| --- | --- |
| Sequential | Take the first precedence-ready task in input order and its first eligible machine. Wait for previously dispatched work to finish. |
| Greedy | Consider each ready task and each eligible machine. Find the first gap that fits the machine and zone. Rank by earliest start, least remaining slack, longer duration, input position, then machine name. |
| MILP | Solve a disjunctive mixed-integer model using SCIP through OR-Tools. Skip pairs already ordered by reachability or disjoint start bounds. |
| CP-SAT | Use optional intervals with exactly one machine choice, mandatory intervals for zones and fixed intervals for outages. Apply `NoOverlap` to every resource. |

Neither dispatch heuristic backtracks. Their proposed orders may miss a hard window. The common entry point validates all returned schedules before assigning a quality score.

For a pair that might share resource $r$, the MILP introduces one order bit $b$, with $b=1$ choosing $i$ before $j$ when both use the resource. A mandatory zone uses $x_{ir}=1$. With start bounds $L_i,U_i$, the model uses

$$
e_i-s_j \le (U_i+p_i-L_j)(3-x_{ir}-x_{jr}-b),
$$

$$
e_j-s_i \le (U_j+p_j-L_i)(2-x_{ir}-x_{jr}+b).
$$

Only one direction binds when both choose $r$. The relaxation uses a different constant for each direction. Outages use the same before-or-after rule with a fixed interval.

### Minimize disruption after finding a finish time

Let $S$ be the operations in the original plan that had not started by the event, excluding newly added work. The first pass obtains a valid schedule with makespan $C_1$. The second pass constrains $C_{\max}\le C_1$ and minimizes

$$
\sum_{i\in S}\mathbf{1}\big[(s_i,r_i)\ne(s_i^0,r_i^0)\big].
$$

An operation counts once even if both its start and its machine change. Each zero-valued change indicator enforces the two original commitments. The primary solution is supplied as a hint. A timeout with no candidate or a worse change count retains the first plan. When the primary optimum is proven, this is lexicographic optimization. With only a feasible incumbent it is a conditional improvement under that incumbent's cap.

The second pass is reported separately. Its objective counts changed tasks, regardless of how far each one shifts. A smaller count can still mean a large shift for an individual order. The replay shows the number of machine changes and the mean absolute start shift as separate diagnostics.

## 3. Checks and status meanings

The [validator](../planner/validator.py) reconstructs all occupancies directly from task and slot records. It checks task completeness and uniqueness, eligibility, durations, releases, deadlines, started work, outage intersections, predecessor delays and overlaps. No solver variables are reused.

| Status | How to read it |
| --- | --- |
| `OPTIMAL` | A validated schedule and an optimal objective bound for the current pass. |
| `FEASIBLE` | A validated schedule with no optimality claim. |
| `REJECTED` | A complete heuristic draft failed the independent checks. Violations are stored. |
| `INFEASIBLE` | An exact formulation or an empty time domain rules out a valid schedule. |
| `NO_PLAN` | The search ended with no incumbent and no proof of infeasibility. |
| `FALLBACK` | The optional second pass kept the valid first schedule. |

The command `python -m planner audit results` reconstructs snapshots from the seeds, revalidates schedules, checks stored bounds for consistency, recomputes change counts and compares regenerated CSVs. The audit cannot independently prove a solver's infeasibility report or reproduce a wall-clock observation. Small hand-checkable problems are also compared with exhaustive enumeration in [the tests](../tests/test_scheduler.py).

## 4. Experiment design

**Base population.** Orders per case are 3, 5, 8 or 12. Each size has seeds 0 through 11. Every order has four operations in sequence. The first release is zero and subsequent release times are sampled uniformly from 0 to twice the order count, inclusive.

| Stage | Duration (s) | Required resources |
| --- | ---: | --- |
| Load | 2–4 | One eligible arm |
| Machine | 5–10 | Mill 1 or Mill 2, alternating by order |
| Transfer | 2–4 | One eligible arm and the shared aisle, with a 4–9 s maximum wait after machining |
| Inspect | 2–5 | The gauge |

Durations and transfer limits are drawn uniformly over their integer ranges. Each arm operation independently has a 22% chance of being restricted to one randomly chosen arm. The data generator uses `Random(1009 * seed + size)`.

**Incident snapshots.** The reference is a validated Greedy schedule in 47 cases, with Sequential as the single fallback. This makes the input state identical for each method. The comparison measures recovery from this reference policy. It does not estimate the cumulative effect of running each method's own policy for an entire shift. For each family, choose a target between 25% and 55% of the reference makespan and create three separate snapshots. Each starts from the same pre-incident plan.

| Event | Injection | Valid Greedy | Valid MILP | Valid CP-SAT | Proven infeasible cases |
| --- | --- | ---: | ---: | ---: | ---: |
| Arm outage | At the nearest transfer start, block its arm for 6, 12 or 20 s. | 34 | 38 | 38 | 10 |
| Mill overrun | At the nearest machining midpoint, add 3, 7 or 13 s to its duration. | 48 | 48 | 48 | 0 |
| Rush order | Release one new order at the target. Its deadline allows its processing time plus 7, 4 or 2 s. | 27 | 43 | 43 | 5 |

Each row contains 48 incidents. The severity index is the seed modulo three. The 192 snapshots belong to 48 related families. They are not independent factory observations. Infeasibility is conditional on the frozen tasks and configured hard limits.

**Timing.** One untimed warm-up per method precedes the measured runs. Case order and method order within each case are shuffled deterministically. A monotonic wall clock times one solve per method and snapshot, including modeling, search, result extraction and validation of returned schedules. Imports, snapshot generation, change reports and file I/O are excluded. Both optimizers run with one worker and one second per search. The second-pass timer includes its own setup and checks. The median of the total times is computed from paired sums.

The run used an Intel Xeon Platinum 8573C, Linux x86-64, Python 3.12.16, OR-Tools 9.15.6755 and SCIP 10.0.0. [Package versions](../results/environment.txt) and run metadata in `plans.json` identify this environment. P95 is the nearest-rank percentile across cases. Each latency distribution reflects workload mix and possible machine noise. Replicated timing under representative load would be needed for a service budget.

**Aggregation.** Feasibility rates include all attempts. Mean finish times in the four-way table use only cases validated for all four methods. An empty comparison set is shown as a dash. The replay's pairwise percentage is the ratio of mean makespans on the intersection with CP-SAT, minus one. Time is measured from zero. The CSV also records the remaining seconds from each snapshot.

For stability, the average per-case fraction changed fell from **69.76% to 46.86%**. This gives every case equal weight. Pooling operations instead gives **1,613 versus 1,078 changes** among 2,097 pending operations, a relative reduction of $535/1613$. The two summaries use different denominators.

## 5. Data and replay

- [plans.json](../results/plans.json) contains metadata, complete inputs, references, candidate slots and a row per method. [runs.csv](../results/runs.csv) flattens those 768 rows. [summary.csv](../results/summary.csv) aggregates by size and event.
- [stability.json](../results/stability.json) stores second-pass plans and metrics for the 129 valid CP-SAT recoveries. [stability.csv](../results/stability.csv) contains the paired measurements.
- [index.html](index.html) embeds the full dataset. Export JSON from a single incident to rerun it. Export CSV from Benchmarks to take only the selected primary attempts. The interface uses the six lanes of the example workcell. The CLI can solve other DAGs described in the same JSON format.
- Run `python scripts/preview.py` to rebuild the README figure for `08-010-outage`. It uses the committed second-pass plan. A transfer appears on its assigned arm and on the aisle, and counts as one operation.
