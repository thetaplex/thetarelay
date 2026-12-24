# How to check your savings

Use the turn log to compare request counts, cache use and costs. The report estimates what the
same requests would have cost on the frontier model alone. To view totals in a browser while
the proxy runs, see [Use the dashboard](use-the-dashboard.md).

1. Start the proxy with your usual provider settings:

   ```sh
   uvx thetarelay proxy
   ```

   The turn log is on by default and writes to `~/.local/state/thetarelay/turns.jsonl` (or
   under `$XDG_STATE_HOME`). The proxy prints the exact path at start. Keep the log private.
   See [Turn log](../reference/http-api.md#turn-log).

2. Use your coding agent through ThetaRelay as usual. See
   [How to connect a coding agent](connect-coding-agents.md).

3. Run the report:

   ```sh
   uvx thetarelay report
   ```

   With no path, `thetarelay report` reads the default log and its rotated `.1` file. Pass a
   file path if you logged to a custom `THETARELAY_TURN_LOG`.

4. Read the totals. The report lists requests and token counts for each tier. Use `--json` if
   you want to read the same data in a script.

   - `actual cost` adds up the dollar amounts in the log. It counts missing costs as zero.
   - `saving` compares that total to the `frontier-only cost (estimate)`.
   - `shadow requests` lists shadow cost separately. It is not in the routing total.

## The estimate is a guide

**Check for missing costs.** OpenRouter can report costs in dollars. Anthropic and Amazon
Bedrock report counts of tokens but not costs. The report does not price those calls for you.
If the report counts a billed call as zero, use your provider's usage data to check spend.

With Claude subscription sign-in, the report can show token counts, not subscription dollars or
remaining usage. Check `/usage` in Claude Code for your account's usage.

The frontier-only estimate prices the lite replies at frontier rates. It uses the token counts
from the routed run, not the result of a second run. The frontier model may use a different
number of tokens. It may also read more or fewer tokens from the cache. For a measured comparison, see
[Benchmarks](../reference/benchmarks.md).

## Use the report offline

Give the prices yourself. The units are USD for one million tokens. `--offline` stops the price lookup:

```sh
uvx thetarelay report --offline --price-input 5 --price-output 25
```

Add `--price-cache-read` and `--price-cache-write` if you know them. Without them, ThetaRelay
uses the input price. These prices change the frontier-only estimate, not the reported cost.
If you give no prices with `--offline`, the estimate and the saving are `n/a`.
