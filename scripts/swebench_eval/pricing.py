"""Bedrock and local token pricing plus per-task turn-log aggregation for SWE-bench evals."""

from __future__ import annotations

from typing import Any

# Published per-million token USD rates (`input`, `output`, `cache_read`, `cache_write`).
# AWS Bedrock US cross-region inference profiles (`us.*`) carry a 1.1x surcharge over `global.*`.
PRICES_USD_PER_M: dict[str, dict[str, float]] = {
    "us.anthropic.claude-opus-5-5": {
        "input": 4.40,
        "output": 22.00,
        "cache_read": 0.22,
        "cache_write": 5.50,
    },
    "global.anthropic.claude-opus-5-5": {
        "input": 4.00,
        "output": 20.00,
        "cache_read": 0.20,
        "cache_write": 5.00,
    },
    "anthropic/claude-opus-5.5": {
        "input": 4.00,
        "output": 20.00,
        "cache_read": 0.20,
        "cache_write": 5.00,
    },
    "us.anthropic.claude-haiku-5-5": {
        "input": 0.11,
        "output": 0.55,
        "cache_read": 0.011,
        "cache_write": 0.1375,
    },
    "global.anthropic.claude-haiku-5-5": {
        "input": 0.10,
        "output": 0.50,
        "cache_read": 0.01,
        "cache_write": 0.125,
    },
    "anthropic/claude-haiku-5.5": {
        "input": 0.10,
        "output": 0.50,
        "cache_read": 0.01,
        "cache_write": 0.125,
    },
}

_ZERO_PRICES: dict[str, float] = {
    "input": 0.0,
    "output": 0.0,
    "cache_read": 0.0,
    "cache_write": 0.0,
}


def _int(row: dict[str, Any], key: str) -> int:
    val = row.get(key)
    return val if isinstance(val, int) and not isinstance(val, bool) else 0


def model_prices(
    model: str | None, overrides: dict[str, dict[str, float]] | None = None
) -> dict[str, float]:
    """Return USD/M token rates for `model`; unknown/local models default to $0."""
    if not model:
        return dict(_ZERO_PRICES)
    if overrides and model in overrides:
        return overrides[model]
    if model in PRICES_USD_PER_M:
        return PRICES_USD_PER_M[model]
    return dict(_ZERO_PRICES)


def _token_usd(
    uncached: int, cached: int, cache_write: int, output: int, prices: dict[str, float]
) -> float:
    return (
        uncached * prices["input"]
        + cached * prices["cache_read"]
        + cache_write * prices["cache_write"]
        + output * prices["output"]
    ) / 1e6


