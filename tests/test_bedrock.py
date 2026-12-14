"""Unit and end-to-end mocked tests for Amazon Bedrock Runtime support."""

from __future__ import annotations

import base64
import json
import types
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from thetarelay import bedrock
from thetarelay.config import RouterConfig
from thetarelay.proxy import STOP_NOTE, create_app

BEDROCK_URL = "https://bedrock-runtime.us-east-1.amazonaws.com"
CLAUDE_BEDROCK = "us.anthropic.claude-opus-5-5-v1:0"
NOVA_BEDROCK = "us.amazon.nova-lite-v1:0"
QWEN_BEDROCK = "qwen.qwen3-coder-30b-a3b-v1:0"
OPENAI_BEDROCK = "us.openai.gpt-6.1-terra"


@pytest.fixture(autouse=True)
def _clean_aws_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "AWS_BEARER_TOKEN_BEDROCK",
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_REGION",
        "AWS_DEFAULT_REGION",
        "AWS_PROFILE",
        "OPENROUTER_API_KEY",
        "THETARELAY_FRONTIER_BASE_URL",
        "THETARELAY_FRONTIER_API_KEY",
        "THETARELAY_FRONTIER_MODEL",
        "THETARELAY_LITE_BASE_URL",
        "THETARELAY_LITE_API_KEY",
        "THETARELAY_LITE_MODEL",
        "THETARELAY_ROUTE_MODE",
    ):
        monkeypatch.delenv(var, raising=False)
    bedrock._BOTO_SESSIONS.clear()


def _invoke_chunk(event: dict[str, Any]) -> bytes:
    raw = json.dumps(event).encode("utf-8")
    payload = json.dumps({"bytes": base64.b64encode(raw).decode("ascii")}).encode("utf-8")
    return bedrock.encode_eventstream_frame(
        {":message-type": "event", ":event-type": "chunk", ":content-type": "application/json"},
        payload,
    )


def _converse_frame(event_type: str, data: dict[str, Any]) -> bytes:
    return bedrock.encode_eventstream_frame(
        {":message-type": "event", ":event-type": event_type, ":content-type": "application/json"},
        json.dumps(data).encode("utf-8"),
    )


def _exception_frame(exc_type: str, message: str) -> bytes:
    return bedrock.encode_eventstream_frame(
        {
            ":message-type": "exception",
            ":exception-type": exc_type,
            ":content-type": "application/json",
        },
        json.dumps({"message": message}).encode("utf-8"),
    )


def test_url_and_region_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    assert bedrock.is_bedrock_url("https://bedrock-runtime.us-west-2.amazonaws.com")
    assert bedrock.is_bedrock_url("https://bedrock-runtime-fips.eu-west-1.amazonaws.com")
    assert bedrock.is_bedrock_url("https://vpce-123.bedrock-runtime.ap-south-1.vpce.amazonaws.com")
    assert not bedrock.is_bedrock_url("https://openrouter.ai/api")
    assert not bedrock.is_bedrock_url("http://127.0.0.1:11434")

    assert bedrock.bedrock_region("https://bedrock-runtime.us-west-2.amazonaws.com") == "us-west-2"
    assert (
        bedrock.bedrock_region("https://bedrock-runtime-fips.eu-west-1.amazonaws.com")
        == "eu-west-1"
    )
    monkeypatch.setenv("AWS_REGION", "ap-northeast-1")
    assert bedrock.bedrock_region("http://bedrock-runtime.local") == "ap-northeast-1"
    monkeypatch.delenv("AWS_REGION")
    assert bedrock.bedrock_region("http://bedrock-runtime.local") == "us-east-1"


