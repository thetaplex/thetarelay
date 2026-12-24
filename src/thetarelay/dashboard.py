"""Pure aggregation for the local ThetaRelay metrics dashboard."""

from __future__ import annotations

import math
import re
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal, TypeGuard

from . import __version__, report
from .steps import SEVERITY

RangeKey = Literal["24h", "7d", "30d", "all"]
STEP_ORDER: tuple[str, ...] = ("text only", "read", "run", "write", "irreversible")
_STEP_SEVERITY: dict[str, int] = {str(k): v for k, v in SEVERITY.items()}
_PAREN_TAIL_RE = re.compile(r"\s*\([^()]*\)\s*$")
_TOKEN_FIELDS = ("input_tokens", "cached_tokens", "cache_write_tokens", "output_tokens")
_COST_FIELDS = ("cost_usd", "triage_cost_usd", "stop_check_cost_usd", "discarded_lite_cost_usd")


def _is_num(val: Any) -> TypeGuard[int | float]:
    return isinstance(val, int | float) and not isinstance(val, bool) and math.isfinite(val)


def _num(val: Any) -> float | None:
    return float(val) if _is_num(val) else None


def _tokens(row: dict[str, Any], key: str) -> int:
    if isinstance(row.get(key), bool):
        return 0
    return max(0, report._tokens(row, key))


def _status(row: dict[str, Any]) -> int | None:
    val = row.get("status")
    return val if isinstance(val, int) and not isinstance(val, bool) else None


def _tier(row: dict[str, Any]) -> str:
    val = row.get("tier")
    return val if isinstance(val, str) and val else "unknown"


