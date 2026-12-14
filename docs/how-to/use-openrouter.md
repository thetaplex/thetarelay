# How to use OpenRouter for both tiers

The default settings send the frontier and lite requests to OpenRouter. Models are Claude
Opus 5.5 and Claude Haiku 5.5.

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- An [OpenRouter](https://openrouter.ai) API key
- Optional: [Ollama](https://ollama.com/download) 0.35 or later, for the judge

## Steps

1. Optional: get the judge. At start-up, ThetaRelay uses the first of these: your
   `THETARELAY_JUDGE_URL`; a local Ollama with `tev1`; the OpenRouter judge. With none of them,
   it prints a warning and uses `triage` mode.

   ```sh
   ollama pull tev1
   ```

2. Start the proxy:

   ```sh
   export OPENROUTER_API_KEY=sk-or-...
   export THETARELAY_LITE_API_KEY=$OPENROUTER_API_KEY
   uvx thetarelay proxy --debug
   ```

3. Connect your agent. See [Connect a coding agent](connect-coding-agents.md).

To see what routing saved, see [Check your savings](check-your-savings.md).
