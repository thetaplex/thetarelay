# How to use Cursor with ThetaRelay

Cursor can send requests to an OpenAI-compatible base URL (`POST /v1/chat/completions`).

## Prerequisites

- [Cursor](https://cursor.com/docs)
- A running proxy. See [Connect a coding agent](connect-coding-agents.md).

## Steps

1. In the Cursor settings, find the models page and the option to override the OpenAI base
   URL. See the [Cursor docs](https://cursor.com/docs) for the exact place in your version.
2. Set the base URL to `http://127.0.0.1:8788/v1`.
3. Add a custom model name, for example `auto`. The proxy replaces the model name.

Cursor can send requests from its own servers. Those requests cannot reach your computer at
`127.0.0.1`. For remote access, put the proxy behind an HTTPS gateway with access controls.
ThetaRelay has no client authentication. Do not expose it through a public tunnel without
authentication.

Cursor plan models do not go through a custom base URL. The base URL applies only to your own
API key, for chat models. So ThetaRelay cannot route Cursor subscription usage.

## Make sure that it works

Start the proxy with `--debug` and send one request. Make sure that the proxy prints a line
with `→ lite` or `→ frontier`.

## See your savings

Set `THETARELAY_TURN_LOG=turns.jsonl` when you start the proxy, then run
`uvx thetarelay report turns.jsonl`. See [Check your savings](check-your-savings.md).
