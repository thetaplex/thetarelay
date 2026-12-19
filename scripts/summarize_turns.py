"""Sanitize ThetaRelay turn logs and generate Markdown summary tables.

Usage:
    uv run python scripts/summarize_turns.py turns.jsonl \
        --sanitize-out sanitized_turns.jsonl \
        --markdown-out summary.md
"""

from __future__ import annotations

import argparse
import copy
import json
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

_STEP_SEVERITY: dict[str, int] = {
    "text_only": 0,
    "read": 1,
    "run": 2,
    "write": 3,
    "irreversible": 4,
}
_STEP_ORDER: tuple[str, ...] = ("read", "run", "write", "irreversible", "text_only")
_BUCKETS: tuple[tuple[str, float, float], ...] = (
    ("0.0-0.2", 0.0, 0.2),
    ("0.2-0.4", 0.2, 0.4),
    ("0.4-0.6", 0.4, 0.6),
    ("0.6-0.8", 0.6, 0.8),
    ("0.8-1.0", 0.8, 1.01),
)


def load_rows(paths: list[Path]) -> tuple[list[dict[str, Any]], int]:
    """Load valid JSON object rows from one or more turn-log files."""
    rows: list[dict[str, Any]] = []
    skipped = 0
    for path in paths:
        for raw in path.read_text(encoding="utf-8").splitlines():
            if not raw.strip():
                continue
            try:
                parsed = json.loads(raw)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict):
                rows.append(parsed)
            else:
                skipped += 1
    return rows, skipped


def sanitize_row(row: dict[str, Any]) -> dict[str, Any]:
    """Return a public-safe copy with `triage_hint` and `shadow.*.target` stripped."""
    clean = copy.deepcopy(row)
    if "triage_hint" in clean:
        clean.pop("triage_hint")
        clean["has_triage_hint"] = True
    shadow = clean.get("shadow")
    if isinstance(shadow, dict):
        for side in ("frontier", "lite"):
            calls = shadow.get(side)
            if isinstance(calls, list):
                for call in calls:
                    if isinstance(call, dict) and "target" in call:
                        call["target"] = None
    return clean


def _int(row: dict[str, Any], key: str) -> int:
    val = row.get(key)
    return val if isinstance(val, int) and not isinstance(val, bool) else 0


def _float(row: dict[str, Any], key: str) -> float | None:
    val = row.get(key)
    if isinstance(val, int | float) and not isinstance(val, bool):
        return float(val)
    return None


def _row_cost(row: dict[str, Any]) -> float | None:
    parts = [
        _float(row, "cost_usd"),
        _float(row, "triage_cost_usd"),
        _float(row, "stop_check_cost_usd"),
        _float(row, "discarded_lite_cost_usd"),
    ]
    present = [x for x in parts if x is not None]
    return sum(present) if present else None


def _prompt_tokens(row: dict[str, Any]) -> tuple[int, int]:
    """Return (cached_tokens, total_prompt_tokens) respecting provider token conventions."""
    inp = _int(row, "input_tokens")
    cached = _int(row, "cached_tokens")
    write = _int(row, "cache_write_tokens")
    if row.get("provider") == "anthropic":
        return cached, inp + cached + write
    return cached, max(inp, cached + write)


def _primary_step_group(row: dict[str, Any]) -> str:
    groups = row.get("step_groups")
    if not isinstance(groups, list) or not groups:
        return "text_only"
    valid = [str(g) for g in groups if str(g) in _STEP_SEVERITY]
    if not valid:
        return "text_only"
    return max(valid, key=lambda g: _STEP_SEVERITY[g])


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    idx = (len(ordered) - 1) * pct
    lo = int(idx)
    hi = min(lo + 1, len(ordered) - 1)
    frac = idx - lo
    return ordered[lo] + (ordered[hi] - ordered[lo]) * frac


def _fmt_usd(amount: float | None) -> str:
    if amount is None:
        return "n/a"
    return f"${amount:.4f}" if amount < 1.0 else f"${amount:.2f}"


