# How to use Aider with ThetaRelay

Aider uses the API for OpenAI Chat Completions (`POST /v1/chat/completions`). Aider has no
subscription login and needs an API key for the frontier tier, set on the proxy or passed by
Aider.

## Prerequisites

- [Aider](https://aider.chat/docs/)
- A running proxy. See [Connect a coding agent](connect-coding-agents.md).

## Steps

1. Set the base URL and a key. The key can be any text if the proxy has a frontier key:

   ```sh
   export OPENAI_API_BASE=http://127.0.0.1:8788/v1
   export OPENAI_API_KEY=unused
   ```

2. Start Aider with an OpenAI-style model name. The proxy replaces it:

   ```sh
   aider --model openai/auto
   ```

   See the [Aider docs on OpenAI-compatible APIs](https://aider.chat/docs/llms/openai-compat.html).

## Make sure that it works

Start the proxy with `--debug` and send one request. Make sure that the proxy prints a line
with `→ lite` or `→ frontier`.

## See your savings

Set `THETARELAY_TURN_LOG=turns.jsonl` when you start the proxy, then run
`uvx thetarelay report turns.jsonl`. See [Check your savings](check-your-savings.md).
