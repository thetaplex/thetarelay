"""Default turn log, redaction, rotation and `thetarelay report` with no PATH."""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any

import pytest

from thetarelay import report
from thetarelay.cli import main
from thetarelay.config import DEFAULT_TURN_LOG_MAX_BYTES, RouterConfig, default_turn_log
from thetarelay.proxy import TurnRecorder


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))  # Windows
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.delenv("THETARELAY_TURN_LOG", raising=False)
    monkeypatch.delenv("THETARELAY_TURN_LOG_TEXT", raising=False)


def _rec(**extra: Any) -> dict[str, Any]:
    return {
        "tier": "lite",
        "model": "haiku",
        "reason": "judge",
        "p_easy": 0.9,
        "conversation": "c1",
        "messages": 1,
        "status": 200,
        "upstream_ms": 12.0,
        **extra,
    }


def test_from_env_unset_uses_xdg_or_local_state(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fallback = str(tmp_path / "home" / ".local" / "state" / "thetarelay" / "turns.jsonl")
    cfg = RouterConfig.from_env()
    assert cfg.turn_log_path == fallback
    assert cfg.turn_log_max_bytes == DEFAULT_TURN_LOG_MAX_BYTES
    assert cfg.turn_log_text is False

    for bad_xdg in ("", "relative/state"):
        monkeypatch.setenv("XDG_STATE_HOME", bad_xdg)
        assert RouterConfig.from_env().turn_log_path == fallback

    xdg = tmp_path / "xdg_state"
    monkeypatch.setenv("XDG_STATE_HOME", str(xdg))
    cfg = RouterConfig.from_env()
    assert cfg.turn_log_path == str(xdg / "thetarelay" / "turns.jsonl")
    assert cfg.turn_log_max_bytes == DEFAULT_TURN_LOG_MAX_BYTES


@pytest.mark.parametrize("val", ["", "   ", "off", "OFF", " Off "])
def test_from_env_off_and_empty_disable(monkeypatch: pytest.MonkeyPatch, val: str) -> None:
    monkeypatch.setenv("THETARELAY_TURN_LOG", val)
    cfg = RouterConfig.from_env()
    assert cfg.turn_log_path == ""
    assert cfg.turn_log_max_bytes == 0


def test_from_env_explicit_path_expands_tilde_and_never_rotates(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("THETARELAY_TURN_LOG", "~/logs/custom.jsonl")
    monkeypatch.setenv("THETARELAY_TURN_LOG_TEXT", "true")
    cfg = RouterConfig.from_env()
    assert cfg.turn_log_path == str(tmp_path / "home" / "logs" / "custom.jsonl")
    assert cfg.turn_log_max_bytes == 0
    assert cfg.turn_log_text is True


def test_redaction_strips_hint_and_targets_without_mutating_record(tmp_path: Path) -> None:
    log = tmp_path / "turns.jsonl"
    f_call = {"name": "bash", "group": "read", "target": "cat /secret/a", "args_sha256": "aaa"}
    l_call = {"name": "bash", "group": "read", "target": "cat /secret/a", "args_sha256": "aaa"}
    rec = _rec(
        triage_hint="Run secret_hint_command",
        shadow={"frontier": [f_call], "lite": [l_call], "match": True, "cost_usd": 0.01},
    )
    TurnRecorder(RouterConfig(turn_log_path=str(log))).record(rec)

    raw = log.read_text(encoding="utf-8")
    assert "secret" not in raw
    on_disk = json.loads(raw)
    assert "triage_hint" not in on_disk
    assert on_disk["shadow"]["match"] is True
    assert on_disk["shadow"]["frontier"][0]["target"] is None
    assert on_disk["shadow"]["lite"][0]["target"] is None

    # Caller's record and nested call dicts are not mutated.
    assert rec["triage_hint"] == "Run secret_hint_command"
    assert rec["shadow"]["frontier"][0]["target"] == "cat /secret/a"
    assert rec["shadow"]["lite"][0]["target"] == "cat /secret/a"


def test_rotation_moves_oversized_file_to_dot_1(tmp_path: Path) -> None:
    log = tmp_path / "turns.jsonl"
    rotated = Path(f"{log}.1")
    recorder = TurnRecorder(RouterConfig(turn_log_path=str(log), turn_log_max_bytes=50))

    recorder.record(_rec(conversation="first"))
    assert log.exists()
    assert not rotated.exists()

    recorder.record(_rec(conversation="second"))
    assert rotated.exists()
    assert json.loads(rotated.read_text(encoding="utf-8"))["conversation"] == "first"
    assert json.loads(log.read_text(encoding="utf-8"))["conversation"] == "second"


def test_explicit_path_is_never_rotated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    log = tmp_path / "explicit.jsonl"
    monkeypatch.setenv("THETARELAY_TURN_LOG", str(log))
    cfg = RouterConfig.from_env()
    assert cfg.turn_log_max_bytes == 0

    recorder = TurnRecorder(cfg)
    recorder.record(_rec(conversation="one"))
    recorder.record(_rec(conversation="two"))
    assert not Path(f"{log}.1").exists()
    assert len(log.read_text(encoding="utf-8").splitlines()) == 2


def test_unwritable_path_warns_once_and_keeps_serving(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    cfg = RouterConfig(turn_log_path=str(blocker / "turns.jsonl"), turn_log_max_bytes=100)
    recorder = TurnRecorder(cfg)

    with caplog.at_level(logging.WARNING, logger="thetarelay.proxy"):
        recorder.record(_rec())
        recorder.record(_rec())

    warnings = [r for r in caplog.records if "Could not write turn log" in r.message]
    assert len(warnings) == 1
    assert recorder.counts["lite_requests"] == 2


def test_default_file_created_with_0600_in_missing_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "missing_state"))
    cfg = RouterConfig.from_env()
    log = Path(cfg.turn_log_path)
    assert not log.parent.exists()

    TurnRecorder(cfg).record(_rec())
    assert log.exists()
    if sys.platform != "win32":
        assert (log.stat().st_mode & 0o777) == 0o600
        assert (log.parent.stat().st_mode & 0o777) == 0o700


def test_report_cli_without_path_reads_rotated_and_current(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    log = Path(default_turn_log())
    log.parent.mkdir(parents=True)
    older = {"tier": "frontier", "model": "opus", "reason": "judge", "cost_usd": 1.0}
    newer = {"tier": "lite", "model": "haiku", "reason": "judge", "cost_usd": 0.25}
    Path(f"{log}.1").write_text(json.dumps(older) + "\n", encoding="utf-8")
    log.write_text(json.dumps(newer) + "\n", encoding="utf-8")

    main(["report", "--offline"])
    out = capsys.readouterr().out
    assert "2 requests" in out
    assert "$1.2500" in out

    # Explicit PATH reads only that file, not `<path>.1`.
    main(["report", str(log), "--offline", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert data["actual_usd"] == pytest.approx(0.25)
    assert "frontier" not in data["tiers"]


def test_from_env_no_home_disables_turn_log(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_home() -> Path:
        raise RuntimeError("no home directory")

    monkeypatch.setattr(Path, "home", staticmethod(no_home))
    cfg = RouterConfig.from_env()
    assert cfg.turn_log_path == ""
    assert cfg.turn_log_max_bytes == 0


def test_load_rotated_missing_raises_file_not_found(tmp_path: Path) -> None:
    missing = tmp_path / "turns.jsonl"
    with pytest.raises(FileNotFoundError, match=r"turns\.jsonl"):
        report.load_rotated(missing)
