# How routing works

For each request, ThetaRelay picks one of two tiers:

| Tier | Default model | Served by |
|---|---|---|
| Lite (easy) | `claude-haiku-5-5` with `--preset anthropic`; `anthropic/claude-haiku-5.5` by default | The Anthropic API, Amazon Bedrock, OpenRouter, or Ollama on your computer |
| Frontier (hard) | `claude-opus-5-5` with `--preset anthropic`; `anthropic/claude-opus-5.5` by default | The Anthropic API, Amazon Bedrock, or OpenRouter |

Each tier has its own provider, so you can mix them. For example: Amazon Bedrock for the
frontier tier and Ollama for the lite tier.

One model writes the full reply the agent sees. The proxy can ask the frontier model to
delegate the step or check a stop. It does not combine the two models' replies.

## The decision

In `hybrid` mode, ThetaRelay makes these checks in order:

1. **Size.** If the request is larger than `THETARELAY_LITE_MAX_REQUEST_CHARS`, it goes to
   the frontier tier. The default is 400,000 characters. Use a lower limit for a model with
   a shorter context.
2. **Recent failure.** The request after a [failed tool result](#failed-steps) goes to the
   frontier tier by default. `THETARELAY_STAY_REQUESTS` sets how long that rule applies.
3. **Judge.** A score above `THETARELAY_EASY_THRESHOLD` sends the request to the lite tier.
4. **Triage.** When the judge does not pick lite, the frontier model gets a short router note. It
   can do the step itself or reply `<EASY>instruction</EASY>` to delegate. When it delegates,
   ThetaRelay adds the instruction to the lite request. When it answers directly, no lite
   call follows. The proxy skips the note for requests that end with a message from the user.

Mode `judge` skips triage. Mode `triage` skips the local judge when choosing a tier.
See [Routing flow](../reference/routing-flow.md) for these modes and the evaluation baselines.

## Fallbacks and optional checks

- **Lite server failure.** ThetaRelay can try the frontier tier after a connection failure or
  a `5xx` from the lite server. It does not replay a stream that stops midway.
- **Lite guard.** `THETARELAY_LITE_GUARD=irreversible` checks for malformed and irreversible
  tool calls. Mode `writes` also checks for file edits. If the guard rejects a reply, the
  frontier model takes the step instead. The guard does not check that the code is right.
- **Stop check.** `THETARELAY_ESCALATE_ON_STOP=true` asks the frontier model to confirm a
  lite reply without a tool call. If the frontier model confirms, the lite reply goes to the
  agent. If the frontier model does not confirm, the proxy uses the frontier reply.

Both checks are off by default. With both on, ThetaRelay checks the tool calls first. In
forced `lite` mode, ThetaRelay does not run these checks or fall back.

## Step groups

ThetaRelay groups the agent's tool calls by what they do:

| Group | Examples |
|---|---|
| `read` | Reading or searching files, `ls`, `git status`, `git diff` |
| `run` | Running tests or code: `pytest`, `uv run`, `npm test`, `cargo build` |
| `write` | Editing files, `mv`, `rm`, `git commit`, `uv add`, `npm install` |
| `irreversible` | Anything else, for example `git push`, `curl` or `make deploy` |

ThetaRelay checks parts of shell commands after `&&`, `;`, `|`, and inside `$(...)`. It uses the
most severe group it finds. The groups `read`, `run`, and `write` cover known tools and programs.
If a tool or program is unknown, ThetaRelay uses `irreversible`.

The [lite guard](#fallbacks-and-optional-checks) uses the groups to decide which replies to
discard. The router also uses them to check for failures. Find the group of each call in the
turn log under `step_groups`.

## Failed steps

A tool failure can send the next step to the frontier tier. It also adds to `failed_results`
in the judge's summary.
ThetaRelay checks the result of a tool call in this order, and the first signal that is present
decides:

1. The error flag that the agent sets on the tool result.
2. The last line that reports the exit code, such as `Command exited with code 2` (Pi).
   A code of `0` means success.
3. The last summary from a test runner (pytest, unittest, Jest, cargo), such as
   `3 passed, 1 failed in 0.4s`.
4. Words such as `FAILED`, `Traceback` or `error:`. The router skips this check for `read` steps.
   A file can contain these words even if the read succeeded.

For searches such as `grep` and `rg`, a code of `1` means there was no match.

## What the judge reads

The judge is a logistic regression inside the proxy. It typically scores a request in less
than a millisecond. It uses numbers, not the words in the prompt. Examples include counts of
tool calls, the size of the last edit, and whether a test failed. Find these numbers under
`features` in the [turn log](../reference/http-api.md#turn-log).

We trained the judge on how the frontier model labeled SWE-bench steps. Its score P(easy)
estimates the chance that the frontier model would call the step easy. It does not estimate
whether the lite model can finish the task.

Agents send the conversation with each request. The judge does not need to store it.

## Prompt cache

Routing does not rewrite the system prompt, message text or tool definitions. For a normal
request, ThetaRelay replaces `model` and can turn off thinking on the lite tier. If the request
has no mark for the cache, the proxy adds a top-level `cache_control` for normal HTTP forwarding.

Triage, stop checks and delegated lite requests can add a note after the last task message.
If the request has no cache marker, ThetaRelay adds one before the note. The cached prefix
can then end before the note. Amazon Bedrock uses its own request format and markers.

The frontier provider can reuse a prefix even if the lite tier answered in between. The
tiers do not share a cache, and providers can remove old entries. Optional
[Headroom compression](../reference/configuration.md#headroom-compression) can change the prompt
prefix and reduce reuse.

## Shadow routing

In shadow mode, the proxy samples requests that go straight to the frontier tier and fit the lite tier's
size limit. The proxy sends a copy to the lite provider in the background. The agent never
sees the lite reply. The [turn log](../reference/http-api.md#turn-log) records the judge's
score and whether the tool names and targets agree. Agreement does not measure task success.

Each shadow adds a lite request. It can add load or cost. Shadow mode is off by default.
See [Compare a lite model in shadow mode](../how-to/compare-in-shadow-mode.md) to try it.
