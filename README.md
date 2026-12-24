# ThetaRelay

[![CI](https://github.com/thetaplex/thetarelay/actions/workflows/ci.yml/badge.svg)](https://github.com/thetaplex/thetarelay/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/thetarelay)](https://pypi.org/p/thetarelay)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

**Not every coding-agent step needs your most expensive model.**

ThetaRelay is a local proxy for coding agents. It sends easy steps to a cheaper hosted or local
model and keeps hard steps on your frontier model.

[Quickstart](#quickstart) · [Agents and providers](#agents-and-providers) · [Benchmarks](#benchmarks)

## Features

- **Route each step.** The built-in judge runs in the proxy, not on a separate model server.
  In hybrid mode, the frontier model can answer or [hand off an instruction](docs/explanation/how-routing-works.md#the-decision).
- **Reuse the prompt cache.** Routing keeps [prompt prefixes](docs/explanation/how-routing-works.md#prompt-cache)
  reusable. Cache hits depend on the provider and model.
- **Mix providers.** Pair a hosted frontier model with [local Ollama](docs/how-to/use-ollama.md)
  or a second hosted model. The lite tier does not get the agent's API key.
- **Fall back to the frontier model.** After a tool failure, the next step goes to the
  frontier tier. Requests that are too large go to the frontier tier too.
  [Optional checks](docs/explanation/how-routing-works.md#fallbacks-and-optional-checks)
  can reject a lite reply or ask the frontier model to confirm a stop.
- **Try a lite model on real requests.** Use [shadow mode](docs/how-to/compare-in-shadow-mode.md)
  to compare the tools both models would call. The agent does not receive the lite reply.
- **See what gets routed.** Use debug logs, `/stats`, the [dashboard](docs/how-to/use-the-dashboard.md), or the [turn log and cost report](docs/how-to/check-your-savings.md).
- **Compress requests if you need to.** [Headroom](docs/reference/configuration.md#headroom-compression)
  is optional. Compare cache hits with and without it.

## Quickstart

You need [uv](https://docs.astral.sh/uv/getting-started/installation/),
[Claude Code](https://docs.claude.com/en/docs/claude-code/overview), and an Anthropic API key.
These commands send requests to the Anthropic API. They do not use your Claude subscription.
To use your saved Claude login with a local or separately billed lite model, see
[Claude subscription setup](docs/how-to/claude-code.md#use-your-claude-subscription-for-the-frontier-tier).
For API billing, set `ANTHROPIC_API_KEY` in both terminals.

Terminal 1, the proxy:

```sh
export ANTHROPIC_API_KEY='your-anthropic-api-key'
uvx thetarelay proxy --preset anthropic --debug
```

Terminal 2, Claude Code through the proxy:

```sh
export ANTHROPIC_API_KEY='your-anthropic-api-key'
ANTHROPIC_BASE_URL=http://127.0.0.1:8788 claude
```

Send a request. The proxy log shows which tier answered. Example log excerpts:

```text
P(easy)=0.99  judge → lite
P(easy)=0.41  judge; triage → frontier
```

## Agents and providers

**Agents:** [Claude Code](docs/how-to/claude-code.md) · [OpenCode](docs/how-to/opencode.md) ·
[Cursor](docs/how-to/cursor.md) · [Aider](docs/how-to/aider.md) · [Pi](docs/how-to/set-up-pi.md)

**Providers:** [Anthropic API](docs/how-to/use-anthropic-api.md) ·
[Amazon Bedrock](docs/how-to/use-amazon-bedrock.md) · [OpenRouter](docs/how-to/use-openrouter.md) ·
[Ollama for the lite tier](docs/how-to/use-ollama.md)

Other clients can use [Anthropic Messages or OpenAI Chat Completions](docs/how-to/connect-coding-agents.md).
For each tier, choose a server that supports your agent's API.

## Benchmarks

In this test, the cost fell by **27%** per task. With routing, Pi solved one fewer task. The
run used 30 held-out tasks from SWE-bench Verified. It paired Claude Opus 5.5 with Claude Haiku
5.5 on Amazon Bedrock.

This benchmark uses prices from the Bedrock list. It does not measure your Claude subscription bill or
usage limit. See [Claude Code billing options](docs/how-to/claude-code.md#choose-the-billing-setup).

| Setup | Resolved | Mean cost/task | Median time | Frontier cache read share |
|---|---:|---:|---:|---:|
| Opus only | 27/30 | $0.155 | 62 s | 86.8% |
| ThetaRelay | 26/30 | $0.114 | 51 s | 88.5% |

The sample is too small to tell if routing changes the solve rate. Cost savings can differ
with other agents, providers, and model pairs. This run used the optional lite guard and stop check.
See the [method and limits](docs/reference/benchmarks.md) and [per-task results](benchmarks/heldout-30/report.md).

## Install

Prerequisites: Python 3.13 or later, [uv](https://docs.astral.sh/uv/getting-started/installation/),
and [just](https://just.systems/man/en/packages.html) for a source checkout.

```sh
uv tool install thetarelay
```

From source:

```sh
git clone https://github.com/thetaplex/thetarelay.git
cd thetarelay
just setup
```

## Usage

| Task | Command |
|---|---|
| Start the proxy | `thetarelay proxy` |
| Start with the Anthropic API for both tiers | `thetarelay proxy --preset anthropic` |
| Print every routing decision | `thetarelay proxy --debug` |
| Turn off the default turn log | `THETARELAY_TURN_LOG=off thetarelay proxy` |
| Summarize usage and provider-reported costs | `thetarelay report` |
| Open the dashboard | `http://127.0.0.1:8788/dashboard` |
| Show request counts per tier | `curl http://127.0.0.1:8788/stats` |

In a source checkout, use `just run` in place of `thetarelay`, for example `just run proxy`.

## Links

- [Documentation](docs/README.md)
- [Known limitations](docs/reference/known-limitations.md)
- [Changelog](CHANGELOG.md)
- [Contributing](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Community guidelines](CODE_OF_CONDUCT.md)

If you find ThetaRelay useful, give it a star so more people can find it.

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