def test_sigv4_double_encoding_and_session_token() -> None:
    arn = "arn:aws:bedrock:us-east-1:123:inference-profile/us.anthropic.claude-opus-5-5-v1:0"
    url = (
        f"{BEDROCK_URL}/model/"
        "arn%3Aaws%3Abedrock%3Aus-east-1%3A123%3Ainference-profile%2F"
        "us.anthropic.claude-opus-5-5-v1%3A0/invoke"
    )
    ts = datetime(2026, 12, 14, 5, 44, 1, tzinfo=UTC)
    hdrs = bedrock.sign_sigv4(
        "POST",
        url,
        {"content-type": "application/json"},
        b"{}",
        ("AKIAEXAMPLE", "SECRETEXAMPLE", "TOKEN123"),
        "us-east-1",
        now=ts,
    )
    assert hdrs["host"] == "bedrock-runtime.us-east-1.amazonaws.com"
    assert hdrs["x-amz-date"] == "20261214T054401Z"
    assert hdrs["x-amz-security-token"] == "TOKEN123"
    assert "Credential=AKIAEXAMPLE/20261214/us-east-1/bedrock/aws4_request" in hdrs["authorization"]
    assert (
        "SignedHeaders=content-type;host;x-amz-date;x-amz-security-token" in hdrs["authorization"]
    )

    assert (
        hdrs["authorization"]
        == "AWS4-HMAC-SHA256 Credential=AKIAEXAMPLE/20261214/us-east-1/bedrock/aws4_request, "
        "SignedHeaders=content-type;host;x-amz-date;x-amz-security-token, "
        "Signature=c00648220d1f6fb47bcf089e55721fd2a8ac1e010c0500205a7b46e448e17a8e"
    )

    # Golden signature cross-check against botocore's SigV4Auth when botocore is installed.
    try:
        from botocore.auth import SigV4Auth
        from botocore.awsrequest import AWSRequest
        from botocore.credentials import Credentials
    except ImportError:
        return
    req = AWSRequest(
        method="POST",
        url=url,
        data=b"{}",
        headers={"content-type": "application/json"},
    )
    signer = SigV4Auth(
        Credentials("AKIAEXAMPLE", "SECRETEXAMPLE", "TOKEN123"),
        "bedrock",
        "us-east-1",
    )
    signer.add_auth(req)
    boto_ts = datetime.strptime(req.headers["X-Amz-Date"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    matched = bedrock.sign_sigv4(
        "POST",
        url,
        {"content-type": "application/json"},
        b"{}",
        ("AKIAEXAMPLE", "SECRETEXAMPLE", "TOKEN123"),
        "us-east-1",
        now=boto_ts,
    )
    assert matched["authorization"] == req.headers["Authorization"]
    assert arn.startswith("arn:")


def test_from_env_does_not_leak_openrouter_key_to_bedrock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-should-not-leak")
    monkeypatch.setenv("THETARELAY_FRONTIER_BASE_URL", BEDROCK_URL)
    cfg = RouterConfig.from_env()
    assert cfg.frontier_api_key == ""


async def test_auth_precedence_and_botocore_chain(monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. Explicit tier API key beats everything else.
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "absk-env")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIAENV")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "SECRETENV")
    assert await bedrock.resolve_auth("absk-explicit") == ("absk-explicit", None)

    # 2. AWS_BEARER_TOKEN_BEDROCK beats AWS env vars.
    assert await bedrock.resolve_auth("") == ("absk-env", None)

    # 3. AWS env vars beat botocore.
    monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "SESS1")
    assert await bedrock.resolve_auth("") == (None, ("AKIAENV", "SECRETENV", "SESS1"))

    # 4. botocore session chain when env vars are unset.
    monkeypatch.delenv("AWS_ACCESS_KEY_ID")
    monkeypatch.delenv("AWS_SECRET_ACCESS_KEY")
    monkeypatch.delenv("AWS_SESSION_TOKEN")

    class _FakeCreds:
        def get_frozen_credentials(self) -> Any:
            return types.SimpleNamespace(access_key="AKIABOTO", secret_key="SECBOTO", token="T2")

    class _FakeSession:
        def get_credentials(self) -> Any:
            return _FakeCreds()

    fake_mod = types.ModuleType("botocore.session")
    fake_mod.Session = _FakeSession  # type: ignore[attr-defined]
    monkeypatch.setitem(__import__("sys").modules, "botocore.session", fake_mod)
    bedrock._BOTO_SESSIONS.clear()
    assert await bedrock.resolve_auth("") == (None, ("AKIABOTO", "SECBOTO", "T2"))

    # 5. Missing credentials raises BedrockAuthError with no secrets.
    class _EmptySession:
        def get_credentials(self) -> None:
            return None

    fake_mod.Session = _EmptySession  # type: ignore[attr-defined]
    bedrock._BOTO_SESSIONS.clear()
    with pytest.raises(bedrock.BedrockAuthError, match="No AWS credentials"):
        await bedrock.resolve_auth("")


async def test_missing_auth_502_on_frontier_and_fallback_on_lite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bedrock, "_botocore_credentials", lambda: None)

    # Frontier on Bedrock without credentials -> 502 JSON with no secrets.
    cfg_frontier = RouterConfig(
        frontier_base_url=BEDROCK_URL,
        frontier_model=CLAUDE_BEDROCK,
        route_mode="frontier",
        turn_log_path=str(tmp_path / "frontier.jsonl"),
        enable_headroom_middleware=False,
    )
    app_f = create_app(cfg_frontier)
    app_f.state.http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json={}))
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_f), base_url="http://relay"
    ) as client:
        resp = await client.post(
            "/v1/messages",
            json={"model": "x", "max_tokens": 16, "messages": [{"role": "user", "content": "hi"}]},
            headers={"x-api-key": "sk-client-secret"},
        )
    assert resp.status_code == 502
    assert "sk-client-secret" not in resp.text

    # Lite on Bedrock without credentials -> falls back to frontier with `; lite_failed`.
    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        if "judge.test" in str(req.url):
            return httpx.Response(
                200, json={"answers": {"route": {"probabilities": {"easy": 0.95, "hard": 0.05}}}}
            )
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": "from frontier"}],
                "usage": {"input_tokens": 5, "output_tokens": 2},
            },
        )

    cfg_lite = RouterConfig(
        lite_base_url=BEDROCK_URL,
        lite_model=CLAUDE_BEDROCK,
        frontier_base_url="http://frontier.test",
        frontier_model="anthropic/claude-opus-5.5",
        frontier_api_key="sk-f",
        judge_url="http://judge.test/v1/systemone",
        route_mode="judge",
        turn_log_path=str(tmp_path / "lite.jsonl"),
        enable_headroom_middleware=False,
    )
    app_l = create_app(cfg_lite)
    app_l.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_l), base_url="http://relay"
    ) as client:
        resp = await client.post(
            "/v1/messages",
            json={"model": "x", "max_tokens": 16, "messages": [{"role": "user", "content": "ls"}]},
        )
    assert resp.status_code == 200
    assert resp.headers["x-thetarelay-tier"] == "frontier"
    assert resp.headers["x-thetarelay-reason"] == "judge; lite_failed"
    assert any("frontier.test" in u for u in calls)


