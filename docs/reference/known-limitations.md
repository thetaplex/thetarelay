# Known limitations

This list applies to version 0.5.0. Date of last check: 2026-12-19.

| Limitation | Effect |
|---|---|
| Cost savings are tested only with Claude Opus 5.5 and Claude Haiku 5.5. | With other models, routing can cost more than no routing. See [Tested models](tested-models.md). |
| Claude subscription passthrough is not in the benchmark. | The benchmark prices Bedrock token use. It does not measure Claude subscription costs or usage limits. See [Claude Code setup](../how-to/claude-code.md#use-your-claude-subscription-for-the-frontier-tier). |
| Only Claude Code can use a subscription login, directly or through the OpenCode Claude Agent provider. | ChatGPT, GitHub Copilot and Cursor plan logins do not work through ThetaRelay. See [Connect a coding agent](../how-to/connect-coding-agents.md). |
| The held-out benchmark has 30 tasks and two arms. | The intervals are wide, and the run cannot separate a small change in resolved tasks from noise. It also has no Haiku-only arm and no matched-random arm. See [Benchmarks](benchmarks.md). |
| ThetaRelay checks only the kind of lite tool calls, not their content. | With `THETARELAY_LITE_GUARD` on, malformed and irreversible calls (and, at `writes`, file edits) go to the frontier tier. A well-formed call with wrong code still reaches the agent; a failed tool result then moves the conversation to the frontier tier. The guard is off by default; the benchmark used `THETARELAY_LITE_GUARD=irreversible`. |
| Failure detection relies on what the agent reports. | The error flag, an exit status line and test runner summaries come first; without them, `run` and `write` results fall back to words such as `FAILED`, `error:` or `Traceback`. A failure the agent reports in none of these ways is not detected. A shell command that prints a file containing an exit status line, such as `exit code 3`, can be counted as failed. |
| The two tiers can see different model names in the history. | Some agents show the model name of the response. |
| The proxy accepts the Anthropic Messages and OpenAI Chat Completions formats, not the OpenAI Responses API. | Each upstream server must support the API your agent uses, including its tool calls. ThetaRelay translates requests for Amazon Bedrock. |
| The lite guard is not a sandbox. | Keep your agent's normal tool permissions. The proxy checks tool calls but does not control what a well-formed call does. |
| The CLI report depends on provider-reported costs. | Providers such as Anthropic and Bedrock do not return dollar costs. The report counts missing costs as zero, so check paid usage with the provider. |
