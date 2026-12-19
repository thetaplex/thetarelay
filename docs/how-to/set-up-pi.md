# How to connect Pi to ThetaRelay

Use ThetaRelay as a provider for the [Pi](https://pi.dev/) coding agent. This example uses
OpenRouter for both tiers. You can use [Bedrock](use-amazon-bedrock.md) instead or choose a
[local lite model on Ollama](use-ollama.md). The optional tools at the end are not needed to
connect Pi.

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [Node.js](https://nodejs.org/) 20 or later, with npm
- An [OpenRouter](https://openrouter.ai/) account and API key

## 1. Install the tools

```sh
uv tool install thetarelay
npm install -g @earendil-works/pi-coding-agent
```

## 2. Start the proxy

Do this step in its own terminal, and keep that terminal open while you use Pi.

```sh
export OPENROUTER_API_KEY='your-openrouter-api-key'
export THETARELAY_LITE_API_KEY="$OPENROUTER_API_KEY"
THETARELAY_TURN_LOG=~/thetarelay-turns.jsonl thetarelay proxy --debug
```

Look in the proxy log for the model and the reason for each request.

## 3. Connect Pi to the proxy

Add a `thetarelay` provider to `~/.pi/agent/models.json`. If the file does not exist, create
it with this content. If it exists, add the `thetarelay` entry to `providers`.

```json
{
  "providers": {
    "thetarelay": {
      "baseUrl": "http://127.0.0.1:8788/v1",
      "api": "openai-completions",
      "apiKey": "unused",
      "models": [{ "id": "auto" }]
    }
  }
}
```

The proxy sends your OpenRouter key, so `apiKey` can be any text. The proxy also replaces the
model name, so `auto` has no effect.

If `~/.pi/agent/settings.json` has an `enabledModels` list, add `"thetarelay/*"` to it.

## 4. Start Pi

In a second terminal, in your project:

```sh
pi --model thetarelay/auto
```

## Make sure that it works

1. Send a request from Pi.
2. Make sure the proxy prints `→ lite` or `→ frontier`. Either shows that Pi reached the proxy.
3. Show the request counts:

   ```sh
   curl http://127.0.0.1:8788/stats
   ```

The file `~/thetarelay-turns.jsonl` has one line for each request, with the token counts and the
OpenRouter cost.

## Subscription logins

Pi subscription logins do not work through ThetaRelay. ChatGPT logins use the OpenAI Responses
API, which ThetaRelay does not serve. GitHub Copilot ignores a configured base URL.

Do not route a Claude subscription login from Pi through the proxy. Anthropic allows
subscription sign-in only in Claude Code itself. See Anthropic's
[authentication terms](https://code.claude.com/docs/en/legal-and-compliance#authentication-and-credential-use).
To use a Claude subscription with routing, use [Claude Code](claude-code.md) or
[OpenCode Claude Agent](opencode.md#use-your-claude-subscription). Use an API key for Pi.

## If something is wrong

| Problem | Cause and fix |
|---|---|
| Most requests show `too_large_for_lite` | The request is longer than 400,000 characters. Skills, RTK and OpenSpec make the system prompt of Pi longer. Remove skills that you do not use, or see `THETARELAY_LITE_MAX_REQUEST_CHARS` in [Configuration](../reference/configuration.md). |
| `cached_tokens` in the turn log stays near 0 for frontier requests | Headroom can change earlier messages, and then the frontier prompt cache does not match. Start the proxy with `--no-headroom-middleware` and compare. |
| Pi cannot connect | The proxy does not run. Do step 2 again. |

## See your savings

```sh
thetarelay report ~/thetarelay-turns.jsonl
```

See [Check your savings](check-your-savings.md).

## Optional tools

- [Headroom](../reference/configuration.md#headroom-compression) compresses requests in the proxy.
- Use RTK to shorten the output from commands before Pi reads it. Use OpenSpec to define changes in a project.
  On a system with [Homebrew](https://brew.sh/), install them and add the RTK hook:

  ```sh
  brew install rtk openspec
  rtk init -g --agent pi
  ```

  Run `openspec init --tools pi` from each project where you want to use OpenSpec.

- Add skills if you need them. For example, install Superpowers and Ponytail as Pi packages:

  ```sh
  pi install git:github.com/obra/superpowers
  pi install git:github.com/DietrichGebert/ponytail
  ```

  Add Codebase to Course as a skill directory with Git:

  ```sh
  mkdir -p ~/.pi/agent/skills
  git clone https://github.com/zarazhangrui/codebase-to-course ~/.pi/agent/skills/codebase-to-course
  ```
