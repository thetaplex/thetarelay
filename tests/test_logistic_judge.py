"""The built-in logistic judge: scoring and routing without any HTTP call to a judge."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import httpx
import pytest

from thetarelay import router
from thetarelay.config import RouterConfig
from thetarelay.router import logistic_p_easy

FAKE = {"features": ["n_events", "n_write"], "weights": [0.5, -1.0], "bias": -1.0}
# 3 events (user, call, result), no writes; ends on a tool result, so triage applies.
BODY = {
    "messages": [
        {"role": "user", "content": "ls"},
        {
            "role": "assistant",
            "content": [
                {"type": "tool_use", "id": "t1", "name": "bash", "input": {"command": "ls"}}
            ],
        },
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "a.py"}],
        },
    ]
}


def test_logistic_p_easy_matches_manual_sigmoid_of_the_shipped_weights() -> None:
    w = json.loads((Path(router.__file__).parent / "judge_weights.json").read_text())
    feats = {n: float(i + 1) for i, n in enumerate(w["features"])}
    z = w["bias"] + sum(c * feats[n] for n, c in zip(w["features"], w["weights"], strict=True))
    assert logistic_p_easy(feats) == pytest.approx(1 / (1 + math.exp(-z)))
    assert 0.0 <= logistic_p_easy({}) <= 1.0  # missing features count as 0


def _decide(monkeypatch: pytest.MonkeyPatch, weights: dict[str, Any], **kw: Any) -> Any:
    import asyncio

    monkeypatch.setattr(router, "WEIGHTS", weights)

    def boom(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"judge called: {request.url}")

    cfg = RouterConfig(route_mode="hybrid", **kw)
    client = httpx.AsyncClient(transport=httpx.MockTransport(boom))
    return asyncio.run(router.decide(cfg, client, BODY, "anthropic"))


def test_hybrid_routes_lite_above_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    d = _decide(monkeypatch, {**FAKE, "bias": 3.0}, easy_threshold=0.7)
    assert (d.tier, d.triage) == ("lite", False)
    assert d.p_easy == pytest.approx(1 / (1 + math.exp(-(3.0 + 1.5))))
    assert d.judge_ms is not None


def test_hybrid_triages_below_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    d = _decide(monkeypatch, {**FAKE, "bias": -3.0}, easy_threshold=0.7)
    assert (d.tier, d.triage) == ("frontier", True)
