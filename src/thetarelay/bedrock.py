"""Amazon Bedrock Runtime transport, SigV4 signing, EventStream decoding, and wire adapters."""

from __future__ import annotations

import asyncio
import base64
import copy
import hashlib
import hmac
import json
import os
import re
import struct
import urllib.parse
import uuid
import zlib
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx

_BEDROCK_HOST_RE = re.compile(r"(?:^|\.)bedrock-runtime(?:-fips)?\.([a-z0-9-]+)\.", re.IGNORECASE)

_INVOKE_ALLOWED_KEYS = frozenset(
    {
        "anthropic_version",
        "anthropic_beta",
        "max_tokens",
        "messages",
        "system",
        "stop_sequences",
        "temperature",
        "top_p",
        "top_k",
        "tools",
        "tool_choice",
        "thinking",
        "metadata",
        "output_config",
        "safeguards",
        "context_management",
    }
)

_BEDROCK_BETA_MAP: dict[str, str] = {
    "advanced-tool-use-2025-11-20": "tool-search-tool-2025-10-19",
    "compact-2026-01-12": "compact-2026-01-12",
    "computer-use-2025-01-24": "computer-use-2025-01-24",
    "computer-use-2025-11-24": "computer-use-2025-11-24",
    "context-1m-2025-08-07": "context-1m-2025-08-07",
    "context-management-2025-06-27": "context-management-2025-06-27",
    "dangerous-tool-use-2026-09-03": "dangerous-tool-use-2026-09-03",
    "effort-2025-11-24": "effort-2025-11-24",
    "fine-grained-tool-streaming-2025-05-14": "fine-grained-tool-streaming-2025-05-14",
    "thinking-binding-controls-2026-08-01": "thinking-binding-controls-2026-08-01",
    "tool-search-tool-2025-10-19": "tool-search-tool-2025-10-19",
}

_CONTEXT_EDIT_BETAS: dict[str, str] = {
    "compact_20260112": "compact-2026-01-12",
    "clear_tool_uses_20250919": "context-management-2025-06-27",
}

_CONVERSE_STOP_TO_OPENAI = {
    "end_turn": "stop",
    "stop_sequence": "stop",
    "max_tokens": "length",
    "tool_use": "tool_calls",
    "content_filtered": "content_filter",
}

_CONVERSE_STOP_TO_ANTHROPIC = {
    "end_turn": "end_turn",
    "stop_sequence": "stop_sequence",
    "max_tokens": "max_tokens",
    "tool_use": "tool_use",
    "content_filtered": "refusal",
}

_BOTO_SESSIONS: dict[tuple[str | None, str | None, str | None], Any] = {}


class BedrockAuthError(httpx.TransportError):
    """Raised when no Bedrock API key or AWS credentials can be resolved."""


def is_bedrock_url(base_url: str) -> bool:
    """True when `base_url` points at an Amazon Bedrock Runtime endpoint."""
    host = (urllib.parse.urlsplit(base_url).hostname or "").lower()
    return "bedrock-runtime" in host


def bedrock_region(base_url: str) -> str:
    """AWS region parsed from a Bedrock Runtime hostname, falling back to env / us-east-1."""
    host = urllib.parse.urlsplit(base_url).hostname or ""
    if m := _BEDROCK_HOST_RE.search(host):
        return m.group(1).lower()
    return (
        os.environ.get("AWS_REGION", "").strip()
        or os.environ.get("AWS_DEFAULT_REGION", "").strip()
        or "us-east-1"
    )


def is_bedrock_claude(model: str) -> bool:
    """True for Anthropic Claude Bedrock model IDs and inference-profile ARNs."""
    return "anthropic.claude" in model.lower()


def is_openai_frontier_model(model: str) -> bool:
    """True for OpenAI models on OpenRouter (`openai/...`) or Bedrock (`openai.*`, `*.openai.*`)."""
    m = model.lower()
    return m.startswith(("openai/", "openai.")) or ".openai." in m or "/openai." in m


def supports_converse_cache_point(model: str) -> bool:
    """True for Bedrock model families that accept Converse `cachePoint` blocks."""
    m = model.lower()
    return "anthropic.claude" in m or "amazon.nova" in m


def _botocore_credentials() -> tuple[str, str, str | None] | None:
    try:
        from botocore.session import Session
    except ImportError:
        return None
    key = (
        os.environ.get("AWS_PROFILE"),
        os.environ.get("AWS_SHARED_CREDENTIALS_FILE"),
        os.environ.get("AWS_CONFIG_FILE"),
    )
    session = _BOTO_SESSIONS.get(key)
    if session is None:
        session = Session()
        _BOTO_SESSIONS[key] = session
    creds = session.get_credentials()
    if creds is None:
        return None
    frozen = creds.get_frozen_credentials()
    if not frozen.access_key or not frozen.secret_key:
        return None
    return str(frozen.access_key), str(frozen.secret_key), frozen.token or None


