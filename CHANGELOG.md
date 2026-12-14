# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `--preset anthropic` (`THETARELAY_PRESET`): use the Anthropic API for both tiers with `claude-opus-5-5` and `claude-haiku-5-5`; the lite key comes from `ANTHROPIC_API_KEY`. The start-up banner shows the preset.
- `thetarelay report` starts with a one-sentence savings headline, also in `--json` as `headline`.
- Automatic judge choice at start-up: `THETARELAY_JUDGE_URL` if set, else Ollama with `tev1`, else the OpenRouter judge (`typesafe/jev-1.14`) when a tier uses OpenRouter and a key is available. With none, ThetaRelay warns and switches `hybrid` to `triage` (OpenAI frontier models: `frontier`) unless `THETARELAY_ROUTE_MODE` is set. Ollama is no longer required. The start-up banner shows the judge source.
- Native Amazon Bedrock Runtime support on either or both tiers (`https://bedrock-runtime.<region>.amazonaws.com`), so users can mix a Bedrock frontier tier with a local Ollama lite tier. Authenticates with explicit tier keys, `AWS_BEARER_TOKEN_BEDROCK`, AWS environment variables (stdlib SigV4), or the AWS credential chain via the optional `thetarelay[bedrock]` extra (`botocore`). Supports `/v1/messages` to Claude (`InvokeModel` / `InvokeModelWithResponseStream` with block-level prompt caching), `/v1/chat/completions` to OpenAI Bedrock models (`/openai/v1/chat/completions`), and `Converse` / `ConverseStream` for all other Bedrock combinations.
- Bedrock OpenAI frontier model IDs (`openai.*`, `*.openai.*`) now also default `THETARELAY_ROUTE_MODE` to `judge`.
- `THETARELAY_ESCALATE_ON_STOP` now confirms a stop instead of always discarding it: the frontier model gets the request with a router note and answers `<EASY/>` if the lite reply was only the final wrap-up (the lite reply is sent), or does the next step itself. The turn log gains `stop_verdict`, `stop_check_cost_usd`, `stop_check_cached_tokens` and `stop_check_cache_write_tokens`; `thetarelay report` counts the check cost.

### Changed

- Tiers on `api.anthropic.com` send their key as `x-api-key` and always carry `anthropic-version`.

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

[Unreleased]: https://github.com/thetaplex/thetarelay/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/thetaplex/thetarelay/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/thetaplex/thetarelay/releases/tag/v0.1.0
