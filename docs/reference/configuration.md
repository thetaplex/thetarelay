# Configuration

The defaults are the only setup measured to reduce cost: see [Tested models](tested-models.md).

ThetaRelay reads its configuration from environment variables when it starts.

## Server

| Variable | Default | Description |
|---|---|---|
| `THETARELAY_HOST` | `127.0.0.1` | Bind address. |
| `THETARELAY_PORT` | `8788` | Bind port. |
| `THETARELAY_HEADROOM_MIDDLEWARE` | `true` | Loads the Headroom `CompressionMiddleware` if `headroom-ai` is installed. |

## Presets

| Variable | Default | Description |
|---|---|---|
| `THETARELAY_PRESET` | Empty | `anthropic`: both tiers use the Anthropic API (`https://api.anthropic.com`), frontier model `claude-opus-5-5`, lite model `claude-haiku-5-5`. The lite key comes from `THETARELAY_LITE_API_KEY`, else `ANTHROPIC_API_KEY`; with neither, start-up fails. Any `THETARELAY_*` variable you set wins over the preset. Same as `thetarelay proxy --preset anthropic`. Without Ollama there is no judge, so ThetaRelay uses `triage`. |

When a tier's base URL is `api.anthropic.com`, its key is sent as `x-api-key` (not `Authorization: Bearer`), and requests carry `anthropic-version` (`2023-06-01` if the agent sent none). The frontier tier forwards the agent's own credentials when `THETARELAY_FRONTIER_API_KEY` is empty; the lite tier never gets them.

## Lite tier

The lite tier takes the easy requests. It can be a local server (Ollama) or a hosted one
(OpenRouter or Amazon Bedrock).

