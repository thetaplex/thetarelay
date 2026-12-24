# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Local web dashboard at `GET /dashboard`, with JSON at
  `GET /dashboard/data?range=24h|7d|30d|all` (default `7d`). It shows routing totals, costs,
  estimated savings, tokens, cache use, `P(easy)`, reasons, step groups, latency, errors,
  models and conversation hashes. It never shows triage hints or shadow targets, and it has no
  login.
- `THETARELAY_TURN_LOG_TEXT` (default `false`) lets you opt in to writing `triage_hint` and
  shadow `target` text to the turn log.
- `thetarelay report` now takes an optional `PATH`. With no path, it reads the default turn
  log and its rotated `.1` file.

### Changed

- The turn log is now on by default at `~/.local/state/thetarelay/turns.jsonl` (or
  `$XDG_STATE_HOME/thetarelay/turns.jsonl` if absolute). The proxy prints the path at start
  and expands `~` in custom paths. Above 50 MB, it rotates the default file to
  `turns.jsonl.1`. It never rotates a path you name. Set `THETARELAY_TURN_LOG=off` (or empty)
  to turn the log off.
- `triage_hint` and shadow `target` now need `THETARELAY_TURN_LOG_TEXT=true`, even with a
  custom log path. By default `triage_hint` is absent and `target` is `null`. `shadow.match`
  still compares the real targets.
- Because the turn log is on by default, `THETARELAY_SHADOW_SHARE` above 0 now sends shadow
  requests without `THETARELAY_TURN_LOG`. On a paid lite tier, those shadow requests add cost.

## [0.5.0] - 2026-12-19

### Added

- A held-out benchmark on 30 SWE-bench Verified tasks. With ThetaRelay (Opus + Haiku), Pi solved
  26 tasks instead of 27 with Opus only and cut the cost by 26.7% per task. See
  `benchmarks/heldout-30/` for data and patches.
- Charts of the held-out benchmark in `docs/reference/benchmarks.md`, made by
  `scripts/benchmark_charts.py`.
- `scripts/summarize_turns.py` prints summary tables from turn logs. It can also write a copy
  without triage hints and shadow-call targets, for sharing.

### Changed

- The README and `docs/reference/benchmarks.md` now lead with the held-out run.
- The README highlights the main features. The quickstart shows two routing examples.
  There are new guides for Ollama and shadow mode. The report docs explain missing costs.
- The guide for Claude Code shows subscription login, API billing, or a mix of providers.
- The OpenCode guide shows how to use a Claude subscription through Claude Agent. The other
  agent guides say which subscription logins do not work.

### Fixed

- Ignore `.sakana/` project-local state.
- The tested-models page said routing cost 32% less than Opus alone with the same results. It
  now gives the measured 27% less and the one fewer resolved task.

## [0.4.0] - 2026-12-17

### Added

- Triage hands over an instruction: the frontier model answers `<EASY>…</EASY>` with what the lite model should do, and the lite model gets it as a router note at the end of its request. `<EASY/>` still works. The turn log gains `triage_hint`.

### Changed

- The triage note asks the frontier model to decide who takes the next step and to name the step for the lite model. The published benchmark ran with the previous note.

### Security

- The frontier tier uses `OPENROUTER_API_KEY` only for `openrouter.ai` URLs; before, any other frontier URL got the OpenRouter key in place of the agent's own key.

### Fixed

- Messages with the `system` role inside the conversation (Claude Code adds them for hook output and status updates) no longer count as the user's turn, which made the next step skip triage.
- Triage and stop checks keep a trailing `system` message at the end of the conversation, as the Anthropic API requires; before, those requests failed with status 400.
- Triaged and stop-checked replies from a frontier tier that compresses its responses (the Anthropic API) no longer fail mid-stream with a decoding error, which made agents retry each step.

## [0.3.0] - 2026-12-17

### Added

- `--preset anthropic` (`THETARELAY_PRESET`): use the Anthropic API for both tiers with `claude-opus-5-5` and `claude-haiku-5-5`; the lite key comes from `ANTHROPIC_API_KEY`. The start-up banner shows the preset.
- `thetarelay report` starts with a one-sentence savings headline, also in `--json` as `headline`.
- Native Amazon Bedrock Runtime support on either or both tiers (`https://bedrock-runtime.<region>.amazonaws.com`), so users can mix a Bedrock frontier tier with a local Ollama lite tier. Authenticates with explicit tier keys, `AWS_BEARER_TOKEN_BEDROCK`, AWS environment variables (stdlib SigV4), or the AWS credential chain via the optional `thetarelay[bedrock]` extra (`botocore`). Supports `/v1/messages` to Claude (`InvokeModel` / `InvokeModelWithResponseStream` with block-level prompt caching), `/v1/chat/completions` to OpenAI Bedrock models (`/openai/v1/chat/completions`), and `Converse` / `ConverseStream` for all other Bedrock combinations.
- Bedrock OpenAI frontier model IDs (`openai.*`, `*.openai.*`) now also default `THETARELAY_ROUTE_MODE` to `judge`.
- `THETARELAY_ESCALATE_ON_STOP` now confirms a stop instead of always discarding it: the frontier model gets the request with a router note and answers `<EASY/>` if the lite reply was only the final wrap-up (the lite reply is sent), or does the next step itself. The turn log gains `stop_verdict`, `stop_check_cost_usd`, `stop_check_cached_tokens` and `stop_check_cache_write_tokens`; `thetarelay report` counts the check cost.
- The turn log gains `features`: numbers that describe the agent state on every request (counts of reads, runs and writes, unverified edits, failed runs and more). It holds no paths or text. Use it to train a router offline.