def _fmt_pct(num: float, den: float) -> str:
    return "n/a" if den <= 0 else f"{100.0 * num / den:.1f}%"


def _fmt_ms(val: float | None) -> str:
    if val is None:
        return "n/a"
    return f"{val:.2f} ms" if val < 10.0 else f"{val:.0f} ms"


def _tier_cache_section(rows: list[dict[str, Any]]) -> list[str]:
    buckets: dict[str, dict[str, Any]] = {}
    for row in rows:
        tier = str(row.get("tier") or "unknown")
        agg = buckets.setdefault(
            tier,
            {
                "requests": 0,
                "input": 0,
                "cached": 0,
                "cache_wr": 0,
                "output": 0,
                "prompt_total": 0,
                "cost": 0.0,
                "has_cost": False,
            },
        )
        agg["requests"] += 1
        agg["input"] += _int(row, "input_tokens")
        agg["cached"] += _int(row, "cached_tokens")
        agg["cache_wr"] += _int(row, "cache_write_tokens")
        agg["output"] += _int(row, "output_tokens")
        _, prompt_total = _prompt_tokens(row)
        agg["prompt_total"] += prompt_total
        cost = _row_cost(row)
        if cost is not None:
            agg["cost"] += cost
            agg["has_cost"] = True

    lines = [
        "## 1. Tier, Token & Prompt Cache Summary",
        "",
        "| Tier | Requests | Input | Cached | Cache Write | Output | Cache Hit | Reported Cost |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    tot_req = tot_in = tot_ca = tot_wr = tot_out = tot_pt = 0
    tot_cost = 0.0
    any_cost = False
    for tier, agg in sorted(buckets.items()):
        tot_req += agg["requests"]
        tot_in += agg["input"]
        tot_ca += agg["cached"]
        tot_wr += agg["cache_wr"]
        tot_out += agg["output"]
        tot_pt += agg["prompt_total"]
        if agg["has_cost"]:
            tot_cost += agg["cost"]
            any_cost = True
        cost_s = _fmt_usd(agg["cost"] if agg["has_cost"] else None)
        lines.append(
            f"| `{tier}` | {agg['requests']} | {agg['input']:,} | {agg['cached']:,} "
            f"| {agg['cache_wr']:,} | {agg['output']:,} "
            f"| {_fmt_pct(agg['cached'], agg['prompt_total'])} | {cost_s} |"
        )
    lines.append(
        f"| **Total** | **{tot_req}** | **{tot_in:,}** | **{tot_ca:,}** "
        f"| **{tot_wr:,}** | **{tot_out:,}** "
        f"| **{_fmt_pct(tot_ca, tot_pt)}** | **{_fmt_usd(tot_cost if any_cost else None)}** |"
    )
    return lines


def _step_group_section(rows: list[dict[str, Any]]) -> list[str]:
    total = len(rows)
    counts: Counter[str] = Counter()
    lite_counts: Counter[str] = Counter()
    costs: dict[str, float] = dict.fromkeys(_STEP_ORDER, 0.0)
    has_cost: dict[str, bool] = dict.fromkeys(_STEP_ORDER, False)

    for row in rows:
        grp = _primary_step_group(row)
        counts[grp] += 1
        if row.get("tier") == "lite":
            lite_counts[grp] += 1
        cost = _row_cost(row)
        if cost is not None:
            costs[grp] += cost
            has_cost[grp] = True

    lines = [
        "## 2. Step-Group Breakdown (Where Your Budget Goes)",
        "",
        "| Highest Step Group | Turns | Share of Turns | Handled by Lite | Reported Cost |",
        "|---|---:|---:|---:|---:|",
    ]
    for grp in _STEP_ORDER:
        n = counts[grp]
        if n == 0:
            continue
        cost_s = _fmt_usd(costs[grp] if has_cost[grp] else None)
        lines.append(
            f"| `{grp}` | {n} | {_fmt_pct(n, total)} | {_fmt_pct(lite_counts[grp], n)} | {cost_s} |"
        )
    return lines


def _latency_section(rows: list[dict[str, Any]]) -> list[str]:
    judge_ms = [v for r in rows if (v := _float(r, "judge_ms")) is not None]
    by_tier: dict[str, list[float]] = {}
    for row in rows:
        ms = _float(row, "upstream_ms")
        if ms is not None:
            by_tier.setdefault(str(row.get("tier") or "unknown"), []).append(ms)

    lines = [
        "## 3. Latency Summary",
        "",
        "| Metric | Samples | Median | P95 |",
        "|---|---:|---:|---:|",
    ]
    if judge_ms:
        lines.append(
            f"| In-process judge (`judge_ms`) | {len(judge_ms)} "
            f"| {_fmt_ms(statistics.median(judge_ms))} "
            f"| {_fmt_ms(_percentile(judge_ms, 0.95))} |"
        )
    for tier, vals in sorted(by_tier.items()):
        lines.append(
            f"| Upstream `{tier}` (`upstream_ms`) | {len(vals)} "
            f"| {_fmt_ms(statistics.median(vals))} "
            f"| {_fmt_ms(_percentile(vals, 0.95))} |"
        )
    return lines


def _guardrails_section(rows: list[dict[str, Any]]) -> list[str]:
    triage_counts: Counter[str] = Counter()
    stop_counts: Counter[str] = Counter()
    reason_tokens: Counter[str] = Counter()
    guarded_turns = 0
    hint_turns = 0
    recent_failure_turns = 0

    for row in rows:
        tv = row.get("triage_verdict")
        if isinstance(tv, str) and tv:
            triage_counts[tv] += 1
        if row.get("triage_hint") or row.get("has_triage_hint"):
            hint_turns += 1
        sv = row.get("stop_verdict")
        if isinstance(sv, str) and sv:
            stop_counts[sv] += 1
        guarded = row.get("guarded_step_groups")
        if isinstance(guarded, list) and guarded:
            guarded_turns += 1
        reason = str(row.get("reason") or "")
        for part in [p.strip() for p in reason.split(";") if p.strip()]:
            if part.startswith("recent_failure"):
                recent_failure_turns += 1
            else:
                reason_tokens[part] += 1

    lines = [
        "## 4. Guardrails, Triage & Escalations",
        "",
        "| Signal | Count |",
        "|---|---:|",
        f"| Triage handed off to lite (`triage_verdict=easy`) | {triage_counts['easy']} |",
        f"| Triage with frontier instruction (`triage_hint`) | {hint_turns} |",
        f"| Triage handled by frontier (`triage_verdict=did_step`) | {triage_counts['did_step']} |",
        f"| Stop-check confirmed done (`stop_verdict=done`) | {stop_counts['done']} |",
        (
            "| Stop-check rescued premature stop (`stop_verdict=continued`) "
            f"| {stop_counts['continued']} |"
        ),
        f"| Lite reply discarded by guard (`guarded_step_groups`) | {guarded_turns} |",
        f"| Guard reason `lite_irreversible` | {reason_tokens['lite_irreversible']} |",
        f"| Guard reason `lite_wrote` | {reason_tokens['lite_wrote']} |",
        f"| Guard reason `lite_malformed` | {reason_tokens['lite_malformed']} |",
        f"| Failure stay-on-frontier (`recent_failure`) | {recent_failure_turns} |",
        f"| Oversized escalation (`too_large_for_lite`) | {reason_tokens['too_large_for_lite']} |",
        f"| Lite upstream failure fallback (`lite_failed`) | {reason_tokens['lite_failed']} |",
    ]
    return lines


def _shadow_section(rows: list[dict[str, Any]]) -> list[str]:
    shadow_rows = [r for r in rows if isinstance(r.get("shadow"), dict)]
    if not shadow_rows:
        return []

    errors: Counter[str] = Counter()
    bucket_stats: dict[str, dict[str, Any]] = {
        label: {"n": 0, "match": 0, "cost": 0.0, "has_cost": False} for label, _, _ in _BUCKETS
    }
    unbucketed_n = 0
    unbucketed_match = 0

    for row in shadow_rows:
        sh = row["shadow"]
        if "error" in sh:
            errors[str(sh["error"])] += 1
            continue
        match = sh.get("match")
        if not isinstance(match, bool):
            continue
        p_easy = _float(row, "p_easy")
        cost = _float(sh, "cost_usd")
        placed = False
        if p_easy is not None:
            for label, lo, hi in _BUCKETS:
                if lo <= p_easy < hi:
                    st = bucket_stats[label]
                    st["n"] += 1
                    st["match"] += int(match)
                    if cost is not None:
                        st["cost"] += cost
                        st["has_cost"] = True
                    placed = True
                    break
        if not placed:
            unbucketed_n += 1
            unbucketed_match += int(match)

    lines = [
        "## 5. Shadow Calibration (Lite vs. Frontier Tool Agreement)",
        "",
        "| `P(easy)` Bucket | Shadow Samples | Matches | Agreement | Shadow Cost |",
        "|---|---:|---:|---:|---:|",
    ]
    for label, _, _ in _BUCKETS:
        st = bucket_stats[label]
        if st["n"] == 0:
            continue
        cost_s = _fmt_usd(st["cost"] if st["has_cost"] else None)
        lines.append(
            f"| `{label}` | {st['n']} | {st['match']} "
            f"| {_fmt_pct(st['match'], st['n'])} | {cost_s} |"
        )
    if unbucketed_n:
        lines.append(
            f"| `no p_easy` | {unbucketed_n} | {unbucketed_match} "
            f"| {_fmt_pct(unbucketed_match, unbucketed_n)} | n/a |"
        )
    if errors:
        err_summary = ", ".join(f"`{k}`: {v}" for k, v in sorted(errors.items()))
        lines.extend(["", f"Shadow errors excluded from calibration: {err_summary}."])
    return lines


def render_markdown(rows: list[dict[str, Any]], *, skipped: int = 0) -> str:
    """Render all summary tables as Markdown."""
    sections: list[list[str]] = [
        [
            "# ThetaRelay Turn-Log Summary",
            "",
            f"Analyzed **{len(rows)}** turns"
            + (f" ({skipped} invalid lines skipped)." if skipped else "."),
        ],
        _tier_cache_section(rows),
        _step_group_section(rows),
        _latency_section(rows),
        _guardrails_section(rows),
    ]
    shadow = _shadow_section(rows)
    if shadow:
        sections.append(shadow)
    return "\n\n".join("\n".join(sec) for sec in sections) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sanitize ThetaRelay turn logs and generate Markdown summary tables."
    )
    parser.add_argument("inputs", nargs="+", type=Path, help="One or more turns.jsonl files")
    parser.add_argument(
        "--sanitize-out",
        type=Path,
        default=None,
        help="Write sanitized JSONL (triage_hint and shadow.*.target stripped) to this path",
    )
    parser.add_argument(
        "--markdown-out",
        type=Path,
        default=None,
        help="Also write the Markdown summary tables to this path",
    )
    args = parser.parse_args()

    rows, skipped = load_rows(args.inputs)
    if args.sanitize_out is not None:
        args.sanitize_out.parent.mkdir(parents=True, exist_ok=True)
        sanitized_lines = [json.dumps(sanitize_row(row), separators=(",", ":")) for row in rows]
        args.sanitize_out.write_text(
            ("\n".join(sanitized_lines) + "\n") if sanitized_lines else "",
            encoding="utf-8",
        )

    markdown = render_markdown(rows, skipped=skipped)
    print(markdown, end="")
    if args.markdown_out is not None:
        args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
        args.markdown_out.write_text(markdown, encoding="utf-8")


if __name__ == "__main__":
    main()