| Variable | Default | Description |
|---|---|---|
| `THETARELAY_LITE_BASE_URL` | `https://openrouter.ai/api` | Base URL without `/v1`. Examples: Ollama (`http://127.0.0.1:11434`), `https://openrouter.ai/api`, or `https://bedrock-runtime.<region>.amazonaws.com`. |
| `THETARELAY_LITE_MODEL` | `anthropic/claude-haiku-5.5` | Model for easy requests. |
| `THETARELAY_LITE_API_KEY` | Empty | Key sent as `Authorization: Bearer` to the lite tier. Empty: ThetaRelay sends no key (or uses AWS credentials for a Bedrock tier). It never sends the key of the agent to the lite tier. |
| `THETARELAY_LITE_DISABLE_THINKING` | `true` | Sends `thinking: {"type": "disabled"}` (Anthropic) or `reasoning_effort: "none"` (OpenAI) to the lite tier. |
| `THETARELAY_LITE_MAX_REQUEST_CHARS` | `400000` | Requests larger than this number of characters go to the frontier tier. The default keeps Haiku 5.5 under about 100k prompt tokens, above which its price is higher. For a local lite model, use about 4 times its context length in tokens. |
| `THETARELAY_LITE_TIMEOUT` | `30.0` | If the lite tier sends nothing for this number of seconds, the request goes to the frontier tier. |
| `THETARELAY_ESCALATE_ON_STOP` | `false` | `true`: if a lite response has no tool call (so it would end the agent's turn), the frontier model checks it first. The frontier request has a short note at the end. If the frontier model answers `<EASY/>` (the task is complete and this was only the final reply), the lite reply goes to the agent and you pay for a few output tokens. Otherwise the frontier model does the next step and its reply goes to the agent; the lite reply is discarded. |

## Frontier tier

| Variable | Default | Description |
|---|---|---|
| `THETARELAY_FRONTIER_BASE_URL` | `https://openrouter.ai/api` | Base URL without `/v1`. Examples: `https://openrouter.ai/api` or `https://bedrock-runtime.<region>.amazonaws.com`. |
| `THETARELAY_FRONTIER_MODEL` | `anthropic/claude-opus-5.5` | Model for hard requests. |
| `THETARELAY_FRONTIER_API_KEY` | Empty | Key sent as `Authorization: Bearer`. For non-Bedrock URLs, ThetaRelay falls back to `OPENROUTER_API_KEY` and then the key of the agent. For Amazon Bedrock URLs, ThetaRelay uses `AWS_BEARER_TOKEN_BEDROCK` or AWS SigV4 credentials (`AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`, or your AWS profile with `thetarelay[bedrock]`). |

## Judge

| Variable | Default | Description |
|---|---|---|
| `THETARELAY_JUDGE_URL` | Chosen at start-up | Decision API endpoint. If set, ThetaRelay uses it and picks nothing. If empty, it picks a judge in this order: (1) Ollama (`http://127.0.0.1:11434/v1/systemone`), if it answers on port 11434 within 1 second and has the judge model; (2) OpenRouter (`https://openrouter.ai/api/alpha/decisions`, `typesafe/jev-1.14`), if the frontier or lite base URL is on `openrouter.ai` and a key is available; (3) no judge. With no judge, ThetaRelay prints a warning and, unless you set `THETARELAY_ROUTE_MODE`, uses `triage` (or `frontier` for OpenAI frontier models, which turns routing off). |
| `THETARELAY_JUDGE_MODEL` | `tev1` (Ollama), `typesafe/jev-1.14` (OpenRouter) | Judge model. On OpenRouter, a value without `/` is ignored and `typesafe/jev-1.14` is used. For Ollama, `tev1` matches `tev1:latest`; a tag such as `tev1:0.8b` must match exactly. |
| `THETARELAY_JUDGE_API_KEY` | Empty | Key for the judge endpoint. Ollama does not need one. For the OpenRouter judge, the order is this variable, `OPENROUTER_API_KEY`, then the API key of the OpenRouter tier. |
| `THETARELAY_JUDGE_TIMEOUT` | `10.0` | Time limit of one judge request, in seconds. If it expires, the request goes to the frontier tier. |
| `THETARELAY_EASY_THRESHOLD` | `0.7` | A request goes to the lite tier only if the judge gives P(easy) above this value. Must be between 0 and 1. For `tev1:0.8b`, use approximately `0.5`. |
| `THETARELAY_STAY_REQUESTS` | `0` | After a failed tool result, this number of agent requests go to the frontier tier without the judge. |
| `THETARELAY_ROUTE_MODE` | `judge` for OpenAI frontier models, `hybrid` otherwise; `triage` or `frontier` if no judge is found and you did not set it | `hybrid`: the judge first; a request it does not send to the lite tier goes to the frontier tier with the note (see `triage`). `judge`: the judge decides alone. `triage`: no judge; the frontier model gets each request with a short note at the end and either does the step or answers `<EASY/>`, and then the request goes to the lite tier. Oversized requests and requests after a failure go to the frontier tier without the note. `random`, `lite`, `frontier`: evaluation baselines. |
| `THETARELAY_LITE_GUARD` | `off` | `irreversible`: a lite reply with an irreversible step or a malformed tool call is discarded and the frontier tier is asked instead. `writes`: also discards file-editing steps. `off`: lite replies are not checked. While the guard is on, calls to tools that have no function name (such as OpenAI `custom` tools) count as malformed. |
| `THETARELAY_SHADOW_SHARE` | `0.0` | Share (0 to 1) of frontier-tier requests that are also sent to the lite tier in the background and logged (`shadow` in the [turn log](http-api.md#turn-log)). Needs `THETARELAY_TURN_LOG`. Each shadow is one more lite request, which costs money on a hosted lite tier. Requests over `THETARELAY_LITE_MAX_REQUEST_CHARS` get no shadow. While it is active, the judge is asked in every route mode, which adds judge latency (up to `THETARELAY_JUDGE_TIMEOUT`) to each request; routing does not change. |

## Logs

| Variable | Default | Description |
|---|---|---|
| `THETARELAY_DEBUG` | `false` | Prints one line to standard error for each request. |
| `THETARELAY_TURN_LOG` | Empty (off) | Path of a JSON Lines file. ThetaRelay appends one line for each request. See [HTTP API](http-api.md#turn-log). |
