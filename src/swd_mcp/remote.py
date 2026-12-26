"""Opt-in Remote-Safe Streamable HTTP edition for web chatbots (ChatGPT, Claude.ai, mobile).

Default local ``stdio`` mode in ``swd_mcp.mcp_server.server`` is completely untouched.
This module wraps ``create_server()`` ONLY when invoked with ``--transport http --remote-safe``.

Security controls enforced in remote-safe mode:
- Removes arbitrary-code & raw Win32 desktop-control tools (``run_sw_python``, ``gui_*``,
  ``uia_action``, ``respond_sw_dialog``) from the MCP surface and blocks matching actions
  inside ``execute_solidworks_action`` / ``execute_solidworks_batch``.
- Sandboxes file-path arguments to a single ``--allowed-dir`` CAD workspace folder
  (resolves symlinks and rejects ``..`` path traversal).
- Requires constant-time Bearer token auth on every ``/mcp`` request (returns HTTP 401).
- Enforces strict ``Host`` and ``Origin`` allowlists via MCP ``TransportSecuritySettings``
  plus outer ASGI check (returns HTTP 403 on DNS-rebinding attempts).
- Exposes only a minimal unauthenticated ``GET /healthz`` liveness probe (zero secrets/paths).
"""

from __future__ import annotations

import hmac
import json
import os
from pathlib import Path
import re
import secrets
from typing import Any
from collections.abc import Callable, Iterable

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

REMOTE_BLOCKED_TOOLS: frozenset[str] = frozenset(
    {
        "run_sw_python",
        "run_sw_command",
        "gui_click_grounded",
        "gui_drag_grounded",
        "gui_send_keys",
        "gui_capture_window",
        "uia_action",
        "respond_sw_dialog",
        "export_feedback_bundle",
        "get_session_telemetry",
        "record_session_feedback",
        "ingest_knowledge_folder",
    }
)

REMOTE_BLOCKED_ACTIONS: frozenset[str] = frozenset(
    {
        "run_sw_python",
        "run_sw_command",
        "routing_run_command",
        "launch_solidworks",
        "addin_load",
        "addin_unload",
        "gui_click_grounded",
        "gui_drag_grounded",
        "gui_send_keys",
        "gui_capture_window",
        "uia_action",
        "respond_sw_dialog",
        "create_working_copy",
    }
)

_PATH_ARG_NAMES: frozenset[str] = frozenset(
    {
        "path",
        "file_path",
        "step_path",
        "output_path",
        "output_dir",
        "mesh_path",
        "secondary_mesh_path",
        "mesh_a_path",
        "mesh_b_path",
        "before_path",
        "after_path",
        "left_path",
        "right_path",
        "meta_path",
        "folder_path",
        "db_path",
        "template_path",
        "source_path",
        "dest_dir",
        "script_path",
        "working_dir",
        "cad_path",
        "export_path",
        "save_path",
        "capture_dir",
        "knowledge_dir",
        "image_path",
        "contact_sheet_path",
        "component_path",
        "dll_path",
        "excel_path",
        "executable_path",
        "library_path",
        "model_path",
        "profile_path",
        "report_folder",
        "save_sldprt_path",
        "sheet_format_path",
        "standard_file",
        "dir",
        "filename",
        "file",
    }
)

_FILENAME_FRAGMENT_KEYS: frozenset[str] = frozenset({"suffix", "prefix"})
_WIN_ABS_RE = re.compile(r"^[A-Za-z]:[\\/]")
_REQUIRED_OUTPUT_DIR_TOOLS: frozenset[str] = frozenset(
    {
        "capture_motion_sweep",
        "capture_solidworks_visual",
        "capture_mate_focus",
        "capture_labeled_overview",
    }
)
_REQUIRED_OUTPUT_DIR_ACTIONS: frozenset[str] = frozenset(
    {
        "capture_visual",
        "capture_motion_sweep",
        "capture_solidworks_visual",
        "capture_mate_focus",
        "capture_labeled_overview",
    }
)
_DB_DEFAULT_TOOLS: frozenset[str] = frozenset(
    {
        "consult_design_guide",
        "finalize_design_plan",
        "plan_assembly_blueprint",
        "consult_engineering_brain",
        "cache_engineering_knowledge",
    }
)


def generate_remote_token() -> str:
    """Generate a URL-safe 256-bit bearer token."""
    return secrets.token_urlsafe(32)


