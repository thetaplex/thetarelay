# thetarelay

Open-source routing proxy (PyPI) for coding agents (Pi, OpenCode, Cursor, Claude Code). A built-in logistic judge (in-process, `judge_weights.json`) sends easy requests to a lite model (local on Ollama or hosted) and hard requests to a frontier model. Each tier can be the Anthropic API, Amazon Bedrock, OpenRouter, or Ollama (or any server with the Anthropic Messages and OpenAI Chat Completions APIs). Part of the ThetaPlex organisation.

## Stack
Python 3.13+, uv, hatchling, FastAPI, uvicorn, httpx. Optional extra: `headroom` (`headroom-ai`). Dev tools live in the `dev` dependency group. Apache-2.0.

## Commands
- `just setup` - install from the lockfile
- `just check` - lint, format check, mypy, tests (what CI runs)
- `just fmt` - format and apply safe lint fixes
- `just run proxy --help` - inspect proxy CLI options

## Rules
- Tests never hit real provider APIs; mock with `httpx.MockTransport`.
- Never print or log secrets or API keys.
- Preserve Anthropic and OpenAI prefix caches: forward request bodies unchanged except `model` (thinking off for the lite tier; a top-level `cache_control` on either tier when the client set no marker). Never edit the system prompt, messages or tools. One exception: `triage` and `hybrid` modes, and the `THETARELAY_ESCALATE_ON_STOP` check, append a router note after the last message and, if the client set no cache marker, mark the last real message (for every frontier model, OpenAI included), so the cache entry ends before the note; after an easy triage, the lite request likewise gets the frontier model's instruction as a router note after the last message.
- Never send the client's cloud credentials to the lite tier; it gets only `THETARELAY_LITE_API_KEY`.
- Uncertain routing goes to the frontier tier (judge error, recent failure, oversized request).
