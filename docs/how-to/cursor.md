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

Cursor can send requests from its own servers. If a `127.0.0.1` address does not work, give
the proxy a public HTTPS address, for example with a tunnel, and keep the proxy private. The
proxy has no login of its own.

## Make sure that it works

Start the proxy with `--debug` and send one request. Make sure that the proxy prints a line
with `→ lite` or `→ frontier`.

## See your savings

Set `THETARELAY_TURN_LOG=turns.jsonl` when you start the proxy, then run
`thetarelay report turns.jsonl`. See [Check your savings](check-your-savings.md).
