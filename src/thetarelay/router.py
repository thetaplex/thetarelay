"""Decide whether a coding-agent request goes to the lite (easy) or frontier (hard) tier.

Everything here is derived from the request itself: agents resend the whole conversation on
every request, so the proxy keeps no per-conversation state and survives restarts.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import httpx

from .config import RouterConfig
from .steps import Group, classify, last_program

Tier = Literal["lite", "frontier"]

# Signs that a tool result is a failure. A failure keeps the conversation on the frontier tier.
# Structured signals come first (see _failure); keywords are the fallback.
_FAILURE = re.compile(
    r"\b(FAILED|FAILURES?|Traceback|AssertionError|panicked|Exception|[Ee]rror:|non-zero exit)"
)
# Structured signals match a whole line (stripped of pytest's `=` framing), never part of one.
# Pi: `Command exited with code N` (only when N is not 0); others: `exit code N`, `exit status N`.
_EXIT = re.compile(r"^(?:Command exited with code (\d+)|(?i:exit (?:code|status)):? (\d+))$")
# Test runner summaries: pytest, unittest, Jest, cargo. A pytest line without failures must
# end `in Ns` to count, so a stray `12 passed` cannot mask a keyword failure.
_PYTEST = re.compile(
    r"^(\d+ (passed|failed|errors?|skipped|warnings?|deselected|xfailed|xpassed)[, ]*)+"
    r"( in [\d.]+s\b.*)?$"
)
_SUMMARY = re.compile(r"^FAILED \((failures|errors)=|^Tests:\s+\d|^test result: (ok|FAILED)\.")
_UNITTEST_OK = re.compile(r"^OK( \(.*\))?$")
_UNITTEST_RAN = re.compile(r"^Ran \d+ tests?\b")
_SUMMARY_FAILED = re.compile(r"\b[1-9]\d* (failed|errors?)\b|FAILED")
# Edit-tool errors (Pi, OpenCode). OpenAI-format tool results carry no error flag, and these
# messages have no failure keyword. Matched only on results of write steps, at the line start.
_EDIT_FAILED = re.compile(
    r"^(Could not (find|edit) |Found \d+ (occurrences|matches) |No changes (made|to apply)"
    r"|Unable to (edit|write) |File not found: |Path is a directory"
    r"|patch (verification failed|rejected)|oldString must not be empty)"
)
_SEARCHES = frozenset({"rg", "grep", "egrep", "fgrep"})
_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.DOTALL)


@dataclass
class Event:
    """One step of the conversation, in a form common to both API formats."""

    kind: Literal["user", "assistant", "call", "result"]
    text: str
    # Results only: the line that decided the failure (None: not a failure), and the step group
    # and shell command of the linked call.
    failure: str | None = None
    group: Group | None = None
    command: str | None = None
    # Calls only: the raw argument text. `group` is also set on calls.
    args: str = ""

    @property
    def failed(self) -> bool:
        return self.failure is not None


@dataclass
class Decision:
    tier: Tier
    reason: str
    p_easy: float | None = None
    judge_ms: float | None = None
    # The frontier request carries the triage note: the frontier model may hand the step back.
    triage: bool = False
    # Numeric request-time features of the agent state, for training a router offline.
    features: dict[str, float] = field(default_factory=dict)


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            b.get("text", "") if isinstance(b, dict) else str(b)
            for b in content
            if not isinstance(b, dict) or b.get("type") in (None, "text")
        )
    return ""


def _link(calls: dict[str, tuple[str, Any]], call_id: Any) -> tuple[Group, str | None]:
    """Step group and shell command of the call a result answers; unknown id is irreversible."""
    if not isinstance(call_id, str) or call_id not in calls:
        return "irreversible", None
    name, args = calls[call_id]
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            args = None
    cmd = args.get("command") if isinstance(args, dict) else None
    return classify(name, calls[call_id][1]), cmd if isinstance(cmd, str) else None


def _failure(text: str, is_error: bool, group: Group, command: str | None) -> str | None:
    """The line that decides the step failed, or None. The first signal present decides:
    the error flag, an exit status, a test summary, then keywords (not for read steps)."""
    lines = [s for ln in text.splitlines() if (s := ln.strip(" \t="))]
    # A non-shell read tool reports no exit status: its text is file content.
    shell = not (group == "read" and command is None)
    exits = [(ln, int(m[1] or m[2])) for ln in lines if shell and (m := _EXIT.match(ln))]
    keyword = next((ln for ln in lines if _FAILURE.search(ln)), None)
    # Exit code 1 from a search means "no match", even when the agent sets the error flag.
    search = group == "read" and command is not None and last_program(command) in _SEARCHES
    if search and exits and exits[-1][1] == 1:
        return None
    if is_error:
        return next((ln for ln, code in exits if code), keyword or (lines[0] if lines else ""))
    if exits:
        line, code = exits[-1]
        return None if code == 0 else line
    if group == "write" and (edit := next((ln for ln in lines if _EDIT_FAILED.match(ln)), None)):
        return edit
    if group == "read":
        return None
    ran = [i for i, ln in enumerate(lines) if _UNITTEST_RAN.match(ln)]
    summaries = [
        ln
        for i, ln in enumerate(lines)
        if _SUMMARY.match(ln)
        or ((m := _PYTEST.match(ln)) and (m[3] or _SUMMARY_FAILED.search(ln)))
        or (_UNITTEST_OK.match(ln) and ran and ran[0] < i)
    ]
    if summaries:
        return summaries[-1] if _SUMMARY_FAILED.search(summaries[-1]) else None
    return keyword


def events(body: dict[str, Any], provider: str) -> list[Event]:
    """Flatten the conversation of an Anthropic or OpenAI request into steps."""
    out: list[Event] = []
    calls: dict[str, tuple[str, Any]] = {}
    for msg in body.get("messages") or []:
        if not isinstance(msg, dict):
            continue
        role, content = msg.get("role"), msg.get("content")
        # Claude Code adds hook output and status notes as system messages: not the user's words.
        # OpenAI system messages stay: they are the system prompt the judge was trained with.
        if provider == "anthropic" and role == "system":
            continue
        if provider == "openai":
            if role == "tool":
                text = _text(content)
                group, cmd = _link(calls, msg.get("tool_call_id"))
                out.append(Event("result", text, _failure(text, False, group, cmd), group, cmd))
                continue
            if text := _text(content).strip():
                out.append(Event("assistant" if role == "assistant" else "user", text))
            for tc in msg.get("tool_calls") or []:
                fn = tc.get("function") or {}
                if isinstance(tc.get("id"), str):
                    calls[tc["id"]] = (fn.get("name", ""), fn.get("arguments", ""))
                a = fn.get("arguments", "")
                a = a if isinstance(a, str) else json.dumps(a)
                out.append(
                    Event(
                        "call",
                        f"{fn.get('name', '')} {a}",
                        group=classify(fn.get("name", ""), a),
                        args=a,
                    )
                )
            continue
        if isinstance(content, str):
            out.append(Event("assistant" if role == "assistant" else "user", content))
            continue
        for block in content or []:
            kind = block.get("type") if isinstance(block, dict) else None
            if kind == "text":
                out.append(Event("assistant" if role == "assistant" else "user", block["text"]))
            elif kind == "tool_use":
                args = json.dumps(block.get("input", {}), ensure_ascii=False)
                if isinstance(block.get("id"), str):
                    calls[block["id"]] = (block.get("name", ""), args)
                out.append(
                    Event(
                        "call",
                        f"{block.get('name', '')} {args}",
                        group=classify(block.get("name", ""), args),
                        args=args,
                    )
                )
            elif kind == "tool_result":
                text = _text(block.get("content", ""))
                group, cmd = _link(calls, block.get("tool_use_id"))
                failure = _failure(text, block.get("is_error") is True, group, cmd)
                out.append(Event("result", text, failure, group, cmd))
    # Agent harness reminders are not part of the task.
    for e in out:
        if e.kind == "user":
            e.text = _REMINDER.sub("", e.text).strip()
    return [e for e in out if e.text.strip() or e.kind == "result"]


def requests_since_failure(evs: list[Event]) -> int | None:
    """Number of agent requests made since the last failed tool result (None: no failure).

    Each tool result that follows an assistant step is one agent request.
    """
    count = 0
    for e in reversed(evs):
        if e.kind == "result":
            if e.failed:
                return count
            count += 1
    return None


_PATH_KEYS = ("path", "file_path", "filename")
_KINDS = {"user": 0, "assistant": 1, "call": 2, "result": 3}
_GROUP_NUM = {"read": 0, "run": 1, "write": 2, "irreversible": 3}


def _paths(args: str) -> set[str]:
    try:
        d = json.loads(args)
    except ValueError:
        return set()
    return {v for k in _PATH_KEYS if isinstance(d, dict) and isinstance(v := d.get(k), str)}


def features(evs: list[Event], body: dict[str, Any]) -> dict[str, float]:
    """Numbers only (no paths or text) that describe the agent state, for an offline router."""
    calls = [e for e in evs if e.kind == "call"]
    writes = [e for e in calls if e.group == "write"]
    runs = [e for e in evs if e.kind == "result" and e.group == "run"]
    last_write = max(
        (i for i, e in enumerate(evs) if e.kind == "call" and e.group == "write"), default=-1
    )
    last_run = max(
        (i for i, e in enumerate(evs) if e.kind == "call" and e.group == "run"), default=-1
    )
    ok_run_after = any(
        e.kind == "result" and e.group == "run" and not e.failed for e in evs[last_write + 1 :]
    )
    since_user = next((i for i in range(len(evs) - 1, -1, -1) if evs[i].kind == "user"), -1)
    since = requests_since_failure(evs)
    last = evs[-1] if evs else None
    return {
        "n_events": len(evs),
        **{f"n_{g}": sum(e.group == g for e in calls) for g in ("read", "run", "write")},
        "n_irreversible": sum(e.group == "irreversible" for e in calls),
        "writes_since_run": sum(
            e.group == "write" for e in evs[last_run + 1 :] if e.kind == "call"
        ),
        "runs_since_write": sum(
            e.group == "run" for e in evs[last_write + 1 :] if e.kind == "call"
        ),
        "unverified_edit": float(last_write >= 0 and not ok_run_after),
        "last_run_failed": float(bool(runs) and runs[-1].failed),
        "failed_results": sum(e.failed for e in evs),
        "requests_since_failure": -1 if since is None else since,
        "last_call_group": _GROUP_NUM.get(calls[-1].group or "", -1) if calls else -1,
        "files_written": len(set().union(*(_paths(e.args) for e in writes))),
        "write_chars_total": sum(len(e.args) for e in writes),
        "last_write_chars": len(writes[-1].args) if writes else 0,
        "last_kind": _KINDS[last.kind] if last else -1,
        "last_text_chars": len(last.text) if last else 0,
        "calls_since_user": sum(e.kind == "call" for e in evs[since_user + 1 :]),
        "request_chars": request_chars(body),
    }


def conversation_key(evs: list[Event]) -> str:
    first = next((e.text for e in evs if e.kind == "user"), "")
    return hashlib.sha256(first.encode()).hexdigest()[:12]


def request_chars(body: dict[str, Any]) -> int:
    return len(json.dumps([body.get("system"), body.get("messages"), body.get("tools")]))


# Built-in judge: logistic regression on `features`, scaler folded into the weights.
WEIGHTS: dict[str, Any] = json.loads((Path(__file__).parent / "judge_weights.json").read_text())


def logistic_p_easy(feats: dict[str, float]) -> float:
    """P(the frontier model would call this step easy); a missing feature counts as 0."""
    pairs = zip(WEIGHTS["features"], WEIGHTS["weights"], strict=True)
    z = WEIGHTS["bias"] + sum(w * feats.get(n, 0.0) for n, w in pairs)
    return 1.0 / (1.0 + math.exp(-z)) if z > -700 else 0.0


def _judge(feats: dict[str, float]) -> tuple[float, float]:
    started = time.perf_counter()
    p = logistic_p_easy(feats)
    return p, (time.perf_counter() - started) * 1000.0


async def decide(
    cfg: RouterConfig, client: httpx.AsyncClient, body: dict[str, Any], provider: str
) -> Decision:
    d = await _decide(cfg, client, body, provider)
    # Shadow routing: record the judge's answer on paths that skip it; tier and reason stay.
    # Without a turn log nobody sees the answer, so the agent must not wait for it.
    if cfg.shadow_share > 0 and cfg.turn_log_path and d.judge_ms is None:
        d.p_easy, d.judge_ms = _judge(d.features)
    return d


async def _decide(
    cfg: RouterConfig, client: httpx.AsyncClient, body: dict[str, Any], provider: str
) -> Decision:
    evs = events(body, provider)
    feats = features(evs, body)
    if cfg.route_mode in ("lite", "frontier"):
        return Decision(cfg.route_mode, f"forced_{cfg.route_mode}", features=feats)  # type: ignore[arg-type]
    if request_chars(body) > cfg.lite_max_request_chars:
        return Decision("frontier", "too_large_for_lite", features=feats)
    since = requests_since_failure(evs)
    if since is not None and since < cfg.stay_requests:
        return Decision("frontier", f"recent_failure ({since} requests ago)", features=feats)
    # The router note would join the user's own message, and on Bedrock the next request then
    # misses the cache written here; so a user turn goes to the frontier tier without a note.
    user_turn = bool(evs) and evs[-1].kind == "user"
    if cfg.route_mode == "triage":
        if user_turn:
            return Decision("frontier", "user_turn", features=feats)
        return Decision("frontier", "triage", features=feats, triage=True)
    if cfg.route_mode == "random":
        coin: Tier = "lite" if random.random() < cfg.random_lite_share else "frontier"  # noqa: S311
        return Decision(coin, "random", features=feats)
    p_easy, ms = _judge(feats)
    tier: Tier = "lite" if p_easy > cfg.easy_threshold else "frontier"
    # Hybrid: a confident judge sends the step to the lite tier; otherwise the frontier triages.
    triage = tier == "frontier" and cfg.route_mode == "hybrid" and not user_turn
    return Decision(
        tier,
        "judge; triage" if triage else "judge",
        features=feats,
        p_easy=p_easy,
        judge_ms=ms,
        triage=triage,
    )
