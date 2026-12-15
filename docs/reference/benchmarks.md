# Benchmarks

Results of ThetaRelay on SWE-bench Verified. Run date: 2026-12-15.

## Method

| Item | Value |
|---|---|
| Benchmark | [SWE-bench Verified](https://www.swebench.com/) |
| Tasks | 60, chosen by `scripts/swebench_eval/select_tasks.py`: 18 of difficulty `<15 min fix`, 24 of `15 min - 1 hour`, 18 of `1-4 hours`, spread over repositories. The list is `scripts/swebench_eval/tasks_60.json`. |
| Agent | [Pi](https://pi.dev/), one attempt per task |
| Frontier model | Claude Opus 5.5 on Amazon Bedrock |
| Lite model | Claude Haiku 5.5 on Amazon Bedrock |
| Judge | The built-in logistic judge (`src/thetarelay/judge_weights.json`) |
| Grading | The official `swebench` evaluation harness |
| Cost | Token usage from each response (input, cache read, cache write, output) at the Bedrock list price per model; triage, stop-check and discarded lite calls included |

## Arms

| Arm | Setup | Settings |
|---|---|---|
| `opus` | Opus only | `THETARELAY_ROUTE_MODE=frontier` |
| `logistic-0.7` | ThetaRelay with the default threshold | `hybrid`, `THETARELAY_EASY_THRESHOLD=0.7`, `THETARELAY_LITE_GUARD=irreversible`, `THETARELAY_ESCALATE_ON_STOP=true` |
| `logistic-0.6` | ThetaRelay with a lower threshold | As `logistic-0.7`, with `THETARELAY_EASY_THRESHOLD=0.6` |
| `haiku` | Haiku only | `THETARELAY_ROUTE_MODE=lite` |

## Results

| Arm | Resolved | Total cost | Cost per task (95% CI) | Lite share of requests | Cache hit |
|---|---|---:|---|---:|---:|
| `opus` | 48/60 (80.0%) | $10.30 | $0.172 [0.126, 0.232] | 0.0% | 87.7% |
| `logistic-0.7` | 44/60 (73.3%) | $7.89 | $0.131 [0.100, 0.170] | 38.7% | 80.8% |
| `logistic-0.6` | 48/60 (80.0%) | $10.12 | $0.169 [0.122, 0.227] | 46.0% | 78.1% |
| `haiku` | 39/60 (65.0%) | $0.37 | $0.006 [0.005, 0.008] | 100.0% | 89.5% |

## Paired comparisons

Each comparison uses the same 60 tasks. Values are the difference of the first arm from the
second. Intervals are 95% bootstrap intervals.

| Comparison | Resolved | Cost per task |
|---|---|---|
| `logistic-0.7` vs `opus` | -6.7 pp [-17.1, +3.7] | -$0.040 (-23.4%) [-0.077, -0.015] |
| `logistic-0.6` vs `opus` | +0.0 pp [-8.6, +8.6] | -$0.003 (-1.8%) [-0.014, +0.008] |
| `logistic-0.7` vs `haiku` | +8.3 pp [-1.3, +17.9] | +$0.125 [+0.095, +0.162] |
| `logistic-0.6` vs `haiku` | +15.0 pp [+3.7, +26.0] | +$0.162 [+0.117, +0.220] |

What the intervals show:

- With the default threshold (0.7), ThetaRelay costs about 23% less than Opus alone. The
  difference in resolved tasks from Opus alone is not significant on 60 tasks.
- A lower threshold (0.6) sends more steps to Haiku but saves almost nothing. Haiku steps did
  not replace Opus steps: the tasks took more requests, more stop checks and more Opus cache
  writes.
- The difference in resolved tasks between 0.6 and 0.7 is not significant: each arm solved
  tasks the other did not.

Limits of these results:

- The judge was trained on Opus routing decisions from these same 60 tasks, so the results
  are not a held-out test.
- These runs had a prompt-cache miss on the second request of each task, fixed after the runs
  (see the changelog). It added cost to both ThetaRelay arms, about 8% for `logistic-0.6`.

## By difficulty

SWE-bench Verified labels each task with the time a person needs to fix it. Easy is `<15 min
fix` (18 tasks), medium is `15 min - 1 hour` (24) and hard is `1-4 hours` (18).

ThetaRelay with the default threshold (`logistic-0.7`) against Opus alone:

| Difficulty | Opus resolved | ThetaRelay resolved | Opus cost per task | ThetaRelay cost per task | Saving | Requests to Haiku |
|---|---|---|---:|---:|---:|---:|
| Easy | 16/18 | 15/18 | $0.081 | $0.071 | 12% | 55% |
| Medium | 20/24 | 20/24 | $0.128 | $0.112 | 13% | 32% |
| Hard | 12/18 | 9/18 | $0.321 | $0.219 | 32% | 33% |

- Most of the saving is on hard tasks, because they are long: each Haiku step there replaces
  an expensive Opus step on a large prompt.
- Most of the lost tasks are hard tasks too. On easy and medium tasks ThetaRelay resolves about
  as many as Opus alone.
- Each group has 18 to 24 tasks, so none of these differences is significant on its own.

All four arms, resolved tasks and cost per task:

| Difficulty | `opus` | `logistic-0.7` | `logistic-0.6` | `haiku` |
|---|---|---|---|---|
| Easy (18) | 16/18, $0.081 | 15/18, $0.071 | 16/18, $0.086 | 15/18, $0.003 |
| Medium (24) | 20/24, $0.128 | 20/24, $0.112 | 21/24, $0.122 | 19/24, $0.005 |
| Hard (18) | 12/18, $0.321 | 9/18, $0.219 | 11/18, $0.313 | 5/18, $0.010 |

## Where routing loses

Tasks solved by Opus alone and not by `logistic-0.7`: `astropy__astropy-13398`,
`django__django-14155`, `matplotlib__matplotlib-25479`, `pylint-dev__pylint-8898`,
`pytest-dev__pytest-5787`, `sphinx-doc__sphinx-11510`, `sphinx-doc__sphinx-9229`.

Tasks solved by `logistic-0.7` and not by Opus alone: `astropy__astropy-14369`,
`scikit-learn__scikit-learn-14629`, `sphinx-doc__sphinx-8548`.

## Reproduce

Run these commands from a source checkout (see the [README](../../README.md#install)).
The harness needs Docker, the `swebench` Python package (path in `SWEBENCH_PYTHON`), Pi and
RTK. The default settings use Amazon Bedrock in `us-east-1`.

```sh
uv run python scripts/swebench_eval/run.py preflight
uv run python scripts/swebench_eval/run.py run --tasks scripts/swebench_eval/tasks_60.json --arms opus,logistic-0.7,logistic-0.6,haiku
uv run python scripts/swebench_eval/run.py grade --arms opus,logistic-0.7,logistic-0.6,haiku
uv run python scripts/swebench_eval/run.py report --markdown report.md
```

`select_tasks.py` picks a new task list. The results of this page are in
`scripts/swebench_eval/results/`. Grading pulls one Docker image of 5 to 10 GB per task; on a
small disk, grade in batches with `--instance-ids`. To run on a temporary EC2 host, use
`scripts/swebench_eval/aws_bench.py`: `up`, `bootstrap`, `link-bedrock --bedrock-profile
<profile>`, `ssh "<command>"`, `sync` and `down`.
