# How to use Amazon Bedrock

You can point the frontier tier at Amazon Bedrock and the lite tier at local Ollama.

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Access to the Claude models in Amazon Bedrock
- [Ollama](https://ollama.com/download) with a lite model, for example `qwen3:8b`
- AWS credentials. Use `AWS_BEARER_TOKEN_BEDROCK`, or `AWS_ACCESS_KEY_ID` and
  `AWS_SECRET_ACCESS_KEY`, or an AWS profile (`aws login` or `aws sso login`). A profile needs the
  `bedrock` extra: `uv tool install "thetarelay[bedrock]"`.

## Steps

```sh
export THETARELAY_FRONTIER_BASE_URL=https://bedrock-runtime.us-east-1.amazonaws.com
export THETARELAY_FRONTIER_MODEL=us.anthropic.claude-opus-5-5-v1:0
export THETARELAY_LITE_BASE_URL=http://127.0.0.1:11434
export THETARELAY_LITE_MODEL=qwen3:8b
export THETARELAY_LITE_MAX_REQUEST_CHARS=128000
thetarelay proxy --debug
```

Then connect your agent. See [Connect a coding agent](connect-coding-agents.md). All
settings are in [Configuration](../reference/configuration.md).
