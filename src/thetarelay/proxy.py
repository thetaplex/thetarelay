"""FastAPI routing proxy: each request goes to the lite or the frontier tier, unchanged."""

from __future__ import annotations

import asyncio
import contextlib
import copy
import hashlib
import json
import logging
import os
import random
import re
import sys
import threading
import time
from collections import Counter
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

import httpx
from fastapi import FastAPI, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse

from . import __version__, dashboard, report
from .bedrock import is_bedrock_url, send_bedrock
from .config import ANTHROPIC_VERSION, RouterConfig, is_anthropic_url
from .router import Decision, conversation_key, decide, events, request_chars
from .steps import SEVERITY, Group, classify, signals_tool_call, tool_calls

logger = logging.getLogger("thetarelay.proxy")

_DROP_REQUEST_HEADERS = frozenset(
    {"host", "content-length", "transfer-encoding", "connection", "keep-alive", "accept-encoding"}
)
_DROP_RESPONSE_HEADERS = frozenset(
    {"content-length", "transfer-encoding", "content-encoding", "connection"}
)
_CREDENTIAL_HEADERS = frozenset({"authorization", "x-api-key"})
_PATHS = {"anthropic": "/v1/messages", "openai": "/v1/chat/completions"}
_DASHBOARD_PATH = Path(__file__).with_name("dashboard.html")
_DASHBOARD_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
_PRICE_FAIL_TTL = 600.0


TRIAGE_NOTE = (
    "[Router note] Before acting, decide who takes your next step. A smaller, cheaper model "
    "({model}) is available. If it can do the next step correctly (for example running a command "
    "whose result you will review, a simple read or search, an edit you have already worked out, "
    "or the final summary), reply with only <EASY>the instruction for it</EASY>: one or two "
    "sentences naming the tool to call and its exact arguments, or the content of the final "
    "reply. It takes that step and you review the result on your next turn. Otherwise take the "
    "step yourself."
)
LITE_HINT_NOTE = (
    "[Router note] The model that leads this task chose you for the next step. "
    "Do exactly this, using your tools: "
)
STOP_NOTE = (
    "[Router note] A smaller, cheaper model ({model}) took the next step and replied without "
    "a tool call, which ends your turn and hands control back to the user. If the task is "
    "complete and only that final reply was left, reply with exactly <EASY/> and nothing "
    "else, and its reply is sent instead. Otherwise ignore this note and continue as you "
    "normally would."
)
_EASY_PREFIXES = ("<EASY/>", "<EASY>")
_EASY_HINT_RE = re.compile(r"<EASY>(.*?)</EASY>", re.DOTALL)
_EASY_HINT_MAX_CHARS = 2000


def _with_triage_note(
    cfg: RouterConfig, body: dict[str, Any], provider: str, note: str
) -> list[Any]:
    """The messages plus the router note (triage or stop check) at the end.

    The note changes on every request, so the cache entry must end before it: a top-level
    marker would land on the note and the next request could not reuse it. Without client
    markers, the last real message gets one (a plain string becomes one text block). OpenAI
    models need it too: without it, GPT-6.1 Terra reused only the system prompt.
    """
    msgs = list(body.get("messages") or [])
    tail: list[Any] = []
    if provider == "anthropic":
        # Anthropic requires a system message to precede an assistant message or end the array.
        while msgs and isinstance(msgs[-1], dict) and msgs[-1].get("role") == "system":
            tail.append(msgs.pop())
        tail.reverse()
    note = note.replace("{model}", cfg.lite_model)
    if not msgs:
        return [{"role": "user", "content": note}, *tail]
    last = msgs[-1]
    blocks = (
        [{"type": "text", "text": last["content"]}]
        if isinstance(last.get("content"), str)
        else list(last.get("content") or [])
    )
    if blocks and b"cache_control" not in json.dumps(body).encode():
        blocks[-1] = {**blocks[-1], "cache_control": {"type": "ephemeral"}}
        msgs[-1] = last = {**last, "content": blocks}
    if provider == "anthropic" and last.get("role") == "user":
        # Anthropic wants alternating roles: the note is one more block of the last user turn.
        msgs[-1] = {**last, "content": [*blocks, {"type": "text", "text": note}]}
    else:
        msgs.append({"role": "user", "content": note})
    return msgs + tail


def _mark_cache(body: dict[str, Any], out: dict[str, Any]) -> None:
    """Add a top-level cache marker if the client set none.

    Anthropic models cache only with a `cache_control` marker, and the client cannot add one:
    it does not know which model the proxy picks. The top-level marker puts the breakpoint at
    the end of the prompt and leaves messages and system prompt untouched. OpenAI models and
    Ollama accept it too. Client markers win: adding one could exceed Anthropic's 4 breakpoints.
    """
    if b"cache_control" not in json.dumps(body).encode():
        out["cache_control"] = {"type": "ephemeral"}