def price_turn_row(
    row: dict[str, Any],
    frontier_model: str,
    lite_model: str,
    *,
    overrides: dict[str, dict[str, float]] | None = None,
) -> dict[str, float]:
    """Compute reply, triage hand-off, discarded-lite, and total USD cost for one turn-log row."""
    tier = str(row.get("tier") or "frontier")
    row_model = str(row.get("model") or (lite_model if tier == "lite" else frontier_model))
    provider = str(row.get("provider") or "openai")

    inp = _int(row, "input_tokens")
    cached = _int(row, "cached_tokens")
    write = _int(row, "cache_write_tokens")
    out = _int(row, "output_tokens")

    if provider == "anthropic":
        uncached = inp
        total_prompt = inp + cached + write
    else:
        uncached = max(0, inp - cached - write)
        total_prompt = inp

    raw_cost = row.get("cost_usd")
    if isinstance(raw_cost, int | float) and not isinstance(raw_cost, bool):
        reply_cost = float(raw_cost)
    else:
        reply_cost = _token_usd(uncached, cached, write, out, model_prices(row_model, overrides))

    def handoff_cost(prefix: str, verdict_key: str, verdict: str) -> float:
        """A frontier call that answered <EASY/>: the logged cost, else an estimate."""
        raw = row.get(f"{prefix}_cost_usd")
        if isinstance(raw, int | float) and not isinstance(raw, bool):
            return float(raw)
        if row.get(verdict_key) != verdict:
            return 0.0
        cached_, write_ = (
            _int(row, f"{prefix}_cached_tokens"),
            _int(row, f"{prefix}_cache_write_tokens"),
        )
        uncached_ = max(0, total_prompt - cached_ - write_)
        return _token_usd(uncached_, cached_, write_, 5, model_prices(frontier_model, overrides))

    triage_cost = handoff_cost("triage", "triage_verdict", "easy")
    stop_cost = handoff_cost("stop_check", "stop_verdict", "done")

    raw_disc = row.get("discarded_lite_cost_usd")
    if isinstance(raw_disc, int | float) and not isinstance(raw_disc, bool):
        discarded_cost = float(raw_disc)
    elif isinstance(row.get("lite_output_chars"), int) and row["lite_output_chars"] > 0:
        disc_out = max(1, row["lite_output_chars"] // 4)
        discarded_cost = _token_usd(
            total_prompt, 0, 0, disc_out, model_prices(lite_model, overrides)
        )
    else:
        discarded_cost = 0.0

    return {
        "reply_cost_usd": reply_cost,
        "triage_cost_usd": triage_cost,
        "stop_check_cost_usd": stop_cost,
        "discarded_lite_cost_usd": discarded_cost,
        "total_cost_usd": reply_cost + triage_cost + stop_cost + discarded_cost,
    }


def summarize_task_turns(
    rows: list[dict[str, Any]],
    frontier_model: str,
    lite_model: str,
    *,
    overrides: dict[str, dict[str, float]] | None = None,
) -> dict[str, Any]:
    """Aggregate costs, tokens, routing counts, and latency for one `(arm, instance_id)` log."""
    lite_requests = 0
    frontier_requests = 0
    triage_handoffs = 0
    judge_direct_lite = 0
    escalations = 0
    judge_errors = 0

    frontier_cost = 0.0
    lite_cost = 0.0
    triage_cost = 0.0
    stop_cost = 0.0
    discarded_cost = 0.0

    tier_tokens: dict[str, dict[str, int]] = {
        "frontier": {"input_uncached": 0, "cache_read": 0, "cache_write": 0, "output": 0},
        "lite": {"input_uncached": 0, "cache_read": 0, "cache_write": 0, "output": 0},
    }
    judge_ms_vals: list[float] = []
    upstream_ms_vals: list[float] = []

    for row in rows:
        tier = "lite" if row.get("tier") == "lite" else "frontier"
        reason = str(row.get("reason") or "")
        if tier == "lite":
            lite_requests += 1
            if reason == "judge":
                judge_direct_lite += 1
        else:
            frontier_requests += 1
        if row.get("triage_verdict") == "easy":
            triage_handoffs += 1
        if "; lite_" in reason:
            escalations += 1
        if row.get("judge_error"):
            judge_errors += 1

        costs = price_turn_row(row, frontier_model, lite_model, overrides=overrides)
        if tier == "lite":
            lite_cost += costs["reply_cost_usd"]
        else:
            frontier_cost += costs["reply_cost_usd"]
        triage_cost += costs["triage_cost_usd"]
        stop_cost += costs["stop_check_cost_usd"]
        discarded_cost += costs["discarded_lite_cost_usd"]

        inp = _int(row, "input_tokens")
        cached = _int(row, "cached_tokens")
        write = _int(row, "cache_write_tokens")
        out = _int(row, "output_tokens")
        uncached = inp if row.get("provider") == "anthropic" else max(0, inp - cached - write)
        tt = tier_tokens[tier]
        tt["input_uncached"] += uncached
        tt["cache_read"] += cached
        tt["cache_write"] += write
        tt["output"] += out

        if isinstance(row.get("judge_ms"), int | float):
            judge_ms_vals.append(float(row["judge_ms"]))
        if isinstance(row.get("upstream_ms"), int | float):
            upstream_ms_vals.append(float(row["upstream_ms"]))

    n = len(rows)
    total_cost = frontier_cost + lite_cost + triage_cost + stop_cost + discarded_cost
    return {
        "requests": n,
        "lite_requests": lite_requests,
        "frontier_requests": frontier_requests,
        "lite_share": round(lite_requests / n, 4) if n else 0.0,
        "triage_handoffs": triage_handoffs,
        "judge_direct_lite": judge_direct_lite,
        "escalations": escalations,
        "judge_errors": judge_errors,
        "tokens": tier_tokens,
        "frontier_cost_usd": round(frontier_cost, 6),
        "lite_cost_usd": round(lite_cost, 6),
        "triage_cost_usd": round(triage_cost, 6),
        "stop_check_cost_usd": round(stop_cost, 6),
        "discarded_lite_cost_usd": round(discarded_cost, 6),
        "cost_usd": round(total_cost, 6),
        "mean_judge_ms": round(sum(judge_ms_vals) / len(judge_ms_vals), 1)
        if judge_ms_vals
        else None,
        "mean_upstream_ms": round(sum(upstream_ms_vals) / len(upstream_ms_vals), 1)
        if upstream_ms_vals
        else None,
    }
