# How to use Claude Code with ThetaRelay

Claude Code uses the Anthropic Messages API (`POST /v1/messages`).

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [Claude Code](https://docs.claude.com/en/docs/claude-code/overview)
- An Anthropic API key for API billing, not a Claude subscription

## Steps

1. In one terminal, start the proxy:

   ```sh
   export ANTHROPIC_API_KEY='your-anthropic-api-key'
   uvx thetarelay proxy --preset anthropic --debug
   ```

2. In a second terminal, set the API key and point Claude Code at the proxy. Do not add `/v1`:

   ```sh
   export ANTHROPIC_API_KEY='your-anthropic-api-key'
   ANTHROPIC_BASE_URL=http://127.0.0.1:8788 claude
   ```

## Make sure that it works

Send a request. Look for a line like this in the proxy terminal:

```text
[thetarelay] conv 33723461a51d msg 1  P(easy)=0.99  judge → lite (claude-haiku-5-5)  status 200  1689 ms
```

A line with `→ lite` or `→ frontier` shows that routing works.

## Check token use

Set `THETARELAY_TURN_LOG=turns.jsonl` before you start the proxy. Then use
`uvx thetarelay report turns.jsonl` to check token counts and cache use. The Anthropic API does
not report dollar costs to ThetaRelay. See [Check your savings](check-your-savings.md).
