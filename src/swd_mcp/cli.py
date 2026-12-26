"""Command-line interface for swd-mcp (doctor, setup, selftest, serve)."""

from __future__ import annotations

import argparse
import copy
import ctypes
from datetime import datetime, UTC
import importlib.metadata
import importlib.util
import json
import locale
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import tomllib
from typing import Any
import urllib.error
import urllib.request

DEFAULT_DOTNET_URL = "http://127.0.0.1:8788"
RAM_FLOOR_FREE_MB = 2048.0
RAM_FLOOR_USED_PCT = 85.0
EXPECTED_TOOL_COUNT = 54
EXPECTED_CATALOG_COUNT = 248
SERVER_NAME = "swd-mcp"

SUPPORTED_CLIENTS: tuple[str, ...] = (
    "claude-desktop",
    "claude-code",
    "cursor",
    "vscode",
    "vscode-legacy",
    "gemini-cli",
    "antigravity",
    "codex",
)

SIDECAR_RELATIVE_CANDIDATES: tuple[Path, ...] = (
    Path("sidecar") / "SwdMcp.DotNetBridge.exe",
    Path("dotnet") / "SwdMcp.DotNetBridge" / "bin" / "Release" / "net8.0-windows" / "SwdMcp.DotNetBridge.exe",
)

DEPENDENCY_SPECS: tuple[tuple[str, str, str], ...] = (
    ("swd_mcp", "swd-mcp", "core"),
    ("numpy", "numpy", "core"),
    ("scipy", "scipy", "core"),
    ("duckdb", "duckdb", "core"),
    ("mcp", "mcp", "core"),
    ("trimesh", "trimesh", "optional"),
    ("PIL", "Pillow", "optional"),
    ("win32com", "pywin32", "optional"),
)

_TOML_HEADER_RE = re.compile(r"^\s*\[(?P<header>[^\[\]]+)\]\s*(?:#.*)?$")
_TABLE_PART_RE = re.compile(r'"(?:\\.|[^"\\])*"|\'[^\']*\'|[A-Za-z0-9_-]+')


def _resolve_repo_dir(explicit: str | Path | None = None) -> Path:
    if explicit is not None:
        return Path(os.path.abspath(os.fspath(explicit)))
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").is_file() and (parent / "src" / "swd_mcp").is_dir():
            return parent
    return Path(os.path.abspath(os.fspath(Path.cwd())))


def _abs_path(path: str | Path) -> str:
    """Return absolute path without resolving venv symlinks away from pyvenv.cfg."""
    return os.path.abspath(os.fspath(path))


def _utc_stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _unique_backup_path(config_path: Path, timestamp: str | None = None) -> Path:
    ts = timestamp or _utc_stamp()
    candidate = config_path.with_name(f"{config_path.name}.{ts}.bak")
    counter = 1
    while candidate.exists():
        candidate = config_path.with_name(f"{config_path.name}.{ts}-{counter}.bak")
        counter += 1
    return candidate


def _write_backup(config_path: Path, timestamp: str | None = None) -> Path:
    backup = _unique_backup_path(config_path, timestamp=timestamp)
    shutil.copy2(config_path, backup)
    return backup


def _resolve_home_dir(home_dir: str | Path | None = None) -> Path:
    if home_dir is not None:
        return Path(_abs_path(home_dir))
    return Path(_abs_path(Path.home()))


def _resolve_appdata(home: Path, appdata: str | Path | None = None) -> Path:
    if appdata is not None:
        return Path(_abs_path(appdata))
    env_val = os.environ.get("APPDATA")
    if env_val:
        return Path(_abs_path(env_val))
    return home / "AppData" / "Roaming"


def _resolve_localappdata(home: Path, localappdata: str | Path | None = None) -> Path:
    if localappdata is not None:
        return Path(_abs_path(localappdata))
    env_val = os.environ.get("LOCALAPPDATA")
    if env_val:
        return Path(_abs_path(env_val))
    return home / "AppData" / "Local"


