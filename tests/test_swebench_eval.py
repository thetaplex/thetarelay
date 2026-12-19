"""Unit tests for scripts/swebench_eval pricing, task selection, and report generation."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import Mock

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def _load(rel: str) -> ModuleType:
    name = rel.replace("/", ".")
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{rel}.py")
    assert spec
    assert spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


pricing = _load("swebench_eval/pricing")
select_tasks = _load("swebench_eval/select_tasks")
run = _load("swebench_eval/run")

OPUS = "us.anthropic.claude-opus-5-5"
HAIKU = "us.anthropic.claude-haiku-5-5"


def test_pricing_openai_vs_anthropic_and_triage_handoff() -> None:
    # OpenAI/Converse format: input_tokens (100_000) includes cached (80_000) + write (10_000),
    # so uncached is 10_000.
    oai_row = {
        "provider": "openai",
        "tier": "frontier",
        "model": OPUS,
        "input_tokens": 100_000,
        "cached_tokens": 80_000,
        "cache_write_tokens": 10_000,
        "output_tokens": 1_000,
        "cost_usd": None,
    }
    res = pricing.price_turn_row(oai_row, OPUS, HAIKU)
    expected = (10_000 * 4.40 + 80_000 * 0.22 + 10_000 * 5.50 + 1_000 * 22.00) / 1e6
    assert res["reply_cost_usd"] == pytest.approx(expected)
    assert res["triage_cost_usd"] == 0.0

    # Anthropic InvokeModel format: input_tokens (10_000) is uncached directly.
    anth_row = {
        "provider": "anthropic",
        "tier": "frontier",
        "model": OPUS,
        "input_tokens": 10_000,
        "cached_tokens": 80_000,
        "cache_write_tokens": 10_000,
        "output_tokens": 1_000,
        "cost_usd": None,
    }
    assert pricing.price_turn_row(anth_row, OPUS, HAIKU)["reply_cost_usd"] == pytest.approx(
        expected
    )

    # Handed-back triage call (<EASY/>) on Bedrock: lite reply priced at Haiku,
    # triage call priced at Opus using triage_cached_tokens + triage_cache_write_tokens.
    handoff_row = {
        "provider": "openai",
        "tier": "lite",
        "model": HAIKU,
        "reason": "judge; triage",
        "triage_verdict": "easy",
        "triage_cost_usd": None,
        "triage_cached_tokens": 90_000,
        "triage_cache_write_tokens": 0,
        "input_tokens": 100_000,
        "cached_tokens": 0,
        "cache_write_tokens": 0,
        "output_tokens": 500,
        "cost_usd": None,
    }
    h = pricing.price_turn_row(handoff_row, OPUS, HAIKU)
    expected_lite = (100_000 * 0.11 + 500 * 0.55) / 1e6
    expected_triage = (10_000 * 4.40 + 90_000 * 0.22 + 5 * 22.00) / 1e6
    assert h["reply_cost_usd"] == pytest.approx(expected_lite)
    assert h["triage_cost_usd"] == pytest.approx(expected_triage)
    assert h["total_cost_usd"] == pytest.approx(expected_lite + expected_triage)

    # Confirm-on-stop: the frontier answered <EASY/> and the lite reply was sent.
    stop_row = {**handoff_row, "reason": "judge", "triage_verdict": None, "triage_cost_usd": None}
    stop_row |= {"stop_verdict": "done", "stop_check_cached_tokens": 90_000}
    s_ = pricing.price_turn_row(stop_row, OPUS, HAIKU)
    assert s_["stop_check_cost_usd"] == pytest.approx(expected_triage)
    assert s_["triage_cost_usd"] == 0.0
    assert s_["total_cost_usd"] == pytest.approx(expected_lite + expected_triage)
    assert (
        pricing.price_turn_row({**stop_row, "stop_verdict": "continued"}, OPUS, HAIKU)[
            "stop_check_cost_usd"
        ]
        == 0.0
    )
    summary = pricing.summarize_task_turns([stop_row], OPUS, HAIKU)
    assert summary["stop_check_cost_usd"] == pytest.approx(expected_triage)
    assert summary["cost_usd"] == pytest.approx(expected_lite + expected_triage, abs=1e-5)

    # Local/unknown lite model costs $0.
    local_row = {
        "provider": "openai",
        "tier": "lite",
        "model": "qwen4:latest",
        "input_tokens": 50_000,
        "output_tokens": 1_000,
        "cost_usd": None,
    }
    assert pricing.price_turn_row(local_row, OPUS, "qwen4:latest")["total_cost_usd"] == 0.0


def test_summarize_task_turns_and_discarded_lite() -> None:
    rows = [
        {
            "provider": "openai",
            "tier": "lite",
            "model": HAIKU,
            "reason": "judge",
            "input_tokens": 10_000,
            "cached_tokens": 0,
            "cache_write_tokens": 0,
            "output_tokens": 200,
            "judge_ms": 180.0,
            "upstream_ms": 420.0,
            "cost_usd": None,
        },
        {
            "provider": "openai",
            "tier": "frontier",
            "model": OPUS,
            "reason": "judge; lite_irreversible",
            "lite_output_chars": 400,
            "input_tokens": 20_000,
            "cached_tokens": 10_000,
            "cache_write_tokens": 0,
            "output_tokens": 500,
            "judge_ms": 220.0,
            "upstream_ms": 1500.0,
            "cost_usd": None,
        },
    ]
    summary = pricing.summarize_task_turns(rows, OPUS, HAIKU)
    assert summary["requests"] == 2
    assert summary["lite_requests"] == 1
    assert summary["frontier_requests"] == 1
    assert summary["judge_direct_lite"] == 1
    assert summary["escalations"] == 1
    assert summary["lite_share"] == 0.5
    assert summary["discarded_lite_cost_usd"] > 0
    assert summary["cost_usd"] == pytest.approx(
        summary["frontier_cost_usd"]
        + summary["lite_cost_usd"]
        + summary["triage_cost_usd"]
        + summary["discarded_lite_cost_usd"],
        abs=1e-5,
    )
    assert summary["mean_judge_ms"] == 200.0


def test_select_stratified_quotas_and_smoke_first() -> None:
    repos = list(select_tasks.PREFERRED_REPOS)
    rows: list[dict[str, Any]] = []
    idx = 0
    for diff in ("<15 min fix", "15 min - 1 hour", "1-4 hours"):
        for repo in repos:
            for j in range(3):
                idx += 1
                rows.append(
                    {
                        "instance_id": f"{repo.replace('/', '__')}-{idx}-{j}",
                        "repo": repo,
                        "base_commit": f"abc{idx}",
                        "difficulty": diff,
                    }
                )
    picked = select_tasks.select_stratified(rows, seed=0)
    assert len(picked) == 20
    assert sum(t["difficulty"] == "<15 min fix" for t in picked) == 6
    assert sum(t["difficulty"] == "15 min - 1 hour" for t in picked) == 8
    assert sum(t["difficulty"] == "1-4 hours" for t in picked) == 6
    assert picked[0]["difficulty"] == "<15 min fix"
    assert picked[0]["repo"] in select_tasks.SMOKE_REPOS
    # Deterministic
    assert picked == select_tasks.select_stratified(rows, seed=0)


def test_build_report_per_task_and_paired_diffs() -> None:
    tasks: list[dict[str, Any]] = []
    grades: dict[str, dict[str, Any]] = {}
    for i, diff in enumerate(("<15 min fix", "15 min - 1 hour", "1-4 hours"), 1):
        iid = f"demo__repo-{i}"
        for arm, cost, secs, lshare, resolved in (
            ("opus", 1.00, 100.0, 0.0, True),
            ("thetarelay", 0.50, 80.0, 0.5, True),
            ("haiku", 0.05, 50.0, 1.0, i == 1),
        ):
            tasks.append(
                {
                    "instance_id": iid,
                    "repo": "demo/repo",
                    "difficulty": diff,
                    "arm": arm,
                    "wall_seconds": secs,
                    "requests": 10,
                    "lite_requests": int(10 * lshare),
                    "frontier_requests": int(10 * (1 - lshare)),
                    "lite_share": lshare,
                    "cost_usd": cost,
                    "mean_judge_ms": 200.0 if arm == "thetarelay" else None,
                    "tokens": {
                        "frontier": {
                            "input_uncached": 1000,
                            "cache_read": 9000,
                            "cache_write": 0,
                            "output": 200,
                        },
                        "lite": {
                            "input_uncached": 500,
                            "cache_read": 500,
                            "cache_write": 0,
                            "output": 100,
                        },
                    },
                }
            )
            grades[f"{arm}::{iid}"] = {"resolved": resolved, "graded": True}

    md = run.build_report(tasks, grades)
    assert "## Per-task results" in md
    assert "`demo__repo-1`" in md
    assert "`demo__repo-3`" in md
    assert "3/3 (100.0%" in md
    assert "1/3 (33.3%" in md
    assert "`thetarelay` vs `opus`" in md
    assert "-50.0%" in md


def test_logistic_arms_and_report_ignores_removed_arms() -> None:
    assert run.ARMS["thetarelay"]["THETARELAY_EASY_THRESHOLD"] == "0.7"
    assert not any("JUDGE" in k for env in run.ARMS.values() for k in env)
    tasks: list[dict[str, Any]] = []
    grades: dict[str, dict[str, Any]] = {}
    iid = "demo__repo-1"
    for arm, cost, secs, lshare, resolved in (
        ("opus", 1.00, 100.0, 0.0, True),
        ("opus-haiku", 0.50, 80.0, 0.6, False),  # removed arm: left in results/, ignored
        ("thetarelay", 0.70, 85.0, 0.4, True),
        ("haiku", 0.05, 50.0, 1.0, False),
    ):
        tasks.append(
            {
                "instance_id": iid,
                "repo": "demo/repo",
                "difficulty": "1-4 hours",
                "arm": arm,
                "wall_seconds": secs,
                "requests": 10,
                "lite_requests": int(10 * lshare),
                "frontier_requests": int(10 * (1 - lshare)),
                "lite_share": lshare,
                "cost_usd": cost,
                "mean_judge_ms": 200.0 if "haiku" in arm and arm != "haiku" else None,
                "tokens": {
                    "frontier": {
                        "input_uncached": 1000,
                        "cache_read": 9000,
                        "cache_write": 0,
                        "output": 200,
                    },
                    "lite": {
                        "input_uncached": 500,
                        "cache_read": 500,
                        "cache_write": 0,
                        "output": 100,
                    },
                },
            }
        )
        grades[f"{arm}::{iid}"] = {"resolved": resolved, "graded": True}

    md = run.build_report(tasks, grades)
    assert "`thetarelay` vs `opus`" in md
    assert "`thetarelay` vs `haiku`" in md
    assert "opus-haiku" not in md


def test_bench_host_ip_and_qwen4_arm(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BENCH_HOST_IP", "host.docker.internal")
    assert run.docker_bridge_ip() == "host.docker.internal"
    assert run.ARMS["thetarelay-qwen4"]["THETARELAY_LITE_MODEL"] == "qwen4-35b-a3b"


def test_rtk_init_does_not_read_from_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rtk = tmp_path / "bin" / "rtk"
    rtk.parent.mkdir()
    rtk.touch()
    monkeypatch.setattr(run, "BENCH_TOOLS", tmp_path)
    monkeypatch.setattr(run, "os", Mock(environ={}))
    monkeypatch.setattr(run.shutil, "which", lambda _: str(rtk))
    monkeypatch.setattr(run.tempfile, "mkdtemp", lambda **_: str(tmp_path / "home"))
    invoke = Mock()
    monkeypatch.setattr(run.subprocess, "run", invoke)

    run._make_pi_home("http://127.0.0.1:8788", "openai-completions")

    init = invoke.call_args_list[0]
    assert init.args == ([str(rtk), "init", "-g", "--agent", "pi"],)
    assert init.kwargs.get("stdin") == subprocess.DEVNULL
