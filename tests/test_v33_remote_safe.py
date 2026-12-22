"""Offline tests for v3.3 opt-in --remote-safe Streamable HTTP edition (leaves stdio untouched)."""

from __future__ import annotations

import asyncio
from pathlib import Path
import subprocess

import pytest

from swd_mcp.mcp_server.server import create_server
from swd_mcp.remote import (
    REMOTE_BLOCKED_TOOLS,
    build_remote_http_app,
    create_remote_safe_server,
    is_path_within_allowed_dir,
    validate_remote_tool_call,
)


def test_default_stdio_server_is_completely_untouched() -> None:
    mcp = create_server()
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert len(names) == 54
    assert "run_sw_python" in names
    assert "gui_click_grounded" in names


def test_remote_safe_strips_dangerous_tools(tmp_path: Path) -> None:
    mcp = create_remote_safe_server(allowed_dir=tmp_path)
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert names.isdisjoint(REMOTE_BLOCKED_TOOLS)
    assert len(names) == 54 - len(REMOTE_BLOCKED_TOOLS)
    assert "execute_solidworks_action" in names
    assert "measure_pairwise_clearances" in names


def test_path_sandbox_and_action_blocking(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    inside = root / "bracket.SLDPRT"
    outside = tmp_path / "secret.txt"

    assert is_path_within_allowed_dir(inside, root) is True
    assert is_path_within_allowed_dir(outside, root) is False
    assert is_path_within_allowed_dir(str(root / ".." / "secret.txt"), root) is False

    assert validate_remote_tool_call("run_sw_python", {"code": "print(1)"}, allowed_dir=root) is not None
    assert validate_remote_tool_call("execute_solidworks_action", {"action": "gui_send_keys", "params": {"keys": "a"}}, allowed_dir=root) is not None
    assert validate_remote_tool_call("execute_solidworks_batch", {"actions": [{"action": "rebuild"}, {"action": "run_sw_python"}]}, allowed_dir=root) is not None
    assert validate_remote_tool_call("audit_step_file", {"step_path": str(outside)}, allowed_dir=root) is not None
    assert validate_remote_tool_call("audit_step_file", {"step_path": str(inside)}, allowed_dir=root) is None


async def _asgi_request(app, method: str, path: str, headers: dict[str, str] | None = None) -> tuple[int, bytes]:
    raw_headers = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in (headers or {}).items()]
    sent_status = 0
    chunks: list[bytes] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(msg):
        nonlocal sent_status
        if msg["type"] == "http.response.start":
            sent_status = msg["status"]
        elif msg["type"] == "http.response.body":
            chunks.append(msg.get("body", b""))

    scope = {"type": "http", "method": method, "path": path, "headers": raw_headers, "query_string": b""}
    await app(scope, receive, send)
    return sent_status, b"".join(chunks)


def test_remote_middleware_enforces_healthz_host_origin_and_bearer(tmp_path: Path) -> None:
    token = "test-secret-token-0123456789abcdef"
    app = build_remote_http_app(
        allowed_dir=tmp_path,
        auth_token=token,
        allowed_hosts=["cad.example.com"],
        allowed_origins=["https://chatgpt.com"],
    )

    st, body = asyncio.run(_asgi_request(app, "GET", "/healthz"))
    assert st == 200
    assert b"remote-safe" in body

    st, _ = asyncio.run(_asgi_request(app, "POST", "/mcp", {"host": "evil.attacker.com", "authorization": f"Bearer {token}"}))
    assert st == 403

    st, _ = asyncio.run(_asgi_request(app, "POST", "/mcp", {"host": "cad.example.com", "origin": "https://evil.com", "authorization": f"Bearer {token}"}))
    assert st == 403

    st, _ = asyncio.run(_asgi_request(app, "POST", "/mcp", {"host": "cad.example.com"}))
    assert st == 401

    st, _ = asyncio.run(_asgi_request(app, "POST", "/mcp", {"host": "cad.example.com", "authorization": "Bearer wrong-token"}))
    assert st == 401

    with pytest.raises(ValueError):
        build_remote_http_app(allowed_dir=tmp_path, auth_token="short")


def test_remote_powershell_scripts_parse_cleanly() -> None:
    for script in ("scripts/setup_remote_task.ps1", "scripts/publish_releases.ps1"):
        ps = (
            f"$errors = $null; "
            f"[System.Management.Automation.Language.Parser]::ParseFile((Resolve-Path '{script}'), [ref]$null, [ref]$errors) | Out-Null; "
            f"if ($errors -and $errors.Count -gt 0) {{ throw ($errors -join '; ') }}"
        )
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, check=False)
        assert res.returncode == 0, f"Parse failed for {script}: {res.stderr or res.stdout}"
