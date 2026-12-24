# How to use Claude Code with ThetaRelay

Claude Code sends Anthropic Messages requests to ThetaRelay. You can keep your saved Claude
subscription login for the frontier tier, use an API key, or use a cloud provider. The lite
tier always has separate credentials. It can run on Ollama without a key.

## Choose the billing setup

| Setup | Frontier tier | Lite tier | Who bills the request? |
|---|---|---|---|
| Subscription with local model | Your saved Claude Code login | Local Ollama | Anthropic usage limits apply only to requests sent to Claude. |
| Subscription with hosted model | Your saved Claude Code login | A separate lite-provider key | Anthropic bills frontier requests. The lite provider bills lite requests. |
| Anthropic API | Anthropic API key | Anthropic API key or another lite provider | Anthropic API usage is billed per token. |
| Amazon Bedrock | AWS credentials | AWS credentials or another lite provider | AWS bills the Bedrock calls. |
| OpenRouter | OpenRouter API key | OpenRouter API key or another lite provider | OpenRouter bills the calls it serves. |

For a mixed setup, configure the [frontier](../reference/configuration.md#frontier-tier) and
[lite](../reference/configuration.md#lite-tier) tiers separately. See
[Bedrock](use-amazon-bedrock.md), [OpenRouter](use-openrouter.md), and
[Ollama](use-ollama.md) for provider-specific steps.

## Use your Claude subscription for the frontier tier

This setup uses the Claude Code login already saved on your computer. ThetaRelay does not ask
for or store that login. It forwards Claude Code's frontier authentication to Anthropic. It
removes the authentication headers before a request goes to the lite tier.

Anthropic documents the `ANTHROPIC_BASE_URL` gateway setup: when you set only that variable,
Claude Code can keep using your saved login. The gateway must forward the `Authorization` and
OAuth `anthropic-beta` headers. ThetaRelay passes these headers to the Anthropic frontier when
you do not set `THETARELAY_FRONTIER_API_KEY`.
See [Anthropic's gateway and subscription notes](https://code.claude.com/docs/en/llm-gateway#subscriptions-and-gateways).

This guide is for your own local Claude Code session. Do not expose the proxy as a shared
service or pass other people's Claude login through it. See Anthropic's
[authentication terms](https://code.claude.com/docs/en/legal-and-compliance#authentication-and-credential-use).

### Subscription and local Ollama

Prerequisites: [uv](https://docs.astral.sh/uv/getting-started/installation/),
[Claude Code](https://docs.claude.com/en/docs/claude-code/overview), a Claude account signed
in to Claude Code, and [Ollama](https://ollama.com/) running on this computer.

1. Pull a lite model that supports tool calls:

   ```sh
   ollama pull qwen3:8b
   ```

2. Start ThetaRelay in one terminal. Do not use `--preset anthropic`: that preset needs an API
   key for its hosted lite tier. This example uses the built-in judge without frontier triage,
   so each hard step makes one Claude request instead of a triage request followed by a handoff.

   ```sh
   env -u THETARELAY_PRESET \
     -u THETARELAY_FRONTIER_API_KEY \
     -u THETARELAY_LITE_API_KEY \
     -u ANTHROPIC_API_KEY \
     -u ANTHROPIC_AUTH_TOKEN \
     THETARELAY_FRONTIER_BASE_URL=https://api.anthropic.com \
     THETARELAY_FRONTIER_MODEL=claude-opus-5-5 \
     THETARELAY_LITE_BASE_URL=http://127.0.0.1:11434 \
     THETARELAY_LITE_MODEL=qwen3:8b \
     THETARELAY_LITE_MAX_REQUEST_CHARS=16000 \
     THETARELAY_ROUTE_MODE=judge \
     uvx thetarelay proxy --debug --no-headroom-middleware
   ```

3. In a second terminal, point Claude Code at the proxy. Remove API-key environment variables
   for this command so Claude Code uses its saved subscription login:

   ```sh
   env -u ANTHROPIC_API_KEY -u ANTHROPIC_AUTH_TOKEN \
     ANTHROPIC_BASE_URL=http://127.0.0.1:8788 claude
   ```

4. In Claude Code, run `/status`. Check that it uses your Claude account login, not an API key.
   Send a request. The proxy log should show `→ lite` for a local request or `→ frontier` for
   one sent to Claude.

The commands above remove `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN` for the Claude Code
process. If either variable is set, Claude Code can use it instead of your saved login. Do not
copy your subscription token into an environment variable or config file.

Set `THETARELAY_ROUTE_MODE=hybrid` if you want Claude to triage uncertain steps. A triage call
uses your Claude account's usage too. `judge` sends uncertain steps straight to Claude instead.

### Subscription and a hosted lite model

Use the same frontier settings as above. In step 2, replace the local lite settings and add an
OpenRouter key:

```sh
env -u THETARELAY_PRESET -u THETARELAY_FRONTIER_API_KEY \
  THETARELAY_FRONTIER_BASE_URL=https://api.anthropic.com \
  THETARELAY_FRONTIER_MODEL=claude-opus-5-5 \
  THETARELAY_LITE_BASE_URL=https://openrouter.ai/api \
  THETARELAY_LITE_MODEL=anthropic/claude-haiku-5.5 \
  THETARELAY_LITE_API_KEY='your-openrouter-api-key' \
  THETARELAY_ROUTE_MODE=judge \
  uvx thetarelay proxy --debug --no-headroom-middleware
```

The lite key is separate from the Claude subscription. OpenRouter bills lite requests to its
account. Use the same pattern with another hosted lite provider that accepts the Anthropic or
OpenAI API, and set its URL, model and key.

## Use an Anthropic API key

This setup uses API billing, not your Claude subscription. In the proxy terminal:

```sh
export ANTHROPIC_API_KEY='your-anthropic-api-key'
uvx thetarelay proxy --preset anthropic --debug
```

In a second terminal:

```sh
export ANTHROPIC_API_KEY='your-anthropic-api-key'
ANTHROPIC_BASE_URL=http://127.0.0.1:8788 claude
```

The preset uses Opus for frontier requests and Haiku for lite requests. The API key pays for
both tiers. You can give the lite tier a separate provider key with
`THETARELAY_LITE_API_KEY`.

## Check that it works

Start the proxy with `--debug`. A line with `→ lite` or `→ frontier` shows which tier answered.
The proxy writes a turn log by default, so you can run `uvx thetarelay report` or open
`http://127.0.0.1:8788/dashboard` without extra flags.

With a Claude subscription, the log can show token and cache counts. Claude does not report
dollar cost to ThetaRelay. The report's dollar estimate is not your subscription bill or usage
limit. Check your account in Claude Code with `/usage`. See [Check your savings](check-your-savings.md).
