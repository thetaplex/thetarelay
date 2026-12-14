"""Deterministic stratified 20-task selector for princeton-nlp/SWE-bench_Verified."""

from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path
from typing import Any

import httpx

DIFFICULTY_QUOTAS: list[tuple[str, int]] = [
    ("<15 min fix", 6),
    ("15 min - 1 hour", 8),
    ("1-4 hours", 6),
]

PREFERRED_REPOS: tuple[str, ...] = (
    "pytest-dev/pytest",
    "psf/requests",
    "django/django",
    "sympy/sympy",
    "scikit-learn/scikit-learn",
    "sphinx-doc/sphinx",
    "astropy/astropy",
    "pydata/xarray",
    "pylint-dev/pylint",
)

SMOKE_REPOS: tuple[str, ...] = ("psf/requests", "pytest-dev/pytest", "django/django")


def select_stratified(
    rows: list[dict[str, Any]],
    *,
    quotas: list[tuple[str, int]] = DIFFICULTY_QUOTAS,
    seed: int = 0,
) -> list[dict[str, Any]]:
    """Pick a deterministic, repo-balanced stratified sample across SWE-bench difficulty buckets.

    Index 0 is guaranteed to be a fast `<15 min fix` task from `SMOKE_REPOS` when available so
    `--limit 1` runs a quick end-to-end smoke gate.
    """
    rng = random.Random(seed)
    by_diff_repo: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for r in rows:
        diff = str(r.get("difficulty") or "")
        repo = str(r.get("repo") or "")
        if not r.get("instance_id") or not repo:
            continue
        by_diff_repo[diff][repo].append(
            {
                "instance_id": str(r["instance_id"]),
                "repo": repo,
                "base_commit": str(r.get("base_commit") or ""),
                "difficulty": diff,
            }
        )

    for repos_map in by_diff_repo.values():
        for items in repos_map.values():
            items.sort(key=lambda x: x["instance_id"])
            rng.shuffle(items)

    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    repo_counts: dict[str, int] = defaultdict(int)

    for diff, target in quotas:
        repos_map = by_diff_repo.get(diff, {})
        ordered_repos = [r for r in PREFERRED_REPOS if r in repos_map] + sorted(
            r for r in repos_map if r not in PREFERRED_REPOS
        )
        picked_for_diff = 0
        while picked_for_diff < target:
            progressed = False
            # Pick from repos with lowest overall count first for even spread.
            candidates = sorted(
                ordered_repos, key=lambda r: (repo_counts[r], ordered_repos.index(r))
            )
            for repo in candidates:
                bucket = repos_map[repo]
                while bucket and bucket[-1]["instance_id"] in seen:
                    bucket.pop()
                if not bucket:
                    continue
                item = bucket.pop()
                seen.add(item["instance_id"])
                selected.append(item)
                repo_counts[repo] += 1
                picked_for_diff += 1
                progressed = True
                if picked_for_diff >= target:
                    break
            if not progressed:
                break

    # Put a fast `<15 min fix` pure-Python task first for `--limit 1` smoke gate.
    for repo in SMOKE_REPOS:
        for i, item in enumerate(selected):
            if item["difficulty"] == "<15 min fix" and item["repo"] == repo:
                if i != 0:
                    selected.insert(0, selected.pop(i))
                return selected
    return selected


def fetch_verified_metadata() -> list[dict[str, Any]]:
    """Fetch all 500 SWE-bench Verified rows via HuggingFace Datasets Server REST API."""
    rows: list[dict[str, Any]] = []
    base = "https://datasets-server.huggingface.co/rows"
    with httpx.Client(timeout=30.0) as client:
        offset = 0
        while True:
            resp = client.get(
                base,
                params={
                    "dataset": "princeton-nlp/SWE-bench_Verified",
                    "config": "default",
                    "split": "test",
                    "offset": offset,
                    "length": 100,
                },
            )
            resp.raise_for_status()
            batch = resp.json().get("rows") or []
            if not batch:
                break
            for entry in batch:
                r = entry.get("row") or {}
                rows.append(
                    {
                        "instance_id": r.get("instance_id"),
                        "repo": r.get("repo"),
                        "base_commit": r.get("base_commit"),
                        "difficulty": r.get("difficulty"),
                    }
                )
            offset += len(batch)
            if len(batch) < 100:
                break
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate stratified SWE-bench Verified manifest")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parent / "tasks_20.json",
        help="Output JSON manifest path",
    )
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    rows = fetch_verified_metadata()
    tasks = select_stratified(rows, seed=args.seed)
    args.out.write_text(json.dumps(tasks, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(tasks)} tasks to {args.out}")


if __name__ == "__main__":
    main()
