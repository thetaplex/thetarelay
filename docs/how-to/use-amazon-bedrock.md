# How to use Amazon Bedrock

Send both tiers to Amazon Bedrock. You can also keep the lite tier on a local Ollama server.

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Access to the Claude models in Amazon Bedrock
- AWS credentials. Use `AWS_BEARER_TOKEN_BEDROCK`, or `AWS_ACCESS_KEY_ID` and
  `AWS_SECRET_ACCESS_KEY`, or an AWS profile (`aws login` or `aws sso login`).

## Both tiers on Bedrock

```sh
export THETARELAY_FRONTIER_BASE_URL=https://bedrock-runtime.us-east-1.amazonaws.com
export THETARELAY_FRONTIER_MODEL=us.anthropic.claude-opus-5-5
export THETARELAY_LITE_BASE_URL=https://bedrock-runtime.us-east-1.amazonaws.com
export THETARELAY_LITE_MODEL=us.anthropic.claude-haiku-5-5
uvx --from "thetarelay[bedrock]" thetarelay proxy --debug
```

The `bedrock` extra lets ThetaRelay read an AWS profile.

If `THETARELAY_LITE_API_KEY` or `THETARELAY_FRONTIER_API_KEY` is set, ThetaRelay sends it as the
Bedrock key. If not, it uses the AWS credentials above.

## Lite tier on Ollama

Install [Ollama](https://ollama.com/download) with a lite model, for example `qwen3:8b`. Then
replace the lite settings:

```sh
export THETARELAY_LITE_BASE_URL=http://127.0.0.1:11434
export THETARELAY_LITE_MODEL=qwen3:8b
export THETARELAY_LITE_MAX_REQUEST_CHARS=128000
```

Then connect your agent. See [Connect a coding agent](connect-coding-agents.md). All
settings are in [Configuration](../reference/configuration.md).
