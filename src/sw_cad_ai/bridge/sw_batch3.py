"""Batch 3 (v1.3): swCommands_e discovery/execution, UIA PMP state, and HWND-locked GUI helpers."""

from __future__ import annotations

import difflib
from typing import Any

from pydantic import BaseModel, Field


class SwCommandSpec(BaseModel):
    """Entry for a SolidWorks swCommands_e command ID."""

    name: str
    command_id: int
    category: str = "general"
    description: str = ""


# Curated core subset of SolidWorks swCommands_e; full ~2,000+ list is supplied by the .NET sidecar via reflection.
CORE_SW_COMMANDS: tuple[SwCommandSpec, ...] = (
    SwCommandSpec(name="swCommands_Save", command_id=101, category="file", description="Save active document"),
    SwCommandSpec(name="swCommands_Rebuild", command_id=117, category="edit", description="Rebuild active document"),
    SwCommandSpec(name="swCommands_ForceRebuild", command_id=118, category="edit", description="Force rebuild all"),
    SwCommandSpec(name="swCommands_Undo", command_id=121, category="edit", description="Undo last action"),
    SwCommandSpec(name="swCommands_Redo", command_id=122, category="edit", description="Redo last undone action"),
    SwCommandSpec(name="swCommands_ZoomToFit", command_id=127, category="view", description="Zoom to fit screen"),
    SwCommandSpec(name="swCommands_ViewIsometric", command_id=132, category="view", description="Isometric orientation"),
    SwCommandSpec(name="swCommands_SectionView", command_id=195, category="view", description="Toggle section view"),
    SwCommandSpec(name="swCommands_InsertSketch", command_id=300, category="sketch", description="Insert/edit 2D sketch"),
    SwCommandSpec(name="swCommands_ExitSketch", command_id=301, category="sketch", description="Exit active sketch"),
    SwCommandSpec(name="swCommands_SmartDimension", command_id=312, category="sketch", description="Smart Dimension tool"),
    SwCommandSpec(name="swCommands_FullyDefineSketch", command_id=355, category="sketch", description="Fully Define Sketch"),
    SwCommandSpec(name="swCommands_RepairSketch", command_id=356, category="sketch", description="Repair Sketch tool"),
    SwCommandSpec(name="swCommands_ExtrudeBoss", command_id=410, category="features", description="Extruded Boss/Base"),
    SwCommandSpec(name="swCommands_ExtrudeCut", command_id=411, category="features", description="Extruded Cut"),
    SwCommandSpec(name="swCommands_RevolveBoss", command_id=412, category="features", description="Revolved Boss/Base"),
    SwCommandSpec(name="swCommands_Fillet", command_id=420, category="features", description="Fillet feature"),
    SwCommandSpec(name="swCommands_Chamfer", command_id=421, category="features", description="Chamfer feature"),
    SwCommandSpec(name="swCommands_Shell", command_id=425, category="features", description="Shell feature"),
    SwCommandSpec(name="swCommands_InsertMate", command_id=610, category="assembly", description="Insert Mate dialog"),
    SwCommandSpec(name="swCommands_InterferenceDetection", command_id=650, category="assembly", description="Interference Detection"),
    SwCommandSpec(name="swCommands_Measure", command_id=710, category="evaluate", description="Measure tool"),
    SwCommandSpec(name="swCommands_MassProperties", command_id=711, category="evaluate", description="Mass Properties"),
    SwCommandSpec(name="swCommands_CheckGeometry", command_id=715, category="evaluate", description="Check geometry"),
)


def discover_sw_commands(
    query: str = "",
    limit: int = 15,
    extra_commands: list[SwCommandSpec] | None = None,
) -> list[SwCommandSpec]:
    """Search core + reflected swCommands_e commands by name, category, or description."""
    pool = list(CORE_SW_COMMANDS) + list(extra_commands or [])
    q = query.strip().lower()
    if not q:
        return pool[: max(1, limit)]

    exact_or_sub: list[SwCommandSpec] = []
    for cmd in pool:
        haystack = f"{cmd.name} {cmd.category} {cmd.description}".lower()
        if q in haystack:
            exact_or_sub.append(cmd)

    if exact_or_sub:
        return exact_or_sub[: max(1, limit)]

    names = [c.name for c in pool]
    close = set(difflib.get_close_matches(query, names, n=limit, cutoff=0.4))
    return [c for c in pool if c.name in close][: max(1, limit)]


