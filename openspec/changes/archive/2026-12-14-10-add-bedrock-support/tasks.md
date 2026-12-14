# Tasks: add Amazon Bedrock support

## 1. Packaging and configuration

- [x] 1.1 Add optional extra `bedrock = ["botocore>=1.40.0"]` and mypy override `"botocore.*"` in `pyproject.toml`, and update `uv.lock`.
- [x] 1.2 Update `RouterConfig.from_env()` to skip `OPENROUTER_API_KEY` fallback for Bedrock frontier URLs and recognise Bedrock OpenAI model IDs for default `judge` mode.

## 2. Bedrock transport and proxy integration

- [x] 2.1 Implement `src/thetarelay/bedrock.py` (URL/region detection, auth resolution + stdlib SigV4, EventStream binary framing, `InvokeModel`, `/openai/v1/chat/completions`, and `Converse` / `ConverseStream` adapters).
- [x] 2.2 Integrate Bedrock dispatch into `src/thetarelay/proxy.py` (`create_app` warning skip, `_outbound` header/cache handling, `send` and `lite_shadow`).

## 3. Tests and documentation

- [x] 3.1 Add mocked unit and end-to-end proxy tests in `tests/test_bedrock.py` and extend `tests/test_route_mode_default.py`.
- [x] 3.2 Update docs (`how-routing-works.md`, `configuration.md`, `connect-coding-agents.md`, `known-limitations.md`) and `CHANGELOG.md`, and verify ASD-STE100 style and `just check`.
