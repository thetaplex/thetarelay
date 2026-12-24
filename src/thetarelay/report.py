"""Usage report: what routing cost vs. the same requests on the frontier tier alone."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import httpx

MODELS_URL = "https://openrouter.ai/api/v1/models"
_FIELDS = ("input_tokens", "cached_tokens", "cache_write_tokens", "output_tokens")


def load(path: str | Path) -> tuple[list[dict[str, Any]], int]:
    """Return (rows, skipped): lines that are not JSON objects are skipped and counted."""
    rows: list[dict[str, Any]] = []
    skipped = 0
    for raw in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except ValueError:
            row = None
        if isinstance(row, dict):
            rows.append(row)
        else:
            skipped += 1
    return rows, skipped


def load_rotated(path: str | Path) -> tuple[list[dict[str, Any]], int]:
    """Read `<path>.1` (if it exists) then `<path>` (if it exists), using `load`."""
    p = Path(path)
    files = [f for f in (Path(f"{p}.1"), p) if f.exists()]
    if not files:
        raise FileNotFoundError(f"No such file: {p}")
    rows: list[dict[str, Any]] = []
    skipped = 0
    for f in files:
        part, bad = load(f)
        rows.extend(part)
        skipped += bad
    return rows, skipped


def fetch_prices(model: str, client: httpx.Client) -> dict[str, float]:
    """Prices in USD per million tokens from OpenRouter's public models list."""
    resp = client.get(MODELS_URL)
    resp.raise_for_status()
    for entry in resp.json().get("data", []):
        if entry.get("id") == model:
            p = entry["pricing"]
            inp = float(p["prompt"]) * 1e6
            read, write = p.get("input_cache_read"), p.get("input_cache_write")
            return {
                "input": inp,
                "output": float(p["completion"]) * 1e6,
                "cache_read": float(read) * 1e6 if read else inp,
                "cache_write": float(write) * 1e6 if write else inp,
            }  # fmt: skip
    raise LookupError(f"model {model} not in OpenRouter models list")


def _tokens(row: dict[str, Any], key: str) -> int:
    v = row.get(key)
    return v if isinstance(v, int) else 0


def _line_estimate(row: dict[str, Any], p: dict[str, float]) -> float:
    inp = p["input"]
    cached = _tokens(row, "cached_tokens")
    write = _tokens(row, "cache_write_tokens")
    uncached = _tokens(row, "input_tokens")
    if row.get("provider") != "anthropic":  # OpenAI format: prompt_tokens includes cache
        uncached = max(0, uncached - cached - write)
    return (
        uncached * inp
        + cached * p.get("cache_read", inp)
        + write * p.get("cache_write", inp)
        + _tokens(row, "output_tokens") * p["output"]
    ) / 1e6


def _cost(row: dict[str, Any], discarded: bool = True) -> float | None:
    """What a line cost: its reply, a handed-back triage call, a stop check and, unless
    `discarded` is False, a lite reply the proxy discarded (frontier-only routing never makes
    that call)."""
    parts = [row.get("cost_usd"), row.get("triage_cost_usd"), row.get("stop_check_cost_usd")]
    if discarded:
        parts.append(row.get("discarded_lite_cost_usd"))
    nums = [x for x in parts if isinstance(x, int | float)]
    return sum(nums) if nums else None


