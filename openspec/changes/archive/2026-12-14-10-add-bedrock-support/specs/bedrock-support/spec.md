# bedrock-support Specification

## Purpose

Allow either or both ThetaRelay tiers to call Amazon Bedrock Runtime directly, with AWS
credentials or Bedrock API keys, for coding agents using either `/v1/messages` or
`/v1/chat/completions`.

## ADDED Requirements

### Requirement: Bedrock Runtime URL and region detection

The system SHALL detect a Bedrock Runtime tier whenever the tier's base URL hostname contains
`bedrock-runtime`, extract the AWS region from the hostname when present, and fall back to
`AWS_REGION`, `AWS_DEFAULT_REGION`, or `us-east-1`.

#### Scenario: Standard regional endpoint

- **WHEN** `THETARELAY_FRONTIER_BASE_URL=https://bedrock-runtime.us-west-2.amazonaws.com`
- **THEN** the tier is treated as Bedrock Runtime in region `us-west-2`

#### Scenario: FIPS or VPC endpoint

- **WHEN** `THETARELAY_FRONTIER_BASE_URL=https://bedrock-runtime-fips.eu-west-1.amazonaws.com`
- **THEN** the tier is treated as Bedrock Runtime in region `eu-west-1`

### Requirement: Bedrock authentication and credential isolation

For a Bedrock tier, the system SHALL authenticate using, in order: the tier API key (`Bearer`),
`AWS_BEARER_TOKEN_BEDROCK` (`Bearer`), AWS environment credentials signed with SigV4
(`service="bedrock"`), or the `botocore` credential chain signed with SigV4. The system SHALL NOT
fall back to `OPENROUTER_API_KEY`, forward client credentials, `anthropic-*` headers, or query
parameters to Bedrock, or include secrets in logs or errors.

#### Scenario: OpenRouter key does not leak to Bedrock frontier

- **WHEN** `OPENROUTER_API_KEY=sk-or-test` and `THETARELAY_FRONTIER_BASE_URL=https://bedrock-runtime.us-east-1.amazonaws.com`
- **THEN** `RouterConfig.from_env().frontier_api_key` is empty and requests use AWS credentials or `AWS_BEARER_TOKEN_BEDROCK`

#### Scenario: SigV4 canonical URI double-encoding for model IDs and ARNs

- **WHEN** a SigV4 request targets a Bedrock model ID containing `:` or an ARN containing `/`
- **THEN** the HTTP path percent-encodes the model ID once and the SigV4 canonical URI percent-encodes path segments again, signed for service `bedrock`

#### Scenario: Missing credentials on lite vs frontier tier

- **WHEN** no Bedrock API key or AWS credentials are available for a Bedrock tier
- **THEN** a frontier request returns HTTP 502 with an upstream error JSON body containing no secrets, and a non-forced lite request falls back to the frontier tier with reason suffix `lite_failed`

### Requirement: Anthropic Messages to Claude on Bedrock

When a `/v1/messages` request targets a Bedrock Claude model, the system SHALL call
`/model/{encoded_model}/invoke` or `/invoke-with-response-stream`, set
`anthropic_version: "bedrock-2023-05-31"`, omit `model`, `stream`, and top-level `cache_control`,
add block-level `cache_control` on the last message when uncached and not triaged, filter
`anthropic-beta` to Bedrock-supported values, drop `thinking` when disabling lite thinking, and
decode binary EventStream frames into Anthropic SSE.

#### Scenario: Streaming Claude InvokeModelWithResponseStream

- **WHEN** a streaming `/v1/messages?beta=true` request is sent to a Bedrock Claude frontier
- **THEN** the proxy calls `/model/{encoded_model}/invoke-with-response-stream` with no query string, adds block-level `cache_control` on the last message without altering `system`, `tools`, or earlier messages, and relays decoded Anthropic SSE events with usage logged

#### Scenario: Hybrid triage hand-off from Bedrock frontier to local lite

- **WHEN** a Bedrock Claude frontier answers `<EASY/>` in `hybrid` mode
- **THEN** the proxy drops the triage reply and forwards the original request to the configured local lite server

### Requirement: OpenAI Chat Completions to OpenAI models on Bedrock

When a `/v1/chat/completions` request targets an OpenAI model on Bedrock, the system SHALL call
`/openai/v1/chat/completions` without injecting `cache_control` markers.

#### Scenario: OpenAI model on Bedrock

- **WHEN** a `/v1/chat/completions` request routes to `us.openai.gpt-6.1-terra` on Bedrock
- **THEN** the proxy sends the request to `/openai/v1/chat/completions` with no `cache_control` field

### Requirement: Converse fallback for cross-format Bedrock requests

When `/v1/chat/completions` targets a non-OpenAI Bedrock model or `/v1/messages` targets a
non-Claude Bedrock model, the system SHALL translate the request to `/model/{encoded_model}/converse`
or `/converse-stream`, emit `cachePoint` only for Claude and Nova models, translate replies and
EventStream frames back to the client format, and report OpenAI `prompt_tokens` as
`inputTokens + cacheReadInputTokens + cacheWriteInputTokens`.

#### Scenario: OpenAI client calling Claude on Bedrock with tool results and triage

- **WHEN** a `/v1/chat/completions` request with consecutive `tool` messages routes to a Bedrock Claude model
- **THEN** consecutive tool results are merged into one Converse `user` turn, `cachePoint` is included, and the reply and token usage (including cached and cache-write tokens) are returned in OpenAI format

#### Scenario: Non-caching model on Bedrock Converse

- **WHEN** a `/v1/chat/completions` request routes to a Bedrock Qwen model via Converse
- **THEN** no `cachePoint` block is included in the Converse request

#### Scenario: Mid-stream EventStream exception

- **WHEN** Bedrock sends an EventStream frame with `:message-type` equal to `exception`
- **THEN** the proxy treats it as a stream transport error (`lite_failed` when buffered on lite, or HTTP 502 with `stream_cut` when streaming)