def _auth(hdrs: dict[str, str], base_url: str, key: str) -> None:
    """Set a tier's own key; the Anthropic API takes `x-api-key` and needs `anthropic-version`."""
    if is_anthropic_url(base_url):
        if key:
            hdrs["x-api-key"] = key
        if not any(k.lower() == "anthropic-version" for k in hdrs):
            hdrs["anthropic-version"] = ANTHROPIC_VERSION
    elif key:
        hdrs["authorization"] = f"Bearer {key}"


def _outbound(
    cfg: RouterConfig,
    body: dict[str, Any],
    headers: dict[str, str],
    tier: str,
    provider: str,
    note: str | None = None,
) -> tuple[str, dict[str, Any], dict[str, str]]:
    """Build the upstream URL, body and headers for the chosen tier.

    Frontier requests change only in `model`, so the frontier provider sees the same prefix on
    every request and its prompt cache keeps working. Lite requests also turn thinking off, so
    the lite model answers quickly; that change never reaches the frontier provider.
    """
    out = copy.copy(body)
    hdrs = {k: v for k, v in headers.items() if k.lower() not in _DROP_REQUEST_HEADERS}
    if tier == "lite":
        out["model"] = cfg.lite_model
        bedrock = is_bedrock_url(cfg.lite_base_url)
        if note:
            out["messages"] = _with_triage_note(cfg, body, provider, note)
        # The client's credentials never go to the lite tier; it gets its own key, if any.
        hdrs = {
            k: v
            for k, v in hdrs.items()
            if k.lower() not in _CREDENTIAL_HEADERS
            and not (bedrock and k.lower().startswith("anthropic-"))
        }
        if not bedrock:
            if cfg.lite_disable_thinking:
                if provider == "anthropic":
                    out["thinking"] = {"type": "disabled"}
                else:
                    out["reasoning_effort"] = "none"
            _auth(hdrs, cfg.lite_base_url, cfg.lite_api_key)
            if not note:
                _mark_cache(body, out)
        return cfg.lite_base_url + _PATHS[provider], out, hdrs
    out["model"] = cfg.frontier_model
    bedrock = is_bedrock_url(cfg.frontier_base_url)
    if note:
        out["messages"] = _with_triage_note(cfg, body, provider, note)
    elif not bedrock:
        _mark_cache(body, out)
    if bedrock:
        hdrs = {
            k: v
            for k, v in hdrs.items()
            if k.lower() not in _CREDENTIAL_HEADERS and not k.lower().startswith("anthropic-")
        }
    else:
        if cfg.frontier_api_key:
            hdrs = {k: v for k, v in hdrs.items() if k.lower() not in _CREDENTIAL_HEADERS}
        _auth(hdrs, cfg.frontier_base_url, cfg.frontier_api_key)
    return cfg.frontier_base_url + _PATHS[provider], out, hdrs


def _guard(cfg: RouterConfig, body: dict[str, Any], raw: bytes) -> tuple[str | None, list[Group]]:
    """Guard reason for a buffered lite reply (None: keep it) and the groups of its tool calls."""
    if cfg.lite_guard == "off":
        return None, []
    try:
        calls = tool_calls(raw)
        groups = [classify(name, args) for name, args in calls]
        if not calls and signals_tool_call(raw):
            return "lite_malformed", ["irreversible"]
        required: dict[str, list[str]] = {}
        for tool in body.get("tools") or []:
            # OpenAI nests the tool under `function`; Anthropic does not.
            spec = tool.get("function", tool)
            schema = spec.get("parameters" if "function" in tool else "input_schema") or {}
            if "name" in spec:  # e.g. OpenAI custom tools have no top-level name
                required[spec["name"]] = schema.get("required") or []
        for name, args in calls:
            parsed = json.loads(args) if name in required else None
            if not isinstance(parsed, dict) or any(k not in parsed for k in required[name]):
                return "lite_malformed", groups
        if "irreversible" in groups:
            return "lite_irreversible", groups
        if cfg.lite_guard == "writes" and "write" in groups:
            return "lite_wrote", groups
        return None, groups
    except Exception:  # an odd reply or request: fail closed
        return "lite_malformed", ["irreversible"]


def _usage(provider: str, data: dict[str, Any]) -> dict[str, Any]:
    u = data.get("usage")
    u = u if isinstance(u, dict) else {}
    if provider == "anthropic":
        return {
            "input_tokens": u.get("input_tokens"),
            "cached_tokens": u.get("cache_read_input_tokens"),
            "cache_write_tokens": u.get("cache_creation_input_tokens"),
            "output_tokens": u.get("output_tokens"),
            "cost_usd": u.get("cost"),
        }
    details = u.get("prompt_tokens_details")
    details = details if isinstance(details, dict) else {}
    return {
        "input_tokens": u.get("prompt_tokens"),
        "cached_tokens": details.get("cached_tokens"),
        "cache_write_tokens": details.get("cache_write_tokens"),
        "output_tokens": u.get("completion_tokens"),
        "cost_usd": u.get("cost"),
    }