### Changed

- The built-in judge is the default: a logistic regression on numeric features of the conversation, run in the proxy. Ollama is no longer needed.
- Tiers on `api.anthropic.com` send their key as `x-api-key` and always carry `anthropic-version`.
- `THETARELAY_STAY_REQUESTS` now defaults to `1`: the request after a failed tool result goes to the frontier tier, so the lite model cannot loop on a failing step. Set `0` for the old behaviour.

### Removed

- The external judge: `THETARELAY_JUDGE_URL`, `THETARELAY_JUDGE_MODEL`, `THETARELAY_JUDGE_API_KEY`, `THETARELAY_JUDGE_TIMEOUT` and the `thetarelay judge` command. The built-in judge is the only judge. The turn log no longer has `judge_error` or `judge_state`, and the `judge_error` routing reason is gone.

### Fixed

- `triage` and `hybrid` modes no longer triage a request that ends with the user's own message; it goes to the frontier tier without a router note (reason `user_turn` in `triage` mode). On Bedrock, the note joined to the user's message made the next request miss the prompt cache, so the second step of every task paid to write the whole prompt again.
- Failed file edits from agents that use the OpenAI API (Pi, OpenCode) now count as failed tool results, so the next request goes to the frontier tier.

## [0.2.0] - 2026-11-12

### Added

- The turn log records the step groups of each reply (`step_groups`), cache-write tokens and the triage verdict.
- `THETARELAY_LITE_GUARD` (`off`, `irreversible`, `writes`): discards a lite reply with a malformed, irreversible or (at `writes`) file-editing tool call and asks the frontier tier instead. New reasons `lite_malformed`, `lite_irreversible` and `lite_wrote`, and the turn-log field `guarded_step_groups`. The turn-log fields `lite_output_chars` and `discarded_lite_cost_usd` record the size and cost of each discarded lite reply, and the evaluation reports count that cost.
- `THETARELAY_SHADOW_SHARE`: send a share of frontier steps to the lite tier as well, never shown to the agent, and log both replies' tool calls and the shadow's cost (`shadow`) in the turn log. The judge is asked in every route mode when the share is above 0.
- `thetarelay report PATH`: reads a turn log and prints the actual cost (including discarded lite replies), the cost of shadow requests, an estimate of the cost with the frontier model only, and the saving. See [How to check your savings](docs/how-to/check-your-savings.md).

### Changed

- Evaluation harnesses (`scripts/routing_eval`, `scripts/app_eval`): matched random arms for `judge`, `triage` and `hybrid`, ablation arms, three app specs, and reports with confidence intervals and paired differences. See [Tested models](docs/reference/tested-models.md#release-run).
- With an `openai/` frontier model and no `THETARELAY_ROUTE_MODE`, the default route mode is now `judge` instead of `hybrid`, because OpenAI models do not hand steps to the lite tier. Set `THETARELAY_ROUTE_MODE=hybrid` to keep the old behaviour. The start-up output shows the route mode.
- `THETARELAY_LITE_MAX_REQUEST_CHARS` is now `400000` by default instead of `100000`, so longer conversations can still go to Haiku 5.5. With a local lite model, set it to about 4 times the model's context length in tokens.
- `THETARELAY_ESCALATE_ON_STOP` is now `false` by default: a lite reply that ends the agent's turn goes to the agent instead of being asked again on the frontier model. Set it to `true` to keep the old behaviour.

### Fixed

- `thetarelay report` can now price the all-frontier cost when every request went to the lite tier: the turn log records `frontier_model`.
- Reading a file that mentions errors no longer counts as a failed step, so the conversation can stay on the lite model.
- Lite requests now get the top-level `cache_control` marker too, so a hosted Anthropic lite model such as Haiku 5.5 caches the conversation. The marker is added for every model and both tiers whenever the client set none.
- Evaluation harnesses run the proxy with the Headroom middleware, as the proxy does by default.
- Pi commands that exit non-zero (`Command exited with code N`) are now caught as failed steps.

## [0.1.0] - 2026-11-06

First release.

### Added

- `thetarelay proxy`: a routing proxy for coding agents that use the Anthropic Messages API or the OpenAI Chat Completions API.
- Hybrid routing (default): a local judge (`tev1` on Ollama) sends easy steps to the lite model. For the other steps, the frontier model either does the step or hands it to the lite model.
- Defaults tested to reduce cost: Claude Opus 5.5 (frontier) and Claude Haiku 5.5 (lite) on OpenRouter. See [Tested models](docs/reference/tested-models.md).
- Fallbacks to the frontier model: oversized requests, judge errors, lite server errors, and lite replies that end the agent's turn.
- The provider prompt cache of the frontier model keeps working: requests change only in `model`, plus a short triage note after a cache marker.
- `THETARELAY_ROUTE_MODE`: `hybrid`, `judge`, `triage`, and the baselines `frontier`, `lite` and `random`.
- `thetarelay proxy --debug`, the turn log (`THETARELAY_TURN_LOG`), `/stats` and `x-thetarelay-*` response headers.
- `thetarelay judge`: ask the judge about one step.
- Optional Headroom compression middleware (`thetarelay[headroom]`).

[Unreleased]: https://github.com/thetaplex/thetarelay/compare/v0.5.0...HEAD
[0.5.0]: https://github.com/thetaplex/thetarelay/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/thetaplex/thetarelay/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/thetaplex/thetarelay/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/thetaplex/thetarelay/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/thetaplex/thetarelay/releases/tag/v0.1.0
