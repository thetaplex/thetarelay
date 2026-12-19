# Held-out SWE-bench Verified run (30 tasks)

This folder records the held-out benchmark in
[docs/reference/benchmarks.md](../../docs/reference/benchmarks.md). Run date: 2026-12-18.

We trained the judge on routing decisions from `scripts/swebench_eval/tasks_60.json`.
None of the 30 tasks in this run appear in that list.

## Provenance

| Item | Value |
|---|---|
| Benchmark | [SWE-bench Verified](https://www.swebench.com/) |
| Tasks | 30 (`tasks.json`): 9 of `<15 min fix`, 12 of `15 min - 1 hour`, 9 of `1-4 hours` |
| Selection | `select_tasks.py` with seed 42, from the Verified pool minus `tasks_60.json` |
| Agent | [Pi](https://pi.dev/), one attempt per task |
| Frontier model | Claude Opus 5.5 on Amazon Bedrock (`us.anthropic.claude-opus-5-5`) |
| Lite model | Claude Haiku 5.5 on Amazon Bedrock (`us.anthropic.claude-haiku-5-5`) |
| Token prices | Amazon Bedrock list price |
| Grading | Official `swebench` harness |
| ThetaRelay version | 0.4.0 |
| ThetaRelay settings | `hybrid`, `THETARELAY_EASY_THRESHOLD=0.7`, `THETARELAY_LITE_GUARD=irreversible`, `THETARELAY_ESCALATE_ON_STOP=true` |

## Files

| File | Contents |
|---|---|
| `tasks.json` | The 30 task IDs, repositories, base commits and difficulty labels |
| `runs.jsonl` | One row for each (task, arm): cost, time, requests, tokens, lite share |
| [`results.csv`](results.csv) | The same run data, plus resolved status, in CSV |
| [`report.md`](report.md) | Per-task and aggregate results, with paired confidence intervals |
| `grades.json` | The official harness verdict for each (task, arm) |
| `predictions-opus.jsonl` | The patches from the Opus arm, in `swebench` format |
| `predictions-thetarelay.jsonl` | The patches from the ThetaRelay arm, in `swebench` format |
| `turns-opus.jsonl` | Sanitized turn log of the Opus arm |
| `turns-thetarelay.jsonl` | Sanitized turn log of the ThetaRelay arm |
| `proof-tables-opus.md` | Cache, step-group and latency tables for the Opus arm |
| `proof-tables-thetarelay.md` | Cache, step-group and latency tables for the ThetaRelay arm |
| `SHA256SUMS` | Checksums of the files above |

The sanitized logs omit the instruction in `triage_hint` and the file path or command in a
shadow call's `target`. The token and routing fields remain. See the
[turn-log reference](../../docs/reference/http-api.md#turn-log).

## Check it yourself

Show that the task list has no overlap with the training list:

```sh
python3 - <<'PY'
import json
train = {row["instance_id"] for row in json.load(open("scripts/swebench_eval/tasks_60.json"))}
held = {row["instance_id"] for row in json.load(open("benchmarks/heldout-30/tasks.json"))}
print(len(train), len(held), len(train & held))
assert len(held) == 30 and not (train & held)
PY
```

Check the checksums:

```sh
cd benchmarks/heldout-30 && shasum -a 256 -c SHA256SUMS
```

To re-grade the patches with the official harness, copy them out of the checkout first:

```sh
results="$(mktemp -d)"
cp benchmarks/heldout-30/predictions-*.jsonl "$results/"
uv run python scripts/swebench_eval/run.py grade --results "$results" --arms opus,thetarelay
```

The harness writes `grades.json` and its other output files in the temporary directory.

## Limits

- With 30 tasks, the intervals are wide. Do not claim a difference in resolved tasks from this run.
- The run has two arms. It has no Haiku-only arm and no matched-random arm.
- With routing, 78.8% of the total input came from the cache. For Opus, it was 86.8% without
  routing and 88.5% with routing.
- The time for `sympy__sympy-16597` on Opus explains about half of the difference in mean time.
  Use the median for a number less sensitive to that task.
