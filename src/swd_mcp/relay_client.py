"""Outbound encrypted WebSocket relay client for ``swd-mcp connect``.

Connects the user's Windows SolidWorks workstation *outbound* to a hosted
``swd-mcp`` Cloudflare Worker relay (e.g. ``https://swd-mcp.abhishek-godara.workers.dev``)
so ChatGPT, Claude.ai, and Gemini web can invoke SolidWorks MCP tools via OAuth 2.0
with **zero open router ports** and **zero cloudflared** required.

Security guarantee:
- ALL ``--remote-safe`` guards (9 blocked PC-control/script tools, blocked batch actions,
  and strict ``--allowed-dir`` path sandboxing) execute **locally in-process on Windows**
  via ``create_remote_safe_server()`` and an in-memory ASGI bridge — zero local ports opened.
"""

from __future__ import annotations

import asyncio
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from collections.abc import AsyncIterator
from urllib.parse import urlparse

from swd_mcp.remote import build_remote_http_app, generate_remote_token

_INTERNAL_LOOPBACK_TOKEN_PLACEHOLDER: str | None = None


def build_relay_ws_url(relay_url: str) -> str:
    """Convert an HTTP(S) or WS(S) relay base URL into its ``/relay/ws`` endpoint."""
    raw = relay_url.strip().rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme in ("https", "wss"):
        ws_scheme = "wss"
    elif parsed.scheme in ("http", "ws") and parsed.hostname in ("127.0.0.1", "localhost", "::1"):
        ws_scheme = "ws"
    else:
        raise ValueError(
            "Relay URL must use https:// (or http:// only for localhost/127.0.0.1 testing)."
        )
    if not parsed.netloc:
        raise ValueError("Invalid relay URL (missing hostname).")
    return f"{ws_scheme}://{parsed.netloc}/relay/ws"


async def dispatch_asgi_request(
    app: Any,
    *,
    method: str,
    path: str,
    headers: dict[str, str],
    body: str,
    internal_token: str,
) -> tuple[int, dict[str, str], str]:
    """Invoke a Starlette/ASGI MCP app in-memory (zero open local TCP ports)."""
    raw_headers: list[tuple[bytes, bytes]] = [
        (b"host", b"127.0.0.1:8765"),
        (b"authorization", f"Bearer {internal_token}".encode("latin-1")),
    ]
    mcp_header_count = 0
    for k, v in headers.items():
        lower = k.lower()
        is_mcp_hdr = (
            lower.startswith("mcp-")
            and len(lower) <= 64
            and all(ch.isalnum() or ch == "-" for ch in lower)
            and mcp_header_count < 20
        )
        if lower in ("content-type", "accept", "last-event-id") or is_mcp_hdr:
            if len(v) > 512:
                continue
            try:
                raw_headers.append((lower.encode("latin-1"), v.encode("latin-1")))
                if is_mcp_hdr:
                    mcp_header_count += 1
            except UnicodeEncodeError:
                return (
                    400,
                    {"content-type": "application/json; charset=utf-8"},
                    json.dumps({"jsonrpc": "2.0", "error": {"code": -32600, "message": "Invalid non-ASCII HTTP header."}}),
                )

    body_bytes = body.encode("utf-8")
    sent = False
    done_event = asyncio.Event()

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body_bytes, "more_body": False}
        await done_event.wait()
        return {"type": "http.disconnect"}

    status_code = 500
    resp_headers: dict[str, str] = {}
    chunks: list[bytes] = []

    async def send(message: dict[str, Any]) -> None:
        nonlocal status_code
        mtype = message.get("type")
        if mtype == "http.response.start":
            status_code = int(message.get("status", 500))
            for hk, hv in message.get("headers", []):
                key = hk.decode("latin-1").lower()
                if key in ("content-type", "mcp-session-id", "cache-control"):
                    resp_headers[key] = hv.decode("latin-1")
        elif mtype == "http.response.body":
            data = message.get("body", b"")
            if data:
                chunks.append(data)
            if not message.get("more_body", False):
                done_event.set()

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": path or "/mcp",
        "raw_path": (path or "/mcp").encode("latin-1"),
        "query_string": b"",
        "headers": raw_headers,
        "client": ("127.0.0.1", 0),
        "server": ("127.0.0.1", 8765),
    }

    try:
        await app(scope, receive, send)
    finally:
        done_event.set()
    return status_code, resp_headers, b"".join(chunks).decode("utf-8", errors="replace")


async def _heartbeat_loop(ws: Any, interval_sec: float = 25.0) -> None:
    while True:
        await asyncio.sleep(interval_sec)
        await ws.send("ping")


@asynccontextmanager
async def asgi_lifespan(app: Any) -> AsyncIterator[None]:
    """Run Starlette's lifespan hooks so MCP StreamableHTTPSessionManager initializes its task group."""
    inner = getattr(app, "app", app)
    router = getattr(inner, "router", None)
    lifespan_ctx = getattr(router, "lifespan_context", None) if router is not None else None
    if lifespan_ctx is None:
        yield
        return
    async with lifespan_ctx(inner):
        yield