async def test_anthropic_invoke_streaming_caching_headers_and_hybrid_triage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIATEST")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "SECRETTEST")
    recorded: list[tuple[str, dict[str, Any], dict[str, str]]] = []
    triage_easy = False

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        recorded.append((str(req.url), body, dict(req.headers)))
        if "judge.test" in str(req.url):
            return httpx.Response(
                200, json={"answers": {"route": {"probabilities": {"easy": 0.2, "hard": 0.8}}}}
            )
        if "local.test" in str(req.url):
            sse = (
                b'event: message_start\ndata: {"type":"message_start","message":{"usage":'
                b'{"input_tokens":10,"output_tokens":1}}}\n\n'
                b'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,'
                b'"delta":{"type":"text_delta","text":"local ok"}}\n\n'
                b'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":'
                b'"end_turn"},"usage":{"output_tokens":4}}\n\n'
                b'event: message_stop\ndata: {"type":"message_stop"}\n\n'
            )
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)
        text = "<EASY/>" if triage_easy else "hard answer"
        frames = b"".join(
            [
                _invoke_chunk(
                    {
                        "type": "message_start",
                        "message": {
                            "id": "msg_1",
                            "type": "message",
                            "role": "assistant",
                            "content": [],
                            "usage": {
                                "input_tokens": 20,
                                "cache_read_input_tokens": 100,
                                "cache_creation_input_tokens": 10,
                                "output_tokens": 1,
                            },
                        },
                    }
                ),
                _invoke_chunk(
                    {
                        "type": "content_block_start",
                        "index": 0,
                        "content_block": {"type": "text", "text": ""},
                    }
                ),
                _invoke_chunk(
                    {
                        "type": "content_block_delta",
                        "index": 0,
                        "delta": {"type": "text_delta", "text": text},
                    }
                ),
                _invoke_chunk(
                    {
                        "type": "message_delta",
                        "delta": {"stop_reason": "end_turn"},
                        "usage": {"output_tokens": 7},
                    }
                ),
                _invoke_chunk({"type": "message_stop"}),
            ]
        )
        return httpx.Response(
            200,
            headers={"content-type": "application/vnd.amazon.eventstream"},
            content=frames,
        )

    cfg = RouterConfig(
        frontier_base_url=BEDROCK_URL,
        frontier_model=CLAUDE_BEDROCK,
        lite_base_url="http://local.test",
        lite_model="qwen3:8b",
        judge_url="http://judge.test/v1/systemone",
        route_mode="frontier",
        turn_log_path=str(tmp_path / "turns.jsonl"),
        enable_headroom_middleware=False,
    )
    app = create_app(cfg)
    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    req_body: dict[str, Any] = {
        "model": "claude-client",
        "max_tokens": 64,
        "stream": True,
        "system": "Be brief",
        "messages": [
            {"role": "user", "content": "first"},
            {"role": "assistant", "content": "second"},
            {"role": "user", "content": "third"},
        ],
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://relay"
    ) as client:
        resp = await client.post(
            "/v1/messages?beta=true",
            json=req_body,
            headers={
                "x-api-key": "sk-client-secret",
                "anthropic-version": "2023-06-01",
                "anthropic-beta": "claude-code-20250219,context-1m-2025-08-07",
            },
        )
    assert resp.status_code == 200
    assert "hard answer" in resp.text
    url, sent_body, sent_hdrs = recorded[-1]
    assert (
        url
        == f"{BEDROCK_URL}/model/us.anthropic.claude-opus-5-5-v1%3A0/invoke-with-response-stream"
    )
    assert "?beta=true" not in url
    assert "x-api-key" not in sent_hdrs
    assert "anthropic-beta" not in sent_hdrs
    assert sent_hdrs["authorization"].startswith("AWS4-HMAC-SHA256 ")
    assert sent_body["anthropic_version"] == "bedrock-2023-05-31"
    assert "model" not in sent_body
    assert "stream" not in sent_body
    assert "cache_control" not in sent_body
    assert sent_body["anthropic_beta"] == ["context-1m-2025-08-07"]
    # Earlier messages and system unchanged; last message block gets cache_control.
    assert sent_body["system"] == "Be brief"
    assert sent_body["messages"][:-1] == req_body["messages"][:-1]
    assert sent_body["messages"][-1]["content"][-1]["cache_control"] == {"type": "ephemeral"}

    log_row = json.loads((tmp_path / "turns.jsonl").read_text().splitlines()[-1])
    assert log_row["input_tokens"] == 20
    assert log_row["cached_tokens"] == 100
    assert log_row["cache_write_tokens"] == 10
    assert log_row["output_tokens"] == 7

    # Hybrid mode: Bedrock frontier answers <EASY/> -> hands off to local lite server.
    triage_easy = True
    cfg.route_mode = "hybrid"
    recorded.clear()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://relay"
    ) as client:
        resp2 = await client.post("/v1/messages", json=req_body)
    assert resp2.status_code == 200
    assert "local ok" in resp2.text
    assert resp2.headers["x-thetarelay-tier"] == "lite"
    assert any("bedrock-runtime" in u for u, _, _ in recorded)
    assert any("local.test/v1/messages" in u for u, _, _ in recorded)


