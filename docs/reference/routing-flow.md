# Routing flow

This page shows, in one diagram, how ThetaRelay picks the tier for each request, and [How routing works](../explanation/how-routing-works.md) explains the reasons.

## Decision diagram

```mermaid
flowchart TD
    req(["Request from agent"]) --> forced{"ROUTE_MODE is lite or frontier?"}
    forced -->|"lite"| forced_lite["Lite server (forced: no guard, no stop check, no fallback)"]
    forced_lite --> reply(["Reply to agent"])
    forced -->|"frontier"| frontier["Frontier server (no note)"]
    forced -->|"No"| size{"Request chars #gt; LITE_MAX_REQUEST_CHARS?"}

    size -->|"Yes"| frontier
    size -->|"No"| stay{"Failed tool result in last STAY_REQUESTS requests? (default 1)"}

    stay -->|"Yes"| frontier
    stay -->|"No"| user_turn{"ROUTE_MODE is triage and last message is the user's own?"}
    user_turn -->|"Yes (user_turn)"| frontier
    user_turn -->|"No"| is_triage{"ROUTE_MODE is triage?"}

    is_triage -->|"Yes"| triage["Frontier server with router note after last message (triage)"]
    is_triage -->|"No"| is_random{"ROUTE_MODE is random?"}

    is_random -->|"Yes"| coin{"Coin #lt; RANDOM_LITE_SHARE?"}
    coin -->|"Yes"| lite_send
    coin -->|"No"| frontier
    is_random -->|"No (judge or hybrid)"| judge["Ask judge (modes judge and hybrid)"]

    judge --> threshold{"p_easy #gt; EASY_THRESHOLD?"}
    threshold -->|"Yes"| lite_send
    threshold -->|"No"| is_hybrid{"ROUTE_MODE is hybrid?"}
    is_hybrid -->|"Yes"| hybrid_user{"Last message is the user's own?"}
    hybrid_user -->|"Yes"| frontier
    hybrid_user -->|"No"| triage
    is_hybrid -->|"No (judge)"| frontier

    triage --> triage_easy{"Frontier delegates with #lt;EASY#gt; or #lt;EASY/#gt;?"}
    triage_easy -->|"No (does the step)"| reply
    triage_easy -->|"Yes (add the handoff instruction if present)"| lite_send

    subgraph lite_stage["Lite stage (from judge, random, or triage)"]
        lite_send["Send to lite server"] --> lite_err{"No answer, or status 5xx?"}
        lite_err -->|"No"| lite_guard{"LITE_GUARD not off and reply fails guard?"}
        lite_guard -->|"No"| lite_stop{"ESCALATE_ON_STOP true and no tool call?"}
    end

    lite_err -->|"Yes (suffix: lite_failed)"| frontier
    lite_guard -->|"Yes (suffix: lite_malformed, lite_irreversible, or lite_wrote at writes)"| frontier
    lite_stop -->|"Yes"| stop_check["Frontier server with router note after last message (stop check)"]
    stop_check --> stop_easy{"Reply is only #lt;EASY/#gt;?"}
    stop_easy -->|"Yes (send the lite reply, no suffix)"| reply
    stop_easy -->|"No (frontier does the step, suffix: lite_stopped)"| reply
    lite_stop -->|"No"| reply

    frontier --> reply

    classDef lite fill:#dbeafe,stroke:#2563eb,color:#0f172a
    classDef frontier fill:#fef3c7,stroke:#d97706,color:#0f172a
    classDef reply fill:#dcfce7,stroke:#16a34a,color:#0f172a

    class forced_lite,lite_send lite
    class triage,frontier frontier
    class reply reply
```

Setting names in the diagram drop the `THETARELAY_` prefix.

## Settings in the diagram

| Setting | Default | Effect |
|---|---|---|
| `THETARELAY_ROUTE_MODE` | `hybrid` (`judge` for recognized OpenAI frontier IDs) | Picks the routing mode: `hybrid`, `judge`, `triage`, `random`, `lite`, or `frontier`. |
| `THETARELAY_LITE_MAX_REQUEST_CHARS` | `400000` | Sends requests larger than this character count to the frontier tier with no note. |
| `THETARELAY_STAY_REQUESTS` | `1` | Sends this many requests after a failed tool result to the frontier tier with no note (`0` turns this rule off). |
| `THETARELAY_EASY_THRESHOLD` | `0.7` | Sends a request to the lite stage when the judge returns `p_easy` above this value. |
| `THETARELAY_RANDOM_LITE_SHARE` | `0.5` | Sets the probability of sending a request to the lite stage in `random` mode. |
| `THETARELAY_LITE_GUARD` | `off` | Checks lite replies before the stop check: `irreversible` drops malformed or irreversible tool calls, and `writes` also drops file-editing steps. |
| `THETARELAY_ESCALATE_ON_STOP` | `false` | When `true`, the frontier tier checks a lite reply with no tool call: `<EASY/>` sends the lite reply, anything else replaces it. |

For all settings and full details, see [Configuration](configuration.md).

## Reason values

| End of diagram | `x-thetarelay-reason` / turn-log `reason` |
|---|---|
| `ROUTE_MODE` is `lite` | `forced_lite` |
| `ROUTE_MODE` is `frontier` | `forced_frontier` |
| Request chars are more than `LITE_MAX_REQUEST_CHARS` | `too_large_for_lite` |
| Failed tool result within `STAY_REQUESTS` requests | `recent_failure (N requests ago)` |
| `ROUTE_MODE` is `triage` and the request ends with the user's own message | `user_turn` |
| `ROUTE_MODE` is `triage` (frontier answers or hands off to lite) | `triage` |
| `ROUTE_MODE` is `random` (lite or frontier) | `random` |
| Judge picks lite (`p_easy > EASY_THRESHOLD`) or picks frontier without triage | `judge` |
| Judge does not pick lite in `hybrid` mode and frontier triages (answers or hands off to lite) | `judge; triage` |

A fallback from the lite tier adds a suffix: `; lite_failed`, `; lite_stopped`, `; lite_malformed`, `; lite_irreversible` or `; lite_wrote` (see [HTTP API](http-api.md#response-headers)).

## Not in the diagram

- **[Shadow routing](../explanation/how-routing-works.md#shadow-routing):** ThetaRelay sends a copy of some frontier requests to the lite tier. The agent never sees the lite reply.
- **[Prompt cache](../explanation/how-routing-works.md#prompt-cache):** The diagram skips the body changes that keep the prompt cache active.
