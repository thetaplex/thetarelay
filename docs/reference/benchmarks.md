# Benchmarks

Results of ThetaRelay on SWE-bench Verified. Run date: 2026-12-14. This page lists 20 tasks;
60-task results are pending.

## Method

| Item | Value |
|---|---|
| Benchmark | [SWE-bench Verified](https://www.swebench.com/) |
| Tasks | 20, chosen by `scripts/swebench_eval/select_tasks.py`: 6 of difficulty `<15 min fix`, 8 of `15 min - 1 hour`, 6 of `1-4 hours`, spread over repositories. The list is `scripts/swebench_eval/tasks_20.json`. |
| Agent | [Pi](https://pi.dev/), one attempt per task |
| Frontier model | Claude Opus 5.5 on Amazon Bedrock |
| Lite model | Claude Haiku 5.5 on Amazon Bedrock |
| Judge | `tev1` on Ollama |
| Grading | The official `swebench` evaluation harness |
| Cost | Token usage from each response (input, cache read, cache write, output) at the Bedrock list price per model; triage, stop-check and discarded lite calls included |

## Arms

Each arm is one setup run on all 20 tasks.

| Arm | Setup | Settings |
|---|---|---|
| `opus` | Opus only | `THETARELAY_ROUTE_MODE=frontier` |
| `opus-haiku` | ThetaRelay, defaults | `THETARELAY_ROUTE_MODE=hybrid` |
| `opus-haiku-t08` | ThetaRelay, tuned | `hybrid`, `THETARELAY_EASY_THRESHOLD=0.8`, `THETARELAY_LITE_GUARD=irreversible`, `THETARELAY_ESCALATE_ON_STOP=true` |
| `opus-haiku-t08-confirm` | ThetaRelay, tuned, with the stop check that asks the frontier model to confirm each lite stop | Same settings as `opus-haiku-t08` |
| `haiku` | Haiku only | `THETARELAY_ROUTE_MODE=lite` |

`opus-haiku-t08-confirm` is the setup in the README.

## Results

20 tasks.

| Arm | Resolved | Total cost | Cost per task (95% CI) | Lite share of requests | Cache hit |
|---|---|---:|---|---:|---:|
| `opus` | 16/20 | $4.31 | $0.215 [0.114, 0.376] | 0.0% | 89.6% |
| `opus-haiku` | 13/20 | $2.65 | $0.133 [0.053, 0.246] | 61.2% | 81.6% |
| `opus-haiku-t08` | 14/20 | $3.39 | $0.170 [0.115, 0.237] | 37.2% | 79.8% |
| `opus-haiku-t08-confirm` | 14/20 | $2.96 | $0.148 [0.090, 0.221] | 44.9% | 78.3% |
| `haiku` | 12/20 | $0.10 | $0.005 [0.003, 0.008] | 100.0% | 88.2% |

## Paired comparisons

Each comparison uses the same 20 tasks. Values are the difference of the first arm from the
second. Intervals are 95% bootstrap intervals.

| Comparison | Resolved | Cost per task |
|---|---|---|
| `opus-haiku-t08-confirm` vs `opus` | -10.0 pp [-29.1, +9.4] | -$0.067 (-31.2%) [-0.165, -0.009] |
| `opus-haiku-t08` vs `opus` | -10.0 pp [-24.9, +4.0] | -$0.046 (-21.2%) [-0.156, +0.018] |
| `opus-haiku` vs `opus` | -15.0 pp [-31.1, +1.0] | -$0.083 (-38.4%) [-0.144, -0.037] |
| `haiku` vs `opus` | -20.0 pp [-36.9, -2.2] | -$0.210 (-97.7%) [-0.370, -0.110] |
| `opus-haiku-t08-confirm` vs `haiku` | +10.0 pp [-3.1, +22.9] | +$0.143 [+0.086, +0.214] |

Only the cost saving of the routed setups and the lower resolve rate of Haiku alone have
intervals that exclude 0. 20 tasks cannot separate the resolve rates of Opus alone and the
routed setups.

## By difficulty

Resolved tasks and cost per task.

| Difficulty | `opus` | `opus-haiku` | `opus-haiku-t08` | `opus-haiku-t08-confirm` | `haiku` |
|---|---|---|---|---|---|
| `<15 min fix` (6) | 5/6, $0.088 | 5/6, $0.051 | 5/6, $0.073 | 5/6, $0.063 | 5/6, $0.002 |
| `15 min - 1 hour` (8) | 7/8, $0.130 | 6/8, $0.067 | 7/8, $0.151 | 6/8, $0.110 | 6/8, $0.006 |
| `1-4 hours` (6) | 4/6, $0.455 | 2/6, $0.301 | 2/6, $0.292 | 3/6, $0.285 | 1/6, $0.006 |

## Where routing loses

Two tasks of difficulty `1-4 hours` are solved by Opus alone and by no routed setup:

- `astropy__astropy-13398`
- `pylint-dev__pylint-4551`

Routed setups spent less on both and did not resolve them. Most of the resolve-rate gap
between Opus alone and the routed setups is on `1-4 hours` tasks.

## Reproduce

Run these commands from a source checkout (see the [README](../../README.md#install)).
The harness needs Docker, the `swebench` Python package (path in `SWEBENCH_PYTHON`), Pi, RTK
and Ollama with `tev1`. The default settings use Amazon Bedrock in `us-east-1`.

```sh
uv run python scripts/swebench_eval/select_tasks.py
uv run python scripts/swebench_eval/run.py preflight
uv run python scripts/swebench_eval/run.py run --arms opus,opus-haiku,opus-haiku-t08-confirm,haiku
uv run python scripts/swebench_eval/run.py grade --arms opus,opus-haiku,opus-haiku-t08-confirm,haiku
uv run python scripts/swebench_eval/run.py report --markdown report.md
```

`select_tasks.py` rewrites `tasks_20.json`. The results of this page are in
`scripts/swebench_eval/results/`. To run on a temporary EC2 host, use
`scripts/swebench_eval/aws_bench.py`: `up`, `bootstrap`, `link-bedrock --bedrock-profile
<profile>`, `ssh "<command>"`, `sync` and `down`.
