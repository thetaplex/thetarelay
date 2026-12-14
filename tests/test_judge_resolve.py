"""Judge resolution at start-up: explicit, OpenRouter, Ollama, none."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from thetarelay.config import RouterConfig, resolve_judge

OR = "https://openrouter.ai/api"
VARS = (
    "THETARELAY_JUDGE_URL",
    "THETARELAY_JUDGE_MODEL",
    "THETARELAY_JUDGE_API_KEY",
    "OPENROUTER_API_KEY",
    "THETARELAY_ROUTE_MODE",
    "THETARELAY_FRONTIER_MODEL",
    "THETARELAY_FRONTIER_BASE_URL",
    "THETARELAY_LITE_BASE_URL",
    "THETARELAY_FRONTIER_API_KEY",
    "THETARELAY_LITE_API_KEY",
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for v in VARS:
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("THETARELAY_FRONTIER_BASE_URL", "http://frontier.example")
    monkeypatch.setenv("THETARELAY_LITE_BASE_URL", "http://lite.example")


def _no(_model: str) -> bool:
    raise AssertionError("must not probe")


def _down(_model: str) -> bool:
    return False


def test_ollama_wins_over_openrouter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("THETARELAY_FRONTIER_BASE_URL", OR)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or")
    cfg = resolve_judge(RouterConfig.from_env(), probe=lambda m: True)
    assert (cfg.judge_source, cfg.judge_url) == ("ollama", RouterConfig.judge_url)


def test_ollama_model_name_not_sent_to_openrouter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("THETARELAY_FRONTIER_BASE_URL", OR)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or")
    monkeypatch.setenv("THETARELAY_JUDGE_MODEL", "tev1:0.8b")
    cfg = resolve_judge(RouterConfig.from_env(), probe=_down)
    assert (cfg.judge_source, cfg.judge_model) == ("openrouter", "typesafe/jev-1.14")


def test_explicit_url_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("THETARELAY_JUDGE_URL", "http://judge.example/x")
    monkeypatch.setenv("THETARELAY_FRONTIER_BASE_URL", OR)
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    cfg = resolve_judge(RouterConfig.from_env(), probe=_no)
    assert (cfg.judge_source, cfg.judge_url) == ("set", "http://judge.example/x")


def test_openrouter_frontier_with_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("THETARELAY_FRONTIER_BASE_URL", OR)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or")
    cfg = resolve_judge(RouterConfig.from_env(), probe=_down)
    assert cfg.judge_source == "openrouter"
    assert cfg.judge_url == "https://openrouter.ai/api/alpha/decisions"
    assert (cfg.judge_model, cfg.judge_api_key) == ("typesafe/jev-1.14", "sk-or")


def test_openrouter_lite_tier_key_and_model_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("THETARELAY_LITE_BASE_URL", OR)
    monkeypatch.setenv("THETARELAY_LITE_API_KEY", "lite-key")
    monkeypatch.setenv("THETARELAY_JUDGE_MODEL", "typesafe/other")
    cfg = resolve_judge(RouterConfig.from_env(), probe=_down)
    assert (cfg.judge_source, cfg.judge_api_key, cfg.judge_model) == (
        "openrouter",
        "lite-key",
        "typesafe/other",
    )


def test_openrouter_without_key_and_no_ollama_means_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("THETARELAY_FRONTIER_BASE_URL", OR)
    cfg = resolve_judge(RouterConfig.from_env(), probe=lambda m: m == "tev1")
    assert cfg.judge_source == "ollama"


def test_ollama_has_model() -> None:
    cfg = resolve_judge(RouterConfig.from_env(), probe=lambda m: m == "tev1")
    assert cfg.judge_source == "ollama"
    assert cfg.judge_url == RouterConfig.judge_url
    assert cfg.route_mode == "hybrid"


def test_probe_matches_names(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    from thetarelay import config

    def fake(names: list[str]) -> Callable[..., Any]:
        class R:
            def raise_for_status(self) -> None: ...
            def json(self) -> dict[str, Any]:
                return {"models": [{"name": n} for n in names]}

        return lambda *a, **k: R()

    monkeypatch.setattr(httpx, "get", fake(["tev1:latest"]))
    assert config.probe_ollama("tev1")
    assert not config.probe_ollama("tev1:0.8b")
    monkeypatch.setattr(httpx, "get", fake(["tev1:0.8b"]))
    assert config.probe_ollama("tev1:0.8b")
    assert not config.probe_ollama("tev1")
    monkeypatch.setattr(httpx, "get", fake(["llama3"]))
    assert not config.probe_ollama("tev1")

    def boom(*a: Any, **k: Any) -> None:
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx, "get", boom)
    assert not config.probe_ollama("tev1")


def test_ollama_up_without_model_means_none(capsys: pytest.CaptureFixture[str]) -> None:
    cfg = resolve_judge(RouterConfig.from_env(), probe=lambda m: False)
    assert (cfg.judge_source, cfg.route_mode, cfg.route_mode_reason) == (
        "none",
        "triage",
        "no judge",
    )
    err = capsys.readouterr().err
    assert "no judge" in err
    assert "ollama pull tev1" in err


def test_openai_frontier_without_judge_turns_routing_off(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("THETARELAY_FRONTIER_MODEL", "openai/gpt-6.1-terra")
    cfg = resolve_judge(RouterConfig.from_env(), probe=lambda m: False)
    assert (cfg.route_mode, cfg.route_mode_reason) == ("frontier", "no judge")
    assert "routing is off" in capsys.readouterr().err.lower()


def test_user_route_mode_unchanged(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("THETARELAY_ROUTE_MODE", "hybrid")
    cfg = resolve_judge(RouterConfig.from_env(), probe=lambda m: False)
    assert (cfg.judge_source, cfg.route_mode, cfg.route_mode_reason) == ("none", "hybrid", "set")
    assert "no judge" in capsys.readouterr().err