def _step_groups(status: int, raw: bytes) -> list[str]:
    """Step groups of the tool calls in a reply; `irreversible` if a call cannot be read."""
    if status != 200:
        return []
    try:
        calls = tool_calls(raw)
        if calls:
            return [classify(name, args) for name, args in calls]
        return ["irreversible"] if signals_tool_call(raw) else []
    except Exception:  # a reply we cannot read must not break the proxy
        return ["irreversible"]


def _cut_step_groups(seen: bytes) -> list[str]:
    """Step groups of a stream cut short; a started but unreadable tool call is irreversible."""
    groups = _step_groups(200, seen)
    started = b'"tool_use"' in seen or b'"tool_calls"' in seen
    return groups or (["irreversible"] if started else [])


def _reply_usage(provider: str, raw: bytes) -> dict[str, Any]:
    """Usage of a whole buffered reply, streamed (SSE) or not."""
    try:
        data = json.loads(raw)
    except ValueError:
        stream = StreamUsage()
        stream.feed(raw + b"\n")
        data = {"usage": stream.usage}
    return _usage(provider, data if isinstance(data, dict) else {})


def _shadow_calls(raw: bytes) -> list[dict[str, Any]]:
    """Tool calls of a reply with only the target as text; the arguments become a hash."""
    out = []
    for name, args in tool_calls(raw):
        parsed = json.loads(args)
        target = next(
            (parsed[k] for k in ("path", "file_path", "command") if parsed.get(k) is not None),
            None,
        )
        canonical = json.dumps(parsed, sort_keys=True, separators=(",", ":"))
        out.append(
            {
                "name": name,
                "group": classify(name, parsed),
                "target": None if target is None else str(target)[:200],
                "args_sha256": hashlib.sha256(canonical.encode()).hexdigest(),
            }
        )
    return out


def _shadow(provider: str, frontier_raw: bytes, status: int, lite_raw: bytes) -> dict[str, Any]:
    """The `shadow` object of a turn-log line: both replies' calls, whether they agree, and
    what the shadow cost."""
    if status != 200:
        return {"error": f"http_{status}"}
    cost = {"cost_usd": _reply_usage(provider, lite_raw)["cost_usd"]}
    try:
        f, lite = _shadow_calls(frontier_raw), _shadow_calls(lite_raw)
        same = len(f) == len(lite) and all(
            (a["name"], a["target"]) == (b["name"], b["target"])
            for a, b in zip(f, lite, strict=False)
        )
        return {"frontier": f, "lite": lite, "match": same, **cost}
    except Exception:  # a reply we cannot read must not lose the line
        return {"error": "parse", **cost}


def _text_verdict(text: str) -> bool | None:
    """True: the reply starts with <EASY/> or <EASY>. False: it does not. None: too short."""
    t = text.lstrip()
    if t.startswith(_EASY_PREFIXES):
        return True
    return None if any(tag.startswith(t) for tag in _EASY_PREFIXES) else False


def _easy_hint(text: str) -> str:
    """Return the stripped instruction inside <EASY>...</EASY>, capped at 2000 chars, or ''."""
    match = _EASY_HINT_RE.search(text)
    return match.group(1).strip()[:_EASY_HINT_MAX_CHARS] if match else ""


def _reply_text(provider: str, data: dict[str, Any]) -> str:
    """Text of the first text block (Anthropic) or message content (OpenAI)."""
    if provider == "openai":
        msg = ((data.get("choices") or [{}])[0] or {}).get("message") or {}
        content = msg.get("content")
        return content if isinstance(content, str) else ""
    for block in data.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            text = block.get("text")
            return text if isinstance(text, str) else ""
    return ""


def _reply_is_easy(provider: str, data: dict[str, Any]) -> bool:
    if provider == "openai":
        msg = ((data.get("choices") or [{}])[0] or {}).get("message") or {}
        return not msg.get("tool_calls") and bool(_text_verdict(msg.get("content") or ""))
    blocks = [b for b in data.get("content") or [] if b.get("type") in ("text", "tool_use")]
    return bool(blocks) and blocks[0]["type"] == "text" and bool(_text_verdict(blocks[0]["text"]))


class TriageSniffer:
    """Reads a frontier SSE stream to see if the reply is easy, and collects the easy text.

    Reasoning and thinking deltas do not count; the first text or tool call decides.
    """

    def __init__(self, provider: str) -> None:
        self.provider = provider
        self.text = ""
        self.verdict: bool | None = None
        self._partial = b""

    def feed(self, chunk: bytes) -> None:
        lines = (self._partial + chunk).split(b"\n")
        self._partial = lines.pop()
        for line in lines:
            if self.verdict is False:
                return
            if not line.startswith(b"data:"):
                continue
            try:
                obj = json.loads(line[5:])
            except ValueError:
                continue
            if isinstance(obj, dict):
                self._event(obj)

    def _event(self, obj: dict[str, Any]) -> None:
        if self.provider == "openai":
            choice = (obj.get("choices") or [{}])[0] or {}
            delta = choice.get("delta") or {}
            if delta.get("tool_calls") and self.verdict is None:
                self.verdict = False
                return
            self.text += delta.get("content") or ""
            done = bool(choice.get("finish_reason"))
        else:
            kind = obj.get("type")
            if (
                kind == "content_block_start"
                and obj["content_block"].get("type") == "tool_use"
                and self.verdict is None
            ):
                self.verdict = False
                return
            delta = obj.get("delta") or {}
            if kind == "content_block_delta" and delta.get("type") == "text_delta":
                self.text += delta.get("text", "")
            done = kind in ("message_delta", "message_stop")
        if self.verdict is None:
            verdict = _text_verdict(self.text) if self.text else None
            self.verdict = verdict if verdict is not None or not done else False

    def finish(self) -> None:
        if self.verdict is None:
            self.verdict = bool(_text_verdict(self.text))


