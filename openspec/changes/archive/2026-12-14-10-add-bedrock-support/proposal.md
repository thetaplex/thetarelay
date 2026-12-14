# Proposal: add Amazon Bedrock support

## Why

Users with Amazon Bedrock access (or AWS credits) cannot point a ThetaRelay tier directly at
`https://bedrock-runtime.<region>.amazonaws.com`. Bedrock Runtime uses AWS SigV4 or Bedrock API
keys instead of OpenRouter bearer auth, uses `/model/{id}/invoke` and `/model/{id}/converse`
instead of `/v1/messages`, frames streaming replies as binary AWS EventStream, and rejects
top-level `cache_control` on `InvokeModel`.

## What Changes

- Detect Amazon Bedrock Runtime URLs (`bedrock-runtime.<region>.amazonaws.com`, FIPS and VPC
  variants) on either the frontier or the lite tier, so tiers can mix freely (for example,
  Bedrock frontier with local Ollama lite).
- Authenticate Bedrock tiers with explicit tier API keys, `AWS_BEARER_TOKEN_BEDROCK`, standard
  AWS environment variables (stdlib SigV4), or the AWS credential chain via optional `botocore`
  (`thetarelay[bedrock]`). Never forward client credentials or `OPENROUTER_API_KEY` to Bedrock.
- Route `/v1/messages` to Claude models on Bedrock via `InvokeModel` /
  `InvokeModelWithResponseStream` (block-level `cache_control`, binary EventStream decoded to
  Anthropic SSE), `/v1/chat/completions` to `openai.*` Bedrock models via
  `/openai/v1/chat/completions`, and all other Bedrock combinations via `Converse` /
  `ConverseStream` (with `cachePoint` on Claude and Nova models).
- Extend the OpenAI frontier default-mode rule (`model-pair-defaults`) so Bedrock OpenAI model
  IDs (`openai.*`, `*.openai.*`) also default to `judge` mode.

## Capabilities

### New Capabilities

- `bedrock-support`: native Amazon Bedrock Runtime upstream transport, authentication, caching
  and wire adaptation for both `/v1/messages` and `/v1/chat/completions`.

### Modified Capabilities

- `model-pair-defaults`: recognise Bedrock OpenAI model IDs (`openai.*`, `*.openai.*`) alongside
  `openai/` when picking the default `judge` route mode.

## Impact

- New module `src/thetarelay/bedrock.py`; small hooks in `src/thetarelay/config.py`,
  `src/thetarelay/proxy.py`, `pyproject.toml`, `uv.lock`, docs, `CHANGELOG.md`, and tests.
- Out of scope: direct `bedrock-mantle` endpoint support, pricing table lookup for Bedrock model
  IDs in `thetarelay report`, and live AWS integration tests (all tests use `httpx.MockTransport`).
