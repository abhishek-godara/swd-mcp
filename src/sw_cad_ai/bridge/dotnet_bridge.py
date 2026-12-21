"""HTTP/JSON client bridge for the local C#/.NET SolidWorks COM sidecar (127.0.0.1:8788)."""

from collections.abc import Sequence
import json
import os
from pathlib import Path
import subprocess
import time
from typing import Any, Literal
import urllib.error
import urllib.parse
import urllib.request

from sw_cad_ai.bridge.solidworks_bridge import (
    BridgeStatus,
    DialogActionResult,
    DialogListResult,
    SolidWorksAssemblyMatesResult,
    SolidWorksInspectionResult,
    SwHealthReport,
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

    def get_health_report(self) -> SwHealthReport:
        """Return typed process, open-tab, system RAM, hang, and dialog health snapshot."""
        raw = self.health()
        if raw.get("status") != "ok":
            return SwHealthReport(
                status=BridgeStatus.UNAVAILABLE,
                backend="dotnet",
                message=str(raw.get("message") or ".NET SolidWorks sidecar unavailable."),
            )
        return SwHealthReport.model_validate(raw)

    def ensure_sidecar_running(self, wait_sec: float = 8.0) -> dict[str, Any]:
        """Start the compiled Release SwCadAi.DotNetBridge.exe if unreachable and wait for /health."""
        current = self.health()
        if current.get("status") == "ok":
            return current
        exe = default_dotnet_exe_path()
        if exe is None:
            return {
                "status": "unavailable",
                "backend": "dotnet",
                "message": "Release SwCadAi.DotNetBridge.exe not found; run dotnet build first.",
            }
        prefix = f"{self.base_url}/"
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            subprocess.Popen(
                [str(exe), prefix],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
        except OSError as exc:
            return {
                "status": "unavailable",
                "backend": "dotnet",
                "message": f"Failed to launch '{exe}': {exc}",
            }
        deadline = time.monotonic() + max(0.5, float(wait_sec))
        while time.monotonic() < deadline:
            res = self.health()
            if res.get("status") == "ok":
                return res
            time.sleep(0.15)
        return {
            "status": "unavailable",
            "backend": "dotnet",
            "message": f"Launched '{exe}' but /health did not respond within {wait_sec:.1f}s.",
        }

    def list_dialogs(
        self,
        target_pid: int | None = None,
        capture_dir: str | None = None,
    ) -> DialogListResult:
        """Enumerate active SolidWorks modal/warning dialogs with body text & buttons."""
        params: dict[str, str] = {}
        if target_pid is not None:
            params["target_pid"] = str(int(target_pid))
        if capture_dir:
            params["capture_dir"] = str(Path(capture_dir).resolve())
        qs = f"?{urllib.parse.urlencode(params)}" if params else ""
        try:
            raw = self._request_json("GET", f"/dialogs{qs}")
            return DialogListResult.model_validate(raw)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return DialogListResult(
                status=BridgeStatus.UNAVAILABLE,
                message=f".NET SolidWorks sidecar unreachable at {self.base_url}: {exc}",
            )

    def respond_dialog(
        self,
        handle: int,
        *,
        control_id: int | None = None,
        button_label: str | None = None,
        close_window: bool = False,
        target_pid: int | None = None,
    ) -> DialogActionResult:
        """Click an explicit button on (or close) a SolidWorks modal dialog."""
        payload: dict[str, Any] = {
            "handle": int(handle),
            "control_id": int(control_id) if control_id is not None else None,
            "button_label": button_label,
            "close_window": bool(close_window),
            "target_pid": int(target_pid) if target_pid is not None else None,
        }
        try:
            raw = self._request_json("POST", "/dialogs/respond", payload)
            return DialogActionResult.model_validate(raw)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return DialogActionResult(
                status="unavailable",
                handle=int(handle),
                message=f".NET SolidWorks sidecar unreachable at {self.base_url}: {exc}",
            )

    def inspect_assembly_tree(self, target_pid: int | None = None) -> dict[str, Any]:
        """Inspect hierarchical live assembly tree (sub-assemblies, materials, bboxes, states)."""
        suffix = f"?target_pid={int(target_pid)}" if target_pid is not None else ""
        try:
            return self._request_json("GET", f"/inspect-tree{suffix}")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "sldworks_running": False, "connected": False, "message": f".NET sidecar unreachable: {exc}"}

    def inspect_component_features(
        self,
        component_name: str | None = None,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Inspect FeatureManager tree, parents/children, errors, and dims of active doc or component."""
        params: dict[str, str] = {}
        if component_name:
            params["component_name"] = component_name
        if target_pid is not None:
            params["target_pid"] = str(int(target_pid))
        qs = f"?{urllib.parse.urlencode(params)}" if params else ""
        try:
            return self._request_json("GET", f"/inspect-features{qs}")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "sldworks_running": False, "connected": False, "message": f".NET sidecar unreachable: {exc}"}

    def inspect_sketch_status(
        self,
        sketch_name: str | None = None,
        component_name: str | None = None,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Inspect active or named sketch constrained status, unconstrained points, relations & dims."""
        params: dict[str, str] = {}
        if sketch_name:
            params["sketch_name"] = sketch_name
        if component_name:
            params["component_name"] = component_name
        if target_pid is not None:
            params["target_pid"] = str(int(target_pid))
        qs = f"?{urllib.parse.urlencode(params)}" if params else ""
        try:
            return self._request_json("GET", f"/inspect-sketch{qs}")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "sldworks_running": False, "connected": False, "message": f".NET sidecar unreachable: {exc}"}

    def capture_mate_focus(
        self,
        mate_name: str,
        output_dir: str | Path,
        *,
        width_px: int = 1280,
        height_px: int = 800,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Isolate a mate's connected components, highlight its entities, capture close-ups, and restore."""
        try:
            return self._request_json(
                "POST",
                "/mate-focus",
                {
                    "mate_name": mate_name,
                    "output_dir": str(Path(output_dir).resolve()),
                    "width_px": int(width_px),
                    "height_px": int(height_px),
                    "target_pid": target_pid,
                },
                timeout_sec=max(self.timeout_sec, 45.0),
            )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "sldworks_running": False, "connected": False, "captured_views": [], "message": f".NET sidecar unreachable: {exc}"}

    def capture_labeled_overview(
        self,
        output_dir: str | Path,
        *,
        views: Sequence[str] = ("isometric", "front", "top", "right"),
        width_px: int = 1280,
        height_px: int = 800,
        apply_distinct_colors: bool = True,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Capture multi-view assembly overview with deterministic component color legend."""
        try:
            return self._request_json(
                "POST",
                "/labeled-overview",
                {
                    "output_dir": str(Path(output_dir).resolve()),
                    "views": list(views),
                    "width_px": int(width_px),
                    "height_px": int(height_px),
                    "apply_distinct_colors": bool(apply_distinct_colors),
                    "target_pid": target_pid,
                },
                timeout_sec=max(self.timeout_sec, 45.0),
            )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "sldworks_running": False, "connected": False, "captured_views": [], "color_legend": [], "message": f".NET sidecar unreachable: {exc}"}

    def list_installed_addins(self) -> dict[str, Any]:
        """List installed SolidWorks add-ins from Windows Registry + bound SW revision."""
        try:
            return self._request_json("GET", "/addins")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "addin_count": 0, "addins": [], "message": f".NET sidecar unreachable: {exc}"}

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
