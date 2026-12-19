# How to use OpenCode with ThetaRelay

This page covers two setups: a custom provider for OpenAI Chat Completions
(`POST /v1/chat/completions`), and the Claude Agent provider for Anthropic Messages.

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [OpenCode](https://opencode.ai/docs/)
- A running proxy. See [Connect a coding agent](connect-coding-agents.md).

## Steps

1. Add a custom provider to `opencode.json`. The provider uses the OpenAI-compatible package:

   ```json
   {
     "$schema": "https://opencode.ai/config.json",
     "provider": {
       "thetarelay": {
         "npm": "@ai-sdk/openai-compatible",
         "name": "ThetaRelay",
         "options": { "baseURL": "http://127.0.0.1:8788/v1" },
         "models": { "auto": { "name": "ThetaRelay" } }
       }
     }
   }
   ```

   If this does not work with your version, see the
   [OpenCode provider docs](https://opencode.ai/docs/providers/) for custom providers.

2. Start OpenCode with the model `thetarelay/auto`. The proxy replaces the model name, so
   `auto` has no effect.

## Use your Claude subscription

OpenCode has a [Claude Agent](https://opencode.ai/docs/claude-agent/) provider. It runs the
real Claude Code (version 2.1.248 or later) on your computer, signed in with
`claude auth login`.

1. Start ThetaRelay as in
   [Claude Code subscription setup](claude-code.md#use-your-claude-subscription-for-the-frontier-tier).

2. Add `settings.baseURL` for `claude-agent` in `opencode.jsonc`, without `/v1` (Anthropic
   Messages):

   ```jsonc
   {
     "$schema": "https://opencode.ai/config.json",
     "providers": {
       "claude-agent": {
         "settings": { "baseURL": "http://127.0.0.1:8788" }
       }
     }
   }
   ```

   OpenCode passes `settings.baseURL` to Claude Code as `ANTHROPIC_BASE_URL`. Claude Code
   keeps its saved subscription login and sends requests through ThetaRelay. Do not set
   `settings.apiKey` or `settings.authToken`. They map to `ANTHROPIC_API_KEY` and
   `ANTHROPIC_AUTH_TOKEN` and replace your saved login. Start OpenCode from a shell
   where `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN` are not set, for the same reason.

3. In OpenCode, run `/connect`, select Claude Agent, and then run `/models`. You can also sign
   in from the terminal with `opencode auth login claude-agent`.

OpenCode shows no cost for a custom base URL. Check your usage in Claude Code with `/usage`.

Other OpenCode subscription logins do not work through ThetaRelay. GitHub Copilot takes its
endpoint from the account and ignores a configured base URL. ChatGPT uses the OpenAI Responses
API, which ThetaRelay does not serve.

## Make sure that it works

Start the proxy with `--debug` and send one request. Make sure that the proxy prints a line
with `→ lite` or `→ frontier`.

## See your savings

Set `THETARELAY_TURN_LOG=turns.jsonl` when you start the proxy, then run
`uvx thetarelay report turns.jsonl`. See [Check your savings](check-your-savings.md).
