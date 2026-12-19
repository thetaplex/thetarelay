# How to use Amazon Bedrock

Send both tiers to Amazon Bedrock. You can also keep the lite tier on a local Ollama server.

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Access to the Claude models in the example, or to other Bedrock models your agent can use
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

With the `bedrock` extra, ThetaRelay can read an AWS profile.

If you set `THETARELAY_LITE_API_KEY` or `THETARELAY_FRONTIER_API_KEY`, ThetaRelay uses it for
that tier. If not, it uses the AWS credentials above.

## Lite tier on Ollama

Keep your Bedrock frontier settings and follow [Use Ollama for the lite tier](use-ollama.md).
Keep the `bedrock` extra if you use an AWS profile.

Then connect your agent. See [Connect a coding agent](connect-coding-agents.md). All
settings are in [Configuration](../reference/configuration.md).