async def test_bedrock_lite_disables_thinking_by_omitting_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "absk-test-token")
    seen: list[tuple[dict[str, Any], dict[str, str]]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((json.loads(req.content), dict(req.headers)))
        return httpx.Response(
            200,
            json={"content": [{"type": "text", "text": "done"}], "usage": {"input_tokens": 3}},
        )

    cfg = RouterConfig(
        lite_base_url=BEDROCK_URL,
        lite_model=CLAUDE_BEDROCK,
        lite_disable_thinking=True,
        route_mode="lite",
        turn_log_path=str(tmp_path / "turns.jsonl"),
        enable_headroom_middleware=False,
    )
    app = create_app(cfg)
    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://relay"
    ) as client:
        resp = await client.post(
            "/v1/messages",
            json={
                "model": "claude-x",
                "max_tokens": 128,
                "thinking": {"type": "enabled", "budget_tokens": 1024},
                "output_config": {"effort": "high"},
                "messages": [{"role": "user", "content": "hi"}],
            },
        )
    assert resp.status_code == 200
    body, hdrs = seen[0]
    assert hdrs["authorization"] == "Bearer absk-test-token"
    assert "thinking" not in body
    assert "output_config" not in body


async def test_openai_model_on_bedrock_uses_openai_endpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "absk-openai")
    seen: list[tuple[str, dict[str, Any]]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((str(req.url), json.loads(req.content)))
        sse = (
            b'data: {"id":"1","choices":[{"index":0,"delta":{"content":"hi"},'
            b'"finish_reason":null}]}\n\n'
            b'data: {"id":"1","choices":[],"usage":{"prompt_tokens":12,"completion_tokens":3}}\n\n'
            b"data: [DONE]\n\n"
        )
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

    cfg = RouterConfig(
        frontier_base_url=BEDROCK_URL,
        frontier_model=OPENAI_BEDROCK,
        route_mode="frontier",
        turn_log_path=str(tmp_path / "turns.jsonl"),
        enable_headroom_middleware=False,
    )
    app = create_app(cfg)
    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://relay"
    ) as client:
        resp = await client.post(
            "/v1/chat/completions",
            json={
                "model": "auto",
                "stream": True,
                "messages": [{"role": "user", "content": "hello"}],
            },
        )
    assert resp.status_code == 200
    url, body = seen[0]
    assert url == f"{BEDROCK_URL}/openai/v1/chat/completions"
    assert body["model"] == OPENAI_BEDROCK
    assert "cache_control" not in body
    assert body["stream_options"] == {"include_usage": True}


