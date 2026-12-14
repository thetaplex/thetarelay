# Command-line interface

```text
thetarelay [proxy | judge | report] [OPTIONS]
```

With no command, `thetarelay` runs `proxy`. All other settings are environment variables. See
[Configuration](configuration.md).

## `thetarelay proxy`

Starts the routing proxy.

| Option | Value | Default |
|---|---|---|
| `--host` | Bind address | `THETARELAY_HOST` or `127.0.0.1` |
| `--port` | Bind port | `THETARELAY_PORT` or `8788` |
| `--preset` | `anthropic`: use the Anthropic API for both tiers (see [Configuration](configuration.md#presets)) | `THETARELAY_PRESET` |
| `--debug` | Flag. Prints one line to standard error for each request. | `THETARELAY_DEBUG` |
| `--no-headroom-middleware` | Flag. Does not load Headroom compression. | Loads it if installed |

## `thetarelay judge`

Sends one step to the judge and prints the answer as JSON. Use it to examine the judge and the
threshold.

| Argument or option | Value |
|---|---|
| `last_message` | Last message of the conversation |
| `--goal` | What the user asked for |

```sh
thetarelay judge --goal "Fix the date test" "[tool bash] FAILED tests/test_dates.py::test_dst"
```

## `thetarelay report`

Reads a turn log and prints the actual cost and an estimate of the cost with the frontier model
only. See [How to check your savings](../how-to/check-your-savings.md).

| Argument or option | Value | Default |
|---|---|---|
| `PATH` | Turn log file (`THETARELAY_TURN_LOG`) | Required |
| `--frontier-model` | Model to price the estimate against | Most common frontier model in the log |
| `--offline` | Flag. Does not fetch prices from OpenRouter. | Fetches prices |
| `--price-input` | Input price, USD per million tokens | None |
| `--price-output` | Output price, USD per million tokens | None |
| `--price-cache-read` | Cache read price, USD per million tokens | Input price |
| `--price-cache-write` | Cache write price, USD per million tokens | Input price |
| `--json` | Flag. Prints one JSON object in place of the text report. | Text report |

The first line of the text report (and the `headline` field of `--json`) is one sentence to share, for example:
`ThetaRelay: $2.71 instead of $4.12 all-frontier (−34%), 58% of requests on claude-haiku-5-5, 213 requests.`
If prices are unknown, it gives the actual cost and says the all-frontier cost is unknown.

The prices apply only if you give both `--price-input` and `--price-output`. They replace the
OpenRouter lookup.

The text report has one row for each tier (requests, tokens and cost), the actual cost, the
frontier-only estimate, the saving, and the count of each routing reason. Each part of a reason
counts on its own: `judge; lite_stopped` adds one to `judge` and one to `lite_stopped`. The cost
of a line includes a triage call that handed the step back, a stop check that confirmed the lite reply, and a lite reply the proxy
discarded (lite guard or `lite_stopped`); the estimate leaves the discarded reply out. If the log
has shadow requests, a separate line shows their number and cost; that cost is not in the totals. A value shows `n/a`
when it is not known, for example the estimate if the price lookup fails or if you use
`--offline` without prices. Lines that are not valid JSON are skipped and counted.

`--json` prints the same data: `tiers`, `actual_usd`, `estimate_usd`, `saving_pct`,
`no_cost_requests`, `shadow_requests`, `shadow_usd`, `reasons`, `skipped_lines`, `frontier_model`, `prices_usd_per_million`,
`prices_source` and `price_error`.

```sh
thetarelay report turns.jsonl --offline --price-input 5 --price-output 25
```

## `just` recipes

| Recipe | Runs |
|---|---|
| `just setup` | `uv sync --locked` |
| `just check` | Lint, format check, type check and tests |
| `just fmt` | Format and apply safe lint fixes |
| `just run` | `uv run thetarelay` |
