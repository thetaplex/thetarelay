"""Tests for the local metrics dashboard aggregation and HTTP endpoints."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from thetarelay import dashboard
from thetarelay.config import RouterConfig
from thetarelay.proxy import create_app

NOW = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)
PRICES = {"input": 5.0, "output": 25.0, "cache_read": 0.5, "cache_write": 6.25}
EXPECTED_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


def _row(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "ts": NOW.isoformat(),
        "provider": "anthropic",
        "conversation": "conv12345678",
        "tier": "lite",
        "model": "haiku",
        "frontier_model": "opus",
        "reason": "judge",
        "p_easy": 0.85,
        "judge_ms": 1.2,
        "status": 200,
        "upstream_ms": 120.0,
        "input_tokens": 200,
        "cached_tokens": 700,
        "cache_write_tokens": 100,
        "output_tokens": 50,
        "cost_usd": 0.001,
        "step_groups": ["read"],
    }
    base.update(overrides)
    return base


def _summarise(rows: list[dict[str, Any]], **overrides: Any) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "range_": "7d",
        "now": NOW,
        "threshold": 0.7,
        "prices": PRICES,
        "price_error": None,
    }
    kwargs.update(overrides)
    return dashboard.summarise(rows, 0, **kwargs)


def test_totals_and_cache_hit_both_providers() -> None:
    anth = _row(
        provider="anthropic",
        tier="lite",
        input_tokens=200,
        cached_tokens=700,
        cache_write_tokens=100,
        output_tokens=50,
        cost_usd=0.001,
    )
    oai = _row(
        provider="openai",
        tier="frontier",
        model="opus",
        input_tokens=1000,
        cached_tokens=700,
        cache_write_tokens=100,
        output_tokens=50,
        cost_usd=0.05,
        step_groups=["read", "write"],
    )

    anth_res = _summarise([anth])
    oai_res = _summarise([oai])
    assert anth_res["totals"]["cache_hit"] == pytest.approx(0.7)
    assert oai_res["totals"]["cache_hit"] == pytest.approx(0.7)
    assert anth_res["totals"]["input_tokens"] == 200
    assert oai_res["totals"]["input_tokens"] == 200

    both = _summarise([anth, oai])
    t = both["totals"]
    assert t["requests"] == 2
    assert t["lite_requests"] == 1
    assert t["lite_share"] == pytest.approx(0.5)
    assert t["errors"] == 0
    assert t["cost_usd"] == pytest.approx(0.051)
    assert t["cache_hit"] == pytest.approx(0.7)
    assert t["estimate_usd"] is not None
    assert t["saving_pct"] is not None
    assert both["step_groups"]["read"]["lite"] == 1
    assert both["step_groups"]["write"]["frontier"] == 1


def test_saving_unpriced_frontier_vs_unpriced_lite() -> None:
    unpriced_f = _summarise([_row(tier="frontier", model="opus", cost_usd=None)])
    assert unpriced_f["totals"]["unpriced_frontier"] == 1
    assert unpriced_f["totals"]["estimate_usd"] is None
    assert unpriced_f["totals"]["saving_pct"] is None
    assert unpriced_f["totals"]["saving_note"]

    unpriced_triage = _summarise(
        [_row(tier="lite", triage_verdict="easy", triage_cost_usd=None, cost_usd=0.001)]
    )
    assert unpriced_triage["totals"]["unpriced_frontier"] == 1
    assert unpriced_triage["totals"]["estimate_usd"] is None
    assert unpriced_triage["totals"]["saving_pct"] is None

    unpriced_stop = _summarise(
        [_row(tier="lite", stop_verdict="done", stop_check_cost_usd=None, cost_usd=0.001)]
    )
    assert unpriced_stop["totals"]["unpriced_frontier"] == 1
    assert unpriced_stop["totals"]["estimate_usd"] is None

    unpriced_l = _summarise(
        [
            _row(tier="lite", cost_usd=None, input_tokens=100_000, cached_tokens=0),
            _row(tier="frontier", model="opus", cost_usd=1.0),
        ]
    )
    assert unpriced_l["totals"]["unpriced_frontier"] == 0
    assert unpriced_l["totals"]["unpriced_lite"] == 1
    assert unpriced_l["totals"]["estimate_usd"] is not None
    assert unpriced_l["totals"]["saving_pct"] is not None
    assert unpriced_l["totals"]["saving_note"] == (
        "Lite requests without a reported cost count as $0."
    )

    err_res = _summarise([_row(tier="lite")], prices=None, price_error="upstream timeout")
    assert err_res["totals"]["estimate_usd"] is None
    assert err_res["totals"]["saving_pct"] is None
    assert err_res["totals"]["saving_note"] == "upstream timeout"


def test_range_filter_and_missing_ts() -> None:
    rows = [
        _row(ts=(NOW - timedelta(hours=2)).isoformat()),
        _row(ts=(NOW - timedelta(days=3)).isoformat()),
        _row(ts=(NOW - timedelta(days=15)).isoformat()),
        _row(ts=(NOW - timedelta(days=60)).isoformat()),
        _row(ts=None),
    ]
    assert _summarise(rows, range_="24h")["totals"]["requests"] == 1
    assert _summarise(rows, range_="7d")["totals"]["requests"] == 2
    assert _summarise(rows, range_="30d")["totals"]["requests"] == 3

    all_res = _summarise(rows, range_="all")
    assert all_res["totals"]["requests"] == 5
    series_total = sum(b["lite"] + b["frontier"] for b in all_res["series"])
    assert series_total == 4


def test_zero_filled_buckets() -> None:
    day_rows = [
        _row(ts=(NOW - timedelta(days=4)).isoformat()),
        _row(ts=NOW.isoformat()),
    ]
    daily = _summarise(day_rows, range_="all")["series"]
    assert len(daily) == 5
    assert [b["lite"] for b in daily] == [1, 0, 0, 0, 1]

    week_rows = [
        _row(ts=(NOW - timedelta(days=100)).isoformat()),
        _row(ts=NOW.isoformat()),
    ]
    weekly = _summarise(week_rows, range_="all")["series"]
    assert 14 <= len(weekly) <= 17
    assert sum(b["lite"] for b in weekly) == 2
    assert any(b["lite"] == 0 for b in weekly)

    hour_rows = [
        _row(ts=(NOW - timedelta(hours=3)).isoformat()),
        _row(ts=NOW.isoformat()),
    ]
    hourly = _summarise(hour_rows, range_="24h")["series"]
    assert len(hourly) >= 24
    assert sum(b["lite"] for b in hourly) == 2


def test_reason_normalising() -> None:
    rows = [
        _row(reason="recent_failure (3 requests ago)"),
        _row(reason="recent_failure (0 requests ago); lite_failed"),
        _row(reason="judge; lite_stopped"),
    ]
    res = _summarise(rows)
    assert res["reasons"] == {
        "recent_failure": 2,
        "lite_failed": 1,
        "judge": 1,
        "lite_stopped": 1,
    }
    assert res["quality"]["lite_failed"] == 1


def test_junk_rows_do_not_raise() -> None:
    junk: list[dict[str, Any]] = [
        {},
        {
            "ts": 12345,
            "tier": ["bad"],
            "model": {"nested": 1},
            "provider": 99,
            "status": "200",
            "cost_usd": "free",
            "triage_cost_usd": True,
            "input_tokens": True,
            "cached_tokens": -50,
            "output_tokens": "ten",
            "p_easy": float("nan"),
            "upstream_ms": float("inf"),
            "judge_ms": -1.0,
            "step_groups": "read",
            "guarded_step_groups": "nope",
            "shadow": "not-a-dict",
            "conversation": ["c"],
            "reason": 42,
        },
        {"ts": "not-a-date", "tier": "lite", "status": 200, "step_groups": [123, "bogus"]},
    ]
    res = _summarise(junk, range_="all")
    assert res["totals"]["requests"] == 3
    encoded = json.dumps(res, allow_nan=False)
    assert "NaN" not in encoded


def _mock_price_client(model: str = "opus") -> httpx.Client:
    payload = {
        "data": [
            {
                "id": model,
                "pricing": {
                    "prompt": "0.000005",
                    "completion": "0.000025",
                    "input_cache_read": "0.0000005",
                    "input_cache_write": "0.00000625",
                },
            }
        ]
    }
    return httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
    )


@pytest.mark.asyncio
async def test_endpoint_redacts_secrets_and_log_path(tmp_path: Path) -> None:
    log_path = tmp_path / "private_log_dir" / "turns.jsonl"
    log_path.parent.mkdir(parents=True)
    rec = _row(
        ts=datetime.now(UTC).isoformat(),
        triage_hint="Run SECRET command now",
        shadow={
            "frontier": [
                {
                    "name": "bash",
                    "group": "read",
                    "target": "cat /etc/SECRET",
                    "args_sha256": "deadbeef12345678",
                }
            ],
            "lite": [],
            "match": False,
            "cost_usd": 0.002,
        },
    )
    log_path.write_text(json.dumps(rec) + "\n", encoding="utf-8")

    cfg = RouterConfig(
        turn_log_path=str(log_path),
        frontier_model="opus",
        lite_model="haiku",
        enable_headroom_middleware=False,
    )
    app = create_app(cfg)
    app.state.price_client = _mock_price_client("opus")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://relay"
    ) as client:
        resp = await client.get("/dashboard/data", params={"range": "all"})

    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "no-store"
    assert "SECRET" not in resp.text
    assert "deadbeef12345678" not in resp.text
    assert "private_log_dir" not in resp.text
    assert str(log_path) not in resp.text

    body = resp.json()
    assert body["log"] == "on"
    assert body["totals"]["requests"] == 1
    assert body["quality"]["shadow_compared"] == 1
    assert body["quality"]["shadow_matched"] == 0
    assert body["extra_costs"]["shadow_usd"] == pytest.approx(0.002)


@pytest.mark.asyncio
async def test_endpoint_log_off_and_invalid_range() -> None:
    cfg = RouterConfig(turn_log_path="", enable_headroom_middleware=False)
    app = create_app(cfg)
    app.state.recorder.counts["lite_requests"] = 4
    app.state.recorder.counts["frontier_errors"] = 1

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://relay"
    ) as client:
        off_resp = await client.get("/dashboard/data")
        bad_resp = await client.get("/dashboard/data", params={"range": "99y"})

    assert off_resp.status_code == 200
    assert off_resp.headers["cache-control"] == "no-store"
    data = off_resp.json()
    assert data["log"] == "off"
    assert data["live_counts"]["lite_requests"] == 4
    assert data["live_counts"]["frontier_errors"] == 1
    assert bad_resp.status_code == 422


@pytest.mark.asyncio
async def test_dashboard_html_route_csp_and_static_safety() -> None:
    cfg = RouterConfig(turn_log_path="", enable_headroom_middleware=False)
    app = create_app(cfg)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://relay"
    ) as client:
        resp = await client.get("/dashboard")

    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert resp.headers["cache-control"] == "no-store"
    assert resp.headers["content-security-policy"] == EXPECTED_CSP

    assert dashboard.__file__ is not None
    html = Path(dashboard.__file__).with_name("dashboard.html").read_text(encoding="utf-8")
    assert "innerHTML" not in html
    assert "insertAdjacentHTML" not in html
    urls = re.findall(r"https?://[^\s\"'<>]+", html)
    assert urls == ["http://www.w3.org/2000/svg"]