def detect_client_config_paths(
    *,
    home_dir: str | Path | None = None,
    appdata: str | Path | None = None,
    localappdata: str | Path | None = None,
    workspace_dir: str | Path | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Detect config file locations for all 7 local MCP clients (8 targets incl. legacy VS Code)."""
    home = _resolve_home_dir(home_dir)
    roaming = _resolve_appdata(home, appdata)
    local = _resolve_localappdata(home, localappdata)
    workspace = Path(_abs_path(workspace_dir if workspace_dir is not None else Path.cwd()))

    claude_entries: list[dict[str, Any]] = []
    std_claude = roaming / "Claude" / "claude_desktop_config.json"
    claude_entries.append(
        {
            "path": _abs_path(std_claude),
            "exists": std_claude.is_file(),
            "variant": "standard",
            "format": "json",
            "root_key": "mcpServers",
        }
    )

    packages_dir = local / "Packages"
    if packages_dir.is_dir():
        for pkg in sorted(packages_dir.glob("Claude_*")):
            if not pkg.is_dir():
                continue
            ms_cfg = pkg / "LocalCache" / "Roaming" / "Claude" / "claude_desktop_config.json"
            claude_entries.append(
                {
                    "path": _abs_path(ms_cfg),
                    "exists": ms_cfg.is_file(),
                    "variant": f"ms-store:{pkg.name}",
                    "format": "json",
                    "root_key": "mcpServers",
                }
            )

    def _single(path: Path, *, fmt: str = "json", root_key: str = "mcpServers", variant: str = "default") -> list[dict[str, Any]]:
        return [
            {
                "path": _abs_path(path),
                "exists": path.is_file(),
                "variant": variant,
                "format": fmt,
                "root_key": root_key,
            }
        ]

    return {
        "claude-desktop": claude_entries,
        "claude-code": _single(home / ".claude.json"),
        "cursor": _single(home / ".cursor" / "mcp.json"),
        "vscode": _single(workspace / ".mcp.json", variant="portable"),
        "vscode-legacy": _single(workspace / ".vscode" / "mcp.json", root_key="servers", variant="legacy"),
        "gemini-cli": _single(home / ".gemini" / "settings.json"),
        "antigravity": _single(home / ".gemini" / "config" / "mcp_config.json"),
        "codex": _single(home / ".codex" / "config.toml", fmt="toml", root_key="mcp_servers"),
    }


def build_client_config_entry(
    client: str,
    python_exe: str | Path | None = None,
    repo_dir: str | Path | None = None,
    *,
    auto_start_dotnet: bool = False,
    env_overrides: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Build a client-specific MCP server entry with properly escaped absolute paths."""
    client_key = client.strip().lower()
    if client_key not in SUPPORTED_CLIENTS:
        raise ValueError(f"Unsupported client '{client}'. Expected one of: {', '.join(SUPPORTED_CLIENTS)}")

    cmd = _abs_path(python_exe if python_exe is not None else sys.executable)
    entry: dict[str, Any] = {}
    if client_key == "vscode-legacy":
        entry["type"] = "stdio"
    entry["command"] = cmd
    entry["args"] = ["-m", "swd_mcp.mcp_server.server"]

    env: dict[str, str] = {}
    if repo_dir is not None:
        src_dir = Path(_abs_path(repo_dir)) / "src"
        if src_dir.is_dir():
            env["PYTHONPATH"] = _abs_path(src_dir)
    if auto_start_dotnet:
        env["SW_CAD_AI_AUTO_START_DOTNET"] = "1"
    if env_overrides:
        for key, value in env_overrides.items():
            env[str(key)] = str(value)
    if env:
        entry["env"] = env
    return entry


def _strip_jsonc_comments(text: str) -> str:
    """Strip // and /* */ comments and trailing commas outside string literals for JSONC compatibility."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_str = False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue
        out.append(ch)
        i += 1
    cleaned = "".join(out)
    return re.sub(r",\s*([}\]])", r"\1", cleaned)


def update_json_mcp_config(
    config_path: str | Path,
    entry: dict[str, Any],
    *,
    server_name: str = SERVER_NAME,
    root_key: str = "mcpServers",
    dry_run: bool = False,
    backup_timestamp: str | None = None,
) -> dict[str, Any]:
    """Insert or update a server entry inside a JSON/JSONC MCP config with .bak backup and idempotency."""
    if root_key not in ("mcpServers", "servers"):
        raise ValueError(f"Unsupported JSON root_key '{root_key}'; expected 'mcpServers' or 'servers'.")

    path = Path(_abs_path(config_path))
    existed = path.is_file()
    existing_data: dict[str, Any] = {}
    if existed:
        raw_text = path.read_text(encoding="utf-8-sig")
        if raw_text.strip():
            try:
                parsed = json.loads(raw_text)
            except json.JSONDecodeError:
                try:
                    parsed = json.loads(_strip_jsonc_comments(raw_text))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Existing JSON config '{path}' is invalid JSON: {exc}") from exc
            if not isinstance(parsed, dict):
                raise ValueError(f"Existing JSON config '{path}' must be a JSON object.")
            existing_data = parsed

    updated = copy.deepcopy(existing_data)
    section = updated.get(root_key)
    if section is None:
        section = {}
        updated[root_key] = section
    elif not isinstance(section, dict):
        raise ValueError(f"Key '{root_key}' in '{path}' must be a JSON object.")
    section[server_name] = copy.deepcopy(entry)

    preview = json.dumps(updated, indent=2, ensure_ascii=False) + "\n"
    if existed and existing_data == updated:
        return {
            "path": str(path),
            "status": "unchanged",
            "backup_path": None,
            "written": False,
            "root_key": root_key,
            "server_name": server_name,
            "preview": preview,
        }

    if dry_run:
        return {
            "path": str(path),
            "status": "would_update" if existed else "would_create",
            "backup_path": None,
            "written": False,
            "root_key": root_key,
            "server_name": server_name,
            "preview": preview,
        }

    backup_path: str | None = None
    if existed:
        backup_path = str(_write_backup(path, timestamp=backup_timestamp))
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(preview, encoding="utf-8", newline="\n")
    return {
        "path": str(path),
        "status": "updated" if existed else "created",
        "backup_path": backup_path,
        "written": True,
        "root_key": root_key,
        "server_name": server_name,
        "preview": preview,
    }


def _parse_toml_header_parts(header: str) -> list[str] | None:
    parts: list[str] = []
    pos = 0
    length = len(header)
    while pos < length:
        while pos < length and header[pos].isspace():
            pos += 1
        if pos >= length:
            break
        match = _TABLE_PART_RE.match(header, pos)
        if not match:
            return None
        token = match.group(0)
        if token.startswith('"') and token.endswith('"'):
            try:
                parts.append(json.loads(token))
            except json.JSONDecodeError:
                parts.append(token[1:-1])
        elif token.startswith("'") and token.endswith("'"):
            parts.append(token[1:-1])
        else:
            parts.append(token)
        pos = match.end()
        while pos < length and header[pos].isspace():
            pos += 1
        if pos < length:
            if header[pos] != ".":
                return None
            pos += 1
    return parts if parts else None


def _toml_quote(value: str) -> str:
    return json.dumps(str(value), ensure_ascii=False)


def _format_toml_key(key: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_-]+", key):
        return key
    return _toml_quote(key)


def _render_codex_toml_block(entry: dict[str, Any], *, server_name: str = SERVER_NAME) -> str:
    key = _format_toml_key(server_name)
    lines = [
        f"[mcp_servers.{key}]",
        f"command = {_toml_quote(entry['command'])}",
        "args = [" + ", ".join(_toml_quote(arg) for arg in entry.get("args", [])) + "]",
    ]
    env = entry.get("env")
    if isinstance(env, dict) and env:
        lines.append("")
        lines.append(f"[mcp_servers.{key}.env]")
        for env_key, env_val in env.items():
            lines.append(f"{_format_toml_key(str(env_key))} = {_toml_quote(str(env_val))}")
    return "\n".join(lines) + "\n"


def _strip_codex_server_tables(text: str, server_name: str) -> str:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    kept: list[str] = []
    skipping = False
    for line in lines:
        match = _TOML_HEADER_RE.match(line)
        if match:
            parts = _parse_toml_header_parts(match.group("header"))
            if parts and len(parts) >= 2 and parts[0] == "mcp_servers" and parts[1] == server_name:
                skipping = True
                continue
            skipping = False
        if not skipping:
            kept.append(line)
    # Collapse excess trailing blank lines while keeping internal structure intact.
    while kept and kept[-1].strip() == "":
        kept.pop()
    return "\n".join(kept)


def update_codex_toml_config(
    config_path: str | Path,
    entry: dict[str, Any],
    *,
    server_name: str = SERVER_NAME,
    dry_run: bool = False,
    backup_timestamp: str | None = None,
) -> dict[str, Any]:
    """Insert or idempotently replace [mcp_servers.swd-mcp] inside Codex config.toml."""
    path = Path(_abs_path(config_path))
    existed = path.is_file()
    existing_text = path.read_text(encoding="utf-8-sig") if existed else ""
    existing_norm = existing_text.replace("\r\n", "\n").replace("\r", "\n")

    if existed and existing_norm.strip():
        try:
            tomllib.loads(existing_norm)
        except tomllib.TOMLDecodeError as exc:
            raise ValueError(f"Existing TOML config '{path}' is invalid TOML: {exc}") from exc

    block = _render_codex_toml_block(entry, server_name=server_name)
    remainder = _strip_codex_server_tables(existing_norm, server_name)
    if remainder.strip():
        new_text = remainder + "\n\n" + block
    else:
        new_text = block

    try:
        new_parsed = tomllib.loads(new_text)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"Generated Codex TOML failed validation: {exc}") from exc

    unchanged = False
    if existed:
        if existing_norm == new_text:
            unchanged = True
        else:
            try:
                old_parsed = tomllib.loads(existing_norm) if existing_norm.strip() else {}
            except tomllib.TOMLDecodeError:
                old_parsed = None
            if old_parsed == new_parsed:
                unchanged = True

    if unchanged:
        return {
            "path": str(path),
            "status": "unchanged",
            "backup_path": None,
            "written": False,
            "root_key": "mcp_servers",
            "server_name": server_name,
            "preview": existing_norm,
        }

    if dry_run:
        return {
            "path": str(path),
            "status": "would_update" if existed else "would_create",
            "backup_path": None,
            "written": False,
            "root_key": "mcp_servers",
            "server_name": server_name,
            "preview": new_text,
        }

    backup_path: str | None = None
    if existed:
        backup_path = str(_write_backup(path, timestamp=backup_timestamp))
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(new_text, encoding="utf-8", newline="\n")
    return {
        "path": str(path),
        "status": "updated" if existed else "created",
        "backup_path": backup_path,
        "written": True,
        "root_key": "mcp_servers",
        "server_name": server_name,
        "preview": new_text,
    }


def install_skill_bundle(
    repo_dir: str | Path,
    target_dir: str | Path | None = None,
    *,
    home_dir: str | Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Copy skills/swd-engineering into ~/.gemini/config/skills/swd-engineering/."""
    repo = Path(_abs_path(repo_dir))
    source = repo / "skills" / "swd-engineering"
    home = _resolve_home_dir(home_dir)
    dest = Path(_abs_path(target_dir)) if target_dir is not None else home / ".gemini" / "config" / "skills" / "swd-engineering"

    if not source.is_dir():
        return {
            "status": "skipped",
            "source": str(source),
            "destination": str(dest),
            "file_count": 0,
            "message": f"Skill source directory not found at '{source}'.",
        }

    files = [p for p in source.rglob("*") if p.is_file()]
    if dry_run:
        return {
            "status": "would_copy",
            "source": str(source),
            "destination": str(dest),
            "file_count": len(files),
            "message": f"Would copy {len(files)} skill file(s) to '{dest}'.",
        }

    dest.parent.mkdir(parents=True, exist_ok=True)
    staging = dest.parent / f".{dest.name}.tmp-{os.getpid()}"
    if staging.exists():
        shutil.rmtree(staging)
    try:
        shutil.copytree(source, staging)
        if dest.exists():
            shutil.rmtree(dest)
        staging.rename(dest)
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)

    return {
        "status": "installed",
        "source": str(source),
        "destination": str(dest),
        "file_count": len(files),
        "message": f"Installed {len(files)} skill file(s) to '{dest}'.",
    }


