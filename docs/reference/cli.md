# Command-line interface

```text
thetarelay [proxy | report] [OPTIONS]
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
| `--no-headroom-middleware` | Flag. Does not load [Headroom compression](configuration.md#headroom-compression). | Loads it if installed and enabled |

## `thetarelay report`

Reads a turn log and prints provider-reported costs and a frontier-only estimate. Missing
costs count as zero in the total. See [How to check your savings](../how-to/check-your-savings.md).

| Argument or option | Value | Default |
|---|---|---|
| `PATH` | Turn log file (`THETARELAY_TURN_LOG`) | Default log (`~/.local/state/thetarelay/turns.jsonl` or `$XDG_STATE_HOME/thetarelay/turns.jsonl`) and its rotated `.1` file |
| `--frontier-model` | Model to price the estimate against | Most common frontier model in the log |
| `--offline` | Flag. Does not fetch prices from OpenRouter. | Fetches prices |
| `--price-input` | Input price, USD per million tokens | None |
| `--price-output` | Output price, USD per million tokens | None |
| `--price-cache-read` | Cache read price, USD per million tokens | Input price |
| `--price-cache-write` | Cache write price, USD per million tokens | Input price |
| `--json` | Flag. Prints one JSON object in place of the text report. | Text report |

The first line of the text report is a summary you can share. The JSON report has the same
summary in `headline`. Example:
`ThetaRelay: $2.71 instead of $4.12 all-frontier (−34%), 58% of requests on claude-haiku-5-5, 213 requests.`
If prices are unknown, it gives the actual cost and says the all-frontier cost is unknown.

The prices apply only if you give both `--price-input` and `--price-output`. They replace the
OpenRouter lookup.

The report shows counts of requests, tokens and costs by tier. It also shows the frontier-only
estimate, the saving, and a count for each part of the routing reason. For `judge; lite_stopped`,
it adds one to `judge` and one to `lite_stopped`.

The total can include reported costs for triage handoffs, stop checks and discarded
lite replies. The frontier-only estimate leaves out the cost of discarded replies. Shadow
requests and their reported costs have a separate line. The report shows `n/a` for unknown
values. It skips lines with invalid JSON and counts them separately.

`--json` prints the same data: `headline`, `tiers`, `actual_usd`, `estimate_usd`, `saving_pct`,
`no_cost_requests`, `shadow_requests`, `shadow_usd`, `reasons`, `skipped_lines`, `frontier_model`, `prices_usd_per_million`,
`prices_source` and `price_error`.

```sh
thetarelay report --offline --price-input 5 --price-output 25
```

## `just` recipes

| Recipe | Runs |
|---|---|
| `just setup` | `uv sync --locked` |
| `just check` | Lint, format check, type check and tests |
| `just fmt` | Format and apply safe lint fixes |
| `just run` | `uv run thetarelay` |