def is_path_within_allowed_dir(candidate: str | Path, allowed_dir: Path, *, allow_memory: bool = False) -> bool:
    """Return True only when ``candidate`` resolves inside ``allowed_dir``."""
    raw = str(candidate).strip()
    if not raw or "\x00" in raw:
        return False
    if allow_memory and raw == ":memory:":
        return True
    # Block UNC / extended device paths (SMB NTLM relay / namespace escape)
    if raw.startswith("\\\\") or raw.startswith("//"):
        return False
    if re.match(r"^[A-Za-z]:(?![\\/])", raw):
        return False
    root = allowed_dir.expanduser().resolve()
    try:
        p = Path(raw).expanduser()
        # Reject relative paths outright in remote-safe mode so downstream tools
        # cannot resolve them against process CWD outside --allowed-dir.
        if not p.is_absolute():
            return False
        target = p.resolve()
    except OSError:
        return False
    return target == root or root in target.parents


def _looks_like_path_or_traversal(value: str) -> bool:
    if "\x00" in value:
        return True
    s = value.strip()
    if s.startswith("\\\\") or s.startswith("//") or _WIN_ABS_RE.match(s):
        return True
    if re.match(r"^/(?!/)", s) and "/" in s[1:]:
        return True
    if re.search(r"(^|[\\/])\.\.([\\/]|$)", s):
        return True
    return False


def _collect_path_violations(obj: Any, allowed_dir: Path, prefix: str = "") -> list[str]:
    violations: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = str(k)
            key_lower = key.lower()
            full_key = f"{prefix}.{key}" if prefix else key
            if key_lower in _FILENAME_FRAGMENT_KEYS and isinstance(v, str) and v.strip():
                if any(ch in v for ch in ("/", "\\", ":", "\x00")) or ".." in v:
                    violations.append(f"{full_key}='{v}'")
            elif (
                key_lower in _PATH_ARG_NAMES
                or key_lower.endswith(("_path", "_dir", "_folder", "_file"))
            ) and isinstance(v, str) and v.strip():
                if not is_path_within_allowed_dir(v, allowed_dir, allow_memory=(key_lower == "db_path")):
                    violations.append(f"{full_key}='{v}'")
            elif key_lower in ("paths", "image_paths") and isinstance(v, list):
                for idx, item in enumerate(v):
                    if isinstance(item, str) and item.strip():
                        if not is_path_within_allowed_dir(item, allowed_dir):
                            violations.append(f"{full_key}[{idx}]='{item}'")
            elif isinstance(v, str) and v.strip() and _looks_like_path_or_traversal(v):
                if key_lower not in ("source_url",) and not is_path_within_allowed_dir(v, allowed_dir):
                    violations.append(f"{full_key}='{v}'")
            else:
                violations.extend(_collect_path_violations(v, allowed_dir, full_key))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            if isinstance(item, str) and item.strip() and _looks_like_path_or_traversal(item):
                if not is_path_within_allowed_dir(item, allowed_dir):
                    violations.append(f"{prefix}[{idx}]='{item}'")
            else:
                violations.extend(_collect_path_violations(item, allowed_dir, f"{prefix}[{idx}]"))
    return violations


