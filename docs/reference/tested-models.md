# Tested models

We measured savings with **Claude Opus 5.5** as the frontier model and **Claude Haiku 5.5**
as the lite model, both on Amazon Bedrock. On 30 held-out tasks, routing cut the cost by 27%
per task. Pi solved one fewer task. See [Benchmarks](benchmarks.md) for the method
and limits. The cost uses Bedrock list prices. It does not measure Claude subscription costs
or usage limits.

With other models, routing can raise costs. Measure before you change models.

## Use the tested model pair

To use this pair on the Anthropic API, use the preset:

```sh
export ANTHROPIC_API_KEY='your-anthropic-api-key'
uvx thetarelay proxy --preset anthropic
```

See [Use the Anthropic API](../how-to/use-anthropic-api.md) for details. We ran the benchmark
on [Amazon Bedrock](../how-to/use-amazon-bedrock.md) with [these routing settings](benchmarks.md#arms).
For OpenRouter, use the default settings and give both tiers your key:

```sh
export OPENROUTER_API_KEY='your-openrouter-api-key'
export THETARELAY_LITE_API_KEY="$OPENROUTER_API_KEY"
uvx thetarelay proxy
```

## Other models

| Frontier model | Result |
|---|---|
| OpenAI (GPT-6.1 Terra, GPT-6 Astra) | No saving. These models do not hand steps to the lite model, so the default route mode is `judge`, which avoids the triage cost. |
| Low-cost models such as GPT-6.1 Terra | Little to save. Use the frontier model without ThetaRelay. |

Some local models, such as `gemma4:e4b`, can stop the agent before it finishes the task.
Set `THETARELAY_ESCALATE_ON_STOP=true` to ask the frontier model to check the stop. This adds a call.

## Measure your models

In a source checkout, run both `pi-frontier` (no routing) and `pi-hybrid` (routing on).
The report compares the test results and cost for each build.

```sh
export OPENROUTER_API_KEY='your-openrouter-api-key'
export THETARELAY_LITE_API_KEY="$OPENROUTER_API_KEY"
export THETARELAY_FRONTIER_MODEL='your-frontier-model-id'
export THETARELAY_LITE_MODEL='your-lite-model-id'
export APP_EVAL_RESULTS="$(mktemp -d)"
uv run python scripts/app_eval/run.py run --runs 3 --specs bookmarks --arms pi-frontier,pi-hybrid
uv run python scripts/app_eval/run.py report
```

This runs your models in three sessions for each arm.

## Release run

For the full comparison, run 12 arms on 3 specs, with 10 runs for each combination. That is
360 sessions. For a random arm, the harness takes the probability of choosing lite from the
lite share of the routed arm. This compares routing to chance at a similar lite share.

List each routed arm before its random arm. The harness reads the earlier log to get the lite
share. If there is no log yet, it skips the random arm.

Before you start:

- To run `claude`, use Claude Code with its normal configuration. Use the Headroom proxy in
  `ANTHROPIC_BASE_URL` (from your settings) and the RTK hook.
- The `pi-*` arms need the `pi` and `rtk` CLIs on your `PATH`, and `OPENROUTER_API_KEY` set.

Use a fresh results folder (`APP_EVAL_RESULTS`) to avoid data from runs with different settings.

```sh
export OPENROUTER_API_KEY='your-openrouter-api-key'
export THETARELAY_LITE_API_KEY="$OPENROUTER_API_KEY"
APP_EVAL_RESULTS=scripts/app_eval/results-release uv run python scripts/app_eval/run.py run --runs 10 --arms claude,pi-frontier,pi-lite,pi-judge,pi-random-judge,pi-triage,pi-random-triage,pi-hybrid,pi-random-hybrid,pi-hybrid-no-stop,pi-hybrid-no-triage,pi-hybrid-no-size-limit
APP_EVAL_RESULTS=scripts/app_eval/results-release uv run python scripts/app_eval/run.py report
```

`--specs` defaults to all specs (`bookmarks`, `todo-cli`, `inventory`). The run resumes where it
stopped if you start it again.

Based on an earlier run, the full comparison can cost 60 to 100 USD and take about 10 hours.
To check your cost first, use `--specs todo-cli --runs 1`.
