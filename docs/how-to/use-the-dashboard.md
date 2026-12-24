# How to use the dashboard

View routing totals, cache use, costs and latency in your browser while the proxy runs.
The dashboard reads your turn log.

## Open the dashboard

1. Start the proxy as usual. The turn log is on by default, so you do not need extra flags.
2. Open `http://127.0.0.1:8788/dashboard` in your browser. If you changed `THETARELAY_PORT`,
   use that port instead.
3. Pick a time range at the top of the page: 24 hours, 7 days, 30 days, or all.

## Read what the page shows

The page shows totals and charts across the selected range:

- Requests by tier (`lite` and `frontier`)
- Reported cost and estimated saving
- Input, output and prompt cache tokens
- Judge `P(easy)` scores against the threshold
- Routing reasons, errors and fallbacks
- Step groups, latency, models and conversations (by hash)

To get the same data as JSON, request `GET /dashboard/data?range=7d` (values: `24h`, `7d`,
`30d`, `all`). That JSON format can change between releases.

## Read cost and saving

The reported cost adds up the dollar amounts that providers return in responses. For the
estimated saving, the proxy fetches public frontier prices from OpenRouter, as
`thetarelay report` does. It prices lite tokens at frontier rates and compares that estimate to
the reported cost.

OpenRouter reports costs in dollars. Anthropic and Amazon Bedrock report token counts, not
costs. The dashboard counts calls without a reported cost separately. If any frontier request
in the range has no reported cost, the dashboard shows `n/a` for the saving. Check your
provider dashboard, or run `/usage` in Claude Code, for your real spend.

For offline pricing or a summary you can share, see [Check your savings](check-your-savings.md).

## If the dashboard is empty or limited

- **No requests yet:** Send a request through your coding agent, then reload the page.
- **Wrong time range:** Switch the range to `all` to check older sessions.
- **Turn log is off:** With `THETARELAY_TURN_LOG=off` (or empty), the page shows only counts
  since the proxy started. Unset `THETARELAY_TURN_LOG` and restart the proxy to log full data.
- **Custom log path:** The dashboard reads `THETARELAY_TURN_LOG`, or the default log and its
  rotated `.1` file.

## Privacy and access

The dashboard shows totals and hashes only. It never shows prompts, replies, triage hints or
shadow targets, even when `THETARELAY_TURN_LOG_TEXT=true`.

The dashboard has no login. Anyone who can reach the proxy port can open it. Keep the default
bind address `127.0.0.1`, or put an authenticated gateway in front of the proxy. See the
[Security policy](../../SECURITY.md#running-the-proxy).