class _Replay(httpx.AsyncByteStream):
    """The bytes already read, then the rest of the upstream stream."""

    def __init__(self, head: list[bytes], rest: AsyncIterator[bytes], upstream: httpx.Response):
        self.head, self.rest, self.upstream = head, rest, upstream

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self.head:
            yield chunk
        async for chunk in self.rest:
            yield chunk

    async def aclose(self) -> None:
        await self.upstream.aclose()


def _replay_headers(headers: httpx.Headers) -> dict[str, str]:
    # Replayed bytes are already decoded by httpx; keeping these makes httpx decode them again.
    return {
        k: v for k, v in headers.items() if k.lower() not in {"content-encoding", "content-length"}
    }


async def _triage(
    upstream: httpx.Response, provider: str, stream: bool
) -> tuple[bool, httpx.Response, dict[str, Any], str]:
    """Whether the frontier reply is easy, its replay if not, usage, and any <EASY> hint.

    An easy reply is read to the end, for its usage and hint (it is only a few tokens).
    """
    if upstream.status_code != 200:
        return False, upstream, {}, ""
    if not stream:
        raw = await upstream.aread()
        await upstream.aclose()
        try:
            data = json.loads(raw)
        except ValueError:
            data = {}
        if isinstance(data, dict) and _reply_is_easy(provider, data):
            hint = _easy_hint(_reply_text(provider, data))
            return True, upstream, _usage(provider, data), hint
        replay = httpx.Response(
            200, headers=_replay_headers(upstream.headers), stream=httpx.ByteStream(raw)
        )
        return False, replay, {}, ""
    sniffer, usage, head = TriageSniffer(provider), StreamUsage(), []
    chunks = upstream.aiter_bytes()
    async for chunk in chunks:
        head.append(chunk)
        sniffer.feed(chunk)
        usage.feed(chunk)
        if sniffer.verdict is False:
            stream_ = _Replay(head, chunks, upstream)
            replay = httpx.Response(200, headers=_replay_headers(upstream.headers), stream=stream_)
            return False, replay, {}, ""
    await upstream.aclose()
    sniffer.finish()
    if sniffer.verdict:
        hint = _easy_hint(sniffer.text)
        return True, upstream, _usage(provider, {"usage": usage.usage}), hint
    done = httpx.Response(
        200, headers=_replay_headers(upstream.headers), stream=httpx.ByteStream(b"".join(head))
    )
    return False, done, {}, ""


class StreamUsage:
    """Collect the `usage` objects of an SSE stream as the bytes pass through.

    OpenAI sends usage in the last chunk; Anthropic sends it in `message_start` (input) and
    `message_delta` (output). Later non-null values win.
    """

    def __init__(self) -> None:
        self.usage: dict[str, Any] = {}
        self._partial = b""

    def feed(self, chunk: bytes) -> None:
        lines = (self._partial + chunk).split(b"\n")
        self._partial = lines.pop()
        for line in lines:
            if not line.startswith(b"data:") or b'"usage"' not in line:
                continue
            try:
                obj = json.loads(line[5:])
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue
            message = obj.get("message")
            u = obj.get("usage") or (message.get("usage") if isinstance(message, dict) else None)
            if isinstance(u, dict):
                self.usage.update({k: v for k, v in u.items() if v is not None})


def _redact_turn_record(record: dict[str, Any]) -> dict[str, Any]:
    """Return a copy without model-written triage hints or shadow call targets."""
    out = {k: v for k, v in record.items() if k != "triage_hint"}
    shadow = out.get("shadow")
    if isinstance(shadow, dict):
        sh = dict(shadow)
        for key in ("frontier", "lite"):
            calls = sh.get(key)
            if isinstance(calls, list):
                sh[key] = [{**c, "target": None} if isinstance(c, dict) else c for c in calls]
        out["shadow"] = sh
    return out