async def test_converse_openai_to_claude_tool_results_triage_and_qwen_no_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "absk-converse")
    seen: list[tuple[str, dict[str, Any]]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((str(req.url), json.loads(req.content)))
        return httpx.Response(
            200,
            json={
                "output": {
                    "message": {
                        "role": "assistant",
                        "content": [
                            {"text": "Checking files"},
                            {
                                "toolUse": {
                                    "toolUseId": "c2",
                                    "name": "read",
                                    "input": {"path": "a.py"},
                                }
                            },
                        ],
                    }
                },
                "stopReason": "tool_use",
                "usage": {
                    "inputTokens": 30,
                    "outputTokens": 12,
                    "cacheReadInputTokens": 200,
                    "cacheWriteInputTokens": 50,
                },
            },
        )

    cfg = RouterConfig(
        frontier_base_url=BEDROCK_URL,
        frontier_model=CLAUDE_BEDROCK,
        route_mode="triage",
        turn_log_path=str(tmp_path / "converse.jsonl"),
        enable_headroom_middleware=False,
    )
    app = create_app(cfg)
    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    oai_body = {
        "model": "auto",
        "max_tokens": 256,
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": "read",
                    "description": "Read a file",
                    "parameters": {"type": "object", "properties": {"path": {"type": "string"}}},
                },
            }
        ],
        "messages": [
            {"role": "system", "content": "You are a coding agent."},
            {"role": "user", "content": "Inspect the repo"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "read", "arguments": '{"path":"x.py"}'},
                    },
                    {
                        "id": "c2",
                        "type": "function",
                        "function": {"name": "read", "arguments": '{"path":"y.py"}'},
                    },
                ],
            },
            {"role": "tool", "tool_call_id": "c1", "content": "x body"},
            {"role": "tool", "tool_call_id": "c2", "content": "y body"},
        ],
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://relay"
    ) as client:
        resp = await client.post("/v1/chat/completions", json=oai_body)
    assert resp.status_code == 200
    data = resp.json()
    assert data["choices"][0]["finish_reason"] == "tool_calls"
    assert data["choices"][0]["message"]["tool_calls"][0]["function"]["name"] == "read"
    # OpenAI prompt_tokens includes cached + cache_write (30 + 200 + 50 = 280).
    assert data["usage"]["prompt_tokens"] == 280
    assert data["usage"]["prompt_tokens_details"] == {
        "cached_tokens": 200,
        "cache_write_tokens": 50,
    }

    url, conv = seen[-1]
    assert url == f"{BEDROCK_URL}/model/us.anthropic.claude-opus-5-5-v1%3A0/converse"
    assert conv["system"] == [{"text": "You are a coding agent."}]
    # Two consecutive tool messages + trailing triage user note merged into ONE Converse user turn,
    # with cachePoint placed right after the last toolResult and BEFORE the triage note!
    last_turn = conv["messages"][-1]
    assert last_turn["role"] == "user"
    kinds = [next(iter(b.keys())) for b in last_turn["content"]]
    assert kinds == ["toolResult", "toolResult", "cachePoint", "text"]

    log_row = json.loads((tmp_path / "converse.jsonl").read_text().splitlines()[-1])
    assert log_row["input_tokens"] == 280
    assert log_row["cached_tokens"] == 200
    assert log_row["cache_write_tokens"] == 50
    assert log_row["step_groups"] == ["read"]

    # Non-caching Bedrock model (Qwen) omits cachePoint completely.
    seen.clear()
    cfg.frontier_model = QWEN_BEDROCK
    cfg.route_mode = "frontier"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://relay"
    ) as client:
        resp_q = await client.post("/v1/chat/completions", json=oai_body)
    assert resp_q.status_code == 200
    assert "cachePoint" not in json.dumps(seen[-1][1])