def _parse_client_selection(raw_client: str | list[str]) -> list[str]:
    tokens: list[str] = []
    raw_items = [raw_client] if isinstance(raw_client, str) else list(raw_client)
    for item in raw_items:
        for part in str(item).split(","):
            name = part.strip().lower()
            if name:
                tokens.append(name)
    if not tokens or "all" in tokens:
        return list(SUPPORTED_CLIENTS)
    selected: list[str] = []
    for name in tokens:
        if name not in SUPPORTED_CLIENTS:
            raise ValueError(f"Unsupported client '{name}'. Choose 'all' or any of: {', '.join(SUPPORTED_CLIENTS)}")
        if name not in selected:
            selected.append(name)
    return selected


def run_setup(
    *,
    clients: str | list[str] = "all",
    python_exe: str | Path | None = None,
    repo_dir: str | Path | None = None,
    workspace_dir: str | Path | None = None,
    home_dir: str | Path | None = None,
    appdata: str | Path | None = None,
    localappdata: str | Path | None = None,
    auto_start_dotnet: bool = False,
    dry_run: bool = False,
    install_skill: bool = False,
    backup_timestamp: str | None = None,
) -> dict[str, Any]:
    """Configure one or more local MCP clients for swd-mcp with safe .bak backups."""
    repo = _resolve_repo_dir(repo_dir)
    selected = _parse_client_selection(clients)
    detected = detect_client_config_paths(
        home_dir=home_dir,
        appdata=appdata,
        localappdata=localappdata,
        workspace_dir=workspace_dir,
    )

    results: list[dict[str, Any]] = []
    for client in selected:
        entry = build_client_config_entry(
            client,
            python_exe=python_exe or sys.executable,
            repo_dir=repo,
            auto_start_dotnet=auto_start_dotnet,
        )
        targets = detected[client]
        if client == "claude-desktop":
            ms_targets = [t for t in targets if t["variant"].startswith("ms-store:")]
            std_targets = [t for t in targets if t["variant"] == "standard"]
            if ms_targets:
                # Update existing standard config alongside MS Store targets; otherwise avoid creating unused AppData file.
                active_targets = [t for t in std_targets if t["exists"]] + ms_targets
            else:
                active_targets = std_targets
        else:
            active_targets = targets

        for target in active_targets:
            if target["format"] == "toml":
                res = update_codex_toml_config(
                    target["path"],
                    entry,
                    dry_run=dry_run,
                    backup_timestamp=backup_timestamp,
                )
            else:
                res = update_json_mcp_config(
                    target["path"],
                    entry,
                    root_key=target["root_key"],
                    dry_run=dry_run,
                    backup_timestamp=backup_timestamp,
                )
            res["client"] = client
            res["variant"] = target["variant"]
            results.append(res)

    skill_result: dict[str, Any] | None = None
    if install_skill:
        skill_result = install_skill_bundle(repo, home_dir=home_dir, dry_run=dry_run)

    return {
        "status": "ok",
        "dry_run": dry_run,
        "python_exe": _abs_path(python_exe or sys.executable),
        "repo_dir": str(repo),
        "auto_start_dotnet": auto_start_dotnet,
        "clients": selected,
        "results": results,
        "skill": skill_result,
    }


def _get_package_version(dist_name: str, module_name: str) -> str | None:
    try:
        return importlib.metadata.version(dist_name)
    except importlib.metadata.PackageNotFoundError:
        pass
    try:
        mod = importlib.import_module(module_name)
        ver = getattr(mod, "__version__", None)
        return str(ver) if ver is not None else None
    except Exception:
        return None


def _check_dependencies() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for module_name, dist_name, tier in DEPENDENCY_SPECS:
        try:
            found = importlib.util.find_spec(module_name) is not None
        except Exception:
            found = False
        version = _get_package_version(dist_name, module_name) if found else None
        items.append(
            {
                "module": module_name,
                "package": dist_name,
                "tier": tier,
                "installed": found,
                "version": version,
            }
        )
    return items