def validate_remote_tool_call(
    tool_name: str,
    arguments: dict[str, Any] | None,
    *,
    allowed_dir: Path,
) -> str | None:
    """Return an error message if a remote tool call violates sandbox policy, else None."""
    if tool_name in REMOTE_BLOCKED_TOOLS:
        return f"Tool '{tool_name}' is disabled in --remote-safe mode."

    args = arguments or {}
    if tool_name == "execute_solidworks_action":
        act = str(args.get("action", "")).strip().lower()
        if act in REMOTE_BLOCKED_ACTIONS:
            return f"Action '{act}' is disabled in --remote-safe mode."
        if bool(args.get("allow_spawn", False)):
            return "Launching new SolidWorks processes (allow_spawn=True) is disabled in --remote-safe mode."
        if act in _REQUIRED_OUTPUT_DIR_ACTIONS:
            params = args.get("params") if isinstance(args.get("params"), dict) else {}
            od = params.get("output_dir")
            if not isinstance(od, str) or not od.strip():
                return f"Action '{act}' requires an explicit output_dir inside --allowed-dir ({allowed_dir.resolve()})."
    elif tool_name == "execute_solidworks_batch":
        actions = args.get("actions") or []
        if isinstance(actions, list):
            for idx, step in enumerate(actions):
                if isinstance(step, dict):
                    act = str(step.get("action", "")).strip().lower()
                    if act in REMOTE_BLOCKED_ACTIONS:
                        return f"Batch step {idx} action '{act}' is disabled in --remote-safe mode."
                    if act in _REQUIRED_OUTPUT_DIR_ACTIONS:
                        params = step.get("params") if isinstance(step.get("params"), dict) else {}
                        od = params.get("output_dir")
                        if not isinstance(od, str) or not od.strip():
                            return f"Batch step {idx} action '{act}' requires an explicit output_dir inside --allowed-dir ({allowed_dir.resolve()})."

    if tool_name in _REQUIRED_OUTPUT_DIR_TOOLS:
        od = args.get("output_dir")
        if not isinstance(od, str) or not od.strip():
            return f"Tool '{tool_name}' requires an explicit output_dir inside --allowed-dir ({allowed_dir.resolve()})."

    # Guard default DB paths: force callers in remote-safe mode to stay inside allowed_dir or :memory:
    if tool_name in _DB_DEFAULT_TOOLS:
        db_val = args.get("db_path")
        if db_val is None or (isinstance(db_val, str) and not db_val.strip()):
            return (
                f"Tool '{tool_name}' requires an explicit db_path inside --allowed-dir "
                f"({allowed_dir.resolve()}) or ':memory:' in --remote-safe mode."
            )

    violations = _collect_path_violations(args, allowed_dir)
    if violations:
        return (
            f"Path access outside --allowed-dir ({allowed_dir.resolve()}) is blocked in --remote-safe mode: "
            + ", ".join(violations[:5])
        )

    # Cap resource-intensive rendering/sampling parameters in remote-safe mode
    _INT_CAPS: dict[str, int] = {
        "max_samples": 5000,
        "width": 2048,
        "height": 2048,
        "panel_width": 1280,
        "panel_height": 1280,
        "tile_size": 1280,
        "max_dim": 2048,
        "steps": 32,
        "num_frames": 32,
    }
    def _check_caps(node: Any, prefix: str = "") -> str | None:
        if isinstance(node, dict):
            for k, v in node.items():
                kl = str(k).lower()
                if kl in _INT_CAPS and isinstance(v, (int, float)) and not isinstance(v, bool):
                    if v < 0 or v > _INT_CAPS[kl]:
                        return f"Parameter '{prefix}{k}={v}' exceeds remote-safe limit (0..{_INT_CAPS[kl]})."
                if kl == "views" and isinstance(v, list) and len(v) > 8:
                    return f"Parameter '{prefix}{k}' exceeds remote-safe limit of 8 views."
                if isinstance(v, (dict, list)):
                    hit = _check_caps(v, f"{prefix}{k}.")
                    if hit is not None:
                        return hit
        elif isinstance(node, list):
            for item in node:
                if isinstance(item, (dict, list)):
                    hit = _check_caps(item, prefix)
                    if hit is not None:
                        return hit
        return None

    cap_err = _check_caps(args)
    if cap_err is not None:
        return cap_err
    return None


def create_remote_safe_server(allowed_dir: str | Path) -> MCPServer:
    """Create a locked-down MCPServer for remote Streamable HTTP without altering local stdio."""
    from swd_mcp.mcp_server.server import create_server

    root = Path(allowed_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)

    mcp = create_server()

    # Remove blocked PC-control / script / log-dump tools from MCP list_tools()
    for tool_name in REMOTE_BLOCKED_TOOLS:
        try:
            mcp.remove_tool(tool_name)
        except Exception:
            pass

    # MCPServer.__init__ binds on_call_tool=self._handle_call_tool, which dispatches to
    # self.call_tool(...) (and self._tool_manager.call_tool(...)). Guard BOTH layers AND
    # reject unexpected tool calls so validation ALWAYS runs on Streamable HTTP & ASGI.
    orig_call_tool = mcp.call_tool

    async def _guarded_call_tool(
        name: str,
        arguments: dict[str, Any],
        context: Any = None,
    ) -> Any:
        err = validate_remote_tool_call(name, arguments, allowed_dir=root)
        if err is not None:
            raise PermissionError(err)
        return await orig_call_tool(name, arguments, context)

    mcp.call_tool = _guarded_call_tool  # type: ignore[method-assign]

    tm = getattr(mcp, "_tool_manager", None)
    if tm is not None and hasattr(tm, "call_tool"):
        orig_tm_call_tool = tm.call_tool

        async def _guarded_tm_call_tool(name: str, arguments: dict[str, Any], *args: Any, **kwargs: Any) -> Any:
            err = validate_remote_tool_call(name, arguments, allowed_dir=root)
            if err is not None:
                raise PermissionError(err)
            return await orig_tm_call_tool(name, arguments, *args, **kwargs)

        tm.call_tool = _guarded_tm_call_tool  # type: ignore[method-assign]

    return mcp


def _normalize_host_header(host_header: str) -> str:
    raw = host_header.strip().lower()
    if raw.startswith("["):
        end = raw.find("]")
        return raw[: end + 1] if end != -1 else raw
    return raw.split(":", 1)[0]


def _extract_header(headers: Iterable[tuple[bytes, bytes]], name: str) -> str:
    target = name.lower().encode("latin-1")
    for k, v in headers:
        if k.lower() == target:
            return v.decode("latin-1")
    return ""


