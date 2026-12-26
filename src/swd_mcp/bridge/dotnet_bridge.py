"""HTTP/JSON client bridge for the local C#/.NET SolidWorks COM sidecar (127.0.0.1:8788)."""

from collections.abc import Sequence
import json
import os
from pathlib import Path
import secrets
import subprocess
import time
from typing import Any, Literal
import urllib.error
import urllib.parse
import urllib.request

from swd_mcp.bridge.solidworks_bridge import (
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
    """Locate the prebuilt or compiled Release SwdMcp.DotNetBridge executable if present."""
    here = Path(__file__).resolve()
    rel_candidates = (
        Path("sidecar") / "SwdMcp.DotNetBridge.exe",
        Path("dotnet")
        / "SwdMcp.DotNetBridge"
        / "bin"
        / "Release"
        / "net8.0-windows"
        / "SwdMcp.DotNetBridge.exe",
    )
    for parent in here.parents:
        for rel in rel_candidates:
            candidate = parent / rel
            if candidate.is_file():
                return candidate
    return None


def _default_sidecar_token_path() -> Path:
    return Path.home() / ".swd_mcp" / "sidecar.token"


def _load_or_create_sidecar_token() -> str:
    env_tok = os.environ.get("SW_BRIDGE_AUTH_TOKEN", "").strip()
    if len(env_tok) >= 16:
        return env_tok
    tok_path = _default_sidecar_token_path()
    try:
        if tok_path.is_file():
            existing = tok_path.read_text(encoding="utf-8").strip()
            if len(existing) >= 16:
                return existing
    except OSError:
        pass
    fresh = secrets.token_urlsafe(32)
    try:
        tok_path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        fd = os.open(str(tok_path), flags, 0o600)
        try:
            os.write(fd, fresh.encode("utf-8"))
        finally:
            os.close(fd)
        try:
            os.chmod(tok_path, 0o600)
        except OSError:
            pass
    except OSError:
        pass
    return fresh


class DotNetSolidWorksBridge:
    """Fail-closed HTTP/JSON client talking to the local SwdMcp.DotNetBridge sidecar."""

    def __init__(
        self,
        base_url: str | None = None,
        timeout_sec: float = 15.0,
        auth_token: str | None = None,
        health_cache_ttl_sec: float = 2.0,
    ) -> None:
        resolved = (base_url or os.environ.get("SW_CAD_AI_DOTNET_URL") or DEFAULT_DOTNET_BRIDGE_URL).rstrip("/")
        self.base_url = resolved
        self.timeout_sec = float(timeout_sec)
        self.auth_token = (auth_token or "").strip()
        self._health_cache_ttl_sec = max(0.0, float(health_cache_ttl_sec))
        self._health_cache: tuple[float, dict[str, Any]] | None = None

    def _resolve_auth_token(self) -> str:
        if len(self.auth_token) >= 16:
            return self.auth_token
        env_tok = os.environ.get("SW_BRIDGE_AUTH_TOKEN", "").strip()
        if len(env_tok) >= 16:
            return env_tok
        tok_path = _default_sidecar_token_path()
        try:
            if tok_path.is_file():
                existing = tok_path.read_text(encoding="utf-8").strip()
                if len(existing) >= 16:
                    return existing
        except OSError:
            pass
        return ""

    def _request_json(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        timeout_sec: float | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers: dict[str, str] = {}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        token = self._resolve_auth_token()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        eff_timeout = float(timeout_sec) if timeout_sec is not None else self.timeout_sec
        with urllib.request.urlopen(req, timeout=eff_timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def health(self, *, use_cache: bool = True) -> dict[str, Any]:
        """Check whether the local .NET sidecar HTTP server is reachable (2s TTL cache for ok responses)."""
        now = time.monotonic()
        if (
            use_cache
            and self._health_cache_ttl_sec > 0
            and self._health_cache is not None
            and (now - self._health_cache[0]) < self._health_cache_ttl_sec
        ):
            return dict(self._health_cache[1])
        try:
            res = self._request_json("GET", "/health")
            if isinstance(res, dict) and res.get("status") == "ok" and self._health_cache_ttl_sec > 0:
                self._health_cache = (now, dict(res))
            else:
                self._health_cache = None
            return res
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            self._health_cache = None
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
        """Start the compiled Release SwdMcp.DotNetBridge.exe if unreachable and wait for /health."""
        current = self.health(use_cache=False)
        if current.get("status") == "ok":
            return current
        exe = default_dotnet_exe_path()
        if exe is None:
            return {
                "status": "unavailable",
                "backend": "dotnet",
                "message": "Release SwdMcp.DotNetBridge.exe not found; run dotnet build first.",
            }
        prefix = f"{self.base_url}/"
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        token = self._resolve_auth_token() or _load_or_create_sidecar_token()
        self.auth_token = token
        env = os.environ.copy()
        env["SW_BRIDGE_AUTH_TOKEN"] = token
        try:
            subprocess.Popen(
                [str(exe), prefix],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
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
            res = self.health(use_cache=False)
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

    def discover_sw_commands(
        self,
        query: str = "",
        category: str = "",
        limit: int = 40,
    ) -> dict[str, Any]:
        """Search all reflected swCommands_e (~2,000+ SolidWorks commands) on the .NET sidecar."""
        try:
            qs = urllib.parse.urlencode({"query": query, "category": category, "limit": int(limit)})
            return self._request_json("GET", f"/commands?{qs}")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "total_reflected_commands": 0, "matches": [], "message": f".NET sidecar unreachable: {exc}"}

    def run_sw_command(
        self,
        *,
        command_id: int | None = None,
        command_name: str | None = None,
        new_title: str = "",
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Execute any reflected swCommands_e command via ISldWorks::RunCommand."""
        try:
            return self._request_json(
                "POST",
                "/run-command",
                {
                    "command_id": command_id,
                    "command_name": command_name,
                    "new_title": new_title,
                    "target_pid": target_pid,
                },
            )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "ok": False, "message": f".NET sidecar unreachable: {exc}"}

    def get_active_pmp_state(
        self,
        *,
        target_pid: int | None = None,
        max_elements: int = 120,
        filter_text: str | None = None,
        hwnd: int | None = None,
    ) -> dict[str, Any]:
        """Walk the PID-locked Windows UI Automation tree of the active SolidWorks window/PMP."""
        try:
            params: dict[str, Any] = {"max_elements": int(max_elements)}
            if target_pid is not None:
                params["target_pid"] = int(target_pid)
            if filter_text:
                params["filter"] = filter_text
            if hwnd is not None:
                params["hwnd"] = int(hwnd)
            qs = urllib.parse.urlencode(params)
            return self._request_json("GET", f"/uia/pmp?{qs}")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "available": False, "elements": [], "message": f".NET sidecar unreachable: {exc}"}

    def uia_action(
        self,
        operation: str,
        *,
        name: str | None = None,
        automation_id: str | None = None,
        control_type: str | None = None,
        value: str | None = None,
        target_pid: int | None = None,
        som_id: int | None = None,
        hwnd: int | None = None,
    ) -> dict[str, Any]:
        """Execute click/double_click/right_click/focus/set_value/toggle/select/expand on a PID-locked SolidWorks UIA element."""
        try:
            return self._request_json(
                "POST",
                "/uia/action",
                {
                    "operation": operation,
                    "name": name,
                    "automation_id": automation_id,
                    "control_type": control_type,
                    "value": value,
                    "target_pid": target_pid,
                    "som_id": som_id,
                    "hwnd": hwnd,
                },
            )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "message": f".NET sidecar unreachable: {exc}"}

    def gui_click_grounded(
        self,
        x: int,
        y: int,
        *,
        hwnd: int | None = None,
        target_pid: int | None = None,
        button: str = "left",
        double_click: bool = False,
    ) -> dict[str, Any]:
        """Last-resort PID-locked Win32 client-coordinate click."""
        try:
            return self._request_json(
                "POST",
                "/gui/click",
                {"x": int(x), "y": int(y), "hwnd": hwnd, "target_pid": target_pid, "button": button, "double_click": bool(double_click)},
            )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "message": f".NET sidecar unreachable: {exc}"}

    def gui_drag_grounded(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        *,
        hwnd: int | None = None,
        target_pid: int | None = None,
        button: str = "left",
        steps: int = 10,
    ) -> dict[str, Any]:
        """Last-resort PID-locked Win32 client-coordinate drag."""
        try:
            return self._request_json(
                "POST",
                "/gui/drag",
                {"x1": int(x1), "y1": int(y1), "x2": int(x2), "y2": int(y2), "hwnd": hwnd, "target_pid": target_pid, "button": button, "steps": int(steps)},
            )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "message": f".NET sidecar unreachable: {exc}"}

    def gui_send_keys(
        self,
        keys: str,
        *,
        hwnd: int | None = None,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Last-resort PID-locked Win32 keyboard input."""
        try:
            return self._request_json(
                "POST",
                "/gui/keys",
                {"keys": keys, "hwnd": hwnd, "target_pid": target_pid},
            )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "message": f".NET sidecar unreachable: {exc}"}

    def gui_capture_window(
        self,
        output_path: str | Path,
        *,
        hwnd: int | None = None,
        target_pid: int | None = None,
        include_som: bool = False,
        max_elements: int = 120,
        filter_text: str | None = None,
    ) -> dict[str, Any]:
        """Last-resort PID-locked Win32 BMP window capture (writes companion .meta.json and optional SoM cache)."""
        try:
            payload: dict[str, Any] = {
                "output_path": str(Path(output_path).resolve()),
                "hwnd": hwnd,
                "target_pid": target_pid,
                "include_som": bool(include_som),
                "max_elements": int(max_elements),
            }
            if filter_text:
                payload["filter"] = filter_text
            return self._request_json("POST", "/gui/capture", payload)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "captured": False, "message": f".NET sidecar unreachable: {exc}"}

    def get_geometry_catalog(
        self,
        *,
        component_name: str | None = None,
        target_pid: int | None = None,
        max_faces: int = 200,
    ) -> dict[str, Any]:
        """Enumerate exact B-Rep planar/cylindrical faces, circular edges, bbox, and COM in assembly world mm."""
        try:
            params: dict[str, str] = {"max_faces": str(int(max_faces))}
            if component_name:
                params["component_name"] = component_name
            if target_pid is not None:
                params["target_pid"] = str(int(target_pid))
            qs = urllib.parse.urlencode(params)
            return self._request_json("GET", f"/geometry-catalog?{qs}")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "sldworks_running": False, "connected": False, "message": f".NET sidecar unreachable: {exc}"}

    def measure_pairwise_clearances(
        self,
        *,
        target_pid: int | None = None,
        max_distance_mm: float = 25.0,
        max_pairs: int = 120,
    ) -> dict[str, Any]:
        """Compute exact closest distances (mm) between nearby resolved assembly component pairs."""
        try:
            params: dict[str, str] = {
                "max_distance_mm": str(float(max_distance_mm)),
                "max_pairs": str(int(max_pairs)),
            }
            if target_pid is not None:
                params["target_pid"] = str(int(target_pid))
            qs = urllib.parse.urlencode(params)
            return self._request_json("GET", f"/pairwise-clearances?{qs}", timeout_sec=max(self.timeout_sec, 45.0))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "sldworks_running": False, "connected": False, "pairs": [], "message": f".NET sidecar unreachable: {exc}"}

    def test_dof_wiggle(
        self,
        component_name: str,
        *,
        step_mm: float = 0.5,
        step_deg: float = 2.0,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Empirically nudge a component along ±X/±Y/±Z/±Rx/±Ry/±Rz and restore its original Transform2."""
        try:
            return self._request_json(
                "POST",
                "/dof-wiggle",
                {
                    "component_name": component_name,
                    "step_mm": float(step_mm),
                    "step_deg": float(step_deg),
                    "target_pid": target_pid,
                },
                timeout_sec=max(self.timeout_sec, 45.0),
            )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "sldworks_running": False, "connected": False, "message": f".NET sidecar unreachable: {exc}"}

    def swap_mate_entity_live(
        self,
        mate_name: str,
        entity_index: int,
        component_name: str,
        entity_name: str,
        *,
        entity_type: str = "FACE",
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Replace one entity reference of an existing assembly mate with automatic rollback on regression."""
        try:
            return self._request_json(
                "POST",
                "/swap-mate-entity",
                {
                    "mate_name": mate_name,
                    "entity_index": int(entity_index),
                    "component_name": component_name,
                    "entity_name": entity_name,
                    "entity_type": entity_type,
                    "target_pid": target_pid,
                },
                timeout_sec=max(self.timeout_sec, 30.0),
            )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "sldworks_running": False, "connected": False, "message": f".NET sidecar unreachable: {exc}"}

    def capture_motion_sweep(
        self,
        driver_name: str,
        start_val: float,
        end_val: float,
        *,
        steps: int = 5,
        output_dir: str | Path = "",
        is_angle: bool = True,
        width_px: int = 1024,
        height_px: int = 640,
        target_pid: int | None = None,
    ) -> dict[str, Any]:
        """Sweep a driving mate, dimension, or global variable, check interferences, save frames, and restore."""
        try:
            resolved_dir = str(Path(output_dir).resolve()) if output_dir else ""
            return self._request_json(
                "POST",
                "/motion-sweep",
                {
                    "driver_name": driver_name,
                    "start_val": float(start_val),
                    "end_val": float(end_val),
                    "steps": int(steps),
                    "output_dir": resolved_dir,
                    "is_angle": bool(is_angle),
                    "width_px": int(width_px),
                    "height_px": int(height_px),
                    "target_pid": target_pid,
                },
                timeout_sec=max(self.timeout_sec, 60.0),
            )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "sldworks_running": False, "connected": False, "frames": [], "message": f".NET sidecar unreachable: {exc}"}

    def get_dotnet_action_names(self) -> dict[str, Any]:
        """Fetch all Wave 1 registered C# action names (Geometry Truth + DomainsCad + Addins)."""
        try:
            return self._request_json("GET", "/action-names")
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "count": 0, "action_names": [], "message": f".NET sidecar unreachable: {exc}"}

    def snapshot_assembly(self, *, target_pid: int | None = None) -> dict[str, Any]:
        """Capture baseline assembly Transform2/mate/GetWhatsWrong snapshot for live diffing."""
        try:
            return self._request_json("POST", "/snapshot", {"target_pid": target_pid})
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "message": f".NET sidecar unreachable: {exc}"}

    def assembly_diff(self, *, pos_tol_mm: float = 0.01, target_pid: int | None = None) -> dict[str, Any]:
        """Compare live assembly state against the last snapshot_assembly baseline."""
        try:
            return self._request_json("POST", "/assembly-diff", {"pos_tol_mm": float(pos_tol_mm), "target_pid": target_pid})
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "message": f".NET sidecar unreachable: {exc}"}

    def run_python(
        self,
        *,
        code: str | None = None,
        script_path: str | None = None,
        working_dir: str | None = None,
        timeout_sec: int = 90,
    ) -> dict[str, Any]:
        """Guarded COM escape hatch executing Python on the live SolidWorks desktop (1-SW check + blocks Dispatch)."""
        try:
            return self._request_json(
                "POST",
                "/run-python",
                {"code": code, "script_path": script_path, "working_dir": working_dir, "timeout_sec": int(timeout_sec)},
                timeout_sec=max(self.timeout_sec, float(timeout_sec) + 10.0),
            )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {"status": "unavailable", "message": f".NET sidecar unreachable: {exc}"}
