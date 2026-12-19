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

`THETARELAY_FRONTIER_API_KEY` is the key for the frontier tier. If it is empty, ThetaRelay uses
a key that depends on the provider:

- Anthropic API: the key of the agent. With `--preset anthropic`, the lite tier uses
  `ANTHROPIC_API_KEY`.
- Amazon Bedrock: `AWS_BEARER_TOKEN_BEDROCK`, AWS environment variables, or the AWS credential
  chain.
- OpenRouter: `OPENROUTER_API_KEY`, then the key of the agent.
- Other URLs: the key of the agent.

ThetaRelay removes the agent's `Authorization` and `x-api-key` headers on lite requests. It
still sends the conversation and tools to the lite provider.

## Make sure that routing works

1. Start the proxy with `--debug`.
2. Send one request from the agent.
3. Make sure that the proxy prints a line with `→ lite` or `→ frontier`.

The model name that the agent sends has no effect. ThetaRelay replaces it with the model of the
tier.