def _model(row: dict[str, Any]) -> str:
    val = row.get("model")
    return val if isinstance(val, str) and val else "unknown"


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _parse_ts(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        dt = datetime.fromisoformat(raw.strip())
    except ValueError:
        return None
    return _to_utc(dt)


def _cutoff(range_: RangeKey, now_utc: datetime) -> datetime | None:
    if range_ == "24h":
        return now_utc - timedelta(hours=24)
    if range_ == "7d":
        return now_utc - timedelta(days=7)
    if range_ == "30d":
        return now_utc - timedelta(days=30)
    return None


def _normalise_reasons(raw: Any) -> list[str]:
    if not isinstance(raw, str) or not raw.strip():
        return ["unknown"]
    out: list[str] = []
    for part in raw.split("; "):
        cleaned = _PAREN_TAIL_RE.sub("", part.strip()).strip()
        if cleaned:
            out.append(cleaned)
    return out or ["unknown"]


def _row_tokens(row: dict[str, Any]) -> tuple[int, int, int, int]:
    """Return (uncached_input, cached, cache_write, output) for one row."""
    inp = _tokens(row, "input_tokens")
    cached = _tokens(row, "cached_tokens")
    write = _tokens(row, "cache_write_tokens")
    out = _tokens(row, "output_tokens")
    uncached = inp if row.get("provider") == "anthropic" else max(0, inp - cached - write)
    return uncached, cached, write, out


def _safe_row_for_report(row: dict[str, Any]) -> dict[str, Any]:
    """Clean a row so report.build_rows and report._cost never raise on bad types."""
    out: dict[str, Any] = {
        "tier": _tier(row),
        "provider": row.get("provider") if isinstance(row.get("provider"), str) else None,
        "model": _model(row),
        "frontier_model": (
            row.get("frontier_model") if isinstance(row.get("frontier_model"), str) else None
        ),
        "reason": row.get("reason") if isinstance(row.get("reason"), str) else "unknown",
    }
    for key in _TOKEN_FIELDS:
        out[key] = _tokens(row, key)
    for key in _COST_FIELDS:
        out[key] = _num(row.get(key))
    shadow = row.get("shadow")
    if isinstance(shadow, dict):
        out["shadow"] = {"cost_usd": _num(shadow.get("cost_usd"))}
    return out


def _valid_prices(prices: dict[str, float] | None) -> dict[str, float] | None:
    if not isinstance(prices, dict):
        return None
    inp = _num(prices.get("input"))
    out = _num(prices.get("output"))
    if inp is None or out is None:
        return None
    cleaned: dict[str, float] = {"input": inp, "output": out}
    for key in ("cache_read", "cache_write"):
        val = _num(prices.get(key))
        if val is not None:
            cleaned[key] = val
    return cleaned


def _percentile(sorted_vals: list[float], pct: float) -> float | None:
    if not sorted_vals:
        return None
    k = (len(sorted_vals) - 1) * pct
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def _latency_stats(vals: list[float]) -> dict[str, Any]:
    if not vals:
        return {"count": 0, "p50": None, "p95": None}
    ordered = sorted(vals)
    return {
        "count": len(ordered),
        "p50": _percentile(ordered, 0.50),
        "p95": _percentile(ordered, 0.95),
    }


def _empty_bucket(start: str, label: str) -> dict[str, Any]:
    return {
        "start": start,
        "label": label,
        "lite": 0,
        "frontier": 0,
        "errors": 0,
        "cost_lite": 0.0,
        "cost_frontier": 0.0,
        "input": 0,
        "cached": 0,
        "cache_write": 0,
        "output": 0,
    }


def _add_to_bucket(bucket: dict[str, Any], row: dict[str, Any], safe_row: dict[str, Any]) -> None:
    tier = safe_row["tier"]
    status = _status(row)
    cost = report._cost(safe_row) or 0.0
    if tier == "lite":
        bucket["lite"] += 1
        bucket["cost_lite"] += cost
    elif tier == "frontier":
        bucket["frontier"] += 1
        bucket["cost_frontier"] += cost
    if status is not None and status >= 400:
        bucket["errors"] += 1
    uncached, cached, write, out = _row_tokens(row)
    bucket["input"] += uncached
    bucket["cached"] += cached
    bucket["cache_write"] += write
    bucket["output"] += out


def _build_series(
    timed_rows: list[tuple[datetime, dict[str, Any], dict[str, Any]]],
    range_: RangeKey,
    now_utc: datetime,
) -> list[dict[str, Any]]:
    if not timed_rows:
        return []
    now_local = now_utc.astimezone()
    local_rows = [(ts.astimezone(), row, safe) for ts, row, safe in timed_rows]
    series: list[dict[str, Any]] = []

    if range_ == "24h":
        cutoff_local = (now_utc - timedelta(hours=24)).astimezone()
        start_local = cutoff_local.replace(minute=0, second=0, microsecond=0)
        max_dt = max(now_local, max(dt for dt, _, _ in local_rows))
        end_local = max_dt.replace(minute=0, second=0, microsecond=0)
        by_hour: dict[str, dict[str, Any]] = {}
        cur_utc = start_local.astimezone(UTC)
        end_utc = end_local.astimezone(UTC)
        while cur_utc <= end_utc:
            cur_local = cur_utc.astimezone()
            key = cur_local.isoformat()
            if key not in by_hour:
                bucket = _empty_bucket(key, cur_local.strftime("%H:00"))
                by_hour[key] = bucket
                series.append(bucket)
            cur_utc += timedelta(hours=1)
        for dt_local, row, safe in local_rows:
            key = dt_local.replace(minute=0, second=0, microsecond=0).isoformat()
            if key in by_hour:
                _add_to_bucket(by_hour[key], row, safe)
        return series

    min_d = min(dt.date() for dt, _, _ in local_rows)
    max_d = max(dt.date() for dt, _, _ in local_rows)

    if range_ == "all" and (max_d - min_d).days > 90:
        start_w = min_d - timedelta(days=min_d.weekday())
        end_w = max_d - timedelta(days=max_d.weekday())
        multi_year = start_w.year != end_w.year
        by_week: dict[date, dict[str, Any]] = {}
        cur = start_w
        while cur <= end_w:
            b_dt = datetime(cur.year, cur.month, cur.day).astimezone()
            label = cur.isoformat() if multi_year else f"{cur.strftime('%b')} {cur.day}"
            bucket = _empty_bucket(b_dt.isoformat(), label)
            by_week[cur] = bucket
            series.append(bucket)
            cur += timedelta(days=7)
        for dt_local, row, safe in local_rows:
            d = dt_local.date()
            w = d - timedelta(days=d.weekday())
            if w in by_week:
                _add_to_bucket(by_week[w], row, safe)
        return series

    if range_ == "7d":
        cutoff_d = (now_utc - timedelta(days=7)).astimezone().date()
        start_d = min(cutoff_d, min_d)
        end_d = max(now_local.date(), max_d)
    elif range_ == "30d":
        cutoff_d = (now_utc - timedelta(days=30)).astimezone().date()
        start_d = min(cutoff_d, min_d)
        end_d = max(now_local.date(), max_d)
    else:
        start_d, end_d = min_d, max_d

    multi_year = start_d.year != end_d.year
    by_day: dict[date, dict[str, Any]] = {}
    cur = start_d
    while cur <= end_d:
        b_dt = datetime(cur.year, cur.month, cur.day).astimezone()
        label = (
            f"{cur.strftime('%b')} {cur.day} '{cur.year % 100:02d}"
            if multi_year
            else f"{cur.strftime('%b')} {cur.day}"
        )
        bucket = _empty_bucket(b_dt.isoformat(), label)
        by_day[cur] = bucket
        series.append(bucket)
        cur += timedelta(days=1)
    for dt_local, row, safe in local_rows:
        d = dt_local.date()
        if d in by_day:
            _add_to_bucket(by_day[d], row, safe)
    return series


def price_model(
    rows: list[dict[str, Any]],
    *,
    range_: RangeKey,
    now: datetime,
    default_model: str | None = None,
) -> str | None:
    """Frontier model to look up prices for, or None when no lite row is in range."""
    now_utc = _to_utc(now)
    cutoff = _cutoff(range_, now_utc)
    frontier_models: Counter[str] = Counter()
    fallback_models: Counter[str] = Counter()
    has_lite = False
    for row in rows:
        if not isinstance(row, dict):
            continue
        ts = _parse_ts(row.get("ts"))
        if cutoff is not None and (ts is None or ts < cutoff):
            continue
        tier = _tier(row)
        if tier == "lite":
            has_lite = True
        elif tier == "frontier":
            m = row.get("model")
            if isinstance(m, str) and m:
                frontier_models[m] += 1
        fm = row.get("frontier_model")
        if isinstance(fm, str) and fm:
            fallback_models[fm] += 1
    if not has_lite:
        return None
    if frontier_models:
        return frontier_models.most_common(1)[0][0]
    if fallback_models:
        return fallback_models.most_common(1)[0][0]
    return default_model or None


def summarise(
    rows: list[dict[str, Any]],
    skipped: int,
    *,
    range_: RangeKey,
    now: datetime,
    threshold: float,
    prices: dict[str, float] | None,
    price_error: str | None,
    log: Literal["on", "off"] = "on",
    config: dict[str, Any] | None = None,
    live_counts: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Aggregate turn-log rows into safe, chart-ready dashboard metrics."""
    now_utc = _to_utc(now)
    cutoff = _cutoff(range_, now_utc)

    filtered: list[tuple[datetime | None, dict[str, Any], dict[str, Any]]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        ts = _parse_ts(row.get("ts"))
        if cutoff is not None and (ts is None or ts < cutoff):
            continue
        filtered.append((ts, row, _safe_row_for_report(row)))

    safe_rows = [safe for _, _, safe in filtered]
    valid_prices = _valid_prices(prices)
    rep = report.build_rows(safe_rows, skipped, offline=True, prices=valid_prices)

    total_requests = len(filtered)
    lite_requests = 0
    frontier_requests = 0
    errors = 0
    unpriced_frontier = 0
    unpriced_lite = 0
    total_uncached = 0
    total_cached = 0
    total_cache_write = 0
    total_output = 0

    triage_usd = 0.0
    stop_check_usd = 0.0
    discarded_lite_usd = 0.0

    p_easy_bins = [0] * 10
    p_easy_count = 0
    lite_ms: list[float] = []
    frontier_ms: list[float] = []
    judge_ms: list[float] = []

    reasons: Counter[str] = Counter()
    step_counts: dict[str, dict[str, int]] = {g: {"lite": 0, "frontier": 0} for g in STEP_ORDER}
    quality: dict[str, int] = {
        "lite_failed": 0,
        "guard_discards": 0,
        "stop_done": 0,
        "stop_continued": 0,
        "streams_cut": 0,
        "triage_easy": 0,
        "triage_did_step": 0,
        "shadow_compared": 0,
        "shadow_matched": 0,
        "shadow_errors": 0,
    }

    model_agg: dict[tuple[str, str], dict[str, Any]] = {}
    conv_agg: dict[str, dict[str, Any]] = {}
    timed_rows: list[tuple[datetime, dict[str, Any], dict[str, Any]]] = []

    for ts, row, safe in filtered:
        if ts is not None:
            timed_rows.append((ts, row, safe))
        tier = safe["tier"]
        model = safe["model"]
        status = _status(row)

        if tier == "lite":
            lite_requests += 1
        elif tier == "frontier":
            frontier_requests += 1
        if status is not None and status >= 400:
            errors += 1

        frontier_missing_cost = (
            (tier == "frontier" and status == 200 and not _is_num(row.get("cost_usd")))
            or (row.get("triage_verdict") == "easy" and not _is_num(row.get("triage_cost_usd")))
            or (row.get("stop_verdict") == "done" and not _is_num(row.get("stop_check_cost_usd")))
        )
        if frontier_missing_cost:
            unpriced_frontier += 1
        if tier == "lite" and status == 200 and not _is_num(row.get("cost_usd")):
            unpriced_lite += 1

        uncached, cached, write, out = _row_tokens(row)
        total_uncached += uncached
        total_cached += cached
        total_cache_write += write
        total_output += out

        if (tc := safe["triage_cost_usd"]) is not None:
            triage_usd += tc
        if (sc := safe["stop_check_cost_usd"]) is not None:
            stop_check_usd += sc
        if (dc := safe["discarded_lite_cost_usd"]) is not None:
            discarded_lite_usd += dc

        pe = _num(row.get("p_easy"))
        if pe is not None and 0.0 <= pe <= 1.0:
            p_easy_bins[min(9, int(pe * 10))] += 1
            p_easy_count += 1

        up_ms = _num(row.get("upstream_ms"))
        if status == 200 and up_ms is not None and up_ms >= 0:
            if tier == "lite":
                lite_ms.append(up_ms)
            elif tier == "frontier":
                frontier_ms.append(up_ms)
        jm = _num(row.get("judge_ms"))
        if jm is not None and jm >= 0:
            judge_ms.append(jm)

        row_reasons = _normalise_reasons(row.get("reason"))
        reasons.update(row_reasons)
        if "lite_failed" in row_reasons:
            quality["lite_failed"] += 1

        if isinstance(row.get("guarded_step_groups"), list):
            quality["guard_discards"] += 1
        stop_v = row.get("stop_verdict")
        if stop_v == "done":
            quality["stop_done"] += 1
        elif stop_v == "continued":
            quality["stop_continued"] += 1
        if row.get("stream_cut") is True:
            quality["streams_cut"] += 1
        triage_v = row.get("triage_verdict")
        if triage_v == "easy":
            quality["triage_easy"] += 1
        elif triage_v == "did_step":
            quality["triage_did_step"] += 1

        shadow = row.get("shadow")
        if isinstance(shadow, dict):
            if shadow.get("error"):
                quality["shadow_errors"] += 1
            elif isinstance(shadow.get("match"), bool):
                quality["shadow_compared"] += 1
                if shadow["match"]:
                    quality["shadow_matched"] += 1

        raw_groups = row.get("step_groups")
        if status == 200 and isinstance(raw_groups, list) and tier in ("lite", "frontier"):
            if not raw_groups:
                step_counts["text only"][tier] += 1
            else:
                valid = [g for g in raw_groups if isinstance(g, str) and g in _STEP_SEVERITY]
                if valid:
                    top_group = max(valid, key=_STEP_SEVERITY.__getitem__)
                    step_counts[top_group][tier] += 1

        row_cost = report._cost(safe)
        m_entry = model_agg.setdefault(
            (tier, model),
            {
                "tier": tier,
                "model": model,
                "requests": 0,
                "errors": 0,
                "tokens": 0,
                "cost_usd": None,
                "ms": [],
            },
        )
        m_entry["requests"] += 1
        if status is not None and status >= 400:
            m_entry["errors"] += 1
        m_entry["tokens"] += uncached + cached + write + out
        if row_cost is not None:
            m_entry["cost_usd"] = (m_entry["cost_usd"] or 0.0) + row_cost
        if status == 200 and up_ms is not None and up_ms >= 0:
            m_entry["ms"].append(up_ms)

        conv_id = row.get("conversation")
        if isinstance(conv_id, str) and conv_id.strip():
            c_entry = conv_agg.setdefault(
                conv_id,
                {"id": conv_id, "requests": 0, "lite": 0, "cost_usd": None, "last_dt": None},
            )
            c_entry["requests"] += 1
            if tier == "lite":
                c_entry["lite"] += 1
            if row_cost is not None:
                c_entry["cost_usd"] = (c_entry["cost_usd"] or 0.0) + row_cost
            if ts is not None and (c_entry["last_dt"] is None or ts > c_entry["last_dt"]):
                c_entry["last_dt"] = ts

    actual_usd = float(rep["actual_usd"])
    estimate_usd: float | None = None
    saving_pct: float | None = None
    saving_note: str | None = None

    if total_requests > 0:
        if unpriced_frontier > 0:
            noun = "request" if unpriced_frontier == 1 else "requests"
            saving_note = f"{unpriced_frontier} frontier {noun} had no reported cost."
        elif lite_requests > 0 and valid_prices is None:
            saving_note = price_error or "Frontier model prices unavailable."
        elif lite_requests == 0:
            if price_error:
                saving_note = price_error
            else:
                est = sum(
                    report._cost(sr, discarded=False) or 0.0
                    for sr in safe_rows
                    if sr["tier"] == "frontier"
                )
                if est > 0:
                    estimate_usd = est
                    saving_pct = (1.0 - actual_usd / est) * 100.0
        else:
            estimate_usd = rep["estimate_usd"]
            saving_pct = rep["saving_pct"]
            if unpriced_lite > 0:
                saving_note = "Lite requests without a reported cost count as $0."

    total_prompt = total_uncached + total_cached + total_cache_write
    ranked_models = sorted(
        model_agg.values(),
        key=lambda x: (-x["requests"], x["tier"], x["model"]),
    )[:20]
    models_out = [
        {
            "tier": m["tier"],
            "model": m["model"],
            "requests": m["requests"],
            "errors": m["errors"],
            "tokens": m["tokens"],
            "cost_usd": m["cost_usd"],
            "p50_ms": _percentile(sorted(m["ms"]), 0.50),
        }
        for m in ranked_models
    ]
    ranked_convs = sorted(
        conv_agg.values(),
        key=lambda x: (-(x["cost_usd"] or 0.0), -x["requests"], x["id"]),
    )[:20]
    conversations_out = [
        {
            "id": c["id"],
            "requests": c["requests"],
            "lite_share": c["lite"] / c["requests"],
            "cost_usd": c["cost_usd"],
            "last_ts": c["last_dt"].isoformat(timespec="seconds") if c["last_dt"] else None,
        }
        for c in ranked_convs
    ]
    safe_config = {
        k: config[k]
        for k in ("lite_model", "frontier_model", "route_mode")
        if config and k in config
    }

    return {
        "version": __version__,
        "generated_at": now.isoformat(timespec="seconds"),
        "range": range_,
        "log": log,
        "config": safe_config,
        "skipped_lines": skipped,
        "live_counts": dict(live_counts) if live_counts is not None else {},
        "totals": {
            "requests": total_requests,
            "lite_requests": lite_requests,
            "frontier_requests": frontier_requests,
            "lite_share": lite_requests / total_requests if total_requests else None,
            "errors": errors,
            "cost_usd": actual_usd,
            "estimate_usd": estimate_usd,
            "saving_pct": saving_pct,
            "saving_note": saving_note,
            "unpriced_frontier": unpriced_frontier,
            "unpriced_lite": unpriced_lite,
            "input_tokens": total_uncached,
            "cached_tokens": total_cached,
            "cache_write_tokens": total_cache_write,
            "output_tokens": total_output,
            "cache_hit": total_cached / total_prompt if total_prompt else None,
        },
        "extra_costs": {
            "triage_usd": triage_usd,
            "stop_check_usd": stop_check_usd,
            "discarded_lite_usd": discarded_lite_usd,
            "shadow_usd": float(rep["shadow_usd"]),
        },
        "series": _build_series(timed_rows, range_, now_utc),
        "p_easy": {
            "threshold": threshold,
            "count": p_easy_count,
            "bins": [
                {"low": round(i / 10, 1), "high": round((i + 1) / 10, 1), "count": p_easy_bins[i]}
                for i in range(10)
            ],
        },
        "latency": {
            "lite": _latency_stats(lite_ms),
            "frontier": _latency_stats(frontier_ms),
            "judge": _latency_stats(judge_ms),
        },
        "models": models_out,
        "reasons": dict(reasons.most_common()),
        "step_groups": step_counts,
        "quality": quality,
        "conversations": conversations_out,
    }
