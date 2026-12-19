# How to use OpenCode with ThetaRelay

This page uses the API for OpenAI Chat Completions (`POST /v1/chat/completions`).

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [OpenCode](https://opencode.ai/docs/)
- A running proxy. See [Connect a coding agent](connect-coding-agents.md).

## Steps

1. Add a custom provider to `opencode.json`. The provider uses the OpenAI-compatible package:

   ```json
   {
     "$schema": "https://opencode.ai/config.json",
     "provider": {
       "thetarelay": {
         "npm": "@ai-sdk/openai-compatible",
         "name": "ThetaRelay",
         "options": { "baseURL": "http://127.0.0.1:8788/v1" },
         "models": { "auto": { "name": "ThetaRelay" } }
       }
     }
   }
   ```

   If this does not work with your version, see the
   [OpenCode provider docs](https://opencode.ai/docs/providers/) for custom providers.

2. Start OpenCode with the model `thetarelay/auto`. The proxy replaces the model name, so
   `auto` has no effect.

## Make sure that it works

Start the proxy with `--debug` and send one request. Make sure that the proxy prints a line
with `→ lite` or `→ frontier`.

## See your savings

Set `THETARELAY_TURN_LOG=turns.jsonl` when you start the proxy, then run
`uvx thetarelay report turns.jsonl`. See [Check your savings](check-your-savings.md).