def _check_solidworks_registry() -> list[dict[str, Any]]:
    installs: list[dict[str, Any]] = []
    seen_dirs: set[str] = set()
    if os.name != "nt":
        return installs

    try:
        import winreg
    except ImportError:
        return installs

    def _add_install(name: str, version: str | None, install_dir: str | None, source: str) -> None:
        if not install_dir:
            return
        norm = os.path.normcase(os.path.normpath(install_dir.strip()))
        if not norm or norm in seen_dirs:
            return
        seen_dirs.add(norm)
        exe = Path(install_dir.strip()) / "SLDWORKS.exe"
        installs.append(
            {
                "name": name,
                "version": version,
                "install_dir": install_dir.strip(),
                "exe_path": str(exe),
                "exe_exists": exe.is_file(),
                "source": source,
            }
        )

    roots = (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\SolidWorks"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\SolidWorks"),
    )
    for hive, base_key in roots:
        try:
            with winreg.OpenKey(hive, base_key) as root_key:
                idx = 0
                while True:
                    try:
                        sub_name = winreg.EnumKey(root_key, idx)
                    except OSError:
                        break
                    idx += 1
                    if "solidworks" not in sub_name.lower():
                        continue
                    sub_path = f"{base_key}\\{sub_name}"
                    try:
                        with winreg.OpenKey(hive, sub_path) as sub_key:
                            install_dir = None
                            version = None
                            for val_name in ("InstallDir", "SOLIDWORKS Folder", "Path"):
                                try:
                                    v, _ = winreg.QueryValueEx(sub_key, val_name)
                                    if isinstance(v, str) and v.strip():
                                        install_dir = v
                                        break
                                except OSError:
                                    pass
                            for val_name in ("SolidWorks Version", "Version", "Build"):
                                try:
                                    v, _ = winreg.QueryValueEx(sub_key, val_name)
                                    if v is not None and str(v).strip():
                                        version = str(v).strip()
                                        break
                                except OSError:
                                    pass
                            if install_dir:
                                _add_install(sub_name, version, install_dir, f"HKLM\\{sub_path}")
                    except OSError:
                        continue
        except OSError:
            continue

    uninstall_paths = (
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
        r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
    )
    for base_key in uninstall_paths:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_key) as uninst:
                idx = 0
                while True:
                    try:
                        sub_name = winreg.EnumKey(uninst, idx)
                    except OSError:
                        break
                    idx += 1
                    try:
                        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{base_key}\\{sub_name}") as item:
                            display_name, _ = winreg.QueryValueEx(item, "DisplayName")
                            if not isinstance(display_name, str) or "solidworks" not in display_name.lower():
                                continue
                            install_dir = None
                            version = None
                            try:
                                v, _ = winreg.QueryValueEx(item, "InstallLocation")
                                if isinstance(v, str) and v.strip():
                                    install_dir = v
                            except OSError:
                                pass
                            try:
                                v, _ = winreg.QueryValueEx(item, "DisplayVersion")
                                if v is not None and str(v).strip():
                                    version = str(v).strip()
                            except OSError:
                                pass
                            # Some uninstall keys point to parent corp dir containing SOLIDWORKS\SLDWORKS.exe
                            if install_dir:
                                cand = Path(install_dir.strip())
                                if not (cand / "SLDWORKS.exe").is_file() and (cand / "SOLIDWORKS" / "SLDWORKS.exe").is_file():
                                    install_dir = str(cand / "SOLIDWORKS")
                                if (Path(install_dir.strip()) / "SLDWORKS.exe").is_file():
                                    _add_install(display_name, version, install_dir, f"HKLM\\{base_key}\\{sub_name}")
                    except OSError:
                        continue
        except OSError:
            continue

    default_dir = Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS")
    if (default_dir / "SLDWORKS.exe").is_file():
        _add_install("SOLIDWORKS (default path)", None, str(default_dir), "filesystem")

    return installs


def _is_current_shell_admin() -> bool | None:
    if os.name != "nt":
        return None
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return None


def _check_running_solidworks_processes() -> list[dict[str, Any]]:
    """Enumerate running SLDWORKS.exe processes and token elevation read-only via Win32."""
    procs: list[dict[str, Any]] = []
    if os.name != "nt":
        return procs

    TH32CS_SNAPPROCESS = 0x00000002
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    TOKEN_QUERY = 0x0008
    TOKEN_ELEVATION = 20
    ERROR_ACCESS_DENIED = 5
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", ctypes.c_uint32),
            ("cntUsage", ctypes.c_uint32),
            ("th32ProcessID", ctypes.c_uint32),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", ctypes.c_uint32),
            ("cntThreads", ctypes.c_uint32),
            ("th32ParentProcessID", ctypes.c_uint32),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", ctypes.c_uint32),
            ("szExeFile", ctypes.c_wchar * 260),
        ]

    class TOKEN_ELEVATION_STRUCT(ctypes.Structure):
        _fields_ = [("TokenIsElevated", ctypes.c_uint32)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == INVALID_HANDLE_VALUE or not snapshot:
        return procs

    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.lower() == "sldworks.exe":
                pid = int(entry.th32ProcessID)
                elevated: bool | None = None
                access_denied = False
                h_proc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
                if not h_proc:
                    err = ctypes.get_last_error()
                    if err == ERROR_ACCESS_DENIED:
                        access_denied = True
                else:
                    try:
                        h_token = ctypes.c_void_p()
                        if advapi32.OpenProcessToken(h_proc, TOKEN_QUERY, ctypes.byref(h_token)):
                            try:
                                te = TOKEN_ELEVATION_STRUCT()
                                ret_len = ctypes.c_uint32(0)
                                if advapi32.GetTokenInformation(
                                    h_token,
                                    TOKEN_ELEVATION,
                                    ctypes.byref(te),
                                    ctypes.sizeof(te),
                                    ctypes.byref(ret_len),
                                ):
                                    elevated = bool(te.TokenIsElevated)
                            finally:
                                kernel32.CloseHandle(h_token)
                        elif ctypes.get_last_error() == ERROR_ACCESS_DENIED:
                            access_denied = True
                    finally:
                        kernel32.CloseHandle(h_proc)
                procs.append({"pid": pid, "elevated": elevated, "access_denied": access_denied})
            ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    return procs


def _check_system_ram() -> dict[str, Any]:
    if os.name == "nt":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_uint32),
                ("dwMemoryLoad", ctypes.c_uint32),
                ("ullTotalPhys", ctypes.c_uint64),
                ("ullAvailPhys", ctypes.c_uint64),
                ("ullTotalPageFile", ctypes.c_uint64),
                ("ullAvailPageFile", ctypes.c_uint64),
                ("ullTotalVirtual", ctypes.c_uint64),
                ("ullAvailVirtual", ctypes.c_uint64),
                ("ullAvailExtendedVirtual", ctypes.c_uint64),
            ]

        try:
            mem = MEMORYSTATUSEX()
            mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
                total_mb = round(mem.ullTotalPhys / (1024 * 1024), 1)
                free_mb = round(mem.ullAvailPhys / (1024 * 1024), 1)
                used_pct = round(((total_mb - free_mb) / total_mb) * 100.0, 1) if total_mb > 0 else 0.0
                return {
                    "total_mb": total_mb,
                    "free_mb": free_mb,
                    "used_pct": used_pct,
                }
        except Exception:
            pass
    return {"total_mb": None, "free_mb": None, "used_pct": None}


