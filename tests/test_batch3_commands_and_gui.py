"""Offline unit tests for MCP Batch 3 (v1.3): swCommands_e, UIA, and HWND-locked GUI guards."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from swd_mcp.bridge.sw_batch3 import (
    discover_sw_commands,
    get_active_pmp_state,
    gui_capture_window,
    gui_click_grounded,
    gui_send_keys,
    run_sw_command,
    validate_hwnd_target,
)
from swd_mcp.bridge.sw_catalog import SOLIDWORKS_ACTION_CATALOG


def test_catalog_hits_100_actions_with_batch3() -> None:
    names = {act.name for act in SOLIDWORKS_ACTION_CATALOG}
    assert len(SOLIDWORKS_ACTION_CATALOG) >= 100
    assert {
        "discover_sw_commands",
        "run_sw_command",
        "get_active_pmp_state",
        "gui_click_grounded",
        "gui_send_keys",
        "gui_capture_window",
    }.issubset(names)


def test_discover_and_run_sw_command() -> None:
    hits = discover_sw_commands("rebuild")
    assert any(c.name == "swCommands_Rebuild" for c in hits)

    calls: list[tuple[int, str]] = []
    fake_app = SimpleNamespace(RunCommand=lambda cid, title: (calls.append((cid, title)), True)[1])
    res = run_sw_command(fake_app, 117)
    assert res["ok"] is True
    assert calls == [(117, "")]

    with pytest.raises(ValueError):
        run_sw_command(fake_app, 0)


def test_pmp_state_reports_unavailable_without_hwnd() -> None:
    rep = get_active_pmp_state(hwnd=None)
    assert rep.available is False
    assert "HWND" in rep.message


def test_hwnd_locked_gui_guards_block_pid_mismatch() -> None:
    def fake_pid(hwnd):
        return 42 if hwnd == 1001 else 999

    assert validate_hwnd_target(1001, 42, pid_lookup=fake_pid)["allowed"] is True
    bad = validate_hwnd_target(2002, 42, pid_lookup=fake_pid)
    assert bad["allowed"] is False
    assert bad["reason"] == "pid_mismatch"

    assert gui_click_grounded(2002, 42, 10, 20, pid_lookup=fake_pid)["status"] == "blocked"
    assert gui_click_grounded(1001, 42, 10, 20, pid_lookup=fake_pid)["status"] == "ok"
    assert gui_send_keys(2002, 42, "{ESC}", pid_lookup=fake_pid)["status"] == "blocked"
    assert gui_send_keys(1001, 42, "{ESC}", pid_lookup=fake_pid)["status"] == "ok"
    assert gui_capture_window(2002, 42, "out.bmp", pid_lookup=fake_pid)["status"] == "blocked"
    assert gui_capture_window(1001, 42, "out.bmp", pid_lookup=fake_pid)["status"] == "ok"
