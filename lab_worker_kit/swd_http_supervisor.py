"""Streamable HTTP Supervisor for swd-mcp with Bearer auth, watchfiles py_compile guard,
auto-started popup watchdog, and SolidWorks COM health/recovery watchdog.

Usage:
  Supervisor mode (default):
    python swd_http_supervisor.py --host 0.0.0.0 --port 8765
  Worker mode (spawned by supervisor):
    python swd_http_supervisor.py --worker --host 0.0.0.0 --port 8765
"""

from __future__ import annotations

import argparse
import contextlib
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from _lab_common import BearerAuthMiddleware, KIT_DIR, REPO_ROOT, ensure_logs_dir, load_env_file

# Ensure src/ and lab_worker_kit/ are importable
for _p in (str(REPO_ROOT / "src"), str(KIT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

logger = logging.getLogger("swd_http_supervisor")

SLDWORKS_COUNT = int(os.environ.get("SLDWORKS_COUNT", "1"))
COM_HUNG_THRESHOLD_SEC = float(os.environ.get("COM_HUNG_THRESHOLD_SEC", "90.0"))
RELOAD_ERROR_LOG = ensure_logs_dir() / "reload_error.log"


def _clear_solidworks_lock_files(search_dirs: list[Path] | None = None) -> list[str]:
    """Remove stale SolidWorks ~$* lock files in working directories."""
    dirs = search_dirs or [
        REPO_ROOT,
        REPO_ROOT / "samples",
        Path(os.environ.get("SW_WORK_DIR", str(REPO_ROOT))),
    ]
    removed: list[str] = []
    seen: set[Path] = set()
    for base in dirs:
        if not base.exists() or base in seen:
            continue
        seen.add(base)
        try:
            for lock_file in base.rglob("~$*"):
                if lock_file.is_file():
                    try:
                        lock_file.unlink()
                        removed.append(str(lock_file))
                    except Exception:
                        pass
        except Exception:
            pass
    return removed


def _get_sldworks_processes() -> list[tuple[int, float]]:
    """Return list of (pid, create_time) for SLDWORKS.exe sorted oldest-first."""
    try:
        import psutil  # type: ignore

        procs: list[tuple[int, float]] = []
        for p in psutil.process_iter(["pid", "name", "create_time"]):
            if (p.info.get("name") or "").lower() == "sldworks.exe":
                procs.append((int(p.info["pid"]), float(p.info.get("create_time") or 0.0)))
        procs.sort(key=lambda item: item[1])
        return procs
    except Exception:
        return []


def _enforce_single_sldworks(max_count: int = SLDWORKS_COUNT) -> list[int]:
    """Ensure at most max_count SLDWORKS.exe instances are running; kill newer duplicates."""
    procs = _get_sldworks_processes()
    killed: list[int] = []
    if len(procs) > max_count:
        import psutil  # type: ignore

        for pid, _ in procs[max_count:]:
            try:
                psutil.Process(pid).kill()
                killed.append(pid)
                logger.warning("Killed duplicate SLDWORKS.exe PID=%d (SLDWORKS_COUNT=%d)", pid, max_count)
            except Exception as exc:
                logger.warning("Failed to kill duplicate SLDWORKS.exe PID=%d: %s", pid, exc)
    return killed


def _probe_solidworks_com() -> tuple[bool, str]:
    """Return (healthy, detail) for SolidWorks COM availability."""
    if sys.platform != "win32":
        return True, "non-windows-skip"
    procs = _get_sldworks_processes()
    if not procs:
        return True, "no_sldworks_running"
    try:
        import pythoncom  # type: ignore
        import win32com.client  # type: ignore

        pythoncom.CoInitialize()
        try:
            sw = win32com.client.GetActiveObject("SldWorks.Application")
            _ = sw.Visible
            return True, f"com_ok(pid={procs[0][0]})"
        finally:
            pythoncom.CoUninitialize()
    except Exception as exc:
        return False, f"com_error: {exc}"


class ComHealthWatchdog:
    """Monitors SLDWORKS_COUNT=1 and recovers hung SolidWorks COM after 90s."""

    def __init__(
        self,
        max_count: int = SLDWORKS_COUNT,
        hung_threshold_sec: float = COM_HUNG_THRESHOLD_SEC,
        poll_interval_sec: float = 15.0,
    ) -> None:
        self.max_count = max_count
        self.hung_threshold_sec = hung_threshold_sec
        self.poll_interval_sec = poll_interval_sec
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._hung_since: float | None = None
        self.last_status: dict[str, Any] = {"com_healthy": True, "detail": "initializing"}

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="sw-com-watchdog", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)

    def check_once(self) -> dict[str, Any]:
        killed_dups = _enforce_single_sldworks(self.max_count)
        healthy, detail = _probe_solidworks_com()
        recovered = False
        cleared_locks: list[str] = []

        if healthy:
            self._hung_since = None
        else:
            now = time.monotonic()
            if self._hung_since is None:
                self._hung_since = now
            elif (now - self._hung_since) >= self.hung_threshold_sec:
                logger.error(
                    "SolidWorks COM hung for >= %.0fs (%s); terminating SLDWORKS.exe and clearing ~$* locks",
                    self.hung_threshold_sec,
                    detail,
                )
                try:
                    import psutil  # type: ignore

                    for pid, _ in _get_sldworks_processes():
                        psutil.Process(pid).kill()
                except Exception:
                    pass
                cleared_locks = _clear_solidworks_lock_files()
                self._hung_since = None
                recovered = True

        self.last_status = {
            "com_healthy": healthy,
            "detail": detail,
            "killed_duplicates": killed_dups,
            "recovered_hung_com": recovered,
            "cleared_locks": cleared_locks,
            "sldworks_pids": [pid for pid, _ in _get_sldworks_processes()],
        }
        return self.last_status

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.check_once()
            except Exception as exc:
                logger.warning("COM health check error: %s", exc)
            self._stop_event.wait(self.poll_interval_sec)




def _probe_dotnet_sidecar(base_url: str, timeout_sec: float = 1.5) -> bool:
    """Return True if the local SwCadAi.DotNetBridge HTTP /health endpoint responds."""
    import urllib.request

    url = f"{base_url.rstrip('/')}/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout_sec) as resp:
            return 200 <= int(resp.status) < 300
    except Exception:
        return False


def _ensure_dotnet_sidecar() -> dict[str, Any]:
    """Ensure SwCadAi.DotNetBridge.exe is running on localhost when available."""
    base_url = os.environ.get("SW_CAD_AI_DOTNET_URL", "http://127.0.0.1:8788").rstrip("/")
    if _probe_dotnet_sidecar(base_url):
        if not os.environ.get("SW_CAD_AI_BACKEND"):
            os.environ["SW_CAD_AI_BACKEND"] = "dotnet"
        return {"healthy": True, "url": base_url, "started": False, "backend": os.environ.get("SW_CAD_AI_BACKEND", "python")}

    exe = REPO_ROOT / "dotnet" / "SwCadAi.DotNetBridge" / "bin" / "Release" / "net8.0-windows" / "SwCadAi.DotNetBridge.exe"
    if not exe.is_file():
        return {"healthy": False, "url": base_url, "started": False, "detail": f"binary_not_found: {exe}", "backend": os.environ.get("SW_CAD_AI_BACKEND", "python")}

    try:
        logs_dir = ensure_logs_dir()
        out_fh = (logs_dir / "dotnet_bridge.out.log").open("a", encoding="utf-8")
        err_fh = (logs_dir / "dotnet_bridge.err.log").open("a", encoding="utf-8")
        creation_flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0
        proc = subprocess.Popen(
            [str(exe), f"{base_url}/"],
            cwd=str(REPO_ROOT),
            stdout=out_fh,
            stderr=err_fh,
            creationflags=creation_flags,
        )
        for _ in range(25):
            if _probe_dotnet_sidecar(base_url, timeout_sec=0.5):
                if not os.environ.get("SW_CAD_AI_BACKEND"):
                    os.environ["SW_CAD_AI_BACKEND"] = "dotnet"
                logger.info("Started SwCadAi.DotNetBridge sidecar (PID=%d) at %s", proc.pid, base_url)
                return {"healthy": True, "url": base_url, "started": True, "pid": proc.pid, "backend": os.environ.get("SW_CAD_AI_BACKEND", "python")}
            time.sleep(0.2)
        return {"healthy": False, "url": base_url, "started": True, "pid": proc.pid, "detail": "sidecar_health_timeout", "backend": os.environ.get("SW_CAD_AI_BACKEND", "python")}
    except Exception as exc:
        logger.warning("Failed to auto-start SwCadAi.DotNetBridge: %s", exc)
        return {"healthy": False, "url": base_url, "started": False, "detail": str(exc), "backend": os.environ.get("SW_CAD_AI_BACKEND", "python")}


def _build_worker_asgi_app(com_watchdog: ComHealthWatchdog, dotnet_status: dict[str, Any] | None = None):
    """Build the authenticated Starlette ASGI app wrapping swd-mcp Streamable HTTP."""
    from mcp.server.transport_security import TransportSecuritySettings
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Mount, Route

    from sw_cad_ai.mcp_server.server import create_server
    from sw_popup_watchdog import (
        sw_apply_silent_com_defaults,
        sw_check_popups,
        sw_click_popup,
    )

    mcp = create_server()

    # Expose popup watchdog tools on the same swd-mcp server
    mcp.tool()(sw_check_popups)
    mcp.tool()(sw_click_popup)
    mcp.tool()(sw_apply_silent_com_defaults)

    mcp_app = mcp.streamable_http_app(
        streamable_http_path="/",
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    async def health(_request):
        return JSONResponse(
            {
                "status": "ok",
                "service": "swd-mcp-worker",
                "worker_name": os.environ.get("WORKER_NAME", "sw-lab-1"),
                "com": com_watchdog.last_status,
                "dotnet_sidecar": dotnet_status or {},
                "default_backend": os.environ.get("SW_CAD_AI_BACKEND", "python"),
            }
        )

    @contextlib.asynccontextmanager
    async def lifespan(app):
        # Ensure mcp session manager lifespan runs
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
        token_getter=lambda: os.environ.get("LAB_WORKER_TOKEN", ""),
        realm="swd-mcp",
    )
    return app


def run_worker(host: str, port: int) -> int:
    """Run the swd-mcp HTTP worker process with popup + COM watchdogs."""
    import uvicorn

    from sw_popup_watchdog import start_watchdog, stop_watchdog, sw_apply_silent_com_defaults

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    load_env_file(KIT_DIR / ".env")
    _clear_solidworks_lock_files()

    popup_wd = start_watchdog()
    com_wd = ComHealthWatchdog()
    com_wd.start()
    sw_apply_silent_com_defaults()
    dotnet_status = _ensure_dotnet_sidecar()
    logger.info("DotNet sidecar status: %s", dotnet_status)

    app = _build_worker_asgi_app(com_wd, dotnet_status=dotnet_status)
    try:
        uvicorn.run(app, host=host, port=port, log_level="info")
    finally:
        popup_wd.stop()
        com_wd.stop()
    return 0


def py_compile_guard(paths: list[Path]) -> tuple[bool, str]:
    """Run `python -m py_compile` on changed Python files. Returns (ok, error_text)."""
    py_files = [str(p) for p in paths if p.suffix == ".py" and p.exists()]
    if not py_files:
        return True, ""

    proc = subprocess.run(
        [sys.executable, "-m", "py_compile", *py_files],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"py_compile exited {proc.returncode}").strip()
        return False, err
    return True, ""


def log_reload_error(files: list[Path], error_text: str) -> None:
    """Append syntax/compile failure to logs/reload_error.log."""
    ensure_logs_dir()
    ts = datetime.now(timezone.utc).isoformat()
    file_list = ", ".join(str(f) for f in files)
    entry = f"[{ts}] RELOAD BLOCKED (py_compile failed) for [{file_list}]:\n{error_text}\n{'-' * 60}\n"
    with RELOAD_ERROR_LOG.open("a", encoding="utf-8") as fh:
        fh.write(entry)


def _iter_watched_changes(watch_dirs: list[Path], stop_event: threading.Event):
    """Yield lists of changed .py Paths using watchfiles (or mtime polling fallback)."""
    try:
        from watchfiles import watch  # type: ignore

        for changes in watch(*[str(d) for d in watch_dirs if d.exists()], stop_event=stop_event):
            changed_py = [Path(path) for _change_type, path in changes if str(path).endswith(".py")]
            if changed_py:
                yield changed_py
        return
    except ImportError:
        logger.warning("watchfiles not installed; using 1.5s mtime polling fallback")

    mtimes: dict[Path, float] = {}
    for d in watch_dirs:
        if d.exists():
            for p in d.rglob("*.py"):
                try:
                    mtimes[p] = p.stat().st_mtime
                except OSError:
                    pass

    while not stop_event.is_set():
        stop_event.wait(1.5)
        changed: list[Path] = []
        for d in watch_dirs:
            if not d.exists():
                continue
            for p in d.rglob("*.py"):
                try:
                    mt = p.stat().st_mtime
                except OSError:
                    continue
                if mtimes.get(p) != mt:
                    mtimes[p] = mt
                    changed.append(p)
        if changed:
            yield changed


def run_supervisor(host: str, port: int) -> int:
    """Supervise the worker subprocess and hot-reload on valid .py changes."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    load_env_file(KIT_DIR / ".env")
    ensure_logs_dir()

    worker_cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--worker",
        "--host",
        host,
        "--port",
        str(port),
    ]

    def _spawn() -> subprocess.Popen:
        logger.info("Starting swd-mcp HTTP worker on %s:%d", host, port)
        return subprocess.Popen(worker_cmd, cwd=str(REPO_ROOT))

    def _stop_proc(proc: subprocess.Popen | None) -> None:
        if proc is None or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)

    worker_proc = _spawn()
    stop_event = threading.Event()

    def _handle_sig(_sig, _frame) -> None:
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)

    watch_dirs = [REPO_ROOT / "src", KIT_DIR]
    try:
        for changed_py in _iter_watched_changes(watch_dirs, stop_event):
            if stop_event.is_set():
                break
            ok, err = py_compile_guard(changed_py)
            if not ok:
                logger.error(
                    "Syntax error in %s; keeping previous worker alive! See %s",
                    [str(p) for p in changed_py],
                    RELOAD_ERROR_LOG,
                )
                log_reload_error(changed_py, err)
                continue
            logger.info("py_compile passed for %d file(s); reloading worker...", len(changed_py))
            _stop_proc(worker_proc)
            time.sleep(0.4)
            worker_proc = _spawn()
    finally:
        _stop_proc(worker_proc)
    return 0


def main() -> int:
    load_env_file(KIT_DIR / ".env")
    parser = argparse.ArgumentParser(description="swd-mcp Streamable HTTP Supervisor")
    parser.add_argument("--host", default=os.environ.get("SWD_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("SWD_PORT", "8765")))
    parser.add_argument("--worker", action="store_true", help="Run as the HTTP worker process")
    args = parser.parse_args()

    if args.worker:
        return run_worker(args.host, args.port)
    return run_supervisor(args.host, args.port)


if __name__ == "__main__":
    raise SystemExit(main())