def find_sidecar_exe(repo_dir: str | Path | None = None) -> Path | None:
    """Return the first existing compiled SwdMcp.DotNetBridge.exe path."""
    repo = _resolve_repo_dir(repo_dir)
    for rel in SIDECAR_RELATIVE_CANDIDATES:
        candidate = repo / rel
        if candidate.is_file():
            return candidate
    return None


def _run_readonly_cmd(args: list[str], timeout_sec: float = 5.0) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        return proc.returncode == 0, (proc.stdout or proc.stderr or "").strip()
    except (OSError, subprocess.SubprocessError):
        return False, ""


def _check_dotnet_and_sidecar(repo_dir: Path) -> dict[str, Any]:
    ok_ver, dotnet_ver = _run_readonly_cmd(["dotnet", "--version"])
    ok_sdks, sdks_raw = _run_readonly_cmd(["dotnet", "--list-sdks"])
    ok_rt, rt_raw = _run_readonly_cmd(["dotnet", "--list-runtimes"])

    sdks = [line.strip() for line in sdks_raw.splitlines() if line.strip()] if ok_sdks else []
    runtimes = [line.strip() for line in rt_raw.splitlines() if line.strip()] if ok_rt else []
    has_net8_sdk = any(s.startswith("8.") for s in sdks)
    has_net8_runtime = any(" 8." in r for r in runtimes)

    candidates: list[dict[str, Any]] = []
    selected: str | None = None
    for rel in SIDECAR_RELATIVE_CANDIDATES:
        full = repo_dir / rel
        exists = full.is_file()
        candidates.append({"path": str(full), "exists": exists})
        if exists and selected is None:
            selected = str(full)

    return {
        "dotnet_cli_available": bool(ok_ver or ok_rt or ok_sdks),
        "dotnet_version": dotnet_ver if ok_ver else None,
        "has_net8_sdk": has_net8_sdk,
        "has_net8_runtime": has_net8_runtime,
        "sdks": sdks,
        "runtimes": runtimes,
        "sidecar_exe": selected,
        "sidecar_candidates": candidates,
    }


def _probe_sidecar_health(base_url: str, timeout_sec: float = 0.5) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout_sec) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return {
            "reachable": True,
            "url": url,
            "status": payload.get("status", "ok"),
            "payload": payload,
        }
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return {
            "reachable": False,
            "url": url,
            "status": "unavailable",
            "error": str(exc),
        }


def _check_ui_locale() -> dict[str, Any]:
    ui_lang_id: int | None = None
    ui_locale_name: str | None = None
    if os.name == "nt":
        try:
            ui_lang_id = int(ctypes.windll.kernel32.GetUserDefaultUILanguage())
            ui_locale_name = locale.windows_locale.get(ui_lang_id)
        except Exception:
            pass
    if ui_locale_name is None:
        loc, _ = locale.getlocale()
        ui_locale_name = loc
    is_english = bool(ui_locale_name and ui_locale_name.lower().startswith("en"))
    return {
        "ui_language_id": ui_lang_id,
        "ui_locale": ui_locale_name,
        "is_english": is_english,
    }