async def run_relay_client(
    *,
    relay_url: str,
    device_token: str,
    allowed_dir: str | Path,
    max_reconnect_delay: float = 30.0,
) -> None:
    """Maintain an auto-reconnecting outbound WebSocket executing remote-safe MCP calls locally."""
    import websockets

    token = device_token.strip()
    if len(token) < 16:
        raise ValueError("Device pairing token is missing or too short.")

    ws_url = build_relay_ws_url(relay_url)
    resolved_dir = Path(allowed_dir).expanduser().resolve()
    resolved_dir.mkdir(parents=True, exist_ok=True)

    # Ephemeral in-memory Bearer token shared only between this dispatcher and build_remote_http_app
    internal_token = generate_remote_token()
    app = build_remote_http_app(
        allowed_dir=resolved_dir,
        auth_token=internal_token,
        host="127.0.0.1",
        port=8765,
    )

    print(f"[swd-mcp connect] Relay endpoint : {ws_url}")
    print(f"[swd-mcp connect] Sandbox folder : {resolved_dir}")
    print("[swd-mcp connect] Mode           : --remote-safe (45 tools; 9 high-risk tools blocked locally)")

    async with asgi_lifespan(app):
        delay = 1.0
        while True:
            hb_task: asyncio.Task[None] | None = None
            try:
                async with websockets.connect(
                    ws_url,
                    additional_headers={"Authorization": f"Bearer {token}"},
                    user_agent_header="swd-mcp-connect/3.3",
                    max_size=6 * 1024 * 1024,
                    ping_interval=None,  # Managed via Durable Object auto-response "ping"/"pong"
                ) as ws:
                    print("[swd-mcp connect] Connected live. Ready for ChatGPT / Claude / Gemini tool calls.")
                    delay = 1.0
                    hb_task = asyncio.create_task(_heartbeat_loop(ws))
                    send_lock = asyncio.Lock()
                    max_concurrent = 16
                    req_timeout_sec = 50.0
                    sem = asyncio.Semaphore(max_concurrent)
                    in_flight: set[asyncio.Task[None]] = set()

                    async def _send_frame(
                        payload_obj: dict[str, Any],
                        *,
                        _ws: Any = ws,
                        _lock: asyncio.Lock = send_lock,
                    ) -> None:
                        try:
                            async with _lock:
                                await _ws.send(json.dumps(payload_obj))
                        except Exception:
                            pass

                    async def _handle_request_frame(
                        req_frame: dict[str, Any],
                        rid: str,
                        *,
                        _sem: asyncio.Semaphore = sem,
                        _timeout: float = req_timeout_sec,
                        _send: Any = _send_frame,
                    ) -> None:
                        try:
                            status, resp_headers, resp_body = await asyncio.wait_for(
                                dispatch_asgi_request(
                                    app,
                                    method=str(req_frame.get("method", "POST")),
                                    path=str(req_frame.get("path", "/mcp")),
                                    headers=req_frame.get("headers") if isinstance(req_frame.get("headers"), dict) else {},
                                    body=str(req_frame.get("body", "")),
                                    internal_token=internal_token,
                                ),
                                timeout=_timeout,
                            )
                        except TimeoutError:
                            status = 504
                            resp_headers = {"content-type": "application/json; charset=utf-8"}
                            resp_body = json.dumps(
                                {
                                    "jsonrpc": "2.0",
                                    "error": {"code": -32002, "message": "Local MCP request timed out."},
                                }
                            )
                        except Exception as exc:
                            print(f"[swd-mcp connect] Local MCP error: {type(exc).__name__}: {exc}", file=sys.stderr)
                            status = 500
                            resp_headers = {"content-type": "application/json; charset=utf-8"}
                            resp_body = json.dumps(
                                {
                                    "jsonrpc": "2.0",
                                    "error": {"code": -32603, "message": "Local MCP execution error."},
                                }
                            )
                        finally:
                            _sem.release()
                        await _send(
                            {
                                "type": "mcp_response",
                                "id": rid,
                                "status": status,
                                "headers": resp_headers,
                                "body": resp_body,
                            }
                        )

                    try:
                        async for raw_msg in ws:
                            if not isinstance(raw_msg, str) or raw_msg == "pong":
                                continue
                            try:
                                frame = json.loads(raw_msg)
                            except json.JSONDecodeError:
                                continue
                            if not isinstance(frame, dict) or frame.get("type") != "mcp_request":
                                continue
                            req_id = frame.get("id")
                            if not isinstance(req_id, str):
                                continue
                            if sem.locked():
                                await _send_frame(
                                    {
                                        "type": "mcp_response",
                                        "id": req_id,
                                        "status": 429,
                                        "headers": {"content-type": "application/json; charset=utf-8"},
                                        "body": json.dumps(
                                            {
                                                "jsonrpc": "2.0",
                                                "error": {
                                                    "code": -32003,
                                                    "message": "Too many concurrent requests on local workstation (max 16).",
                                                },
                                            }
                                        ),
                                    }
                                )
                                continue
                            await sem.acquire()
                            task = asyncio.create_task(_handle_request_frame(frame, req_id))
                            in_flight.add(task)
                            task.add_done_callback(in_flight.discard)
                    finally:
                        for task in list(in_flight):
                            task.cancel()
            except Exception as exc:
                err_text = str(exc)
                if "401" in err_text or "Invalid or revoked" in err_text:
                    print(
                        "[swd-mcp connect] Device token rejected (HTTP 401). Generate a fresh token on the website.",
                        file=sys.stderr,
                    )
                    raise SystemExit(2) from exc
                print(
                    f"[swd-mcp connect] Disconnected ({err_text}). Reconnecting in {delay:.0f}s...",
                    file=sys.stderr,
                )
                await asyncio.sleep(delay)
                delay = min(delay * 2.0, max_reconnect_delay)
            finally:
                if hb_task is not None:
                    hb_task.cancel()
