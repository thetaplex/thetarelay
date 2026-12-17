"""Route mode default by frontier model, and the start-up line."""

from __future__ import annotations

import pytest
import uvicorn

from thetarelay import cli
from thetarelay.config import RouterConfig

OPENAI = "openai/gpt-6.1-terra"
REASON = "OpenAI frontier models do not hand steps to the lite tier, so the triage step is off"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("THETARELAY_ROUTE_MODE", raising=False)
    monkeypatch.delenv("THETARELAY_FRONTIER_MODEL", raising=False)
    # The built-in judge is the default; a stray judge URL in the shell must not change that.


@pytest.mark.parametrize(
    ("model", "mode_env", "mode", "reason"),
    [
        (OPENAI, None, "judge", "openai frontier model"),
        ("openai.gpt-oss-120b-1:0", None, "judge", "openai frontier model"),
        ("us.openai.gpt-6.1-terra", None, "judge", "openai frontier model"),
        ("anthropic/claude-opus-5.5", None, "hybrid", "default"),
        (OPENAI, "", "judge", "openai frontier model"),
        (OPENAI, "hybrid", "hybrid", "set"),
    ],
)
def test_default_mode_by_frontier_model(
    monkeypatch: pytest.MonkeyPatch, model: str, mode_env: str | None, mode: str, reason: str
) -> None:
    monkeypatch.setenv("THETARELAY_FRONTIER_MODEL", model)
    if mode_env is not None:
        monkeypatch.setenv("THETARELAY_ROUTE_MODE", mode_env)
    cfg = RouterConfig.from_env()
    assert (cfg.route_mode, cfg.route_mode_reason) == (mode, reason)


def _startup(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> str:
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: None)
    monkeypatch.setattr(cli, "create_app", lambda cfg: None)
    cli.main(["proxy"])
    return capsys.readouterr().err


def test_startup_mode_set_by_user(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("THETARELAY_ROUTE_MODE", "triage")
    err = _startup(monkeypatch, capsys)
    assert "route mode: triage" in err
    assert "do not hand steps" not in err


def test_startup_mode_chosen_by_model(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("THETARELAY_FRONTIER_MODEL", OPENAI)
    err = _startup(monkeypatch, capsys)
    assert f"route mode: judge ({REASON})" in err


def test_startup_plain_default(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("THETARELAY_ROUTE_MODE", raising=False)
    monkeypatch.setenv("THETARELAY_FRONTIER_MODEL", "anthropic/claude-opus-5.5")
    err = _startup(monkeypatch, capsys)
    assert "route mode: hybrid\n" in err


def test_startup_names_the_built_in_judge(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert "judge:    built-in (logistic," in _startup(monkeypatch, capsys)


def test_openrouter_key_used_for_openrouter_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("THETARELAY_PRESET", raising=False)
    monkeypatch.delenv("THETARELAY_FRONTIER_API_KEY", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or")
    monkeypatch.setenv("THETARELAY_FRONTIER_BASE_URL", "https://openrouter.ai/api")
    assert RouterConfig.from_env().frontier_api_key == "sk-or"


def test_openrouter_key_not_used_for_custom_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("THETARELAY_PRESET", raising=False)
    monkeypatch.delenv("THETARELAY_FRONTIER_API_KEY", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or")
    monkeypatch.setenv("THETARELAY_FRONTIER_BASE_URL", "http://127.0.0.1:8800")
    assert RouterConfig.from_env().frontier_api_key == ""