class TurnRecorder:
    """Writes the turn log, the debug line and the per-tier counters."""

    def __init__(self, cfg: RouterConfig) -> None:
        self.cfg = cfg
        self.counts: Counter[str] = Counter()
        self._warned = False

    def record(self, record: dict[str, Any]) -> None:
        self.counts[f"{record['tier']}_requests"] += 1
        if record.get("status", 200) >= 400:
            self.counts[f"{record['tier']}_errors"] += 1
        if self.cfg.debug:
            p = record["p_easy"]
            judge = f"P(easy)={p:.2f}" if p is not None else "no judge"
            print(
                f"[thetarelay] conv {record['conversation']} msg {record['messages']}  "
                f"{judge}  {record['reason']} → {record['tier']} ({record['model']})  "
                f"status {record['status']}  {record['upstream_ms']:.0f} ms",
                file=sys.stderr,
            )
        if not self.cfg.turn_log_path:
            return
        to_write = record if self.cfg.turn_log_text else _redact_turn_record(record)
        path = Path(self.cfg.turn_log_path)
        try:
            if self.cfg.turn_log_max_bytes > 0:
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                # ponytail: two proxies rotating at the same moment can drop the older file;
                # add a lock if that matters.
                if path.exists() and path.stat().st_size > self.cfg.turn_log_max_bytes:
                    path.replace(Path(f"{path}.1"))
            # ponytail: blocking append per request; fine for one developer, queue it if hot.
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(to_write, ensure_ascii=False) + "\n")
        except OSError as exc:
            if not self._warned:
                self._warned = True
                logger.warning("Could not write turn log: %s", exc)


