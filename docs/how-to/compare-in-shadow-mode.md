# How to compare a lite model in shadow mode

Keep the frontier model in charge while you see which tools the lite model would call. The
agent never receives the shadow reply.

## Steps

1. Configure both tiers as usual. Use a lite endpoint you trust: it gets a copy of sampled
   requests, including their conversation and tool definitions.
2. Set shadow mode and start the proxy. The turn log is on by default, so you do not need
   `THETARELAY_TURN_LOG`. Keep any options your setup needs, such as `--preset`.

   ```sh
   export THETARELAY_ROUTE_MODE=frontier
   export THETARELAY_SHADOW_SHARE=0.25
   uvx thetarelay proxy
   ```

   To log file paths and commands in `shadow.*.target`, also set `THETARELAY_TURN_LOG_TEXT=true`.

3. [Connect your agent](connect-coding-agents.md) and use it as usual. The proxy samples about
   one in four requests. It skips requests that are too large for the lite tier.
4. Check `shadow.match` in the [turn log](../reference/http-api.md#turn-log) (the proxy prints
   its path at start). `shadow.match` compares tool names and real targets even when `target`
   is `null`. It does not check whether the task succeeded. If neither reply calls a tool, they
   match.

Each shadow adds a request to the lite provider, which can add cost on a paid tier. Because
the turn log is on by default, setting `THETARELAY_SHADOW_SHARE` above 0 sends shadow requests
right away. Keep the log private, especially with `THETARELAY_TURN_LOG_TEXT=true`, because
targets can hold paths, commands or secrets. To stop shadow requests, set
`THETARELAY_SHADOW_SHARE=0` and restart the proxy. Unset `THETARELAY_ROUTE_MODE` to go back to
default routing.
