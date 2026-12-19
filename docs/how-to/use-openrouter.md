# How to use OpenRouter for both tiers

The default settings send the frontier and lite requests to OpenRouter. Models are Claude
Opus 5.5 and Claude Haiku 5.5.

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- An [OpenRouter](https://openrouter.ai) API key

## Steps

1. Start the proxy:

   ```sh
   export OPENROUTER_API_KEY='your-openrouter-api-key'
   export THETARELAY_LITE_API_KEY=$OPENROUTER_API_KEY
   uvx thetarelay proxy --debug
   ```

2. Connect your agent. See [Connect a coding agent](connect-coding-agents.md).

To check estimated savings, see [Check your savings](check-your-savings.md). To keep your
frontier model on OpenRouter and run a local lite model, see [Use Ollama](use-ollama.md).
