# Benchmarks

Results of ThetaRelay on SWE-bench Verified. Held-out run: 2026-12-18. Earlier run: 2026-12-15.

## Held-out run

### Method

| Item | Value |
|---|---|
| Benchmark | [SWE-bench Verified](https://www.swebench.com/) |
| Tasks | 30: 9 of `<15 min fix`, 12 of `15 min - 1 hour`, 9 of `1-4 hours`. The list is `scripts/swebench_eval/tasks_30_heldout.json`. |
| Selection | `scripts/swebench_eval/select_tasks.py` with seed 42, from the Verified pool minus `tasks_60.json` |
| Agent | [Pi](https://pi.dev/), one attempt per task |
| Frontier model | Claude Opus 5.5 on Amazon Bedrock |
| Lite model | Claude Haiku 5.5 on Amazon Bedrock |
| Judge | The built-in logistic judge (`src/thetarelay/judge_weights.json`) |
| Version | 0.4.0 |
| Grading | The official `swebench` evaluation harness |
| Cost | Token usage priced at the Bedrock list rates in [pricing.py](../../scripts/swebench_eval/pricing.py). Includes estimates for triage handoffs, stop checks and discarded lite calls. Not an AWS invoice. |

The judge's training used routing decisions from the 60 tasks in `tasks_60.json`. The 30 tasks
below do not overlap that list. The [artifact index](../../benchmarks/heldout-30/) links to
per-task results, grades, and sanitized turn logs.

### Arms

| Arm | Setup | Settings |
|---|---|---|
| `opus` | Opus only | `THETARELAY_ROUTE_MODE=frontier` |
| `thetarelay` | ThetaRelay (Opus + Haiku): hybrid routing with two optional checks | `hybrid`, `THETARELAY_EASY_THRESHOLD=0.7`, `THETARELAY_LITE_GUARD=irreversible`, `THETARELAY_ESCALATE_ON_STOP=true` |

The quickstart uses the default guard settings (`THETARELAY_LITE_GUARD=off`,
`THETARELAY_ESCALATE_ON_STOP=false`). The harness turns on both for the `thetarelay` arm.

### Results

Easy, Medium and Hard are SWE-bench Verified's estimates of a person's fix time: `<15 min fix`
(9 tasks), `15 min - 1 hour` (12) and `1-4 hours` (9).

| Arm | Resolved | Resolved (Easy) | Resolved (Medium) | Resolved (Hard) | Total cost | Cost per task (95% CI) | Mean s/task (95% CI) | Median s | Lite share of requests | Cache read share |
|---|---|---|---|---|---:|---|---:|---:|---:|---:|
| `opus` | 27/30 (90.0%) | 8/9 | 11/12 | 8/9 | $4.65 | $0.155 [0.123, 0.189] | 130.5 [71.3, 225.8] | 61.5 | 0.0% | 86.8% |
| `thetarelay` | 26/30 (86.7%) | 8/9 | 11/12 | 7/9 | $3.41 | $0.114 [0.089, 0.142] | 66.7 [49.2, 87.8] | 51.2 | 27.4% | 78.8% |

![Mean cost per task: Opus only $0.155, ThetaRelay (Opus + Haiku) $0.114, with 95% confidence intervals](../assets/cost-per-task.png)

![Per-task cost, Opus only against ThetaRelay (Opus + Haiku); ThetaRelay is cheaper on 28 of 30 tasks](../assets/per-task-cost.png)

![ThetaRelay (Opus + Haiku): share of turns sent to Haiku by step type: final replies 73%, commands 61%, edits 24%, reads 8%, irreversible commands 0%](../assets/lite-share-by-step.png)

`scripts/benchmark_charts.py` makes these charts from `benchmarks/heldout-30/results.csv`.

One task, `sympy__sympy-16597`, explains about half of the difference in mean time. It took
about 20 minutes on Opus alone and 4 minutes with routing. The medians are less sensitive to
that task.

### Paired comparisons

Each comparison uses the same 30 tasks. Values are the difference of the first arm from the
second. The 95% intervals use paired bootstrap for cost and time, and a Newcombe score interval
for the difference in solve rates.

| Comparison | Resolved | Cost per task | Wall-clock time per task |
|---|---|---|---|
| `thetarelay` vs `opus` | -3.3 pp [-14.7, +6.4] | -$0.041 (-26.7%) [-0.060, -0.024] | -63.8 s [-145.0, -12.0] |

The interval for cost is below zero. For solved tasks, the interval includes losses and gains.
This run is too small to tell if routing changes the solve rate.

### Prompt cache

| Tier | Replies to the agent | Cache read share |
|---|---:|---:|
| Frontier (ThetaRelay) | 196 | 88.5% |
| Frontier (Opus only) | 288 | 86.8% |
| Lite (ThetaRelay) | 74 | 54.2% |
| Both tiers (ThetaRelay) | 270 | 78.8% |

Cache read share is the fraction of input tokens that came from the cache, not the fraction of
requests with a hit. This table covers replies that the proxy sent to the agent. Costs also
include calls that did not reach the agent. The lite tier had fewer cache reads as a share of
input. That lowers the share for both tiers together.

### Where the lite tier works

| Highest step group | Turns | Handled by the lite tier |
|---|---:|---:|
| `run` | 28 | 60.7% |
| `text_only` | 30 | 73.3% |
| `write` | 114 | 23.7% |
| `read` | 96 | 8.3% |
| `irreversible` | 2 | 0.0% |

The lite tier handled most run and text-only replies. The frontier tier handled most reads.
The lite guard discarded 1 irreversible call. The stop check confirmed 22 stops and replaced
1 lite reply with a frontier reply that continued the task.

### Where routing loses

Opus only solved `django__django-10554` and ThetaRelay (Opus + Haiku) did not. There were no wins in the
other direction. That task is in the hard group, where the saving was largest.

## Earlier run (not held out)

This run uses the same 60 tasks as the judge's training. It is not a held-out test. It shows
the trade-off on a larger task set and includes a Haiku-only arm.

### Method

| Item | Value |
|---|---|
| Tasks | 60, chosen by `scripts/swebench_eval/select_tasks.py`: 18 of `<15 min fix`, 24 of `15 min - 1 hour`, 18 of `1-4 hours`, spread over repositories. The list is `scripts/swebench_eval/tasks_60.json`. |
| Agent | Pi, one attempt per task |
| Models, judge, grading, cost | As in the held-out run |
| Version | `main` at 2026-12-15, before the 0.3.0 cache fix. The run had a prompt-cache miss on the second request of each task. Without it, ThetaRelay would have cost less. |

### Arms

| Arm | Setup | Settings |
|---|---|---|
| `opus` | Opus only | `THETARELAY_ROUTE_MODE=frontier` |
| `thetarelay` | ThetaRelay (Opus + Haiku): hybrid routing with two optional checks | `hybrid`, `THETARELAY_EASY_THRESHOLD=0.7`, `THETARELAY_LITE_GUARD=irreversible`, `THETARELAY_ESCALATE_ON_STOP=true` |
| `haiku` | Haiku only | `THETARELAY_ROUTE_MODE=lite` |

### Results

| Arm | Resolved | Resolved (Easy) | Resolved (Medium) | Resolved (Hard) | Total cost | Cost per task (95% CI) | Lite share of requests | Cache hit |
|---|---|---|---|---|---:|---|---:|---:|
| `opus` | 48/60 (80.0%) | 16/18 | 20/24 | 12/18 | $10.30 | $0.172 [0.126, 0.232] | 0.0% | 87.7% |
| `thetarelay` | 44/60 (73.3%) | 15/18 | 20/24 | 9/18 | $7.89 | $0.131 [0.100, 0.170] | 38.7% | 80.8% |
| `haiku` | 39/60 (65.0%) | 15/18 | 19/24 | 5/18 | $0.37 | $0.006 [0.005, 0.008] | 100.0% | 89.5% |

### Paired comparisons

| Comparison | Resolved | Cost per task |
|---|---|---|
| `thetarelay` vs `opus` | -6.7 pp [-17.1, +3.7] | -$0.040 (-23.4%) [-0.077, -0.015] |
| `thetarelay` vs `haiku` | +8.3 pp [-1.3, +17.9] | +$0.125 [+0.095, +0.162] |

What the intervals show:

- With the default threshold (0.7), ThetaRelay (Opus + Haiku) costs about 23% less than Opus
  only. The difference in resolved tasks from Opus only is not significant on 60 tasks.
- Most of the saving and most of the lost tasks are in the hard group. The differences by
  difficulty are not significant on their own.

| Difficulty | Opus only per task | ThetaRelay per task | Saving |
|---|---:|---:|---:|
| Easy | $0.081 | $0.071 | 12% |
| Medium | $0.128 | $0.112 | 13% |
| Hard | $0.321 | $0.219 | 32% |

### Where routing loses

Tasks solved by Opus alone and not by `thetarelay`: `astropy__astropy-13398`,
`django__django-14155`, `matplotlib__matplotlib-25479`, `pylint-dev__pylint-8898`,
`pytest-dev__pytest-5787`, `sphinx-doc__sphinx-11510`, `sphinx-doc__sphinx-9229`.

Tasks solved by `thetarelay` and not by Opus alone: `astropy__astropy-14369`,
`scikit-learn__scikit-learn-14629`, `sphinx-doc__sphinx-8548`.

## Reproduce

Run these commands from a source checkout (see the [README](../../README.md#install)).
The harness needs Docker, the `swebench` Python package (path in `SWEBENCH_PYTHON`), Pi and
RTK. With the defaults, it runs on Bedrock in `us-east-1`.

Use a fresh results directory so the harness does not reuse earlier runs:

```sh
results="$(mktemp -d)"
uv run python scripts/swebench_eval/run.py preflight
uv run python scripts/swebench_eval/run.py run --results "$results" \
  --tasks scripts/swebench_eval/tasks_30_heldout.json --arms opus,thetarelay
uv run python scripts/swebench_eval/run.py grade --results "$results" --arms opus,thetarelay
uv run python scripts/swebench_eval/run.py report --results "$results" \
  --markdown "$results/report.md"
```

For the old task list and three arms, use `--tasks scripts/swebench_eval/tasks_60.json` and
`--arms opus,thetarelay,haiku`. Use `select_tasks.py` to pick a new task list. Each Docker image
for grading can use several GB of space. On a small disk, grade in batches with `--instance-ids`.
To run on a temporary EC2 host, use `scripts/swebench_eval/aws_bench.py`: `up`, `bootstrap`, `link-bedrock
--bedrock-profile <profile>`, `ssh "<command>"`, `sync` and `down`.
