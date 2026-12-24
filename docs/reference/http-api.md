# HTTP API, headers and turn log

## Endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/v1/messages` | Anthropic Messages API. Streaming is supported. |
| `POST` | `/v1/chat/completions`, `/chat/completions` | OpenAI Chat Completions API. Streaming is supported. |
| `GET` | `/health` | Returns `{"service": "thetarelay", "status": "healthy"}`. |
| `GET` | `/stats`, `/thetarelay/stats` | Counts by reply tier, error counts, selected routing settings and Headroom status. Counts describe this proxy process, not all upstream calls. |
| `GET` | `/dashboard` | HTML dashboard for routing totals, tokens, cache use, costs and latency. No login. See [Use the dashboard](../how-to/use-the-dashboard.md). |
| `GET` | `/dashboard/data` | JSON data for the dashboard. Optional query `range=24h\|7d\|30d\|all` (default `7d`). Its format can change between releases. |

For normal forwarding to HTTP providers, ThetaRelay makes these body changes:

- ThetaRelay sets `model` to the model of the tier.
- It can turn off thinking for the lite tier (see `THETARELAY_LITE_DISABLE_THINKING`).
- If the client set no `cache_control`, ThetaRelay adds `"cache_control": {"type": "ephemeral"}` at the top level.

Triage, stop checks and lite handoffs can add a router note. If the request has no cache marker,
the proxy puts one before the note instead. See [Prompt cache](../explanation/how-routing-works.md#prompt-cache)
for cache boundaries, Bedrock and optional Headroom compression.

## Authentication headers

For an HTTP frontier, the proxy forwards the client's `Authorization` and `x-api-key` headers
when it has no `THETARELAY_FRONTIER_API_KEY`. For OpenRouter, `OPENROUTER_API_KEY` supplies the
frontier key if set. An explicit frontier key replaces the client's credentials. For the
Anthropic API, the proxy also passes `anthropic-beta` and adds `anthropic-version` if missing.
This can pass Claude Code's saved subscription login through to Anthropic. See
[Claude Code setup](../how-to/claude-code.md#use-your-claude-subscription-for-the-frontier-tier).

The proxy removes the client's `Authorization` and `x-api-key` headers before it sends a lite
request. A hosted lite tier needs `THETARELAY_LITE_API_KEY`. Bedrock uses AWS credentials instead
of the client's HTTP credentials.

## Response headers

| Header | Value |
|---|---|
| `x-thetarelay-tier` | `lite` or `frontier` |
| `x-thetarelay-model` | Model that wrote the response |
| `x-thetarelay-reason` | Reason for the choice and any lite fallback. See [Reason values](routing-flow.md#reason-values) for the full list. |
| `x-thetarelay-p-easy` | The judge's P(easy), if the judge was asked |

## Turn log

The turn log is on by default. ThetaRelay appends one line of JSON for each request to
`~/.local/state/thetarelay/turns.jsonl`, or `$XDG_STATE_HOME/thetarelay/turns.jsonl` when
`XDG_STATE_HOME` holds an absolute path. The proxy prints the log path at start and creates
the file with mode `0600` on Unix-like systems. Above 50 MB, the proxy renames the default
file to `turns.jsonl.1` and replaces any older `.1` file. Set `THETARELAY_TURN_LOG=<path>` to
log to another file, or set `THETARELAY_TURN_LOG=off` (or empty) to turn it off. The proxy
expands `~` in a custom path and never rotates a file you name.

The log does not store request headers, prompts or replies. By default it also leaves out
`triage_hint` and shadow `target` text. Set `THETARELAY_TURN_LOG_TEXT=true` to write those
two fields. Keep the log private, especially with `THETARELAY_TURN_LOG_TEXT=true`, because
those fields can hold paths, commands or secrets.

| Field | Value |
|---|---|
| `ts` | Time the request started (after the routing decision), ISO 8601, UTC |
| `provider` | `anthropic` or `openai` |
| `conversation` | First 12 hex characters of the SHA-256 of the first user message |
| `messages` | Number of messages in the request |
| `stream` | `true` if the request was streamed |
| `client_model` | Model name that the agent sent |
| `frontier_model` | The configured frontier model, also when the request went to the lite tier. `thetarelay report` uses it to price the all-frontier cost. |
| `tier`, `model`, `reason` | The decision. Same values as the headers. |
| `p_easy`, `threshold`, `judge_ms` | The judge's answer, the threshold and the judge time |
| `features` | Numbers that describe the agent state, such as counts of reads, runs and writes, `unverified_edit`, `last_run_failed` and `request_chars`. No paths or text. For training a router offline. |
| `status`, `upstream_ms` | Status code and time of the model request |
| `input_tokens`, `cached_tokens`, `cache_write_tokens`, `output_tokens`, `cost_usd` | Usage from the response (both streamed and non-streamed). `cost_usd` is the cost that OpenRouter reports. `cache_write_tokens` is `null` when the provider does not report it. `input_tokens`, `output_tokens` and `cost_usd` are absent on error replies. |
| `triage_cost_usd`, `triage_cached_tokens`, `triage_cache_write_tokens` | Reported cost and cache tokens of the frontier call when triage hands a step to lite (`easy`). A value is `null` when the provider does not report it. |
| `stop_verdict` | With `THETARELAY_ESCALATE_ON_STOP=true`, when a lite reply without a tool call was checked: `done` if the frontier model answered `<EASY/>` and the lite reply was sent, `continued` if the frontier model did the step itself (`; lite_stopped`). Absent when no check ran or the check reply had a status other than 200. |
| `stop_check_cost_usd`, `stop_check_cached_tokens`, `stop_check_cache_write_tokens` | Cost and cache tokens of the frontier call of a `done` stop check (`stop_check_cost_usd` is `null` if not reported). For `continued`, the line's usage fields are those of that call. |
| `step_groups` | The step groups (`read`, `run`, `write`, `irreversible`) of the tool calls in the reply that reached the agent, in order. `[]` for a text-only reply or a status other than 200; `["irreversible"]` when a tool call signals but cannot be read. |
| `stream_cut` | `true` when a streamed reply ended early (upstream error or client disconnect). `step_groups` then comes from the bytes already relayed, and is `["irreversible"]` when a tool call had started. Absent when the stream finished. |
| `triage_verdict` | `easy` if the frontier model handed the step to the lite tier, `did_step` if it answered itself. Absent when the request was not triaged or the triage reply had a status other than 200. |
| `triage_hint` | Only when `THETARELAY_TURN_LOG_TEXT=true`: the instruction the frontier model gave the lite model in `<EASY>…</EASY>`. Absent by default. |
| `guarded_step_groups` | Only when the lite guard discarded a lite reply: the step groups of that reply's tool calls (`read`, `run`, `write` or `irreversible`). For a call that cannot be read it is `["irreversible"]`. |
| `lite_output_chars`, `discarded_lite_cost_usd` | When a lite reply was discarded, by the lite guard or after a `continued` stop check (`lite_stopped`): the size of the reply in bytes and the cost OpenRouter reported for it (`null` if not reported). The line's other usage fields are those of the frontier call that replaced it. |
| `shadow` | Present only on requests that got a shadow (see [How routing works](../explanation/how-routing-works.md#shadow-routing)). `{"frontier": [...], "lite": [...], "match": true\|false, "cost_usd": ...}`, or `{"error": "<reason>"}`. `cost_usd` is the cost OpenRouter reported for the shadow lite reply (`null` if not reported); it is present whenever the lite tier answered with status 200, also with `"error": "parse"`, and is not part of the line's own `cost_usd`. Each call is `{"name", "group", "target", "args_sha256"}`. When `THETARELAY_TURN_LOG_TEXT=true`, `target` is the `path`, `file_path` or shell `command` argument, cut to 200 characters, or `null`; by default `target` is `null`. `args_sha256` is the SHA-256 of the arguments as canonical JSON (sorted keys, no spaces, non-ASCII characters as `\uXXXX` escapes), matching Python's `json.dumps(..., sort_keys=True, separators=(",", ":"))`. `match` is `true` when both replies have the same number of calls and each pair has the same `name` and real `target`, even when `target` is `null` in the log. Error values: `timeout` (no lite reply within `THETARELAY_LITE_TIMEOUT`), the exception class name (for example `ConnectError`), `http_<n>` (lite status other than 200), `parse` (a reply could not be read), `shutdown` (ThetaRelay stopped first). |

The proxy waits for the shadow to finish before it writes the log line. The agent does not wait.
To read lines in order of request start, sort by `ts`. With `THETARELAY_TURN_LOG_TEXT=true`,
the only free text in the log is `triage_hint` and shadow `target` (at most 200 characters).
By default, the log writes neither.
