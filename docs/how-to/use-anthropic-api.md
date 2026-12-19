# How to use the Anthropic API

Use the Anthropic preset to send both tiers to the Anthropic API. The table below lists the
models for each tier.

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- An Anthropic API key

This page uses API billing. To use a saved Claude Code subscription login for frontier requests,
see [Claude Code subscription setup](claude-code.md#use-your-claude-subscription-for-the-frontier-tier).

## Steps

1. Start the proxy:

   ```sh
   export ANTHROPIC_API_KEY='your-anthropic-api-key'
   uvx thetarelay proxy --preset anthropic
   ```

2. Connect your agent. For Claude Code, in a second terminal:

   ```sh
   export ANTHROPIC_API_KEY='your-anthropic-api-key'
   ANTHROPIC_BASE_URL=http://127.0.0.1:8788 claude
   ```

   The frontier tier sends the agent's API key. This example uses the Anthropic API key in both
   terminals. For the subscription login, follow the separate guide above.

   For other agents, see [Connect a coding agent](connect-coding-agents.md).

## What the preset sets

| Setting | Value |
|---|---|
| `THETARELAY_FRONTIER_BASE_URL` and `THETARELAY_LITE_BASE_URL` | `https://api.anthropic.com` |
| `THETARELAY_FRONTIER_MODEL` | `claude-opus-5-5` |
| `THETARELAY_LITE_MODEL` | `claude-haiku-5-5` |

The lite tier uses `THETARELAY_LITE_API_KEY`, or `ANTHROPIC_API_KEY` if that is empty. The
proxy does not start without one of them. ThetaRelay sends the key as `x-api-key`. The frontier
tier uses the key of the agent unless you set `THETARELAY_FRONTIER_API_KEY`.

`THETARELAY_PRESET=anthropic` is the same as `--preset anthropic`.

## Use other models

A `THETARELAY_*` variable you set wins over the preset:

```sh
export THETARELAY_LITE_MODEL='your-lite-model-id'
```

To mix providers, set the base URL and model of one tier. See
[Configuration](../reference/configuration.md). Only the Opus 5.5 and Haiku 5.5 pair is
tested: see [Tested models](../reference/tested-models.md).
