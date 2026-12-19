# How to connect a coding agent

Set the base URL of the agent to the proxy address. The default address is
`http://127.0.0.1:8788`. Start the proxy first, for example with
`uvx thetarelay proxy --preset anthropic --debug`.

| Agent | API | Subscription login | Page |
|---|---|---|---|
| Claude Code | Anthropic Messages | Claude subscription | [Claude Code](claude-code.md) |
| OpenCode | OpenAI Chat Completions, or Anthropic Messages through Claude Agent | Claude subscription, through Claude Agent | [OpenCode](opencode.md) |
| Cursor | OpenAI Chat Completions | No | [Cursor](cursor.md) |
| Aider | OpenAI Chat Completions | No | [Aider](aider.md) |
| Pi | OpenAI Chat Completions | No | [Pi](set-up-pi.md) |

Setups for the proxy itself:

- [Anthropic API](use-anthropic-api.md): `--preset anthropic`
- [OpenRouter](use-openrouter.md)
- [Amazon Bedrock](use-amazon-bedrock.md)
- [Ollama for the lite tier](use-ollama.md)

## Paths

- Anthropic Messages API: set the base URL without `/v1`, for example `http://127.0.0.1:8788`.
- OpenAI Chat Completions: set the base URL with `/v1`, for example
  `http://127.0.0.1:8788/v1`.

Use upstream servers that support your agent's API and tool calls. ThetaRelay does not offer
the OpenAI Responses API.

## Keys

`THETARELAY_FRONTIER_API_KEY` sets the frontier credential. If it is empty, ThetaRelay forwards
the agent's credentials for ordinary HTTP providers. On a direct Anthropic frontier, this can
include Claude Code's saved subscription login. The agent's environment must not set
`ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN` if you want Claude Code to use that login. See
[Claude Code subscription setup](claude-code.md#use-your-claude-subscription-for-the-frontier-tier).

- Anthropic API: forwards the agent's `x-api-key` or `Authorization` header. An explicit
  `THETARELAY_FRONTIER_API_KEY` replaces it.
- Amazon Bedrock: uses `AWS_BEARER_TOKEN_BEDROCK`, AWS environment variables, or the AWS
  credential chain. It does not use the agent's Anthropic login.
- OpenRouter: uses `OPENROUTER_API_KEY` if set, else the agent's key. An explicit
  `THETARELAY_FRONTIER_API_KEY` takes precedence.
- Other URLs: forwards the agent's key unless `THETARELAY_FRONTIER_API_KEY` is set.

ThetaRelay removes the agent's `Authorization` and `x-api-key` headers on lite requests. A
hosted lite tier needs its own `THETARELAY_LITE_API_KEY`, or AWS credentials for Bedrock. A
local lite server such as Ollama usually needs no key. With `--preset anthropic`, the lite tier
uses `ANTHROPIC_API_KEY` or `THETARELAY_LITE_API_KEY`.

## Make sure that routing works

1. Start the proxy with `--debug`.
2. Send one request from the agent.
3. Make sure that the proxy prints a line with `→ lite` or `→ frontier`.

The model name that the agent sends has no effect. ThetaRelay replaces it with the model of the
tier.