def run_doctor_checks(
    *,
    repo_dir: str | Path | None = None,
    workspace_dir: str | Path | None = None,
    home_dir: str | Path | None = None,
    appdata: str | Path | None = None,
    localappdata: str | Path | None = None,
    probe_url: str | None = None,
    probe_timeout: float = 0.5,
    shell_is_admin: bool | None = None,
    sw_installs: list[dict[str, Any]] | None = None,
    sw_processes: list[dict[str, Any]] | None = None,
    ram_info: dict[str, Any] | None = None,
    dotnet_info: dict[str, Any] | None = None,
    health_probe: dict[str, Any] | None = None,
    locale_info: dict[str, Any] | None = None,
    dependencies: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run strictly read-only environment diagnostics (never launches or touches SolidWorks)."""
    repo = _resolve_repo_dir(repo_dir)
    deps = dependencies if dependencies is not None else _check_dependencies()
    installs = sw_installs if sw_installs is not None else _check_solidworks_registry()
    admin = _is_current_shell_admin() if shell_is_admin is None else shell_is_admin
    procs = sw_processes if sw_processes is not None else _check_running_solidworks_processes()
    ram = ram_info if ram_info is not None else _check_system_ram()
    dotnet = dotnet_info if dotnet_info is not None else _check_dotnet_and_sidecar(repo)
    target_url = (probe_url or os.environ.get("SW_CAD_AI_DOTNET_URL") or DEFAULT_DOTNET_URL).rstrip("/")
    probe = health_probe if health_probe is not None else _probe_sidecar_health(target_url, timeout_sec=probe_timeout)
    ui_locale = locale_info if locale_info is not None else _check_ui_locale()
    clients = detect_client_config_paths(
        home_dir=home_dir,
        appdata=appdata,
        localappdata=localappdata,
        workspace_dir=workspace_dir,
    )

    warnings: list[str] = []

    py_ok = sys.version_info >= (3, 11)
    if not py_ok:
        warnings.append(f"Python {platform.python_version()} detected; swd-mcp requires Python >= 3.11.")

    missing_core = [d["package"] for d in deps if d["tier"] == "core" and not d["installed"]]
    if missing_core:
        warnings.append(f"Missing core packages: {', '.join(missing_core)}.")

    elevation_mismatch = False
    for proc in procs:
        p_elev = proc.get("elevated")
        if admin is not None and p_elev is not None and bool(p_elev) != bool(admin):
            elevation_mismatch = True
            warnings.append(
                f"Elevation mismatch: shell admin={admin}, SLDWORKS.exe PID {proc['pid']} admin={p_elev}. "
                "COM GetActiveObject requires matching integrity levels."
            )
        elif admin is False and proc.get("access_denied"):
            elevation_mismatch = True
            warnings.append(
                f"Possible elevation mismatch: cannot inspect SLDWORKS.exe PID {proc['pid']} (access denied). "
                "SolidWorks may be running as Administrator while this shell is not."
            )

    if len(procs) > 1:
        warnings.append(f"Detected {len(procs)} running SLDWORKS.exe processes; swd-mcp expects exactly 1.")

    free_mb = ram.get("free_mb")
    used_pct = ram.get("used_pct")
    ram_low = False
    if (free_mb is not None and free_mb < RAM_FLOOR_FREE_MB) or (used_pct is not None and used_pct >= RAM_FLOOR_USED_PCT):
        ram_low = True
        warnings.append(
            f"System RAM below safety floor (free={free_mb} MB, used={used_pct}%; "
            f"floor: free>={int(RAM_FLOOR_FREE_MB)} MB and used<{int(RAM_FLOOR_USED_PCT)}%)."
        )

    if not dotnet.get("sidecar_exe"):
        warnings.append(
            "Compiled .NET sidecar SwdMcp.DotNetBridge.exe not found in sidecar\\ or Release bin\\; "
            "live early-bound COM acceleration unavailable until built or installed."
        )
    elif not dotnet.get("has_net8_runtime") and "sidecar\\" not in str(dotnet.get("sidecar_exe")).lower():
        warnings.append(".NET 8 runtime not detected; framework-dependent Release sidecar requires .NET 8 runtime.")

    if ui_locale.get("ui_locale") and not ui_locale.get("is_english"):
        warnings.append(
            f"Windows UI locale is '{ui_locale['ui_locale']}' (non-English). "
            "Non-English SolidWorks locales are currently beta compatibility."
        )

    return {
        "status": "warn" if warnings else "ok",
        "read_only": True,
        "repo_dir": str(repo),
        "warnings": warnings,
        "os": {
            "platform": platform.platform(),
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
        },
        "python": {
            "version": platform.python_version(),
            "executable": _abs_path(sys.executable),
            "prefix": _abs_path(sys.prefix),
            "meets_minimum": py_ok,
        },
        "dependencies": deps,
        "solidworks": {
            "installations": installs,
            "running_count": len(procs),
            "running_processes": procs,
            "shell_is_admin": admin,
            "elevation_mismatch": elevation_mismatch,
        },
        "memory": {
            **ram,
            "floor_free_mb": RAM_FLOOR_FREE_MB,
            "floor_used_pct": RAM_FLOOR_USED_PCT,
            "below_floor": ram_low,
        },
        "dotnet": dotnet,
        "sidecar_health": probe,
        "locale": ui_locale,
        "clients": clients,
    }


def _format_doctor_report(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"swd-doctor (read-only) - status: {report['status'].upper()}")
    lines.append(f"OS      : {report['os']['platform']} ({report['os']['machine']})")
    lines.append(f"Python  : {report['python']['version']} ({report['python']['executable']})")
    lines.append(f"Repo    : {report['repo_dir']}")
    lines.append(f"Locale  : {report['locale'].get('ui_locale') or 'unknown'}")

    mem = report["memory"]
    if mem.get("total_mb") is not None:
        tag = " [WARN: low RAM]" if mem.get("below_floor") else ""
        lines.append(f"RAM     : {mem['free_mb']:.0f} MB free / {mem['total_mb']:.0f} MB total ({mem['used_pct']:.1f}% used){tag}")
    else:
        lines.append("RAM     : unavailable on this platform")

    lines.append("Packages:")
    for dep in report["dependencies"]:
        state = "OK" if dep["installed"] else "MISS"
        ver = f" {dep['version']}" if dep["version"] else ""
        lines.append(f"  [{state:4}] {dep['package']}{ver} ({dep['tier']})")

    sw = report["solidworks"]
    lines.append(f"SolidWorks installs: {len(sw['installations'])}")
    for inst in sw["installations"]:
        ver = f" v{inst['version']}" if inst.get("version") else ""
        lines.append(f"  - {inst['name']}{ver}: {inst['install_dir']}")
    lines.append(f"SLDWORKS.exe running: {sw['running_count']} (shell admin: {sw['shell_is_admin']})")
    for proc in sw["running_processes"]:
        elev = "access_denied" if proc.get("access_denied") else str(proc.get("elevated"))
        lines.append(f"  - PID {proc['pid']} (admin={elev})")

    dn = report["dotnet"]
    lines.append(
        f".NET    : cli={dn['dotnet_cli_available']} ver={dn.get('dotnet_version') or 'none'} "
        f"net8_sdk={dn['has_net8_sdk']} net8_runtime={dn['has_net8_runtime']}"
    )
    lines.append(f"Sidecar : {dn.get('sidecar_exe') or 'NOT FOUND'}")

    hp = report["sidecar_health"]
    if hp.get("reachable"):
        lines.append(f"Health  : REACHABLE ({hp['url']}, status={hp.get('status')})")
    else:
        lines.append(f"Health  : not running ({hp['url']})")

    lines.append("Clients :")
    for client_name, entries in report["clients"].items():
        found_paths = [e["path"] for e in entries if e["exists"]]
        if found_paths:
            for fp in found_paths:
                lines.append(f"  [FOUND] {client_name}: {fp}")
        else:
            lines.append(f"  [-----] {client_name}: {entries[0]['path']}")

    if report["warnings"]:
        lines.append("Warnings:")
        for warning in report["warnings"]:
            lines.append(f"  ! {warning}")
    return "\n".join(lines)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _http_get_json(url: str, timeout_sec: float = 1.0) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=timeout_sec) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _check_sidecar_commands(
    *,
    sidecar_url: str | None = None,
    sidecar_exe: str | Path | None = None,
    repo_dir: str | Path | None = None,
    probe_timeout: float = 0.5,
) -> dict[str, Any]:
    base_url = (sidecar_url or os.environ.get("SW_CAD_AI_DOTNET_URL") or DEFAULT_DOTNET_URL).rstrip("/")
    probe = _probe_sidecar_health(base_url, timeout_sec=probe_timeout)
    if probe.get("reachable"):
        try:
            payload = _http_get_json(f"{base_url}/commands?limit=5", timeout_sec=2.0)
            ok = payload.get("status") == "ok" and int(payload.get("match_count", 0)) >= 0
            return {
                "name": "dotnet_sidecar_commands",
                "status": "pass" if ok else "fail",
                "mode": "existing",
                "url": base_url,
                "total_reflected_commands": payload.get("total_reflected_commands"),
                "match_count": payload.get("match_count"),
            }
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {
                "name": "dotnet_sidecar_commands",
                "status": "fail",
                "mode": "existing",
                "url": base_url,
                "error": str(exc),
            }

    exe_path = Path(_abs_path(sidecar_exe)) if sidecar_exe is not None else find_sidecar_exe(repo_dir)
    if exe_path is None or not exe_path.is_file():
        return {
            "name": "dotnet_sidecar_commands",
            "status": "skipped",
            "mode": "none",
            "message": "Sidecar not running and compiled executable not found.",
        }

    port = _find_free_port()
    ephemeral_url = f"http://127.0.0.1:{port}"
    prefix = f"{ephemeral_url}/"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc: subprocess.Popen[bytes] | None = None
    with tempfile.TemporaryDirectory(prefix="swd_selftest_q_") as temp_queue_dir:
        env = os.environ.copy()
        env["SW_BRIDGE_QUEUE_DIR"] = temp_queue_dir
        try:
            proc = subprocess.Popen(
                [str(exe_path), prefix],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
                creationflags=flags,
            )
            deadline = time.monotonic() + 6.0
            healthy = False
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    return {
                        "name": "dotnet_sidecar_commands",
                        "status": "fail",
                        "mode": "ephemeral",
                        "exe": str(exe_path),
                        "error": f"Sidecar exited early with code {proc.returncode}.",
                    }
                if _probe_sidecar_health(ephemeral_url, timeout_sec=0.3).get("reachable"):
                    healthy = True
                    break
                time.sleep(0.15)
            if not healthy:
                return {
                    "name": "dotnet_sidecar_commands",
                    "status": "fail",
                    "mode": "ephemeral",
                    "exe": str(exe_path),
                    "error": f"Sidecar /health did not respond on {ephemeral_url} within 6s.",
                }
            payload = _http_get_json(f"{ephemeral_url}/commands?limit=5", timeout_sec=2.0)
            ok = payload.get("status") == "ok" and int(payload.get("total_reflected_commands", 0)) > 0
            return {
                "name": "dotnet_sidecar_commands",
                "status": "pass" if ok else "fail",
                "mode": "ephemeral",
                "exe": str(exe_path),
                "url": ephemeral_url,
                "total_reflected_commands": payload.get("total_reflected_commands"),
                "match_count": payload.get("match_count"),
            }
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            return {
                "name": "dotnet_sidecar_commands",
                "status": "fail",
                "mode": "ephemeral",
                "exe": str(exe_path),
                "error": str(exc),
            }
        finally:
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=2.0)
                    except subprocess.TimeoutExpired:
                        pass


def run_selftest(
    *,
    skip_sidecar: bool = False,
    sidecar_url: str | None = None,
    sidecar_exe: str | Path | None = None,
    repo_dir: str | Path | None = None,
    probe_timeout: float = 0.5,
) -> dict[str, Any]:
    """Run deterministic offline self-checks (never launches or touches SolidWorks)."""
    checks: list[dict[str, Any]] = []

    # 1. MCP server import & eager tool count
    try:
        from swd_mcp.mcp_server.server import create_server

        server = create_server()
        tools = server._tool_manager.list_tools()  # type: ignore[attr-defined]
        count = len(tools)
        checks.append(
            {
                "name": "mcp_server_tools",
                "status": "pass" if count == EXPECTED_TOOL_COUNT else "fail",
                "tool_count": count,
                "expected": EXPECTED_TOOL_COUNT,
            }
        )
    except Exception as exc:
        checks.append({"name": "mcp_server_tools", "status": "fail", "error": str(exc)})

    # 2. Action catalog count
    try:
        from swd_mcp.bridge.sw_catalog import SOLIDWORKS_ACTION_CATALOG

        cat_count = len(SOLIDWORKS_ACTION_CATALOG)
        checks.append(
            {
                "name": "action_catalog",
                "status": "pass" if cat_count == EXPECTED_CATALOG_COUNT else "fail",
                "catalog_count": cat_count,
                "expected": EXPECTED_CATALOG_COUNT,
            }
        )
    except Exception as exc:
        checks.append({"name": "action_catalog", "status": "fail", "error": str(exc)})

    # 3. Synthetic box NumPy overhang check
    try:
        import trimesh

        from swd_mcp.perception.heatmaps import analyze_mesh_overhangs

        box = trimesh.creation.box(extents=(20.0, 20.0, 10.0))
        res = analyze_mesh_overhangs(box, build_dir=(0, 0, 1), max_overhang_deg=45.0)
        ok = (
            res["face_count"] == 12
            and res["steep_face_count"] == 2
            and res["unsupported_steep_face_count"] == 0
        )
        checks.append(
            {
                "name": "numpy_overhang_box",
                "status": "pass" if ok else "fail",
                "face_count": res["face_count"],
                "steep_face_count": res["steep_face_count"],
                "unsupported_steep_face_count": res["unsupported_steep_face_count"],
            }
        )
    except Exception as exc:
        checks.append({"name": "numpy_overhang_box", "status": "fail", "error": str(exc)})

    # 4. .NET sidecar /commands check (read-only / ephemeral port, never launches SolidWorks)
    if skip_sidecar:
        checks.append(
            {
                "name": "dotnet_sidecar_commands",
                "status": "skipped",
                "mode": "skipped",
                "message": "Sidecar check skipped.",
            }
        )
    else:
        checks.append(
            _check_sidecar_commands(
                sidecar_url=sidecar_url,
                sidecar_exe=sidecar_exe,
                repo_dir=repo_dir,
                probe_timeout=probe_timeout,
            )
        )

    failed = [c for c in checks if c["status"] == "fail"]
    return {
        "status": "fail" if failed else "ok",
        "passed": not failed,
        "checks": checks,
    }


def _format_selftest_report(report: dict[str, Any]) -> str:
    lines = [f"swd-mcp selftest - status: {report['status'].upper()}"]
    for chk in report["checks"]:
        badge = chk["status"].upper()
        detail_parts = []
        for key in ("tool_count", "catalog_count", "face_count", "steep_face_count", "total_reflected_commands", "mode", "message", "error"):
            if key in chk and chk[key] is not None:
                detail_parts.append(f"{key}={chk[key]}")
        suffix = f" ({', '.join(detail_parts)})" if detail_parts else ""
        lines.append(f"  [{badge:7}] {chk['name']}{suffix}")
    return "\n".join(lines)


def _format_setup_report(report: dict[str, Any]) -> str:
    prefix = "swd-mcp setup (DRY RUN)" if report["dry_run"] else "swd-mcp setup"
    lines = [
        prefix,
        f"Python  : {report['python_exe']}",
        f"Repo    : {report['repo_dir']}",
        f"AutoDotNet: {report['auto_start_dotnet']}",
    ]
    for item in report["results"]:
        bak = f" (backup: {item['backup_path']})" if item.get("backup_path") else ""
        lines.append(f"  [{item['status'].upper():12}] {item['client']} ({item['variant']}): {item['path']}{bak}")
    if report.get("skill"):
        sk = report["skill"]
        lines.append(f"  [{sk['status'].upper():12}] skill: {sk['destination']} ({sk['message']})")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="swd-mcp",
        description="swd-mcp SolidWorks MCP server, diagnostics, client setup, and offline self-test CLI.",
    )
    sub = parser.add_subparsers(dest="command")

    p_doc = sub.add_parser("doctor", help="Run strictly read-only environment diagnostics (zero SolidWorks launch).")
    p_doc.add_argument("--json", action="store_true", help="Print JSON output.")

    p_setup = sub.add_parser("setup", help="Configure local MCP clients for swd-mcp with timestamped .bak backups.")
    p_setup.add_argument(
        "--client",
        default="all",
        help="Target client: all, " + ", ".join(SUPPORTED_CLIENTS) + " (or comma-separated list).",
    )
    p_setup.add_argument("--python-exe", default=None, help="Absolute path to Python executable for MCP stdio.")
    p_setup.add_argument("--repo-dir", default=None, help="Path to swd-mcp repository root.")
    p_setup.add_argument("--workspace-dir", default=None, help="Workspace dir for .mcp.json and .vscode/mcp.json.")
    p_setup.add_argument("--auto-start-dotnet", action="store_true", help="Set SW_CAD_AI_AUTO_START_DOTNET=1 in client env.")
    p_setup.add_argument("--dry-run", action="store_true", help="Preview changes without writing any files.")
    p_setup.add_argument("--install-skill", action="store_true", help="Copy skills/swd-engineering/ to ~/.gemini/config/skills/.")
    p_setup.add_argument("--json", action="store_true", help="Print JSON output.")

    p_test = sub.add_parser("selftest", help="Run deterministic offline self-tests without touching SolidWorks.")
    p_test.add_argument("--json", action="store_true", help="Print JSON output.")

    p_serve = sub.add_parser("serve", help="Run the swd-mcp MCP server (default: local stdio; optional: --transport http --remote-safe).")
    p_serve.add_argument("--transport", choices=("stdio", "http"), default="stdio", help="Transport mode (default: stdio).")
    p_serve.add_argument("--remote-safe", action="store_true", help="Lock down HTTP mode (no run_sw_python/gui_*, auth token, Host/Origin, --allowed-dir sandbox).")
    p_serve.add_argument("--host", default="127.0.0.1", help="Bind host for HTTP mode (default: 127.0.0.1).")
    p_serve.add_argument("--port", type=int, default=8765, help="Bind port for HTTP mode (default: 8765).")
    p_serve.add_argument("--allowed-dir", default=None, help="Dedicated CAD workspace folder allowed in --remote-safe mode.")
    p_serve.add_argument("--auth-token", default=None, help="Bearer token for HTTP mode (or set SWD_REMOTE_TOKEN; auto-generated if omitted).")
    p_serve.add_argument("--allowed-host", action="append", default=[], help="Extra allowed Host header for tunnel domain (repeatable).")
    p_serve.add_argument("--allowed-origin", action="append", default=[], help="Allowed browser Origin header (repeatable).")
    p_serve.add_argument(
        "--profile",
        choices=("full", "core", "read-only"),
        default="full",
        help="Tool surface profile: 'full' (54 tools), 'core' (14 multiplexed tools for smaller models), or 'read-only' (inspect only).",
    )

    p_connect = sub.add_parser(
        "connect",
        help="Connect this Windows SolidWorks PC outbound to an swd-mcp OAuth cloud relay (zero open ports).",
    )
    p_connect.add_argument("--relay", required=True, help="Relay base URL (e.g. https://swd-mcp.abhishek-godara.workers.dev).")
    p_connect.add_argument("--token", default=None, help="Revocable PC pairing token (or set SWD_DEVICE_TOKEN).")
    p_connect.add_argument("--allowed-dir", required=True, help="Dedicated CAD workspace folder allowed for remote tool calls.")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point for swd-mcp CLI (defaults to 'serve' when invoked with no arguments)."""
    args_list = list(sys.argv[1:] if argv is None else argv)
    if not args_list:
        from swd_mcp.mcp_server.server import main as server_main

        server_main()
        return 0

    parser = build_parser()
    ns = parser.parse_args(args_list)

    if ns.command in (None, "serve"):
        if getattr(ns, "transport", "stdio") == "http":
            if not ns.remote_safe:
                print(
                    "Error: Refusing unguarded HTTP server. Pass --remote-safe --allowed-dir <CAD_FOLDER> "
                    "to enable Streamable HTTP safely (blocks run_sw_python & raw GUI tools, requires auth).",
                    file=sys.stderr,
                )
                return 2
            if not ns.allowed_dir:
                print("Error: --allowed-dir <CAD_FOLDER> is required with --remote-safe.", file=sys.stderr)
                return 2
            from swd_mcp.remote import serve_remote_http

            serve_remote_http(
                allowed_dir=ns.allowed_dir,
                host=ns.host,
                port=ns.port,
                auth_token=ns.auth_token,
                allowed_hosts=ns.allowed_host,
                allowed_origins=ns.allowed_origin,
            )
            return 0

        import os

        if getattr(ns, "profile", "full") != "full":
            os.environ["SWD_TOOLSET"] = ns.profile

        from swd_mcp.mcp_server.server import main as server_main

        server_main()
        return 0

    if ns.command == "doctor":
        report = run_doctor_checks()
        if ns.json:
            print(json.dumps(report, indent=2))
        else:
            print(_format_doctor_report(report))
        return 0

    if ns.command == "setup":
        try:
            report = run_setup(
                clients=ns.client,
                python_exe=ns.python_exe,
                repo_dir=ns.repo_dir,
                workspace_dir=ns.workspace_dir,
                auto_start_dotnet=ns.auto_start_dotnet,
                dry_run=ns.dry_run,
                install_skill=ns.install_skill,
            )
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        if ns.json:
            print(json.dumps(report, indent=2))
        else:
            print(_format_setup_report(report))
        return 0

    if ns.command == "selftest":
        report = run_selftest()
        if ns.json:
            print(json.dumps(report, indent=2))
        else:
            print(_format_selftest_report(report))
        return 0 if report["passed"] else 1

    if ns.command == "connect":
        import asyncio
        import os

        token = (ns.token or os.environ.get("SWD_DEVICE_TOKEN", "")).strip()
        if not token:
            print("Error: Pass --token <PAIRING_TOKEN> or set SWD_DEVICE_TOKEN.", file=sys.stderr)
            return 2
        from swd_mcp.relay_client import run_relay_client

        try:
            asyncio.run(
                run_relay_client(
                    relay_url=ns.relay,
                    device_token=token,
                    allowed_dir=ns.allowed_dir,
                )
            )
        except KeyboardInterrupt:
            print("\n[swd-mcp connect] Disconnected cleanly.")
        return 0

    parser.print_help()
    return 2


def doctor_main(argv: list[str] | None = None) -> int:
    """Entry point for standalone swd-doctor command."""
    extra = list(sys.argv[1:] if argv is None else argv)
    return main(["doctor", *extra])


if __name__ == "__main__":
    raise SystemExit(main())