def build_rows(
    rows: list[dict[str, Any]],
    skipped: int = 0,
    *,
    frontier_model: str | None = None,
    offline: bool = False,
    prices: dict[str, float] | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    tiers: dict[str, dict[str, Any]] = {}
    reasons: Counter[str] = Counter()
    no_cost = 0
    for row in rows:
        t = tiers.setdefault(
            str(row.get("tier") or "unknown"),
            {"requests": 0, **dict.fromkeys(_FIELDS, 0), "cost_usd": None},
        )
        t["requests"] += 1
        for f in _FIELDS:
            t[f] += _tokens(row, f)
        c = _cost(row)
        if c is None:
            no_cost += 1
        else:
            t["cost_usd"] = (t["cost_usd"] or 0) + c
        reasons.update((str(row.get("reason") or "unknown")).split("; "))
    actual = sum(t["cost_usd"] or 0 for t in tiers.values())
    # Shadow requests label steps; they are not routing cost, so they stay out of the totals.
    shadows = [r["shadow"] for r in rows if isinstance(r.get("shadow"), dict)]
    shadow_usd = sum(c for x in shadows if isinstance(c := x.get("cost_usd"), int | float))

    models = Counter(r.get("model") for r in rows if r.get("tier") == "frontier")
    if not models:  # all-lite log: fall back to the configured frontier model
        models = Counter(r.get("frontier_model") for r in rows if r.get("frontier_model"))
    model = frontier_model or (models.most_common(1)[0][0] if models else None)
    price_error = None
    source = "given" if prices is not None else None
    if prices is None and not offline:
        try:
            if not model:
                raise LookupError("no frontier model: no frontier lines and no --frontier-model")
            if client is None:
                with httpx.Client(timeout=15) as http:
                    prices = fetch_prices(model, http)
            else:
                prices = fetch_prices(model, client)
        except (httpx.HTTPError, LookupError, KeyError, ValueError, AttributeError) as e:
            price_error = str(e) or type(e).__name__
        else:
            source = "OpenRouter"
    estimate = None
    if prices is not None:
        estimate = sum(
            (_cost(r, discarded=False) or 0)
            if r.get("tier") == "frontier"
            else _line_estimate(r, prices)
            for r in rows
        )
    saving = 1 - actual / estimate if estimate else None
    return {
        "headline": _headline(
            tiers,
            actual,
            estimate,
            saving,
            len(rows),
            Counter(r.get("model") for r in rows if r.get("tier") == "lite").most_common(1),
        ),
        "tiers": tiers,
        "actual_usd": actual,
        "estimate_usd": estimate,
        "saving_pct": None if saving is None else saving * 100,
        "no_cost_requests": no_cost,
        "shadow_requests": len(shadows),
        "shadow_usd": shadow_usd,
        "reasons": dict(reasons),
        "skipped_lines": skipped,
        "frontier_model": model,
        "prices_usd_per_million": prices,
        "prices_source": source,
        "price_error": price_error,
    }


def build(
    path: str | Path,
    *,
    frontier_model: str | None = None,
    offline: bool = False,
    prices: dict[str, float] | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    rows, skipped = load(path)
    return build_rows(
        rows,
        skipped,
        frontier_model=frontier_model,
        offline=offline,
        prices=prices,
        client=client,
    )


def _headline(
    tiers: dict[str, dict[str, Any]],
    actual: float,
    estimate: float | None,
    saving: float | None,
    n: int,
    lite_models: list[tuple[Any, int]],
) -> str:
    """One shareable sentence; empty for an empty log."""
    if not n:
        return ""

    def usd(x: float) -> str:  # cents hide short sessions; show 4 decimals below $1
        return f"${x:.2f}" if x >= 1 else f"${x:.4f}"

    lite = tiers.get("lite", {}).get("requests", 0)
    name = lite_models[0][0] if lite_models and lite_models[0][0] else "the lite model"
    tail = f"{round(100 * lite / n)}% of requests on {name}, {n} request{'s' * (n != 1)}."
    if estimate is None or saving is None:
        return f"ThetaRelay: {usd(actual)} spent; all-frontier cost unknown (no prices), {tail}"
    sign = "\u2212" if saving >= 0 else "+"
    return (
        f"ThetaRelay: {usd(actual)} instead of {usd(estimate)} all-frontier "
        f"({sign}{abs(saving) * 100:.0f}%), {tail}"
    )


def _usd(x: float | None) -> str:
    return "n/a" if x is None else f"${x:.4f}"


def format_text(r: dict[str, Any]) -> str:
    out = [r["headline"]] if r["headline"] else []
    out += ["tier      requests     input    cached  cache_wr    output  cost"]
    for name, t in sorted(r["tiers"].items()):
        out.append(
            f"{name:<9}{t['requests']:>9}{t['input_tokens']:>10}{t['cached_tokens']:>10}"
            f"{t['cache_write_tokens']:>10}{t['output_tokens']:>10}  {_usd(t['cost_usd'])}"
        )
    out.append(f"actual cost: {_usd(r['actual_usd'])}")
    est = _usd(r["estimate_usd"])
    if r["price_error"]:
        est += f" ({r['price_error']})"
    out.append(f"frontier-only cost (estimate): {est}")
    pr = r["prices_usd_per_million"]
    model = f"{r['frontier_model']} " if r["frontier_model"] else "frontier "
    line = f"Estimate: lite requests priced at {model}prices with the same token counts"
    if pr:
        inp = pr["input"]
        line += (
            f" (input ${inp:.2f}/M, output ${pr['output']:.2f}/M, "
            f"cache read ${pr.get('cache_read', inp):.2f}/M, "
            f"cache write ${pr.get('cache_write', inp):.2f}/M; source: {r['prices_source']})"
        )
    out.append(line)
    out.append(
        "saving: n/a" if r["saving_pct"] is None else f"saving: {r['saving_pct']:.1f}% (estimate)"
    )
    if r["shadow_requests"]:
        out.append(
            f"shadow requests: {r['shadow_requests']}, {_usd(r['shadow_usd'])}"
            " (labelling; not in the totals above)"
        )
    if r["no_cost_requests"]:
        n = r["no_cost_requests"]
        out.append(f"{n} request{'s' * (n != 1)} had no reported cost (counted as 0)")
    if r["skipped_lines"]:
        n = r["skipped_lines"]
        out.append(f"{n} line{'s' * (n != 1)} skipped (not valid JSON)")
    if r["reasons"]:
        out.append("reasons:")
        out += [f"  {k}: {v}" for k, v in sorted(r["reasons"].items())]
    return "\n".join(out)