async def resolve_auth(api_key: str) -> tuple[str | None, tuple[str, str, str | None] | None]:
    """Return `(bearer_token, sigv4_creds)` for a Bedrock request; raises BedrockAuthError."""
    if api_key.strip():
        return api_key.strip(), None
    if bearer := os.environ.get("AWS_BEARER_TOKEN_BEDROCK", "").strip():
        return bearer, None
    ak = os.environ.get("AWS_ACCESS_KEY_ID", "").strip()
    sk = os.environ.get("AWS_SECRET_ACCESS_KEY", "").strip()
    if ak and sk:
        return None, (ak, sk, os.environ.get("AWS_SESSION_TOKEN", "").strip() or None)
    creds = await asyncio.to_thread(_botocore_credentials)
    if creds is not None:
        return None, creds
    raise BedrockAuthError(
        "No AWS credentials or Bedrock API key configured for Bedrock tier "
        "(set AWS_BEARER_TOKEN_BEDROCK, AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY, "
        "or install thetarelay[bedrock] with an AWS profile)"
    )


def _hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def sign_sigv4(
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes,
    creds: tuple[str, str, str | None],
    region: str,
    service: str = "bedrock",
    now: datetime | None = None,
) -> dict[str, str]:
    """Sign an HTTP request with AWS Signature Version 4 (non-S3 double URI encoding)."""
    access_key, secret_key, session_token = creds
    ts = (now or datetime.now(UTC)).astimezone(UTC)
    amz_date = ts.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = ts.strftime("%Y%m%d")

    parsed = urllib.parse.urlsplit(url)
    path = parsed.path or "/"
    # Non-S3 SigV4 percent-encodes each path segment again (`%3A` -> `%253A`, `%2F` -> `%252F`).
    canonical_uri = "/".join(urllib.parse.quote(seg, safe="-_.~") for seg in path.split("/"))
    qs_pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    canonical_qs = "&".join(
        f"{urllib.parse.quote(k, safe='-_.~')}={urllib.parse.quote(v, safe='-_.~')}"
        for k, v in sorted(qs_pairs)
    )

    out = {k.lower(): v for k, v in headers.items()}
    out.setdefault("content-type", "application/json")
    out["host"] = parsed.netloc
    out["x-amz-date"] = amz_date
    if session_token:
        out["x-amz-security-token"] = session_token

    sign_keys = sorted(
        k for k in ("content-type", "host", "x-amz-date", "x-amz-security-token") if k in out
    )
    canonical_headers = "".join(f"{k}:{out[k].strip()}\n" for k in sign_keys)
    signed_headers = ";".join(sign_keys)
    payload_hash = hashlib.sha256(body).hexdigest()

    canonical_req = "\n".join(
        [
            method.upper(),
            canonical_uri,
            canonical_qs,
            canonical_headers,
            signed_headers,
            payload_hash,
        ]
    )
    scope = f"{date_stamp}/{region}/{service}/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            scope,
            hashlib.sha256(canonical_req.encode("utf-8")).hexdigest(),
        ]
    )

    k_date = _hmac_sha256(f"AWS4{secret_key}".encode(), date_stamp)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, service)
    k_signing = _hmac_sha256(k_service, "aws4_request")
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    out["authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return out


def encode_eventstream_frame(headers: dict[str, str], payload: bytes) -> bytes:
    """Encode one AWS binary EventStream frame with prelude and message CRC32 checksums."""
    hdr_buf = bytearray()
    for name, val in headers.items():
        nb = name.encode("utf-8")
        vb = val.encode("utf-8")
        hdr_buf.append(len(nb))
        hdr_buf += nb
        hdr_buf.append(7)  # string header value type
        hdr_buf += struct.pack(">H", len(vb))
        hdr_buf += vb
    total_len = 12 + len(hdr_buf) + len(payload) + 4
    prelude = struct.pack(">II", total_len, len(hdr_buf))
    prelude_crc = zlib.crc32(prelude) & 0xFFFFFFFF
    body = prelude + struct.pack(">I", prelude_crc) + bytes(hdr_buf) + payload
    msg_crc = zlib.crc32(body) & 0xFFFFFFFF
    return body + struct.pack(">I", msg_crc)


_FIXED_HEADER_SIZES = {0: 0, 1: 0, 2: 1, 3: 2, 4: 4, 5: 8, 8: 8, 9: 16}


def _parse_eventstream_headers(raw: memoryview) -> dict[str, str]:
    headers: dict[str, str] = {}
    pos = 0
    end = len(raw)
    while pos < end:
        name_len = raw[pos]
        pos += 1
        name = bytes(raw[pos : pos + name_len]).decode("utf-8", errors="replace")
        pos += name_len
        if pos >= end:
            raise httpx.ReadError("Truncated Bedrock eventstream header")
        vtype = raw[pos]
        pos += 1
        if vtype in _FIXED_HEADER_SIZES:
            pos += _FIXED_HEADER_SIZES[vtype]
        elif vtype in (6, 7):
            if pos + 2 > end:
                raise httpx.ReadError("Truncated Bedrock eventstream header value length")
            vlen = struct.unpack(">H", raw[pos : pos + 2])[0]
            pos += 2
            val_bytes = bytes(raw[pos : pos + vlen])
            pos += vlen
            if vtype == 7:
                headers[name] = val_bytes.decode("utf-8", errors="replace")
        else:
            raise httpx.ReadError(f"Unknown Bedrock eventstream header type: {vtype}")
    return headers


async def iter_eventstream(
    chunks: AsyncIterator[bytes],
) -> AsyncIterator[tuple[dict[str, str], bytes]]:
    """Decode AWS `application/vnd.amazon.eventstream` frames from a byte iterator."""
    buf = bytearray()
    async for chunk in chunks:
        buf += chunk
        while len(buf) >= 12:
            total_len, headers_len, prelude_crc = struct.unpack(">III", buf[:12])
            if total_len < 16 or headers_len > total_len - 16:
                raise httpx.ReadError("Invalid Bedrock eventstream frame length")
            if (zlib.crc32(buf[:8]) & 0xFFFFFFFF) != prelude_crc:
                raise httpx.ReadError("Invalid Bedrock eventstream prelude checksum")
            if len(buf) < total_len:
                break
            frame = bytes(buf[:total_len])
            del buf[:total_len]
            msg_crc = struct.unpack(">I", frame[-4:])[0]
            if (zlib.crc32(frame[:-4]) & 0xFFFFFFFF) != msg_crc:
                raise httpx.ReadError("Invalid Bedrock eventstream message checksum")
            headers = _parse_eventstream_headers(memoryview(frame)[12 : 12 + headers_len])
            payload = frame[12 + headers_len : -4]
            if headers.get(":message-type") in ("exception", "error"):
                exc_type = (
                    headers.get(":exception-type") or headers.get(":error-code") or "exception"
                )
                msg = ""
                try:
                    data = json.loads(payload)
                    if isinstance(data, dict):
                        msg = str(data.get("message") or data.get("Message") or "")
                except ValueError:
                    msg = payload.decode("utf-8", errors="replace")[:200]
                raise httpx.ReadError(f"Bedrock stream error ({exc_type}): {msg}".strip(": "))
            yield headers, payload
    if buf:
        raise httpx.ReadError("Truncated Bedrock eventstream frame at EOF")


def _sanitize_cache_control(cc: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in cc.items() if k != "scope"}
    if "ttl" in out and out["ttl"] not in ("5m", "1h"):
        out.pop("ttl", None)
    return out


def _sanitize_blocks(blocks: list[Any]) -> list[Any]:
    changed = False
    out: list[Any] = []
    for item in blocks:
        if isinstance(item, dict) and isinstance(item.get("cache_control"), dict):
            clean = _sanitize_cache_control(item["cache_control"])
            if clean != item["cache_control"]:
                changed = True
                out.append({**item, "cache_control": clean})
                continue
        out.append(item)
    return out if changed else blocks


def _mark_last_message_block(messages: list[Any]) -> list[Any]:
    if not messages:
        return messages
    msgs = list(messages)
    last = msgs[-1]
    if not isinstance(last, dict):
        return msgs
    content = last.get("content")
    if isinstance(content, str):
        blocks: list[Any] = [{"type": "text", "text": content}]
    elif isinstance(content, list):
        blocks = list(content)
    else:
        return msgs
    if blocks and isinstance(blocks[-1], dict):
        blocks[-1] = {**blocks[-1], "cache_control": {"type": "ephemeral"}}
        msgs[-1] = {**last, "content": blocks}
    return msgs


def _prepare_invoke_body(
    orig_body: dict[str, Any],
    out_body: dict[str, Any],
    in_headers: dict[str, str],
    *,
    disable_thinking: bool,
    triage: bool,
) -> dict[str, Any]:
    """Build a Bedrock InvokeModel body for Anthropic Claude without mutating earlier messages."""
    out = copy.copy(out_body)
    out.pop("model", None)
    out.pop("stream", None)
    out.pop("cache_control", None)
    out.setdefault("anthropic_version", "bedrock-2023-05-31")

    if not triage and b"cache_control" not in json.dumps(orig_body).encode():
        out["messages"] = _mark_last_message_block(list(out.get("messages") or []))

    # Sanitize client cache_control fields Bedrock rejects (`scope`, unsupported `ttl`).
    if isinstance(out.get("system"), list):
        out["system"] = _sanitize_blocks(out["system"])
    if isinstance(out.get("tools"), list):
        out["tools"] = _sanitize_blocks(out["tools"])
    if isinstance(out.get("messages"), list):
        sanitized_msgs: list[Any] = []
        changed = False
        for msg in out["messages"]:
            if isinstance(msg, dict) and isinstance(msg.get("content"), list):
                new_content = _sanitize_blocks(msg["content"])
                if new_content is not msg["content"]:
                    changed = True
                    sanitized_msgs.append({**msg, "content": new_content})
                    continue
            sanitized_msgs.append(msg)
        if changed:
            out["messages"] = sanitized_msgs

    if disable_thinking:
        # Older Bedrock Claude models reject `thinking` completely; omitting it disables thinking.
        out.pop("thinking", None)
        if isinstance(out.get("output_config"), dict):
            oc = {k: v for k, v in out["output_config"].items() if k != "effort"}
            if oc:
                out["output_config"] = oc
            else:
                out.pop("output_config", None)

    betas: set[str] = set()
    existing_betas = out.get("anthropic_beta")
    if isinstance(existing_betas, list):
        for b in existing_betas:
            if isinstance(b, str) and (mapped := _BEDROCK_BETA_MAP.get(b.strip())):
                betas.add(mapped)
    for k, v in in_headers.items():
        if k.lower() == "anthropic-beta":
            for raw_beta in v.split(","):
                if mapped := _BEDROCK_BETA_MAP.get(raw_beta.strip()):
                    betas.add(mapped)

    cm = out.get("context_management")
    if isinstance(cm, dict) and isinstance(cm.get("edits"), list):
        kept = [
            e for e in cm["edits"] if isinstance(e, dict) and e.get("type") in _CONTEXT_EDIT_BETAS
        ]
        if kept:
            out["context_management"] = {**cm, "edits": kept}
            for e in kept:
                betas.add(_CONTEXT_EDIT_BETAS[e["type"]])
        else:
            out.pop("context_management", None)
    elif "context_management" in out:
        out.pop("context_management", None)

    if betas:
        out["anthropic_beta"] = sorted(betas)
    else:
        out.pop("anthropic_beta", None)

    return {k: v for k, v in out.items() if k in _INVOKE_ALLOWED_KEYS}


def _strip_cache_control_from_messages(messages: list[Any]) -> list[Any]:
    out: list[Any] = []
    for msg in messages:
        if isinstance(msg, dict) and isinstance(msg.get("content"), list):
            blocks = [
                {k: v for k, v in b.items() if k != "cache_control"} if isinstance(b, dict) else b
                for b in msg["content"]
            ]
            out.append({**msg, "content": blocks})
        else:
            out.append(msg)
    return out


def _prepare_openai_body(
    out_body: dict[str, Any], model: str, *, stream: bool, disable_thinking: bool
) -> dict[str, Any]:
    out = copy.copy(out_body)
    out["model"] = model
    out.pop("cache_control", None)
    if isinstance(out.get("messages"), list):
        out["messages"] = _strip_cache_control_from_messages(out["messages"])
    if disable_thinking:
        out["reasoning_effort"] = "none"
    if stream:
        out.setdefault("stream_options", {"include_usage": True})
    return out


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "\n".join(parts)
    return ""


def _parse_json_obj(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return {}
        try:
            parsed = json.loads(s)
            return parsed if isinstance(parsed, dict) else {"value": parsed}
        except ValueError:
            return {"_raw": raw}
    return {}


def _append_converse_msg(
    messages: list[dict[str, Any]], role: str, blocks: list[dict[str, Any]]
) -> None:
    if not blocks:
        return
    if messages and messages[-1]["role"] == role:
        messages[-1]["content"].extend(blocks)
    else:
        messages.append({"role": role, "content": list(blocks)})


def _to_converse_request(
    orig_body: dict[str, Any],
    out_body: dict[str, Any],
    provider: str,
    model: str,
    *,
    triage: bool,
) -> dict[str, Any]:
    """Deterministically translate OpenAI or Anthropic chat body to Bedrock Converse."""
    use_cache = supports_converse_cache_point(model)
    system: list[dict[str, Any]] = []
    messages: list[dict[str, Any]] = []
    referenced_tools: set[str] = set()

    if provider == "anthropic":
        raw_sys = out_body.get("system")
        if isinstance(raw_sys, str) and raw_sys:
            system.append({"text": raw_sys})
        elif isinstance(raw_sys, list):
            for b in raw_sys:
                if isinstance(b, dict) and b.get("type") == "text" and b.get("text"):
                    system.append({"text": b["text"]})
                    if use_cache and b.get("cache_control"):
                        system.append({"cachePoint": {"type": "default"}})
        for msg in out_body.get("messages") or []:
            if not isinstance(msg, dict):
                continue
            role = "assistant" if msg.get("role") == "assistant" else "user"
            content = msg.get("content")
            blocks: list[dict[str, Any]] = []
            if isinstance(content, str):
                blocks.append({"text": content or " "})
            elif isinstance(content, list):
                for b in content:
                    if not isinstance(b, dict):
                        continue
                    btype = b.get("type")
                    if btype == "text":
                        txt = str(b.get("text") or "")
                        if txt:
                            blocks.append({"text": txt})
                    elif btype == "tool_use":
                        name = str(b.get("name") or "")
                        referenced_tools.add(name)
                        blocks.append(
                            {
                                "toolUse": {
                                    "toolUseId": str(b.get("id") or f"call_{uuid.uuid4().hex[:8]}"),
                                    "name": name,
                                    "input": _parse_json_obj(b.get("input")),
                                }
                            }
                        )
                    elif btype == "tool_result":
                        tr_txt = _text_of(b.get("content"))
                        tr: dict[str, Any] = {
                            "toolUseId": str(b.get("tool_use_id") or ""),
                            "content": [{"text": tr_txt or "(empty)"}],
                        }
                        if b.get("is_error"):
                            tr["status"] = "error"
                        blocks.append({"toolResult": tr})
                    if use_cache and b.get("cache_control") and blocks:
                        blocks.append({"cachePoint": {"type": "default"}})
            if not blocks:
                blocks.append({"text": " "})
            _append_converse_msg(messages, role, blocks)
    else:
        for msg in out_body.get("messages") or []:
            if not isinstance(msg, dict):
                continue
            role = str(msg.get("role") or "user")
            if role in ("system", "developer"):
                txt = _text_of(msg.get("content"))
                if txt:
                    system.append({"text": txt})
                    has_cc = bool(msg.get("cache_control")) or (
                        isinstance(msg.get("content"), list)
                        and any(
                            isinstance(p, dict) and p.get("cache_control") for p in msg["content"]
                        )
                    )
                    if use_cache and has_cc:
                        system.append({"cachePoint": {"type": "default"}})
                continue
            if role == "tool":
                tr_txt = _text_of(msg.get("content"))
                has_cc = bool(msg.get("cache_control")) or (
                    isinstance(msg.get("content"), list)
                    and any(isinstance(p, dict) and p.get("cache_control") for p in msg["content"])
                )
                tool_blocks: list[dict[str, Any]] = [
                    {
                        "toolResult": {
                            "toolUseId": str(msg.get("tool_call_id") or ""),
                            "content": [{"text": tr_txt or "(empty)"}],
                        }
                    }
                ]
                if use_cache and has_cc:
                    tool_blocks.append({"cachePoint": {"type": "default"}})
                _append_converse_msg(messages, "user", tool_blocks)
                continue
            if role == "assistant":
                blocks = []
                content = msg.get("content")
                if isinstance(content, str) and content:
                    blocks.append({"text": content})
                elif isinstance(content, list):
                    for part in content:
                        if isinstance(part, dict) and part.get("text"):
                            blocks.append({"text": str(part["text"])})
                            if use_cache and part.get("cache_control"):
                                blocks.append({"cachePoint": {"type": "default"}})
                for tc in msg.get("tool_calls") or []:
                    if not isinstance(tc, dict):
                        continue
                    fn = tc.get("function") or {}
                    name = str(fn.get("name") or "")
                    referenced_tools.add(name)
                    blocks.append(
                        {
                            "toolUse": {
                                "toolUseId": str(tc.get("id") or f"call_{uuid.uuid4().hex[:8]}"),
                                "name": name,
                                "input": _parse_json_obj(fn.get("arguments")),
                            }
                        }
                    )
                if not blocks:
                    blocks.append({"text": " "})
                _append_converse_msg(messages, "assistant", blocks)
                continue
            # user message
            blocks = []
            content = msg.get("content")
            if isinstance(content, str):
                blocks.append({"text": content or " "})
            elif isinstance(content, list):
                for part in content:
                    if isinstance(part, str) and part:
                        blocks.append({"text": part})
                    elif isinstance(part, dict) and part.get("text"):
                        blocks.append({"text": str(part["text"])})
                        if use_cache and part.get("cache_control"):
                            blocks.append({"cachePoint": {"type": "default"}})
            if not blocks:
                blocks.append({"text": " "})
            _append_converse_msg(messages, "user", blocks)

    if use_cache and not triage and b"cache_control" not in json.dumps(orig_body).encode():
        if messages:
            messages[-1]["content"].append({"cachePoint": {"type": "default"}})
        elif system:
            system.append({"cachePoint": {"type": "default"}})

    req: dict[str, Any] = {"messages": messages}
    if system:
        req["system"] = system

    # Tools
    tool_specs: list[dict[str, Any]] = []
    seen_tools: set[str] = set()
    for tool in out_body.get("tools") or []:
        if not isinstance(tool, dict):
            continue
        fn = tool.get("function")
        spec: dict[str, Any] = fn if isinstance(fn, dict) else tool
        name = str(spec.get("name") or "")
        if not name:
            continue
        seen_tools.add(name)
        schema = spec.get("parameters") or spec.get("input_schema")
        if not isinstance(schema, dict):
            schema = {"type": "object", "properties": {}}
        ts: dict[str, Any] = {"name": name, "inputSchema": {"json": schema}}
        if desc := spec.get("description"):
            ts["description"] = str(desc)
        tool_specs.append({"toolSpec": ts})
    # Converse requires toolConfig whenever history contains toolUse/toolResult.
    for missing in sorted(referenced_tools - seen_tools):
        if missing:
            tool_specs.append(
                {
                    "toolSpec": {
                        "name": missing,
                        "inputSchema": {"json": {"type": "object", "properties": {}}},
                    }
                }
            )
    if tool_specs:
        tool_cfg: dict[str, Any] = {"tools": tool_specs}
        tc_raw = out_body.get("tool_choice")
        if tc_raw == "auto" or (isinstance(tc_raw, dict) and tc_raw.get("type") == "auto"):
            tool_cfg["toolChoice"] = {"auto": {}}
        elif tc_raw in ("required", "any") or (
            isinstance(tc_raw, dict) and tc_raw.get("type") == "any"
        ):
            tool_cfg["toolChoice"] = {"any": {}}
        elif isinstance(tc_raw, dict):
            fn_name = (
                tc_raw.get("function", {}).get("name")
                if isinstance(tc_raw.get("function"), dict)
                else tc_raw.get("name")
            )
            if fn_name:
                tool_cfg["toolChoice"] = {"tool": {"name": str(fn_name)}}
        req["toolConfig"] = tool_cfg

    inf: dict[str, Any] = {}
    max_tok = out_body.get("max_tokens") or out_body.get("max_completion_tokens")
    if isinstance(max_tok, int):
        inf["maxTokens"] = max_tok
    if isinstance(out_body.get("temperature"), int | float):
        inf["temperature"] = float(out_body["temperature"])
    if isinstance(out_body.get("top_p"), int | float):
        inf["topP"] = float(out_body["top_p"])
    stops = out_body.get("stop") or out_body.get("stop_sequences")
    if isinstance(stops, str) and stops:
        inf["stopSequences"] = [stops]
    elif isinstance(stops, list) and stops:
        inf["stopSequences"] = [str(s) for s in stops if s]
    if inf:
        req["inferenceConfig"] = inf

    return req


def _converse_usage(usage: dict[str, Any]) -> tuple[int, int, int, int]:
    inp = int(usage.get("inputTokens") or 0)
    out = int(usage.get("outputTokens") or 0)
    cr = int(usage.get("cacheReadInputTokens") or usage.get("cacheReadInputTokenCount") or 0)
    cw = int(usage.get("cacheWriteInputTokens") or usage.get("cacheWriteInputTokenCount") or 0)
    return inp, out, cr, cw


def _converse_to_client_json(data: dict[str, Any], provider: str, model: str) -> bytes:
    msg = (data.get("output") or {}).get("message") or {}
    content = msg.get("content") or []
    stop_raw = str(data.get("stopReason") or "end_turn")
    inp, out_tok, cr, cw = _converse_usage(data.get("usage") or {})
    msg_id = f"msg_bedrock_{uuid.uuid4().hex[:12]}"

    if provider == "anthropic":
        blocks: list[dict[str, Any]] = []
        for item in content:
            if not isinstance(item, dict):
                continue
            if "text" in item:
                blocks.append({"type": "text", "text": str(item["text"])})
            elif isinstance(item.get("toolUse"), dict):
                tu = item["toolUse"]
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": str(tu.get("toolUseId") or ""),
                        "name": str(tu.get("name") or ""),
                        "input": tu.get("input") if isinstance(tu.get("input"), dict) else {},
                    }
                )
        reply: dict[str, Any] = {
            "id": msg_id,
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": blocks,
            "stop_reason": _CONVERSE_STOP_TO_ANTHROPIC.get(stop_raw, "end_turn"),
            "stop_sequence": None,
            "usage": {
                "input_tokens": inp,
                "output_tokens": out_tok,
                "cache_read_input_tokens": cr,
                "cache_creation_input_tokens": cw,
            },
        }
        return json.dumps(reply).encode("utf-8")

    text_parts: list[str] = []
    tool_calls: list[dict[str, Any]] = []
    for item in content:
        if not isinstance(item, dict):
            continue
        if "text" in item:
            text_parts.append(str(item["text"]))
        elif isinstance(item.get("toolUse"), dict):
            tu = item["toolUse"]
            tool_calls.append(
                {
                    "id": str(tu.get("toolUseId") or ""),
                    "type": "function",
                    "function": {
                        "name": str(tu.get("name") or ""),
                        "arguments": json.dumps(tu.get("input") or {}),
                    },
                }
            )
    oai_msg: dict[str, Any] = {"role": "assistant", "content": "".join(text_parts) or None}
    if tool_calls:
        oai_msg["tool_calls"] = tool_calls
    prompt_total = inp + cr + cw
    oai_reply = {
        "id": msg_id,
        "object": "chat.completion",
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": oai_msg,
                "finish_reason": _CONVERSE_STOP_TO_OPENAI.get(stop_raw, "stop"),
            }
        ],
        "usage": {
            "prompt_tokens": prompt_total,
            "completion_tokens": out_tok,
            "total_tokens": prompt_total + out_tok,
            "prompt_tokens_details": {"cached_tokens": cr, "cache_write_tokens": cw},
        },
    }
    return json.dumps(oai_reply).encode("utf-8")