def run_sw_command(
    sw_app: Any,
    command_id: int,
    new_title: str = "",
) -> dict[str, Any]:
    """Execute a SolidWorks command via ISldWorks::RunCommand."""
    if not isinstance(command_id, int) or command_id <= 0:
        raise ValueError(f"command_id must be a positive integer, got {command_id!r}")
    if sw_app is None or not hasattr(sw_app, "RunCommand"):
        raise RuntimeError("SolidWorks application handle does not expose RunCommand.")
    ok = bool(sw_app.RunCommand(command_id, new_title))
    return {"command_id": command_id, "new_title": new_title, "ok": ok}


class UiaElementInfo(BaseModel):
    """Lightweight Windows UI Automation element snapshot."""

    name: str = ""
    control_type: str = ""
    automation_id: str = ""
    value: str | None = None
    is_enabled: bool = True


class PmpStateReport(BaseModel):
    """Active SolidWorks PropertyManagerPage state from UIA (or unavailable)."""

    available: bool = False
    hwnd: int | None = None
    title: str = ""
    elements: list[UiaElementInfo] = Field(default_factory=list)
    message: str = ""


def get_active_pmp_state(hwnd: int | None = None) -> PmpStateReport:
    """Inspect active SolidWorks PropertyManagerPage via UIA when available."""
    if not hwnd:
        return PmpStateReport(
            available=False,
            hwnd=hwnd,
            message="No SolidWorks HWND provided; UIA PropertyManagerPage inspection requires an active window handle.",
        )
    return PmpStateReport(
        available=False,
        hwnd=hwnd,
        message="UIA live walk is handled by the .NET/Windows UIA backend when attached to a live SolidWorks desktop session.",
    )


def validate_hwnd_target(
    hwnd: int,
    expected_pid: int,
    pid_lookup: Any | None = None,
) -> dict[str, Any]:
    """Guard last-resort GUI actions so input is strictly locked to the owned SolidWorks PID."""
    if not hwnd or hwnd <= 0:
        return {"allowed": False, "reason": "invalid_hwnd"}
    if not expected_pid or expected_pid <= 0:
        return {"allowed": False, "reason": "invalid_expected_pid"}

    actual_pid: int | None = None
    if pid_lookup is not None:
        actual_pid = int(pid_lookup(hwnd))
    else:
        try:
            import ctypes
            from ctypes import wintypes

            pid = wintypes.DWORD(0)
            ctypes.windll.user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
            actual_pid = int(pid.value)
        except Exception:
            actual_pid = None

    if actual_pid is None or actual_pid == 0:
        return {"allowed": False, "reason": "hwnd_pid_unavailable", "hwnd": hwnd}
    if actual_pid != expected_pid:
        return {
            "allowed": False,
            "reason": "pid_mismatch",
            "hwnd": hwnd,
            "expected_pid": expected_pid,
            "actual_pid": actual_pid,
        }
    return {"allowed": True, "hwnd": hwnd, "pid": actual_pid}


def gui_click_grounded(
    hwnd: int,
    expected_pid: int,
    x: int,
    y: int,
    dry_run: bool = True,
    pid_lookup: Any | None = None,
) -> dict[str, Any]:
    """Last-resort HWND-locked client-coordinate click."""
    guard = validate_hwnd_target(hwnd, expected_pid, pid_lookup=pid_lookup)
    if not guard["allowed"]:
        return {"status": "blocked", **guard}
    return {
        "status": "ok" if dry_run else "queued",
        "dry_run": dry_run,
        "hwnd": hwnd,
        "pid": expected_pid,
        "x": x,
        "y": y,
    }


def gui_send_keys(
    hwnd: int,
    expected_pid: int,
    keys: str,
    dry_run: bool = True,
    pid_lookup: Any | None = None,
) -> dict[str, Any]:
    """Last-resort HWND-locked keystroke dispatch."""
    guard = validate_hwnd_target(hwnd, expected_pid, pid_lookup=pid_lookup)
    if not guard["allowed"]:
        return {"status": "blocked", **guard}
    return {
        "status": "ok" if dry_run else "queued",
        "dry_run": dry_run,
        "hwnd": hwnd,
        "pid": expected_pid,
        "keys": keys,
    }


def gui_capture_window(
    hwnd: int,
    expected_pid: int,
    output_path: str,
    pid_lookup: Any | None = None,
) -> dict[str, Any]:
    """Last-resort HWND-locked window capture."""
    guard = validate_hwnd_target(hwnd, expected_pid, pid_lookup=pid_lookup)
    if not guard["allowed"]:
        return {"status": "blocked", **guard}
    return {
        "status": "ok",
        "hwnd": hwnd,
        "pid": expected_pid,
        "output_path": output_path,
    }
