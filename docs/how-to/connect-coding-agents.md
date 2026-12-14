# How to connect a coding agent

Set the base URL of the agent to the proxy address. The default address is
`http://127.0.0.1:8788`. Start the proxy first, for example with
`uvx thetarelay proxy --preset anthropic --debug`.

| Agent | API | Page |
|---|---|---|
| Claude Code | Anthropic Messages | [Claude Code](claude-code.md) |
| OpenCode | OpenAI Chat Completions | [OpenCode](opencode.md) |
| Cursor | OpenAI Chat Completions | [Cursor](cursor.md) |
| Aider | OpenAI Chat Completions | [Aider](aider.md) |
| Pi | OpenAI Chat Completions | [Pi](set-up-pi.md) |

Setups for the proxy itself:

- [Anthropic API for both tiers](../reference/configuration.md#presets): `--preset anthropic`
- [OpenRouter](use-openrouter.md)
- [Amazon Bedrock](use-amazon-bedrock.md)

## Paths

- Anthropic Messages API: set the base URL without `/v1`, for example `http://127.0.0.1:8788`.
- OpenAI Chat Completions API: set the base URL with `/v1`, for example
  `http://127.0.0.1:8788/v1`.

## Keys

ThetaRelay sends the frontier key (`OPENROUTER_API_KEY` or `THETARELAY_FRONTIER_API_KEY`) to
the frontier tier in place of the key of the agent. If neither variable is set, it sends the
key of the agent. It never sends the key of the agent to the lite tier.

## Make sure that routing works

1. Start the proxy with `--debug`.
2. Send one request from the agent.
3. Make sure that the proxy prints a line with `→ lite` or `→ frontier`.

The model name that the agent sends has no effect. ThetaRelay replaces it with the model of the
tier.
