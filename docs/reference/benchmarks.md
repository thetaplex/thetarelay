# Benchmarks

Results of ThetaRelay on SWE-bench Verified. Run dates: 2026-12-14 and 2026-12-15.

## Method

| Item | Value |
|---|---|
| Benchmark | [SWE-bench Verified](https://www.swebench.com/) |
| Tasks | 60, chosen by `scripts/swebench_eval/select_tasks.py`: 18 of difficulty `<15 min fix`, 24 of `15 min - 1 hour`, 18 of `1-4 hours`, spread over repositories. The list is `scripts/swebench_eval/tasks_60.json`. The first 20 are `tasks_20.json`. |
| Agent | [Pi](https://pi.dev/), one attempt per task |
| Frontier model | Claude Opus 5.5 on Amazon Bedrock |
| Lite model | Claude Haiku 5.5 on Amazon Bedrock |
| Judge | `tev1` on Ollama |
| Grading | The official `swebench` evaluation harness |
| Cost | Token usage from each response (input, cache read, cache write, output) at the Bedrock list price per model; triage, stop-check and discarded lite calls included |

## Arms

| Arm | Tasks | Setup | Settings |
|---|---:|---|---|
| `opus` | 60 | Opus only | `THETARELAY_ROUTE_MODE=frontier` |
| `opus-haiku-t08-confirm` | 60 | ThetaRelay, the setup in the README | `hybrid`, `THETARELAY_EASY_THRESHOLD=0.8`, `THETARELAY_LITE_GUARD=irreversible`, `THETARELAY_ESCALATE_ON_STOP=true` |
| `random-t08` | 60 | Control: random routing instead of the judge, with the same guard and stop check | `random`, `THETARELAY_RANDOM_LITE_SHARE=0.45`, `THETARELAY_LITE_GUARD=irreversible`, `THETARELAY_ESCALATE_ON_STOP=true` |
| `haiku` | 60 | Haiku only | `THETARELAY_ROUTE_MODE=lite` |
| `opus-haiku` | 20 | ThetaRelay, defaults | `THETARELAY_ROUTE_MODE=hybrid` |
| `opus-haiku-t08` | 20 | As `opus-haiku-t08-confirm`, before the stop check asked the frontier model to confirm each lite stop | Same settings as `opus-haiku-t08-confirm` |

## Results

60 tasks.

| Arm | Resolved | Total cost | Cost per task (95% CI) | Lite share of requests | Cache hit |
|---|---|---:|---|---:|---:|
| `opus` | 48/60 (80.0%) | $10.30 | $0.172 [0.126, 0.232] | 0.0% | 87.7% |
| `opus-haiku-t08-confirm` | 45/60 (75.0%) | $7.90 | $0.132 [0.104, 0.164] | 48.3% | 80.5% |
| `random-t08` | 44/60 (73.3%) | $7.94 | $0.132 [0.103, 0.168] | 37.5% | 81.5% |
| `haiku` | 39/60 (65.0%) | $0.37 | $0.006 [0.005, 0.008] | 100.0% | 89.5% |

20 tasks (the first 20 of the 60).

| Arm | Resolved | Total cost | Cost per task (95% CI) | Lite share of requests |
|---|---|---:|---|---:|
| `opus` | 16/20 | $4.31 | $0.215 [0.114, 0.376] | 0.0% |
| `opus-haiku` | 13/20 | $2.65 | $0.133 [0.053, 0.246] | 61.2% |
| `opus-haiku-t08` | 14/20 | $3.39 | $0.170 [0.115, 0.237] | 37.2% |
| `opus-haiku-t08-confirm` | 14/20 | $2.96 | $0.148 [0.090, 0.221] | 44.9% |
| `haiku` | 12/20 | $0.10 | $0.005 [0.003, 0.008] | 100.0% |

## Paired comparisons

Each comparison uses the same tasks. Values are the difference of the first arm from the
second. Intervals are 95% bootstrap intervals.

| Comparison | Tasks | Resolved | Cost per task |
|---|---:|---|---|
| `opus-haiku-t08-confirm` vs `opus` | 60 | -5.0 pp [-14.0, +3.8] | -$0.040 (-23.3%) [-0.077, -0.015] |
| `random-t08` vs `opus` | 60 | -6.7 pp [-15.1, +1.4] | -$0.039 (-22.9%) [-0.084, -0.011] |
| `opus-haiku-t08-confirm` vs `random-t08` | 60 | +1.7 pp [-4.5, +7.9] | -$0.001 (-0.5%) [-0.016, +0.016] |
| `opus-haiku-t08-confirm` vs `haiku` | 60 | +10.0 pp [+1.1, +19.0] | +$0.126 [+0.099, +0.156] |
| `haiku` vs `opus` | 60 | -15.0 pp [-26.0, -3.7] | -$0.166 (-96.4%) [-0.225, -0.121] |
| `opus-haiku-t08-confirm` vs `opus-haiku-t08` | 20 | +0.0 pp [-14.2, +14.2] | -$0.021 (-12.6%) [-0.042, -0.001] |

What the intervals show:

- ThetaRelay costs about 23% less than Opus alone. The difference in resolved tasks from Opus
  alone is not significant on 60 tasks.
- ThetaRelay resolves more tasks than Haiku alone.
- **The judge does not beat random routing.** `random-t08` sends 37.5% of requests to Haiku at
  random, with the same lite guard and stop check, and has the same cost and resolve rate. On
  this benchmark the saving comes from the lite guard and the stop check, not from the judge's
  choice of steps.
- The stop check that asks the frontier model to confirm each lite stop saves 12.6% against
  the earlier stop handling, with no change in resolved tasks.

## By difficulty

60 tasks. Resolved tasks and cost per task.

| Difficulty | `opus` | `opus-haiku-t08-confirm` | `random-t08` | `haiku` |
|---|---|---|---|---|
| `<15 min fix` (18) | 16/18, $0.081 | 15/18, $0.067 | 15/18, $0.071 | 15/18, $0.003 |
| `15 min - 1 hour` (24) | 20/24, $0.128 | 20/24, $0.111 | 20/24, $0.114 | 19/24, $0.005 |
| `1-4 hours` (18) | 12/18, $0.321 | 10/18, $0.224 | 9/18, $0.218 | 5/18, $0.010 |

## Where routing loses

Tasks solved by Opus alone and not by `opus-haiku-t08-confirm`:

- `astropy__astropy-13398` (`1-4 hours`)
- `pylint-dev__pylint-4551` (`1-4 hours`)
- `pytest-dev__pytest-10356` (`1-4 hours`)
- `django__django-14155` (`15 min - 1 hour`)
- `matplotlib__matplotlib-25479` (`<15 min fix`)

Tasks solved by `opus-haiku-t08-confirm` and not by Opus alone:

- `sphinx-doc__sphinx-8548` (`1-4 hours`)
- `django__django-11141` (`15 min - 1 hour`)

Most of the gap is on `1-4 hours` tasks, where Haiku alone also resolves the fewest tasks.

## Reproduce

Run these commands from a source checkout (see the [README](../../README.md#install)).
The harness needs Docker, the `swebench` Python package (path in `SWEBENCH_PYTHON`), Pi, RTK
and Ollama with `tev1`. The default settings use Amazon Bedrock in `us-east-1`.

```sh
uv run python scripts/swebench_eval/run.py preflight
uv run python scripts/swebench_eval/run.py run --tasks scripts/swebench_eval/tasks_60.json --arms opus,opus-haiku-t08-confirm,random-t08,haiku
uv run python scripts/swebench_eval/run.py grade --arms opus,opus-haiku-t08-confirm,random-t08,haiku
uv run python scripts/swebench_eval/run.py report --markdown report.md
```

`select_tasks.py` picks a new task list. The results of this page are in
`scripts/swebench_eval/results/`. Grading pulls one Docker image of 5 to 10 GB per task; on a
small disk, grade in batches with `--instance-ids`. To run on a temporary EC2 host, use
`scripts/swebench_eval/aws_bench.py`: `up`, `bootstrap`, `link-bedrock --bedrock-profile
<profile>`, `ssh "<command>"`, `sync` and `down`.
