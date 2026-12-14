# How to use Claude Code with ThetaRelay

Claude Code uses the Anthropic Messages API (`POST /v1/messages`).

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [Claude Code](https://docs.claude.com/en/docs/claude-code/overview)
- An Anthropic API key

## Steps

1. In one terminal, start the proxy:

   ```sh
   export ANTHROPIC_API_KEY=sk-ant-...
   uvx thetarelay proxy --preset anthropic --debug
   ```

2. In a second terminal, point Claude Code at the proxy. Do not add `/v1`:

   ```sh
   ANTHROPIC_BASE_URL=http://127.0.0.1:8788 claude
   ```

## Make sure that it works

Send one request. The proxy terminal prints one line for each request:

```text
[thetarelay] conv 33723461a51d msg 1  P(easy)=0.99  judge → lite (claude-haiku-5-5)  status 200  1689 ms
```

Without a judge, the lines show `triage` in place of `judge`. A line with `→ lite` or
`→ frontier` shows that routing works.

## See your savings

```sh
THETARELAY_TURN_LOG=turns.jsonl uvx thetarelay proxy --preset anthropic
thetarelay report turns.jsonl
```

The first line of the report is the headline. See [Check your savings](check-your-savings.md).
