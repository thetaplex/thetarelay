# Configuration

The tested setup is Claude Opus 5.5 and Claude Haiku 5.5: see [Tested models](tested-models.md).
Without a preset, both tiers default to OpenRouter.

ThetaRelay reads its configuration from environment variables when it starts.

## Server

| Variable | Default | Description |
|---|---|---|
| `THETARELAY_HOST` | `127.0.0.1` | Bind address. |
| `THETARELAY_PORT` | `8788` | Bind port. |
| `THETARELAY_HEADROOM_MIDDLEWARE` | `true` | Loads [Headroom compression](#headroom-compression) if `headroom-ai` is installed. |

ThetaRelay has no client authentication. Bind to a local address unless a gateway controls
access. See the [Security policy](../../SECURITY.md#running-the-proxy).

## Presets

| Variable | Default | Description |
|---|---|---|
| `THETARELAY_PRESET` | Empty | `anthropic`: both tiers use the Anthropic API (`https://api.anthropic.com`), frontier model `claude-opus-5-5`, lite model `claude-haiku-5-5`. This is for API-key billing. The lite key comes from `THETARELAY_LITE_API_KEY`, else `ANTHROPIC_API_KEY`; with neither, start-up fails. Any `THETARELAY_*` variable you set wins over the preset. Same as `thetarelay proxy --preset anthropic`. For a Claude subscription login, leave the preset and frontier key empty. See [Claude Code setup](../how-to/claude-code.md#use-your-claude-subscription-for-the-frontier-tier). |

For `api.anthropic.com`, the proxy sends an API key in `x-api-key`, not `Authorization: Bearer`.
If the client sends no `anthropic-version`, the proxy sets it to `2023-06-01`. With an empty
`THETARELAY_FRONTIER_API_KEY`, the proxy forwards the agent's authentication headers. This can
include Claude Code's saved subscription login. An explicit frontier key replaces those
headers. The proxy strips `Authorization` and `x-api-key` before it sends a lite request.

## Lite tier

The lite tier takes the easy requests. It can be a local server (Ollama) or a hosted one
(the Anthropic API, Amazon Bedrock or OpenRouter).

| Variable | Default | Description |
|---|---|---|
| `THETARELAY_LITE_BASE_URL` | `https://openrouter.ai/api` | Base URL without `/v1`. Examples: Ollama (`http://127.0.0.1:11434`), `https://api.anthropic.com`, `https://openrouter.ai/api`, or `https://bedrock-runtime.<region>.amazonaws.com`. |
| `THETARELAY_LITE_MODEL` | `anthropic/claude-haiku-5.5` | Model for easy requests. |
| `THETARELAY_LITE_API_KEY` | Empty | Key sent as `Authorization: Bearer` to the lite tier. Empty: ThetaRelay sends no key (or uses AWS credentials for a Bedrock tier). It never sends the key of the agent to the lite tier. |
| `THETARELAY_LITE_DISABLE_THINKING` | `true` | Sends `thinking: {"type": "disabled"}` (Anthropic) or `reasoning_effort: "none"` (OpenAI) to the lite tier. |
| `THETARELAY_LITE_MAX_REQUEST_CHARS` | `400000` | Requests larger than this number of characters go to the frontier tier. The default keeps Haiku 5.5 under about 100k prompt tokens, above which its price is higher. For a local lite model, use about 4 times its context length in tokens. |
| `THETARELAY_LITE_TIMEOUT` | `30.0` | If the lite tier sends nothing for this number of seconds, the request goes to the frontier tier. |
| `THETARELAY_ESCALATE_ON_STOP` | `false` | Asks the frontier tier to check before a lite reply with no tool call ends the turn. The proxy sends the lite reply if the frontier model confirms the stop with `<EASY/>`. Otherwise, the frontier reply replaces it. The check adds a frontier call. |

## Frontier tier

| Variable | Default | Description |
|---|---|---|
| `THETARELAY_FRONTIER_BASE_URL` | `https://openrouter.ai/api` | Base URL without `/v1`. Examples: `https://api.anthropic.com`, `https://openrouter.ai/api` or `https://bedrock-runtime.<region>.amazonaws.com`. |
| `THETARELAY_FRONTIER_MODEL` | `anthropic/claude-opus-5.5` | Model for hard requests. |
| `THETARELAY_FRONTIER_API_KEY` | Empty | Frontier credential. On the Anthropic API, ThetaRelay sends this key as `x-api-key`. On other HTTP providers, it sends `Authorization: Bearer`. When empty, the proxy forwards the agent's authentication headers, except for Bedrock, which uses AWS credentials. For OpenRouter URLs only, the proxy uses `OPENROUTER_API_KEY` before the agent's key. |

## Routing

| Variable | Default | Description |
|---|---|---|
| `THETARELAY_EASY_THRESHOLD` | `0.7` | A request goes to the lite tier only if the judge gives P(easy) above this value. For the built-in judge, P(easy) is the estimated probability that the frontier model would call the step easy. Must be between 0 and 1. |
| `THETARELAY_STAY_REQUESTS` | `1` | After a failed tool result, this number of agent requests go to the frontier tier without the judge. |
| `THETARELAY_ROUTE_MODE` | `judge` for recognized OpenAI frontier IDs, `hybrid` otherwise | `hybrid`: the judge can pick lite directly. Otherwise the frontier model can answer or hand off with `<EASY>instruction</EASY>`. `judge`: no frontier triage. `triage`: let the frontier model decide without the judge. Requests that end with the user's own message skip triage. `random`, `lite`, and `frontier` are evaluation baselines. See [Routing flow](routing-flow.md). |
| `THETARELAY_RANDOM_LITE_SHARE` | `0.5` | Probability of choosing the lite tier in `random` mode after the size and recent-failure checks. |
| `THETARELAY_LITE_GUARD` | `off` | `irreversible`: a lite reply with an irreversible step or a malformed tool call is discarded and the frontier tier is asked instead. `writes`: also discards file-editing steps. `off`: lite replies are not checked. While the guard is on, calls to tools that have no function name (such as OpenAI `custom` tools) count as malformed. |
| `THETARELAY_SHADOW_SHARE` | `0.0` | Share (0 to 1) of eligible frontier requests to also send to the lite tier. Needs the turn log, which is on by default, so values above 0 send shadow requests without setting `THETARELAY_TURN_LOG`. The agent does not see the lite reply. Each shadow adds a lite request, which can add cost on a paid tier. See [Shadow mode](../how-to/compare-in-shadow-mode.md). |

## Headroom compression

Use the `headroom` extra to load the compression middleware. Run it with
`uvx --from 'thetarelay[headroom]' thetarelay proxy` plus the options for your provider.
`/stats` reports whether the middleware is active as `headroom_middleware_active`.

Compression can change earlier messages and reduce prompt-cache reuse. Use
`--no-headroom-middleware` or set `THETARELAY_HEADROOM_MIDDLEWARE=false` to turn it off.

## Logs

| Variable | Default | Description |
|---|---|---|
| `THETARELAY_DEBUG` | `false` | Prints one line to standard error for each request. |
| `THETARELAY_TURN_LOG` | `~/.local/state/thetarelay/turns.jsonl` (or `$XDG_STATE_HOME/thetarelay/turns.jsonl`) | Path of a JSON Lines file. ThetaRelay appends one line for each request and prints the path at start. Uses `$XDG_STATE_HOME` when it holds an absolute path. Rotates the default file above 50 MB into `turns.jsonl.1` (replaces an older `.1`). Never rotates a path you set. Expands `~`. Set `off` or empty to turn the log off. See [HTTP API](http-api.md#turn-log). |
| `THETARELAY_TURN_LOG_TEXT` | `false` | When `true`, also writes `triage_hint` and shadow call `target` text to the turn log. These fields can hold paths, commands or secrets. When `false`, `triage_hint` is absent and `target` is `null`, even for a path you set. `shadow.match` still compares the real targets. |