async def test_converse_stream_lite_guard_and_anthropic_to_nova(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "absk-stream")
    seen_urls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen_urls.append(str(req.url))
        if "judge.test" in str(req.url):
            return httpx.Response(
                200, json={"answers": {"route": {"probabilities": {"easy": 0.95, "hard": 0.05}}}}
            )
        if "frontier.test" in str(req.url):
            sse = (
                b'data: {"id":"f1","choices":[{"index":0,"delta":{"content":"safe"},'
                b'"finish_reason":"stop"}]}\n\n'
                b"data: [DONE]\n\n"
            )
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)
        # Lite Bedrock ConverseStream emits an irreversible `git push` tool call.
        frames = b"".join(
            [
                _converse_frame("messageStart", {"role": "assistant"}),
                _converse_frame(
                    "contentBlockStart",
                    {
                        "contentBlockIndex": 0,
                        "start": {"toolUse": {"toolUseId": "t1", "name": "bash"}},
                    },
                ),
                _converse_frame(
                    "contentBlockDelta",
                    {
                        "contentBlockIndex": 0,
                        "delta": {"toolUse": {"input": '{"command":"git push"}'}},
                    },
                ),
                _converse_frame("contentBlockStop", {"contentBlockIndex": 0}),
                _converse_frame("messageStop", {"stopReason": "tool_use"}),
                _converse_frame(
                    "metadata",
                    {"usage": {"inputTokens": 10, "outputTokens": 5, "cacheReadInputTokens": 4}},
                ),
            ]
        )
        return httpx.Response(
            200,
            headers={"content-type": "application/vnd.amazon.eventstream"},
            content=frames,
        )

    cfg = RouterConfig(
        lite_base_url=BEDROCK_URL,
        lite_model=NOVA_BEDROCK,
        frontier_base_url="http://frontier.test",
        frontier_model="anthropic/claude-opus-5.5",
        frontier_api_key="sk-f",
        judge_url="http://judge.test/v1/systemone",
        route_mode="judge",
        lite_guard="irreversible",
        turn_log_path=str(tmp_path / "guard.jsonl"),
        enable_headroom_middleware=False,
    )
    app = create_app(cfg)
    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://relay"
    ) as client:
        resp = await client.post(
            "/v1/chat/completions",
            json={
                "model": "auto",
                "stream": True,
                "tools": [
                    {
                        "type": "function",
                        "function": {
                            "name": "bash",
                            "parameters": {"type": "object", "required": ["command"]},
                        },
                    }
                ],
                "messages": [{"role": "user", "content": "push it"}],
            },
        )
    assert resp.status_code == 200
    assert "safe" in resp.text
    assert resp.headers["x-thetarelay-tier"] == "frontier"
    assert resp.headers["x-thetarelay-reason"] == "judge; lite_irreversible"
    assert any("converse-stream" in u for u in seen_urls)

    # Anthropic `/v1/messages` to non-Claude Bedrock Nova model via ConverseStream.
    def nova_handler(req: httpx.Request) -> httpx.Response:
        frames = b"".join(
            [
                _converse_frame("messageStart", {"role": "assistant"}),
                _converse_frame(
                    "contentBlockDelta", {"contentBlockIndex": 0, "delta": {"text": "nova hi"}}
                ),
                _converse_frame("contentBlockStop", {"contentBlockIndex": 0}),
                _converse_frame("messageStop", {"stopReason": "end_turn"}),
                _converse_frame(
                    "metadata",
                    {"usage": {"inputTokens": 11, "outputTokens": 4, "cacheReadInputTokens": 2}},
                ),
            ]
        )
        return httpx.Response(
            200,
            headers={"content-type": "application/vnd.amazon.eventstream"},
            content=frames,
        )

    cfg_nova = RouterConfig(
        lite_base_url=BEDROCK_URL,
        lite_model=NOVA_BEDROCK,
        route_mode="lite",
        turn_log_path=str(tmp_path / "nova.jsonl"),
        enable_headroom_middleware=False,
    )
    app_nova = create_app(cfg_nova)
    app_nova.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(nova_handler))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_nova), base_url="http://relay"
    ) as client:
        resp_nova = await client.post(
            "/v1/messages",
            json={
                "model": "claude-x",
                "max_tokens": 32,
                "stream": True,
                "messages": [{"role": "user", "content": "hi"}],
            },
        )
    assert resp_nova.status_code == 200
    assert "nova hi" in resp_nova.text
    nova_row = json.loads((tmp_path / "nova.jsonl").read_text().splitlines()[-1])
    assert nova_row["input_tokens"] == 11
    assert nova_row["cached_tokens"] == 2
    assert nova_row["output_tokens"] == 4


