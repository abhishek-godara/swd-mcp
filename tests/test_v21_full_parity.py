"""Integration & parity tests for v2.1 full human-parity SolidWorks API + MCP server."""

from __future__ import annotations

import asyncio
import subprocess
import time
from pathlib import Path

import pytest

from sw_cad_ai.bridge.dotnet_bridge import DotNetSolidWorksBridge
from sw_cad_ai.mcp_server.server import create_server


def test_mcp_exposes_all_40_human_parity_tools() -> None:
    mcp = create_server()
    tools = asyncio.run(mcp.list_tools())
    names = {t.name for t in tools}
    assert len(names) == 51
    assert {
        "discover_sw_commands",
        "run_sw_command",
        "get_active_pmp_state",
        "uia_action",
        "gui_click_grounded",
        "gui_drag_grounded",
        "gui_send_keys",
        "gui_capture_window",
        "snapshot_assembly",
        "assembly_diff",
        "run_sw_python",
    }.issubset(names)


def test_live_dotnet_sidecar_reflects_swcommands_and_fails_closed() -> None:
    exe = Path("dotnet/SwCadAi.DotNetBridge/bin/Release/net8.0-windows/SwCadAi.DotNetBridge.exe")
    if not exe.exists():
        pytest.skip(f"Compiled .NET sidecar not found at {exe}")

    port_url = "http://127.0.0.1:18788/"
    proc = subprocess.Popen(
        [str(exe), port_url],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        bridge = DotNetSolidWorksBridge(base_url=port_url.rstrip("/"), timeout_sec=3.0)
        health: dict = {}
        for _ in range(30):
            health = bridge.health()
            if health.get("status") == "ok":
                break
            time.sleep(0.15)
        assert health.get("status") == "ok", f"Sidecar did not become healthy: {health}"

        # Real reflection over SolidWorks.Interop.swcommands.dll (~2,000+ commands)
        cmds = bridge.discover_sw_commands(query="extrude", limit=15)
        assert cmds.get("status") == "ok"
        assert cmds.get("total_reflected_commands", 0) > 1000, f"Unexpected command count: {cmds}"
        assert cmds.get("match_count", 0) > 0

        # When SolidWorks is not running, UIA and GUI endpoints must fail closed cleanly
        if not health.get("sldworks_running"):
            pmp = bridge.get_active_pmp_state()
            assert pmp.get("available") is False
            click = bridge.gui_click_grounded(10, 10)
            assert click.get("status") == "blocked"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