def create_app(config: RouterConfig | None = None) -> FastAPI:
    """Create the ThetaRelay routing proxy application."""
    cfg = config or RouterConfig.from_env()
    recorder = TurnRecorder(cfg)
    # Shadow requests and the deferred turn-log lines waiting for them; cancelled at shutdown.
    shadow_tasks: set[asyncio.Task[Any]] = set()

    def track(task: asyncio.Task[Any]) -> asyncio.Task[Any]:
        shadow_tasks.add(task)
        task.add_done_callback(shadow_tasks.discard)
        return task

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(300.0, connect=10.0),
            limits=httpx.Limits(max_connections=200, max_keepalive_connections=50),
        )
        try:
            yield
        finally:
            # Cancel the shadow requests; the lines waiting for them then record "shutdown".
            for task in list(shadow_tasks):
                if task.get_name() == "shadow":
                    task.cancel()
            await asyncio.gather(*list(shadow_tasks), return_exceptions=True)
            await app.state.http_client.aclose()

    app = FastAPI(title="ThetaRelay", version=__version__, lifespan=lifespan)
    app.state.config = cfg
    app.state.recorder = recorder
    app.state.shadow_tasks = shadow_tasks
    app.state.headroom_middleware_active = False
    app.state.price_client = None
    price_lock = threading.Lock()
    price_ok: dict[str, dict[str, float]] = {}
    price_fail: dict[str, tuple[float, str]] = {}

    def lookup_prices(model: str) -> tuple[dict[str, float] | None, str | None]:
        with price_lock:
            if model in price_ok:
                return price_ok[model], None
            if model in price_fail:
                failed_at, reason = price_fail[model]
                if time.monotonic() - failed_at < _PRICE_FAIL_TTL:
                    return None, reason
        try:
            client: httpx.Client | None = app.state.price_client
            if client is not None:
                fetched = report.fetch_prices(model, client)
            else:
                with httpx.Client(timeout=5.0) as http:
                    fetched = report.fetch_prices(model, http)
        except (httpx.HTTPError, LookupError, KeyError, ValueError, AttributeError) as exc:
            reason = str(exc) or type(exc).__name__
            with price_lock:
                price_fail[model] = (time.monotonic(), reason)
            return None, reason
        with price_lock:
            price_ok[model] = fetched
            price_fail.pop(model, None)
        return fetched, None

    if cfg.host not in ("127.0.0.1", "localhost", "::1") and (
        cfg.frontier_api_key or cfg.lite_api_key
    ):
        logger.warning(
            "Binding to %s with a configured API key exposes upstream credentials to the network.",
            cfg.host,
        )
    if (
        not cfg.lite_api_key
        and not is_bedrock_url(cfg.lite_base_url)
        and not cfg.lite_base_url.startswith(
            ("http://127.0.0.1", "http://localhost", "http://[::1]")
        )
    ):
        # The client's key never goes to the lite tier, so a hosted lite model needs its own.
        logger.warning(
            "The lite tier %s is hosted, but THETARELAY_LITE_API_KEY is empty: lite requests "
            "will fail and fall back to the frontier tier.",
            cfg.lite_base_url,
        )
    if cfg.enable_headroom_middleware:
        try:
            from headroom.integrations.asgi import CompressionMiddleware

            app.add_middleware(CompressionMiddleware)
            app.state.headroom_middleware_active = True
        except ImportError:
            logger.info("headroom-ai not installed; running without compression.")

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"service": "thetarelay", "status": "healthy"}

    @app.get("/stats")
    @app.get("/thetarelay/stats")
    async def stats() -> dict[str, Any]:
        return {
            "service": "thetarelay",
            "headroom_middleware_active": app.state.headroom_middleware_active,
            "config": {
                "lite_model": cfg.lite_model,
                "frontier_model": cfg.frontier_model,
                "easy_threshold": cfg.easy_threshold,
                "stay_requests": cfg.stay_requests,
            },
            "counts": dict(recorder.counts),
        }

    @app.get("/dashboard")
    def dashboard_page() -> HTMLResponse:
        return HTMLResponse(
            content=_DASHBOARD_PATH.read_text(encoding="utf-8"),
            headers={
                "Cache-Control": "no-store",
                "Content-Security-Policy": _DASHBOARD_CSP,
            },
        )

    @app.get("/dashboard/data")
    def dashboard_data(
        range_: Annotated[Literal["24h", "7d", "30d", "all"], Query(alias="range")] = "7d",
    ) -> JSONResponse:
        now = datetime.now(UTC)
        dash_cfg = {
            "lite_model": cfg.lite_model,
            "frontier_model": cfg.frontier_model,
            "route_mode": cfg.route_mode,
        }
        if not cfg.turn_log_path:
            data = dashboard.summarise(
                [],
                0,
                range_=range_,
                now=now,
                threshold=cfg.easy_threshold,
                prices=None,
                price_error=None,
                log="off",
                config=dash_cfg,
                live_counts=dict(recorder.counts),
            )
            return JSONResponse(content=data, headers={"Cache-Control": "no-store"})

        try:
            loader = report.load_rotated if cfg.turn_log_max_bytes > 0 else report.load
            rows, skipped = loader(cfg.turn_log_path)
        except FileNotFoundError:
            rows, skipped = [], 0

        model = dashboard.price_model(
            rows,
            range_=range_,
            now=now,
            default_model=cfg.frontier_model,
        )
        prices: dict[str, float] | None = None
        price_error: str | None = None
        if model is not None:
            prices, price_error = lookup_prices(model)

        data = dashboard.summarise(
            rows,
            skipped,
            range_=range_,
            now=now,
            threshold=cfg.easy_threshold,
            prices=prices,
            price_error=price_error,
            log="on",
            config=dash_cfg,
            live_counts=dict(recorder.counts),
        )
        return JSONResponse(content=data, headers={"Cache-Control": "no-store"})

    async def route(request: Request, provider: str) -> Response:
        client: httpx.AsyncClient = request.app.state.http_client
        body = await request.json()
        decision: Decision = await decide(cfg, client, body, provider)
        in_headers = dict(request.headers.items())
        url, out_body, hdrs = _outbound(cfg, body, in_headers, decision.tier, provider)
        evs = events(body, provider)
        record: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "provider": provider,
            "conversation": conversation_key(evs),
            "messages": len(body.get("messages") or []),
            "stream": bool(body.get("stream")),
            "client_model": body.get("model"),
            "frontier_model": cfg.frontier_model,
            "tier": decision.tier,
            "model": out_body["model"],
            "reason": decision.reason,
            "p_easy": decision.p_easy,
            "threshold": cfg.easy_threshold,
            "judge_ms": decision.judge_ms,
            "features": decision.features,
            "cached_tokens": None,
            "cache_write_tokens": None,
        }
        route_headers = {
            "x-thetarelay-tier": decision.tier,
            "x-thetarelay-model": out_body["model"],
            "x-thetarelay-reason": decision.reason,
        }
        if decision.p_easy is not None:
            route_headers["x-thetarelay-p-easy"] = f"{decision.p_easy:.3f}"
        query = f"?{request.url.query}" if request.url.query else ""
        started = time.perf_counter()

        async def send(
            tier: str,
            url: str,
            out_body: dict[str, Any],
            hdrs: dict[str, str],
            *,
            triage: bool = False,
        ) -> httpx.Response:
            base_url = cfg.lite_base_url if tier == "lite" else cfg.frontier_base_url
            timeout = (
                httpx.Timeout(cfg.lite_timeout_seconds, connect=5.0) if tier == "lite" else None
            )
            if is_bedrock_url(base_url):
                return await send_bedrock(
                    client,
                    base_url=base_url,
                    model=cfg.lite_model if tier == "lite" else cfg.frontier_model,
                    orig_body=body,
                    out_body=out_body,
                    in_headers=in_headers,
                    provider=provider,
                    stream=record["stream"],
                    api_key=cfg.lite_api_key if tier == "lite" else cfg.frontier_api_key,
                    disable_thinking=tier == "lite" and cfg.lite_disable_thinking,
                    triage=triage,
                    timeout=timeout,
                )
            req = client.build_request(
                "POST",
                url + query,
                content=json.dumps(out_body).encode(),
                headers=hdrs,
                # A silent lite model falls back quickly; the frontier keeps the client default.
                timeout=timeout,
            )
            return await client.send(req, stream=record["stream"])

        async def lite_shadow() -> tuple[int, bytes]:
            # The lite tier's answer to the same step, never shown to the agent.
            # Same request as the lite tier gets; `post` buffers a streamed reply whole.
            url, out, hdrs = _outbound(cfg, body, in_headers, "lite", provider)
            async with asyncio.timeout(cfg.lite_timeout_seconds):
                if is_bedrock_url(cfg.lite_base_url):
                    resp = await send_bedrock(
                        client,
                        base_url=cfg.lite_base_url,
                        model=cfg.lite_model,
                        orig_body=body,
                        out_body=out,
                        in_headers=in_headers,
                        provider=provider,
                        stream=False,
                        api_key=cfg.lite_api_key,
                        disable_thinking=cfg.lite_disable_thinking,
                        triage=False,
                        timeout=None,
                    )
                    raw = await resp.aread()
                    await resp.aclose()
                    return resp.status_code, raw
                resp = await client.post(
                    url + query, content=json.dumps(out).encode(), headers=hdrs
                )
            return resp.status_code, resp.content

        shadow: asyncio.Task[tuple[int, bytes]] | None = None
        if (
            decision.tier == "frontier"
            and not decision.triage
            and cfg.shadow_share > 0
            and cfg.turn_log_path  # a shadow exists only to be logged
            and request_chars(body) <= cfg.lite_max_request_chars  # too big for the lite tier
            and random.random() < cfg.shadow_share  # noqa: S311
        ):
            shadow = track(asyncio.create_task(lite_shadow(), name="shadow"))

        async def record_after_shadow(task: asyncio.Task[tuple[int, bytes]], raw: bytes) -> None:
            try:
                record["shadow"] = _shadow(provider, raw, *await task)
            except asyncio.CancelledError:
                record["shadow"] = {"error": "shutdown"}
                recorder.record(record)
                raise
            except Exception as exc:
                timed_out = isinstance(exc, TimeoutError | httpx.TimeoutException)
                record["shadow"] = {"error": "timeout" if timed_out else type(exc).__name__}
            recorder.record(record)

        def write(raw: bytes) -> None:
            """Write this request's line, after its shadow if it has one; never wait for it."""
            if shadow is None:
                recorder.record(record)
            else:
                track(asyncio.create_task(record_after_shadow(shadow, raw)))

        def _bad_gateway(exc: httpx.TransportError) -> Response:
            record["status"] = 502
            record["step_groups"] = []
            record["upstream_ms"] = (time.perf_counter() - started) * 1000.0
            write(b"")
            return Response(
                content=json.dumps({"error": {"type": "upstream_error", "message": str(exc)}}),
                status_code=502,
                media_type="application/json",
                headers=route_headers,
            )

        triaged: httpx.Response | None = None
        triage_hint = ""
        if decision.triage:
            url, out_body, hdrs = _outbound(
                cfg, body, in_headers, "frontier", provider, TRIAGE_NOTE
            )
            try:
                easy, triaged, triage_usage, hint = await _triage(
                    await send("frontier", url, out_body, hdrs, triage=True),
                    provider,
                    record["stream"],
                )
            except httpx.TransportError as exc:
                return _bad_gateway(exc)
            if triaged.status_code == 200:
                record["triage_verdict"] = "easy" if easy else "did_step"
            if easy:
                # The frontier model hands the step over; attach its hint as a note if present.
                triaged = None
                record["triage_cost_usd"] = triage_usage.get("cost_usd")
                record["triage_cached_tokens"] = triage_usage.get("cached_tokens")
                record["triage_cache_write_tokens"] = triage_usage.get("cache_write_tokens")
                if hint:
                    record["triage_hint"] = hint
                    triage_hint = hint
                decision.tier = "lite"
                lite_note = LITE_HINT_NOTE + hint if hint else None
                url, out_body, hdrs = _outbound(cfg, body, in_headers, "lite", provider, lite_note)
                record.update(tier="lite", model=out_body["model"])
                route_headers.update(
                    {"x-thetarelay-tier": "lite", "x-thetarelay-model": out_body["model"]}
                )

        # Forced-lite mode (evaluation baseline) must not fall back to the frontier.
        can_fall_back = decision.tier == "lite" and cfg.route_mode != "lite"
        escalation = ""
        lite_raw: bytes | None = None  # a lite reply held back while the frontier decides
        lite_headers = httpx.Headers()
        try:
            upstream = triaged or await send(
                decision.tier, url, out_body, hdrs, triage=bool(triage_hint)
            )
            if can_fall_back and upstream.status_code >= 500:
                escalation = "lite_failed"
                await upstream.aclose()
            elif (
                can_fall_back
                and (cfg.escalate_on_stop or cfg.lite_guard != "off")
                and upstream.status_code == 200
            ):
                # Buffer the lite reply; replay it only if its tool calls pass the guard and it
                # continues the agent loop.
                raw = await upstream.aread()
                await upstream.aclose()
                reason, groups = _guard(cfg, body, raw)
                if reason:
                    escalation = reason
                    record["guarded_step_groups"] = sorted(set(groups), key=SEVERITY.__getitem__)
                elif cfg.escalate_on_stop and not signals_tool_call(raw):
                    escalation = "lite_stopped"
                if escalation:
                    lite_raw, lite_headers = raw, upstream.headers
                else:
                    upstream = httpx.Response(
                        200, headers=_replay_headers(upstream.headers), stream=httpx.ByteStream(raw)
                    )
        except httpx.TransportError as exc:
            if not can_fall_back:
                return _bad_gateway(exc)
            escalation = "lite_failed"
        confirmed: httpx.Response | None = None
        if escalation == "lite_stopped" and lite_raw is not None:
            # The reply would end the agent's turn. The frontier model decides: <EASY/> means
            # it is just the final wrap-up and the lite reply goes out; otherwise it continues.
            url, out_body, hdrs = _outbound(cfg, body, in_headers, "frontier", provider, STOP_NOTE)
            try:
                done, confirmed, stop_usage, _ = await _triage(
                    await send("frontier", url, out_body, hdrs, triage=True),
                    provider,
                    record["stream"],
                )
            except httpx.TransportError as exc:
                return _bad_gateway(exc)
            if confirmed.status_code == 200:
                record["stop_verdict"] = "done" if done else "continued"
            if done:
                escalation, confirmed = "", None
                record["stop_check_cost_usd"] = stop_usage.get("cost_usd")
                record["stop_check_cached_tokens"] = stop_usage.get("cached_tokens")
                record["stop_check_cache_write_tokens"] = stop_usage.get("cache_write_tokens")
                upstream = httpx.Response(
                    200, headers=_replay_headers(lite_headers), stream=httpx.ByteStream(lite_raw)
                )
        if escalation:
            # The lite server is down, its reply would end the agent's turn, or the guard
            # discarded it. The frontier request is built from the client's body.
            if lite_raw is not None:
                record["lite_output_chars"] = len(lite_raw)
                record["discarded_lite_cost_usd"] = _reply_usage(provider, lite_raw)["cost_usd"]
            decision.tier = "frontier"
            record["reason"] = decision.reason = f"{decision.reason}; {escalation}"
            url, out_body, hdrs = _outbound(cfg, body, in_headers, "frontier", provider)
            record.update(tier="frontier", model=out_body["model"])
            route_headers.update(
                {
                    "x-thetarelay-tier": "frontier",
                    "x-thetarelay-model": out_body["model"],
                    "x-thetarelay-reason": decision.reason,
                }
            )
            try:
                upstream = confirmed or await send("frontier", url, out_body, hdrs)
            except httpx.TransportError as exc:
                return _bad_gateway(exc)

        if record["stream"]:

            async def relay() -> AsyncIterator[bytes]:
                usage = StreamUsage()
                seen = bytearray()
                finished = False
                try:
                    async for chunk in upstream.aiter_bytes():
                        usage.feed(chunk)
                        seen += chunk
                        yield chunk
                    finished = True
                except httpx.TransportError as exc:
                    logger.warning("Upstream stream interrupted: %s", exc)
                    record["status"] = 502
                finally:
                    if usage.usage:
                        record.update(_usage(provider, {"usage": usage.usage}))
                    record.setdefault("status", upstream.status_code)
                    if finished:
                        record["step_groups"] = _step_groups(record["status"], bytes(seen))
                    else:
                        # Cut short (upstream error or client gone): the agent may already
                        # hold a tool call, so count what was relayed, whatever the status.
                        record["stream_cut"] = True
                        record["step_groups"] = _cut_step_groups(bytes(seen))
                    record["upstream_ms"] = (time.perf_counter() - started) * 1000.0
                    write(bytes(seen))
                    await upstream.aclose()

            resp_headers = {
                k: v for k, v in upstream.headers.items() if k.lower() not in _DROP_RESPONSE_HEADERS
            }
            return StreamingResponse(
                relay(),
                status_code=upstream.status_code,
                media_type=upstream.headers.get("content-type", "text/event-stream"),
                headers={**resp_headers, **route_headers},
            )

        resp = upstream
        try:
            await resp.aread()
        except httpx.TransportError as exc:
            await resp.aclose()
            return _bad_gateway(exc)
        record["status"] = resp.status_code
        record["upstream_ms"] = (time.perf_counter() - started) * 1000.0
        record["step_groups"] = _step_groups(resp.status_code, resp.content)
        if resp.status_code == 200:
            with contextlib.suppress(ValueError):
                record.update(_usage(provider, resp.json()))
        write(resp.content)
        resp_headers = {
            k: v for k, v in resp.headers.items() if k.lower() not in _DROP_RESPONSE_HEADERS
        }
        return Response(
            content=resp.content,
            status_code=resp.status_code,
            media_type=resp.headers.get("content-type", "application/json"),
            headers={**resp_headers, **route_headers},
        )

    @app.post("/v1/messages")
    async def anthropic_messages(request: Request) -> Response:
        return await route(request, "anthropic")

    @app.post("/v1/chat/completions")
    @app.post("/chat/completions")
    async def openai_chat(request: Request) -> Response:
        return await route(request, "openai")

    return app