class _InvokeSSEStream(httpx.AsyncByteStream):
    """Decode Bedrock InvokeModelWithResponseStream EventStream chunks to Anthropic SSE."""

    def __init__(self, upstream: httpx.Response) -> None:
        self._upstream = upstream

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for headers, payload in iter_eventstream(self._upstream.aiter_bytes()):
            if headers.get(":event-type") != "chunk":
                continue
            outer = json.loads(payload)
            b64 = outer.get("bytes")
            if not isinstance(b64, str):
                continue
            raw_json = base64.b64decode(b64)
            try:
                obj = json.loads(raw_json)
            except ValueError:
                continue
            etype = obj.get("type", "message") if isinstance(obj, dict) else "message"
            yield f"event: {etype}\ndata: {raw_json.decode('utf-8')}\n\n".encode()

    async def aclose(self) -> None:
        await self._upstream.aclose()


class _ConverseSSEStream(httpx.AsyncByteStream):
    """Decode Bedrock ConverseStream EventStream frames to OpenAI or Anthropic SSE."""

    def __init__(self, upstream: httpx.Response, provider: str, model: str) -> None:
        self._upstream = upstream
        self._provider = provider
        self._model = model

    async def __aiter__(self) -> AsyncIterator[bytes]:
        msg_id = f"msg_bedrock_{uuid.uuid4().hex[:12]}"
        if self._provider == "openai":
            async for chunk in self._iter_openai(msg_id):
                yield chunk
        else:
            async for chunk in self._iter_anthropic(msg_id):
                yield chunk

    async def _iter_openai(self, msg_id: str) -> AsyncIterator[bytes]:
        tool_idx_by_block: dict[int, int] = {}
        next_tool_idx = 0
        async for headers, payload in iter_eventstream(self._upstream.aiter_bytes()):
            etype = headers.get(":event-type", "")
            data = json.loads(payload) if payload else {}
            if not isinstance(data, dict):
                continue
            if etype == "contentBlockStart":
                tu = (data.get("start") or {}).get("toolUse")
                if isinstance(tu, dict):
                    bidx = int(data.get("contentBlockIndex", 0))
                    tidx = next_tool_idx
                    next_tool_idx += 1
                    tool_idx_by_block[bidx] = tidx
                    chunk: dict[str, Any] = {
                        "id": msg_id,
                        "object": "chat.completion.chunk",
                        "model": self._model,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {
                                    "role": "assistant",
                                    "tool_calls": [
                                        {
                                            "index": tidx,
                                            "id": str(tu.get("toolUseId") or ""),
                                            "type": "function",
                                            "function": {
                                                "name": str(tu.get("name") or ""),
                                                "arguments": "",
                                            },
                                        }
                                    ],
                                },
                                "finish_reason": None,
                            }
                        ],
                    }
                    yield f"data: {json.dumps(chunk)}\n\n".encode()
            elif etype == "contentBlockDelta":
                delta = data.get("delta") or {}
                bidx = int(data.get("contentBlockIndex", 0))
                if isinstance(delta.get("text"), str):
                    chunk = {
                        "id": msg_id,
                        "object": "chat.completion.chunk",
                        "model": self._model,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"content": delta["text"]},
                                "finish_reason": None,
                            }
                        ],
                    }
                    yield f"data: {json.dumps(chunk)}\n\n".encode()
                elif isinstance(delta.get("toolUse"), dict):
                    tidx = tool_idx_by_block.get(bidx, 0)
                    chunk = {
                        "id": msg_id,
                        "object": "chat.completion.chunk",
                        "model": self._model,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {
                                    "tool_calls": [
                                        {
                                            "index": tidx,
                                            "function": {
                                                "arguments": str(delta["toolUse"].get("input", ""))
                                            },
                                        }
                                    ]
                                },
                                "finish_reason": None,
                            }
                        ],
                    }
                    yield f"data: {json.dumps(chunk)}\n\n".encode()
            elif etype == "messageStop":
                reason = _CONVERSE_STOP_TO_OPENAI.get(str(data.get("stopReason") or ""), "stop")
                chunk = {
                    "id": msg_id,
                    "object": "chat.completion.chunk",
                    "model": self._model,
                    "choices": [{"index": 0, "delta": {}, "finish_reason": reason}],
                }
                yield f"data: {json.dumps(chunk)}\n\n".encode()
            elif etype == "metadata" and isinstance(data.get("usage"), dict):
                inp, out_tok, cr, cw = _converse_usage(data["usage"])
                prompt_total = inp + cr + cw
                chunk = {
                    "id": msg_id,
                    "object": "chat.completion.chunk",
                    "model": self._model,
                    "choices": [],
                    "usage": {
                        "prompt_tokens": prompt_total,
                        "completion_tokens": out_tok,
                        "total_tokens": prompt_total + out_tok,
                        "prompt_tokens_details": {"cached_tokens": cr, "cache_write_tokens": cw},
                    },
                }
                yield f"data: {json.dumps(chunk)}\n\n".encode()
        yield b"data: [DONE]\n\n"

    async def _iter_anthropic(self, msg_id: str) -> AsyncIterator[bytes]:
        def sse(etype: str, obj: dict[str, Any]) -> bytes:
            return f"event: {etype}\ndata: {json.dumps(obj)}\n\n".encode()

        started_msg = False
        started_blocks: set[int] = set()
        stop_reason = "end_turn"
        usage_dict: dict[str, int] = {"input_tokens": 0, "output_tokens": 0}

        def ensure_msg_start() -> bytes | None:
            nonlocal started_msg
            if started_msg:
                return None
            started_msg = True
            return sse(
                "message_start",
                {
                    "type": "message_start",
                    "message": {
                        "id": msg_id,
                        "type": "message",
                        "role": "assistant",
                        "model": self._model,
                        "content": [],
                        "stop_reason": None,
                        "stop_sequence": None,
                        "usage": {"input_tokens": 0, "output_tokens": 0},
                    },
                },
            )

        async for headers, payload in iter_eventstream(self._upstream.aiter_bytes()):
            etype = headers.get(":event-type", "")
            data = json.loads(payload) if payload else {}
            if not isinstance(data, dict):
                continue
            if etype == "messageStart":
                if start := ensure_msg_start():
                    yield start
            elif etype == "contentBlockStart":
                if start := ensure_msg_start():
                    yield start
                bidx = int(data.get("contentBlockIndex", 0))
                tu = (data.get("start") or {}).get("toolUse")
                if isinstance(tu, dict):
                    started_blocks.add(bidx)
                    yield sse(
                        "content_block_start",
                        {
                            "type": "content_block_start",
                            "index": bidx,
                            "content_block": {
                                "type": "tool_use",
                                "id": str(tu.get("toolUseId") or ""),
                                "name": str(tu.get("name") or ""),
                                "input": {},
                            },
                        },
                    )
            elif etype == "contentBlockDelta":
                if start := ensure_msg_start():
                    yield start
                bidx = int(data.get("contentBlockIndex", 0))
                delta = data.get("delta") or {}
                if isinstance(delta.get("text"), str):
                    if bidx not in started_blocks:
                        started_blocks.add(bidx)
                        yield sse(
                            "content_block_start",
                            {
                                "type": "content_block_start",
                                "index": bidx,
                                "content_block": {"type": "text", "text": ""},
                            },
                        )
                    yield sse(
                        "content_block_delta",
                        {
                            "type": "content_block_delta",
                            "index": bidx,
                            "delta": {"type": "text_delta", "text": delta["text"]},
                        },
                    )
                elif isinstance(delta.get("toolUse"), dict):
                    yield sse(
                        "content_block_delta",
                        {
                            "type": "content_block_delta",
                            "index": bidx,
                            "delta": {
                                "type": "input_json_delta",
                                "partial_json": str(delta["toolUse"].get("input", "")),
                            },
                        },
                    )
            elif etype == "contentBlockStop":
                bidx = int(data.get("contentBlockIndex", 0))
                if bidx in started_blocks:
                    yield sse("content_block_stop", {"type": "content_block_stop", "index": bidx})
            elif etype == "messageStop":
                stop_reason = _CONVERSE_STOP_TO_ANTHROPIC.get(
                    str(data.get("stopReason") or ""), "end_turn"
                )
            elif etype == "metadata" and isinstance(data.get("usage"), dict):
                inp, out_tok, cr, cw = _converse_usage(data["usage"])
                usage_dict = {
                    "input_tokens": inp,
                    "output_tokens": out_tok,
                    "cache_read_input_tokens": cr,
                    "cache_creation_input_tokens": cw,
                }

        if start := ensure_msg_start():
            yield start
        yield sse(
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": stop_reason, "stop_sequence": None},
                "usage": usage_dict,
            },
        )
        yield sse("message_stop", {"type": "message_stop"})

    async def aclose(self) -> None:
        await self._upstream.aclose()


