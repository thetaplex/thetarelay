"""Anthropic API preset and x-api-key handling."""

from __future__ import annotations

import pytest

from thetarelay.config import ConfigError, RouterConfig
from thetarelay.proxy import _outbound

VARS = (
    "THETARELAY_PRESET", "THETARELAY_LITE_API_KEY", "THETARELAY_FRONTIER_API_KEY",
    "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "THETARELAY_LITE_MODEL",
    "THETARELAY_FRONTIER_MODEL", "THETARELAY_LITE_BASE_URL", "THETARELAY_FRONTIER_BASE_URL",
)  # fmt: skip


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for v in VARS:
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("THETARELAY_PRESET", "anthropic")


def test_preset_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or")
    cfg = RouterConfig.from_env()
    assert cfg.preset == "anthropic"
    assert cfg.lite_base_url == cfg.frontier_base_url == "https://api.anthropic.com"
    assert (cfg.frontier_model, cfg.lite_model) == ("claude-opus-5-5", "claude-haiku-5-5")
    assert cfg.lite_api_key == "sk-ant"
    assert cfg.frontier_api_key == ""  # the client's credentials pass through


def test_explicit_env_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant")
    monkeypatch.setenv("THETARELAY_LITE_API_KEY", "sk-lite")
    monkeypatch.setenv("THETARELAY_LITE_MODEL", "my-lite")
    monkeypatch.setenv("THETARELAY_FRONTIER_BASE_URL", "http://f.example")
    cfg = RouterConfig.from_env()
    assert (cfg.lite_api_key, cfg.lite_model) == ("sk-lite", "my-lite")
    assert cfg.frontier_base_url == "http://f.example"
    assert cfg.lite_base_url == "https://api.anthropic.com"


def test_missing_key() -> None:
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
        RouterConfig.from_env()


def test_unknown_preset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("THETARELAY_PRESET", "nope")
    with pytest.raises(ConfigError, match="unknown preset"):
        RouterConfig.from_env()


CLIENT = {"x-api-key": "client-secret", "authorization": "Bearer client-secret"}


def test_lite_uses_x_api_key_and_default_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant")
    cfg = RouterConfig.from_env()
    url, _, h = _outbound(cfg, {"messages": []}, dict(CLIENT), "lite", "anthropic")
    assert url == "https://api.anthropic.com/v1/messages"
    assert h["x-api-key"] == "sk-ant"
    assert "authorization" not in {k.lower() for k in h}
    assert "client-secret" not in str(h)
    assert h["anthropic-version"] == "2023-06-01"


def test_frontier_passthrough_and_own_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant")
    cfg = RouterConfig.from_env()
    hdrs = {**CLIENT, "anthropic-version": "2024-01-01"}
    _, _, h = _outbound(cfg, {"messages": []}, hdrs, "frontier", "anthropic")
    assert h["x-api-key"] == "client-secret"
    assert h["anthropic-version"] == "2024-01-01"
    cfg.frontier_api_key = "sk-front"
    _, _, h = _outbound(cfg, {"messages": []}, hdrs, "frontier", "anthropic")
    assert h["x-api-key"] == "sk-front"
    assert "authorization" not in {k.lower() for k in h}


def test_subscription_auth_passes_only_to_anthropic_frontier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("THETARELAY_PRESET", "")
    monkeypatch.setenv("THETARELAY_FRONTIER_BASE_URL", "https://api.anthropic.com")
    monkeypatch.setenv("THETARELAY_LITE_BASE_URL", "http://127.0.0.1:11434")
    monkeypatch.setenv("THETARELAY_LITE_MODEL", "qwen3:8b")
    cfg = RouterConfig.from_env()
    client_headers = {
        "authorization": "Bearer subscription-session-token",
        "anthropic-beta": "claude-code-20250219,oauth-2025-04-20",
    }

    _, _, frontier_headers = _outbound(
        cfg, {"messages": []}, dict(client_headers), "frontier", "anthropic"
    )
    assert frontier_headers["authorization"] == "Bearer subscription-session-token"
    assert frontier_headers["anthropic-beta"] == client_headers["anthropic-beta"]
    assert "x-api-key" not in {k.lower() for k in frontier_headers}

    _, _, lite_headers = _outbound(cfg, {"messages": []}, dict(client_headers), "lite", "anthropic")
    assert "authorization" not in {k.lower() for k in lite_headers}
    assert "x-api-key" not in {k.lower() for k in lite_headers}
    assert "subscription-session-token" not in str(lite_headers)