async def test_eventstream_exception_frame_triggers_lite_fallback_and_stream_cut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "absk-exc")
    exc_bytes = _exception_frame("throttlingException", "Rate exceeded")

    # 1. Buffered lite guard catches EventStream exception -> escalates (`lite_failed`).
    def handler(req: httpx.Request) -> httpx.Response:
        if "judge.test" in str(req.url):
            return httpx.Response(
                200, json={"answers": {"route": {"probabilities": {"easy": 0.95, "hard": 0.05}}}}
            )
        if "frontier.test" in str(req.url):
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=b'event: message_stop\ndata: {"type":"message_stop"}\n\n',
            )
        return httpx.Response(
            200,
            headers={"content-type": "application/vnd.amazon.eventstream"},
            content=exc_bytes,
        )

    cfg = RouterConfig(
        lite_base_url=BEDROCK_URL,
        lite_model=CLAUDE_BEDROCK,
        frontier_base_url="http://frontier.test",
        frontier_model="anthropic/claude-opus-5.5",
        frontier_api_key="sk-f",
        judge_url="http://judge.test/v1/systemone",
        route_mode="judge",
        lite_guard="irreversible",
        turn_log_path=str(tmp_path / "exc1.jsonl"),
        enable_headroom_middleware=False,
    )
    app = create_app(cfg)
    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://relay"
    ) as client:
        resp = await client.post(
            "/v1/messages",
            json={
                "model": "x",
                "max_tokens": 16,
                "stream": True,
                "messages": [{"role": "user", "content": "hi"}],
            },
        )
    assert resp.status_code == 200
    assert resp.headers["x-thetarelay-tier"] == "frontier"
    assert resp.headers["x-thetarelay-reason"] == "judge; lite_failed"

    # 2. Direct frontier streaming catches EventStream exception -> records status 502 + stream_cut.
    cfg_f = RouterConfig(
        frontier_base_url=BEDROCK_URL,
        frontier_model=CLAUDE_BEDROCK,
        route_mode="frontier",
        turn_log_path=str(tmp_path / "exc2.jsonl"),
        enable_headroom_middleware=False,
    )
    app_f = create_app(cfg_f)
    app_f.state.http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200,
                headers={"content-type": "application/vnd.amazon.eventstream"},
                content=exc_bytes,
            )
        )
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_f), base_url="http://relay"
    ) as client:
        await client.post(
            "/v1/messages",
            json={
                "model": "x",
                "max_tokens": 16,
                "stream": True,
                "messages": [{"role": "user", "content": "hi"}],
            },
        )
    row = json.loads((tmp_path / "exc2.jsonl").read_text().splitlines()[-1])
    assert row["status"] == 502
    assert row["stream_cut"] is True


