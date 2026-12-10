"""Independent Control Plane HTTP MCP Server (port 8766, Bearer LAB_ADMIN_TOKEN).

Provides remote lab administration tools (shell, process management, app launch,
screenshots, UI clicks, git pull, swd-mcp restart, and screen curtain toggle)
while blocking destructive system commands and credential/system paths.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import ctypes
import io
import logging
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from _lab_common import BearerAuthMiddleware, KIT_DIR, REPO_ROOT, ensure_logs_dir, load_env_file

logger = logging.getLogger("control_plane_agent")

BLOCKED_PATH_FRAGMENTS = (
    "windows\\system32",
    "windows/system32",
    "windows\\syswow64",
    "windows/syswow64",
    "system32\\config",
    "\\.ssh",
    "/.ssh",
    "id_rsa",
    "id_ed25519",
    ".env",
    "\\credentials",
    "/credentials",
    "credential manager",
    "appdata\\local\\google",
    "appdata\\roaming\\mozilla",
    "/etc/shadow",
    "/etc/passwd",
)

BLOCKED_COMMAND_PATTERNS = (
    r"\bformat\s+[a-z]:",
    r"\bdiskpart\b",
    r"\bbcdedit\b",
    r"\breg\s+delete\b",
    r"\bshutdown\b",
    r"\breboot\b",
    r"\bnet\s+user\b",
    r"\brm\s+-rf\s+/",
    r"\brmdir\s+/s\s+/q\s+[a-z]:\\",
    r"\bdel\s+/f\s+/s\s+/q\s+[a-z]:\\",
    r"\bcipher\s+/w",
    r"\bmimikatz\b",
)

PROTECTED_PROCESS_NAMES = {
    "system",
    "idle",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "winlogon.exe",
    "svchost.exe",
    "explorer.exe",
    "tailscaled.exe",
}


def _check_path_safety(text: str) -> str | None:
    """Return an error message if text references a blocked system or credential path."""
    lowered = text.lower()
    for frag in BLOCKED_PATH_FRAGMENTS:
        if frag in lowered:
            return f"Blocked access to protected system or credential path ({frag})"
    return None


def _check_command_safety(command: str) -> str | None:
    """Return an error message if command matches a blocked destructive pattern or path."""
    path_err = _check_path_safety(command)
    if path_err:
        return path_err
    for pat in BLOCKED_COMMAND_PATTERNS:
        if re.search(pat, command, re.IGNORECASE):
            return f"Blocked destructive command matching pattern: {pat}"
    return None


def create_control_plane_server():
    """Create and configure the independent Control Plane MCPServer."""
    from mcp.server.mcpserver import MCPServer

    mcp = MCPServer("sw-lab-control-plane")

    @mcp.tool()
    def lab_shell_exec(
        command: str,
        timeout_sec: int = 30,
        cwd: str | None = None,
    ) -> dict[str, Any]:
        """Execute a non-destructive shell command in the lab workspace."""
        err = _check_command_safety(command)
        if err:
            return {"ok": False, "blocked": True, "error": err}

        work_dir = Path(cwd) if cwd else REPO_ROOT
        if cwd:
            p_err = _check_path_safety(str(work_dir))
            if p_err:
                return {"ok": False, "blocked": True, "error": p_err}
        if not work_dir.exists():
            return {"ok": False, "error": f"Working directory does not exist: {work_dir}"}

        timeout_sec = max(1, min(int(timeout_sec), 120))
        try:
            proc = subprocess.run(
                command,
                shell=True,
                cwd=str(work_dir),
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )
            return {
                "ok": proc.returncode == 0,
                "returncode": proc.returncode,
                "stdout": proc.stdout[-8000:],
                "stderr": proc.stderr[-4000:],
            }
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"Command timed out after {timeout_sec}s"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool()
    def lab_process_list(name_filter: str | None = None) -> dict[str, Any]:
        """List running processes, optionally filtered by substring."""
        try:
            import psutil  # type: ignore

            flt = (name_filter or "").strip().lower()
            items: list[dict[str, Any]] = []
            for p in psutil.process_iter(["pid", "name", "status", "memory_info"]):
                pname = p.info.get("name") or ""
                if flt and flt not in pname.lower():
                    continue
                mem = p.info.get("memory_info")
                rss_mb = round(mem.rss / (1024 * 1024), 1) if mem else None
                items.append(
                    {
                        "pid": p.info["pid"],
                        "name": pname,
                        "status": p.info.get("status"),
                        "rss_mb": rss_mb,
                    }
                )
            items.sort(key=lambda x: (x["rss_mb"] or 0.0), reverse=True)
            return {"ok": True, "count": len(items), "processes": items[:100]}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool()
    def lab_process_kill(
        pid: int | None = None,
        name: str | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        """Terminate a non-protected process by PID or exact process name."""
        if pid is None and not name:
            return {"ok": False, "error": "Provide either pid or name"}
        try:
            import psutil  # type: ignore

            targets: list[psutil.Process] = []
            if pid is not None:
                targets.append(psutil.Process(int(pid)))
            else:
                target_name = name.strip().lower()
                for p in psutil.process_iter(["pid", "name"]):
                    if (p.info.get("name") or "").lower() == target_name:
                        targets.append(p)

            if not targets:
                return {"ok": False, "error": "No matching process found"}

            killed: list[int] = []
            for proc in targets:
                pname = proc.name().lower()
                if pname in PROTECTED_PROCESS_NAMES:
                    return {
                        "ok": False,
                        "blocked": True,
                        "error": f"Refusing to kill protected OS process: {proc.name()}",
                    }
                if force:
                    proc.kill()
                else:
                    proc.terminate()
                killed.append(proc.pid)
            return {"ok": True, "killed_pids": killed, "force": force}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool()
    def lab_launch_app(
        executable: str,
        args: list[str] | None = None,
        cwd: str | None = None,
    ) -> dict[str, Any]:
        """Launch an application detached in the background."""
        p_err = _check_path_safety(executable)
        if p_err:
            return {"ok": False, "blocked": True, "error": p_err}
        if args:
            for a in args:
                a_err = _check_path_safety(a)
                if a_err:
                    return {"ok": False, "blocked": True, "error": a_err}

        cmd = [executable, *(args or [])]
        work_dir = cwd or str(REPO_ROOT)
        try:
            creation_flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0
            proc = subprocess.Popen(
                cmd,
                cwd=work_dir,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creation_flags,
            )
            return {"ok": True, "pid": proc.pid, "command": cmd}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool()
    def lab_screenshot(quality: int = 75, max_width: int = 1600) -> dict[str, Any]:
        """Capture the full virtual desktop screenshot as JPEG (path + base64)."""
        try:
            from PIL import Image, ImageGrab  # type: ignore

            img = ImageGrab.grab(all_screens=True).convert("RGB")
            if max_width > 0 and img.width > max_width:
                ratio = max_width / float(img.width)
                img = img.resize((max_width, int(img.height * ratio)), Image.Resampling.LANCZOS)

            ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            out_path = ensure_logs_dir() / f"screenshot_{ts}.jpg"
            q = max(20, min(int(quality), 95))
            img.save(out_path, format="JPEG", quality=q)

            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=q)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            return {
                "ok": True,
                "width": img.width,
                "height": img.height,
                "path": str(out_path),
                "jpeg_base64": b64,
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool()
    def lab_ui_click(
        x: int,
        y: int,
        button: Literal["left", "right"] = "left",
        double: bool = False,
    ) -> dict[str, Any]:
        """Click at absolute screen coordinates (x, y) on Windows."""
        if sys.platform != "win32":
            return {"ok": False, "error": "lab_ui_click requires Windows"}
        try:
            user32 = ctypes.windll.user32
            user32.SetCursorPos(int(x), int(y))
            down_flag = 0x0002 if button == "left" else 0x0008
            up_flag = 0x0004 if button == "left" else 0x0010
            clicks = 2 if double else 1
            for _ in range(clicks):
                user32.mouse_event(down_flag, 0, 0, 0, 0)
                time.sleep(0.03)
                user32.mouse_event(up_flag, 0, 0, 0, 0)
                time.sleep(0.05)
            return {"ok": True, "x": x, "y": y, "button": button, "double": double}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool()
    def lab_git_pull(remote: str = "origin", branch: str | None = None) -> dict[str, Any]:
        """Run git pull --ff-only in the repository root."""
        cmd = ["git", "pull", "--ff-only", remote]
        if branch:
            cmd.append(branch)
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=60,
            )
            return {
                "ok": proc.returncode == 0,
                "returncode": proc.returncode,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool()
    def lab_restart_swd_mcp() -> dict[str, Any]:
        """Restart swd_http_supervisor.py cleanly."""
        killed: list[int] = []
        try:
            import psutil  # type: ignore

            for p in psutil.process_iter(["pid", "name", "cmdline"]):
                cmdline = " ".join(p.info.get("cmdline") or []).lower()
                if "swd_http_supervisor.py" in cmdline:
                    p.terminate()
                    killed.append(int(p.info["pid"]))
            time.sleep(1.0)
        except Exception as exc:
            return {"ok": False, "error": f"Failed stopping supervisor: {exc}"}

        supervisor_path = KIT_DIR / "swd_http_supervisor.py"
        creation_flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0
        proc = subprocess.Popen(
            [sys.executable, str(supervisor_path)],
            cwd=str(REPO_ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creation_flags,
        )
        return {"ok": True, "stopped_pids": killed, "started_pid": proc.pid}

    @mcp.tool()
    def lab_toggle_curtain(locked: bool) -> dict[str, Any]:
        """Lock or unlock the full-screen PIN-protected lab screen curtain."""
        lock_flag = ensure_logs_dir() / "curtain.lock"
        curtain_script = KIT_DIR / "lab_screen_curtain.py"

        if locked:
            if lock_flag.exists():
                return {"ok": True, "locked": True, "status": "already_locked"}
            creation_flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0
            proc = subprocess.Popen(
                [sys.executable, str(curtain_script)],
                cwd=str(KIT_DIR),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creation_flags,
            )
            return {"ok": True, "locked": True, "pid": proc.pid}

        # Unlock
        lock_flag.unlink(missing_ok=True)
        killed: list[int] = []
        try:
            import psutil  # type: ignore

            for p in psutil.process_iter(["pid", "cmdline"]):
                cmdline = " ".join(p.info.get("cmdline") or []).lower()
                if "lab_screen_curtain.py" in cmdline:
                    p.terminate()
                    killed.append(int(p.info["pid"]))
        except Exception:
            pass
        return {"ok": True, "locked": False, "terminated_pids": killed}

    return mcp


def build_control_plane_app():
    """Build the authenticated Starlette ASGI app for the Control Plane."""
    from mcp.server.transport_security import TransportSecuritySettings
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Mount, Route

    mcp = create_control_plane_server()
    mcp_app = mcp.streamable_http_app(
        streamable_http_path="/",
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    async def health(_request):
        return JSONResponse(
            {
                "status": "ok",
                "service": "sw-lab-control-plane",
                "worker_name": os.environ.get("WORKER_NAME", "sw-lab-1"),
            }
        )

    @contextlib.asynccontextmanager
    async def lifespan(app):
        async with mcp.session_manager.run():
            yield

    app = Starlette(
        routes=[
            Route("/health", health, methods=["GET"]),
            Mount("/mcp", app=mcp_app),
        ],
        lifespan=lifespan,
    )
    app.add_middleware(
        BearerAuthMiddleware,
        token_getter=lambda: os.environ.get("LAB_ADMIN_TOKEN", ""),
        realm="sw-lab-control-plane",
    )
    return app


def main() -> int:
    load_env_file(KIT_DIR / ".env")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    parser = argparse.ArgumentParser(description="Lab Control Plane HTTP MCP Server")
    parser.add_argument("--host", default=os.environ.get("ADMIN_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("ADMIN_PORT", "8766")))
    args = parser.parse_args()

    import uvicorn

    app = build_control_plane_app()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
