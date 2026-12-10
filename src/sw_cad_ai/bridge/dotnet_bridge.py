"""HTTP/JSON client bridge for the local C#/.NET SolidWorks COM sidecar (127.0.0.1:8788)."""

from collections.abc import Sequence
import json
import os
from pathlib import Path
from typing import Any, Literal
import urllib.error
import urllib.request

from sw_cad_ai.bridge.solidworks_bridge import (
    BridgeStatus,
    SolidWorksAssemblyMatesResult,
    SolidWorksInspectionResult,
)

BridgeBackend = Literal["python", "dotnet"]
DEFAULT_DOTNET_BRIDGE_URL = "http://127.0.0.1:8788"


def resolve_bridge_backend(backend: str | None = None) -> BridgeBackend:
    """Resolve active SolidWorks COM backend ('python' or 'dotnet') via arg or SW_CAD_AI_BACKEND."""
    raw = (backend if backend is not None else os.environ.get("SW_CAD_AI_BACKEND", "python")).strip().lower()
    if raw == "python":
        return "python"
    if raw == "dotnet":
        return "dotnet"
    raise ValueError(f"Unsupported SW_CAD_AI_BACKEND '{raw}'; expected 'python' or 'dotnet'.")


def default_dotnet_exe_path() -> Path | None:
    """Locate the compiled Release SwCadAi.DotNetBridge executable if built locally."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = (
            parent
            / "dotnet"
            / "SwCadAi.DotNetBridge"
            / "bin"
            / "Release"
            / "net8.0-windows"
            / "SwCadAi.DotNetBridge.exe"
        )
        if candidate.is_file():
            return candidate
    return None


class DotNetSolidWorksBridge:
    """Fail-closed HTTP/JSON client talking to the local SwCadAi.DotNetBridge sidecar."""

    def __init__(
        self,
        base_url: str | None = None,
        timeout_sec: float = 15.0,
    ) -> None:
        resolved = (base_url or os.environ.get("SW_CAD_AI_DOTNET_URL") or DEFAULT_DOTNET_BRIDGE_URL).rstrip("/")
        self.base_url = resolved
        self.timeout_sec = float(timeout_sec)

    def _request_json(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        timeout_sec: float | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if payload is not None else {}
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        eff_timeout = float(timeout_sec) if timeout_sec is not None else self.timeout_sec
        with urllib.request.urlopen(req, timeout=eff_timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def health(self) -> dict[str, Any]:
        """Check whether the local .NET sidecar HTTP server is reachable."""
        try:
            return self._request_json("GET", "/health")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {
                "status": "unavailable",
                "backend": "dotnet",
                "base_url": self.base_url,
                "message": f".NET SolidWorks sidecar unavailable at {self.base_url}: {exc}",
            }

    def inspect_active_document(self, target_pid: int | None = None) -> SolidWorksInspectionResult:
        """Inspect active SolidWorks document via the .NET sidecar (fail-closed)."""
        try:
            suffix = f"?target_pid={int(target_pid)}" if target_pid is not None else ""
            raw = self._request_json("GET", f"/inspect{suffix}")
            return SolidWorksInspectionResult.model_validate(raw)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return SolidWorksInspectionResult(
                status=BridgeStatus.UNAVAILABLE,
                sldworks_running=False,
                connected=False,
                whats_wrong_count=None,
                message=f".NET SolidWorks sidecar unreachable at {self.base_url}: {exc}",
            )

    def inspect_assembly_mates(self, target_pid: int | None = None) -> SolidWorksAssemblyMatesResult:
        """Inspect active SolidWorks assembly components & mates via .NET sidecar (fail-closed)."""
        try:
            suffix = f"?target_pid={int(target_pid)}" if target_pid is not None else ""
            raw = self._request_json("GET", f"/inspect-mates{suffix}")
            return SolidWorksAssemblyMatesResult.model_validate(raw)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return SolidWorksAssemblyMatesResult(
                status=BridgeStatus.UNAVAILABLE,
                sldworks_running=False,
                connected=False,
                message=f".NET SolidWorks sidecar unreachable at {self.base_url}: {exc}",
            )

    def execute(
        self,
        action: str,
        params: dict[str, Any] | None = None,
        *,
        rollback_on_error: bool = True,
        target_pid: int | None = None,
        allow_spawn: bool = False,
    ) -> dict[str, Any]:
        """Execute a SolidWorks COM action via the .NET STA sidecar (fail-closed)."""
        try:
            action_key = action.strip().lower()
            req_timeout = self.timeout_sec
            if allow_spawn or action_key in ("launch_solidworks", "new_part", "new_assembly"):
                wait_s = float((params or {}).get("timeout_sec", 60.0)) if action_key == "launch_solidworks" else 60.0
                req_timeout = max(self.timeout_sec, wait_s + 15.0)
            return self._request_json(
                "POST",
                "/execute",
                {
                    "action": action,
                    "params": params or {},
                    "rollback_on_error": rollback_on_error,
                    "target_pid": target_pid,
                    "allow_spawn": allow_spawn,
                },
                timeout_sec=req_timeout,
            )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {
                "status": "unavailable",
                "action": action.strip().lower(),
                "sldworks_running": False,
                "connected": False,
                "bound_pid": None,
                "bound_hwnd": None,
                "running_pids": [],
                "visible_sldworks_processes": [],
                "multiple_windows": False,
                "data": {},
                "whats_wrong_before": None,
                "whats_wrong_after": None,
                "new_whats_wrong_items": [],
                "rolled_back": False,
                "message": f".NET SolidWorks sidecar unreachable at {self.base_url}: {exc}",
            }

    def execute_batch(
        self,
        actions: Sequence[dict[str, Any]],
        *,
        stop_on_error: bool = True,
        rollback_on_error: bool = True,
        target_pid: int | None = None,
        allow_spawn: bool = False,
    ) -> dict[str, Any]:
        """Execute a batch of SolidWorks COM actions sequentially on the .NET STA sidecar."""
        step_list = [
            {
                "action": str(step["action"]),
                "params": dict(step.get("params") or {}),
            }
            for step in actions
        ]
        try:
            req_timeout = min(300.0, max(self.timeout_sec, 15.0 * max(1, len(step_list))))
            return self._request_json(
                "POST",
                "/execute_batch",
                {
                    "actions": step_list,
                    "stop_on_error": bool(stop_on_error),
                    "rollback_on_error": bool(rollback_on_error),
                    "target_pid": target_pid,
                    "allow_spawn": bool(allow_spawn),
                },
                timeout_sec=req_timeout,
            )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {
                "status": "unavailable",
                "total_steps": len(step_list),
                "executed_steps": 0,
                "succeeded_steps": 0,
                "failed_step_index": 0 if step_list else None,
                "stop_on_error": bool(stop_on_error),
                "rollback_on_error": bool(rollback_on_error),
                "results": [],
                "whats_wrong_count": None,
                "whats_wrong_items": [],
                "message": f".NET SolidWorks sidecar unreachable at {self.base_url}: {exc}",
            }

    def capture_visual(
        self,
        output_dir: str | Path,
        *,
        views: Sequence[str] = ("isometric", "front", "top", "right"),
        width_px: int = 1280,
        height_px: int = 800,
        density_kg_m3: float = 2700.0,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Capture SolidWorks views via the .NET STA sidecar (fail-closed)."""
        try:
            return self._request_json(
                "POST",
                "/visual",
                {
                    "output_dir": str(Path(output_dir).resolve()),
                    "views": list(views),
                    "width_px": int(width_px),
                    "height_px": int(height_px),
                    "density_kg_m3": float(density_kg_m3),
                    "target_pid": target_pid,
                },
            )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {
                "status": "unavailable",
                "sldworks_running": False,
                "connected": False,
                "bound_pid": None,
                "bound_hwnd": None,
                "running_pids": [],
                "visible_sldworks_processes": [],
                "multiple_windows": False,
                "captured_views": [],
                "whats_wrong_count": None,
                "whats_wrong_items": [],
                "message": f".NET SolidWorks sidecar unreachable at {self.base_url}: {exc}",
            }
