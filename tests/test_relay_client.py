"""Offline tests for the swd-mcp outbound WebSocket relay client."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from swd_mcp.relay_client import build_relay_ws_url, dispatch_asgi_request
from swd_mcp.remote import (
    REMOTE_BLOCKED_TOOLS,
    build_remote_http_app,
    generate_remote_token,
    validate_remote_tool_call,
)


def test_build_relay_ws_url() -> None:
    assert (
        build_relay_ws_url("https://swd-mcp.abhishek-godara.workers.dev")
        == "wss://swd-mcp.abhishek-godara.workers.dev/relay/ws"
    )
    assert (
        build_relay_ws_url("https://swd-mcp.abhishek-godara.workers.dev/")
        == "wss://swd-mcp.abhishek-godara.workers.dev/relay/ws"
    )
    assert build_relay_ws_url("http://127.0.0.1:8787") == "ws://127.0.0.1:8787/relay/ws"
    with pytest.raises(ValueError):
        build_relay_ws_url("http://evil.example.com")


def test_dispatch_asgi_healthz_and_guards(tmp_path: Path) -> None:
    token = generate_remote_token()
    app = build_remote_http_app(allowed_dir=tmp_path, auth_token=token)

    status, headers, body = asyncio.run(
        dispatch_asgi_request(
            app,
            method="GET",
            path="/healthz",
            headers={},
            body="",
            internal_token=token,
        )
    )
    assert status == 200
    assert json.loads(body) == {"status": "ok", "mode": "remote-safe"}
    assert "application/json" in headers.get("content-type", "")

    # Confirm high-risk tool and path traversal stay blocked in remote-safe policy
    assert "run_sw_python" in REMOTE_BLOCKED_TOOLS
    assert validate_remote_tool_call("run_sw_python", {}, allowed_dir=tmp_path) is not None
    assert (
        validate_remote_tool_call(
            "inspect_part",
            {"path": str(tmp_path.parent / "secret.SLDPRT")},
            allowed_dir=tmp_path,
        )
        is not None
    )
