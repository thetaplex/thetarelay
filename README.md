# ThetaRelay

[![CI](https://github.com/thetaplex/thetarelay/actions/workflows/ci.yml/badge.svg)](https://github.com/thetaplex/thetarelay/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/thetarelay)](https://pypi.org/p/thetarelay)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

Cut your coding agent's model bill by about a fifth: easy steps go to Haiku, hard ones stay on Opus.

![Claude Code fixes a bug through ThetaRelay; each step goes to Haiku, and the report shows the cost against Opus only](docs/assets/demo.gif)

A one-file bug fix, so every step went to Haiku. On real tasks the saving is smaller; see below.

SWE-bench Verified, 60 tasks, Claude Opus 5.5 and Claude Haiku 5.5 on Amazon Bedrock, Pi agent:

| Setup | Resolved | Cost per task |
|---|---|---|
| Opus only | 48/60 | $0.172 |
| ThetaRelay | 45/60 | $0.132 (-23%) |
| Haiku only | 39/60 | $0.006 |

The cost saving is significant. The difference in resolved tasks from Opus only is not.
A control run that sent steps to Haiku at random, with the same safety checks, did as well as
the judge: on this benchmark the judge's choices did not add to the saving. See
[Benchmarks](docs/reference/benchmarks.md).

## Quickstart

For Claude Code with an Anthropic API key. Prerequisite: [uv](https://docs.astral.sh/uv/getting-started/installation/).

Terminal 1, the proxy:

```sh
export ANTHROPIC_API_KEY=sk-ant-...
uvx thetarelay proxy --preset anthropic
```

Terminal 2, Claude Code through the proxy:

```sh
export ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_BASE_URL=http://127.0.0.1:8788 claude
```

Add `--debug` to the
proxy to see each routing decision:

```text
[thetarelay] conv 33723461a51d msg 1  P(easy)=0.99  judge → lite (claude-haiku-5-5)  status 200  1689 ms
[thetarelay] conv 1af65bd07298 msg 7  P(easy)=0.41  judge; triage → frontier (claude-opus-5-5)  status 200  21734 ms
```

Other setups: [OpenRouter](docs/how-to/use-openrouter.md),
[Amazon Bedrock](docs/how-to/use-amazon-bedrock.md), and one page per agent:
[Claude Code](docs/how-to/claude-code.md), [OpenCode](docs/how-to/opencode.md),
[Cursor](docs/how-to/cursor.md), [Aider](docs/how-to/aider.md), [Pi](docs/how-to/set-up-pi.md).

> **Tested models.** Cost savings are measured only with Claude Opus 5.5 (frontier) and Claude
> Haiku 5.5 (lite). With other models, routing can cost more than no routing. See
> [Tested models](docs/reference/tested-models.md).

## Why it exists

Most requests in a coding-agent session are routine: read a file, search, list, run the tests.
A frontier model is expensive for these steps. ThetaRelay sends them to a cheap lite model and
keeps the frontier model for debugging, planning and difficult edits. A small judge model
decides which is which. Without a judge, the frontier model decides. The agent sees one model:
each response comes from one model, unchanged.

ThetaRelay works with agents that use the Anthropic Messages API or the OpenAI Chat Completions
API.

### The prompt cache keeps working

ThetaRelay changes only the `model` field of a request. On requests that the frontier model
triages, it also adds a short note after the last message. It never edits the system prompt,
the messages or the tools. The provider prompt cache keeps working. Routers that rewrite
prompts lose it.

## Install

Prerequisites: Python 3.13 or later, [uv](https://docs.astral.sh/uv/getting-started/installation/),
and [just](https://just.systems/man/en/packages.html) for a source checkout. Optional:
[Ollama](https://ollama.com/download) 0.35 or later, for a local judge.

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
| Write a JSON line for each request | `THETARELAY_TURN_LOG=turns.jsonl thetarelay proxy` |
| Show your savings (first line is a one-sentence headline) | `thetarelay report turns.jsonl` |
| Ask the judge about one step | `thetarelay judge "[tool bash] FAILED test_dst"` |
| Show request counts per tier | `curl http://127.0.0.1:8788/stats` |

In a source checkout, use `just run` in place of `thetarelay`, for example `just run proxy`.

## Documentation

- [Connect a coding agent](docs/how-to/connect-coding-agents.md)
- [Check your savings](docs/how-to/check-your-savings.md)
- [How routing works](docs/explanation/how-routing-works.md)
- [Reference: CLI, configuration, HTTP API](docs/README.md#reference)
- [Benchmarks](docs/reference/benchmarks.md)
- [Tested models](docs/reference/tested-models.md)
- [Known limitations](docs/reference/known-limitations.md)

## Links

- [Changelog](CHANGELOG.md)
- [Contributing](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Code of conduct](CODE_OF_CONDUCT.md)

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