async def send_bedrock(
    client: httpx.AsyncClient,
    *,
    base_url: str,
    model: str,
    orig_body: dict[str, Any],
    out_body: dict[str, Any],
    in_headers: dict[str, str],
    provider: str,
    stream: bool,
    api_key: str,
    disable_thinking: bool,
    triage: bool,
    timeout: httpx.Timeout | None,
) -> httpx.Response:
    """Send one request to Amazon Bedrock Runtime and return an Anthropic or OpenAI Response."""
    root = base_url.rstrip("/").removesuffix("/openai")
    encoded_model = urllib.parse.quote(model, safe="")
    mode: str

    if provider == "anthropic" and is_bedrock_claude(model):
        mode = "invoke"
        op = "invoke-with-response-stream" if stream else "invoke"
        url = f"{root}/model/{encoded_model}/{op}"
        payload_obj = _prepare_invoke_body(
            orig_body, out_body, in_headers, disable_thinking=disable_thinking, triage=triage
        )
    elif provider == "openai" and is_openai_frontier_model(model):
        mode = "openai"
        url = f"{root}/openai/v1/chat/completions"
        payload_obj = _prepare_openai_body(
            out_body, model, stream=stream, disable_thinking=disable_thinking
        )
    else:
        mode = "converse"
        op = "converse-stream" if stream else "converse"
        url = f"{root}/model/{encoded_model}/{op}"
        payload_obj = _to_converse_request(orig_body, out_body, provider, model, triage=triage)

    raw_body = json.dumps(payload_obj).encode("utf-8")
    bearer, sigv4_creds = await resolve_auth(api_key)
    hdrs: dict[str, str] = {"content-type": "application/json"}
    if mode in ("invoke", "converse"):
        hdrs["accept"] = "application/vnd.amazon.eventstream" if stream else "application/json"

    if bearer is not None:
        hdrs["authorization"] = f"Bearer {bearer}"
    else:
        assert sigv4_creds is not None  # noqa: S101
        hdrs = sign_sigv4("POST", url, hdrs, raw_body, sigv4_creds, bedrock_region(base_url))

    req = client.build_request("POST", url, content=raw_body, headers=hdrs, timeout=timeout)
    upstream = await client.send(req, stream=stream)

    if upstream.status_code != 200 or mode == "openai":
        return upstream

    if mode == "invoke":
        if not stream:
            return upstream
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_InvokeSSEStream(upstream),
        )

    # Converse response translation
    if not stream:
        raw_resp = await upstream.aread()
        await upstream.aclose()
        try:
            parsed = json.loads(raw_resp)
        except ValueError:
            return httpx.Response(
                200,
                headers={"content-type": "application/json"},
                stream=httpx.ByteStream(raw_resp),
            )
        translated = _converse_to_client_json(
            parsed if isinstance(parsed, dict) else {}, provider, model
        )
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            stream=httpx.ByteStream(translated),
        )

    return httpx.Response(
        200,
        headers={"content-type": "text/event-stream"},
        stream=_ConverseSSEStream(upstream, provider, model),
    )