@pytest.mark.parametrize("easy", [True, False])
async def test_stop_check_reaches_bedrock_frontier(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, easy: bool
) -> None:
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "absk-test-token")
    sent: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if "judge.test" in str(req.url):
            return httpx.Response(
                200, json={"answers": {"route": {"probabilities": {"easy": 0.95, "hard": 0.05}}}}
            )
        text = "wrap-up"
        if "bedrock-runtime" in str(req.url):
            sent.append(json.loads(req.content))
            text = "<EASY/>" if easy else "more work"
        return httpx.Response(
            200, json={"content": [{"type": "text", "text": text}], "usage": {"input_tokens": 5}}
        )

    cfg = RouterConfig(
        lite_base_url="http://local.test",
        lite_model="qwen3:8b",
        frontier_base_url=BEDROCK_URL,
        frontier_model=CLAUDE_BEDROCK,
        judge_url="http://judge.test/v1/systemone",
        route_mode="judge",
        escalate_on_stop=True,
        turn_log_path=str(tmp_path / "turns.jsonl"),
        enable_headroom_middleware=False,
    )
    app = create_app(cfg)
    app.state.http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://relay"
    ) as client:
        resp = await client.post(
            "/v1/messages",
            json={"model": "x", "max_tokens": 16, "messages": [{"role": "user", "content": "ls"}]},
        )
    assert resp.status_code == 200
    assert len(sent) == 1
    assert STOP_NOTE.format(model="qwen3:8b") in json.dumps(sent[0]["messages"])
    assert resp.headers["x-thetarelay-tier"] == ("lite" if easy else "frontier")
    assert ("wrap-up" if easy else "more work") in resp.text