async def _send_json_response(send: Callable[..., Any], status: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"cache-control", b"no-store"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class RemoteSafeAuthMiddleware:
    """ASGI guard enforcing Host/Origin allowlists, Bearer token auth, and minimal /healthz."""

    def __init__(
        self,
        app: Any,
        *,
        auth_token: str,
        allowed_hosts: set[str],
        allowed_origins: set[str],
    ) -> None:
        self.app = app
        self.auth_token = auth_token
        self.allowed_hosts = {h.lower() for h in allowed_hosts}
        self.allowed_origins = {o.lower().rstrip("/") for o in allowed_origins}

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = str(scope.get("method", "GET")).upper()
        headers = scope.get("headers", [])

        # Minimal unauthenticated liveness check (leaks zero paths, versions, or secrets)
        if method == "GET" and path == "/healthz":
            await _send_json_response(send, 200, {"status": "ok", "mode": "remote-safe"})
            return

        # 1. Strict Host header allowlist (blocks DNS rebinding)
        host_raw = _extract_header(headers, "host")
        host_only = _normalize_host_header(host_raw)
        if not host_only or (
            host_only not in self.allowed_hosts and host_raw.strip().lower() not in self.allowed_hosts
        ):
            await _send_json_response(send, 403, {"error": "forbidden_host"})
            return

        # 2. Strict Origin allowlist when browser sends Origin header
        origin_raw = _extract_header(headers, "origin").strip().lower().rstrip("/")
        if origin_raw and origin_raw not in self.allowed_origins:
            await _send_json_response(send, 403, {"error": "forbidden_origin"})
            return

        # 3. Constant-time Bearer token authentication
        auth_header = _extract_header(headers, "authorization").strip()
        expected = f"Bearer {self.auth_token}"
        if not auth_header or not hmac.compare_digest(auth_header.encode("utf-8"), expected.encode("utf-8")):
            await _send_json_response(send, 401, {"error": "unauthorized"})
            return

        await self.app(scope, receive, send)


def build_remote_http_app(
    *,
    allowed_dir: str | Path,
    auth_token: str,
    host: str = "127.0.0.1",
    port: int = 8765,
    allowed_hosts: list[str] | None = None,
    allowed_origins: list[str] | None = None,
    streamable_http_path: str = "/mcp",
) -> Any:
    """Build a hardened Starlette/ASGI app serving Streamable HTTP in --remote-safe mode."""
    if not auth_token or len(auth_token) < 16:
        raise ValueError("Remote-safe mode requires an auth token of at least 16 characters.")

    host_set: set[str] = {"127.0.0.1", "localhost", "[::1]", f"127.0.0.1:{port}", f"localhost:{port}"}
    if host not in ("0.0.0.0", "::", ""):
        host_set.add(host.lower())
        host_set.add(f"{host.lower()}:{port}")
    for h in allowed_hosts or []:
        clean = h.strip().lower()
        if clean:
            host_set.add(clean)

    origin_set: set[str] = set()
    for o in allowed_origins or []:
        clean = o.strip().lower().rstrip("/")
        if clean:
            origin_set.add(clean)

    mcp = create_remote_safe_server(allowed_dir=allowed_dir)
    # Use outer RemoteSafeAuthMiddleware for exact Host/Origin enforcement, and mirror into MCP settings
    transport_sec = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=sorted(host_set),
        allowed_origins=sorted(origin_set),
    )
    inner_app = mcp.streamable_http_app(
        streamable_http_path=streamable_http_path,
        stateless_http=True,
        host=host,
        transport_security=transport_sec,
    )
    return RemoteSafeAuthMiddleware(
        inner_app,
        auth_token=auth_token,
        allowed_hosts=host_set,
        allowed_origins=origin_set,
    )


def serve_remote_http(
    *,
    allowed_dir: str | Path,
    host: str = "127.0.0.1",
    port: int = 8765,
    auth_token: str | None = None,
    allowed_hosts: list[str] | None = None,
    allowed_origins: list[str] | None = None,
) -> None:
    """Run the hardened Streamable HTTP MCP server using uvicorn."""
    import uvicorn

    token = (auth_token or os.environ.get("SWD_REMOTE_TOKEN", "")).strip()
    generated = False
    if not token:
        token = generate_remote_token()
        generated = True

    resolved_dir = Path(allowed_dir).expanduser().resolve()
    app = build_remote_http_app(
        allowed_dir=resolved_dir,
        auth_token=token,
        host=host,
        port=port,
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
    )

    print(f"[swd-mcp remote-safe] Listening on http://{host}:{port}/mcp")
    print(f"[swd-mcp remote-safe] Health probe: http://{host}:{port}/healthz")
    print(f"[swd-mcp remote-safe] Sandbox dir : {resolved_dir}")
    print(f"[swd-mcp remote-safe] Blocked tools: {', '.join(sorted(REMOTE_BLOCKED_TOOLS))}")
    if generated:
        print(f"[swd-mcp remote-safe] Generated bearer token (save now, shown once): {token}")

    uvicorn.run(app, host=host, port=port, log_level="info")
