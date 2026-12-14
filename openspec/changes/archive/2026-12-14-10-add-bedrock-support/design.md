# Design: Amazon Bedrock support

## Context

ThetaRelay forwards coding-agent requests on `/v1/messages` (Anthropic Messages) and
`/v1/chat/completions` (OpenAI Chat Completions) to independent lite and frontier tiers while
preserving provider prompt caches and never leaking client credentials to the lite tier.

## Decisions

- **Detect Bedrock from the tier base URL.** Any tier whose `base_url` hostname contains
  `bedrock-runtime` (regional, FIPS, VPC, or mock test hosts like `bedrock-runtime.us-east-1.test`)
  uses the Bedrock adapter. Region is parsed from the hostname, falling back to `AWS_REGION`,
  `AWS_DEFAULT_REGION`, then `us-east-1`. No new environment variables are needed.
- **Credential precedence and isolation.** Explicit tier key (`THETARELAY_*_API_KEY`) wins, then
  `AWS_BEARER_TOKEN_BEDROCK`, then `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY` (pure stdlib
  SigV4), then optional `botocore` session (`aws login`, SSO profiles, IAM roles, run via
  `asyncio.to_thread`). `RouterConfig.from_env()` does not fall back to `OPENROUTER_API_KEY` when
  `frontier_base_url` is a Bedrock URL, and client `Authorization`/`x-api-key`/`anthropic-*`
  headers and client query strings (`?beta=true`) are never forwarded to Bedrock.
- **Stdlib SigV4 and EventStream, optional `botocore` extra.** CI runs `uv sync --locked` without
  optional extras. Pure-stdlib SigV4 (`service="bedrock"`, double-percent-encoded canonical URI
  segments for `:0` and ARN `/` paths) and binary AWS EventStream decoding (prelude and message
  CRC32 checks, all 10 header value types) keep base installs light and CI fully tested. Adding
  `bedrock = ["botocore>=1.40.0"]` as an optional extra enables full AWS CLI / SSO credential
  chains.
- **Three wire paths.**
  1. `/v1/messages` + Claude model (`anthropic.claude` in model ID): `InvokeModel` /
     `InvokeModelWithResponseStream`, leaving `system`, `tools`, and `messages[:-1]` untouched,
     placing block-level `cache_control` on the last block of `messages[-1]` when the client set
     none, dropping `thinking` when `lite_disable_thinking` is true, filtering `anthropic-beta`
     to Bedrock's allowlist, and decoding binary EventStream chunks to Anthropic SSE.
  2. `/v1/chat/completions` + OpenAI model (`openai.` / `.openai.` / `/openai.`): Bedrock's native
     `/openai/v1/chat/completions` without `cache_control` markers.
  3. All other Bedrock combinations (`/v1/chat/completions` to Claude/Nova/Qwen/Llama/DeepSeek,
     or `/v1/messages` to non-Claude Bedrock models): deterministic `Converse` / `ConverseStream`
     translation, merging consecutive same-role messages (including OpenAI `tool` results and
     triage notes), emitting `cachePoint` only for Claude and Nova models, and normalizing
     Converse's uncached `inputTokens` into OpenAI `prompt_tokens = inp + cache_read + cache_write`.
- **Unified error handling.** Missing credentials raise `BedrockAuthError(httpx.RequestError)` and
  EventStream exceptions or CRC mismatches raise `httpx.ReadError`, so existing `proxy.py`
  `httpx.TransportError` handling automatically escalates lite failures (`lite_failed`) and
  returns 502 JSON on frontier failures without ever logging secrets.

## Risks / Trade-offs

- [Converse translation on `/v1/chat/completions` to Claude omits Anthropic-only extended thinking
  blocks] -> Agents that need native Claude thinking blocks can connect via `/v1/messages`.
- [Bedrock does not return inline USD cost] -> Token and cache counts are recorded accurately;
  `thetarelay report` computes costs via `--price-input`/`--price-output`.
