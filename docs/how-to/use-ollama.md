# How to use Ollama for the lite tier

Keep your frontier model hosted and run the lite model on your computer with
[Ollama](https://ollama.com/). There is no change to the address your agent uses.

## Steps

1. Start Ollama and pull a model that supports tool calls. For example:

   ```sh
   ollama pull qwen3:8b
   ```

2. Choose your frontier provider. For [OpenRouter](use-openrouter.md), set `OPENROUTER_API_KEY`
   and keep the default frontier URL and model. For [Bedrock](use-amazon-bedrock.md), keep your
   frontier settings and AWS credentials. To use Anthropic for the frontier tier, set its
   [URL and model](../reference/configuration.md#frontier-tier), not `--preset anthropic`.

3. Set the lite URL and model. Leave the lite key empty:

   ```sh
   THETARELAY_PRESET= THETARELAY_LITE_API_KEY= \
     THETARELAY_LITE_BASE_URL=http://127.0.0.1:11434 \
     THETARELAY_LITE_MODEL=qwen3:8b \
     THETARELAY_LITE_MAX_REQUEST_CHARS=16000 \
     uvx thetarelay proxy --debug
   ```

   Set `THETARELAY_LITE_MAX_REQUEST_CHARS` to suit Ollama's configured context length. For a
   4,096-token context, 16,000 characters is a rough starting point, not a hard token limit.
   If most requests are too large, use a model that can handle a longer context.
   To use a Bedrock AWS profile, replace `uvx thetarelay` with `uvx --from 'thetarelay[bedrock]' thetarelay`.

4. [Connect your agent](connect-coding-agents.md). Check the debug output for the tier that
   answered each request.

To compare tool calls before you use the lite model's replies, start in
[shadow mode](compare-in-shadow-mode.md). Routing still sends requests to the frontier
provider when needed. This is not a fully offline setup.
