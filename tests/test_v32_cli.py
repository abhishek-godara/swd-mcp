"""Offline unit tests for swd-mcp CLI (doctor, setup, selftest) and PowerShell scripts."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import shutil
import subprocess
import threading
import tomllib

import pytest

from sw_cad_ai import cli

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_fake_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "src" / "sw_cad_ai").mkdir(parents=True)
    (repo / "pyproject.toml").write_text('[project]\nname = "swd-mcp"\n', encoding="utf-8")
    skill_dir = repo / "skills" / "swd-engineering"
    (skill_dir / "references").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("# swd-engineering\n", encoding="utf-8")
    (skill_dir / "references" / "modes.md").write_text("Modes\n", encoding="utf-8")
    return repo


def test_build_client_config_entry_schemas_and_escaping(tmp_path: Path) -> None:
    repo = _make_fake_repo(tmp_path)
    py_exe = tmp_path / "dir with spaces" / ".venv" / "Scripts" / "python.exe"

    std_entry = cli.build_client_config_entry("claude-desktop", py_exe, repo)
    assert "type" not in std_entry
    assert std_entry["command"] == str(py_exe)
    assert std_entry["args"] == ["-m", "sw_cad_ai.mcp_server.server"]
    assert std_entry["env"]["PYTHONPATH"] == str(repo / "src")
    assert "SW_CAD_AI_AUTO_START_DOTNET" not in std_entry["env"]

    # Round-trip JSON guarantees Windows backslashes are properly escaped
    serialized = json.dumps(std_entry)
    assert json.loads(serialized) == std_entry

    legacy_entry = cli.build_client_config_entry(
        "vscode-legacy",
        py_exe,
        repo,
        auto_start_dotnet=True,
    )
    assert legacy_entry["type"] == "stdio"
    assert legacy_entry["env"]["SW_CAD_AI_AUTO_START_DOTNET"] == "1"

    with pytest.raises(ValueError):
        cli.build_client_config_entry("nonexistent-client", py_exe, repo)


def test_detect_client_config_paths_all_clients_and_ms_store(tmp_path: Path) -> None:
    home = tmp_path / "home"
    appdata = tmp_path / "roaming"
    localappdata = tmp_path / "local"
    workspace = tmp_path / "workspace"

    ms_cfg = localappdata / "Packages" / "Claude_pzs8sxrjxfjjc" / "LocalCache" / "Roaming" / "Claude" / "claude_desktop_config.json"
    ms_cfg.parent.mkdir(parents=True)
    ms_cfg.write_text('{"mcpServers": {}}', encoding="utf-8")

    detected = cli.detect_client_config_paths(
        home_dir=home,
        appdata=appdata,
        localappdata=localappdata,
        workspace_dir=workspace,
    )
    assert set(detected.keys()) == set(cli.SUPPORTED_CLIENTS)
    assert len(detected["claude-desktop"]) == 2
    assert detected["claude-desktop"][0]["variant"] == "standard"
    assert detected["claude-desktop"][1]["variant"] == "ms-store:Claude_pzs8sxrjxfjjc"
    assert detected["claude-desktop"][1]["exists"] is True
    assert detected["vscode"][0]["path"].endswith(".mcp.json")
    assert detected["vscode"][0]["root_key"] == "mcpServers"
    assert detected["vscode-legacy"][0]["path"].endswith(str(Path(".vscode") / "mcp.json"))
    assert detected["vscode-legacy"][0]["root_key"] == "servers"
    assert detected["codex"][0]["format"] == "toml"
    assert detected["antigravity"][0]["path"].endswith(str(Path(".gemini") / "config" / "mcp_config.json"))
    assert detected["gemini-cli"][0]["path"].endswith(str(Path(".gemini") / "settings.json"))


@pytest.mark.parametrize("root_key", ["mcpServers", "servers"])
def test_update_json_mcp_config_backup_preserve_and_idempotency(tmp_path: Path, root_key: str) -> None:
    cfg = tmp_path / "nested" / "mcp.json"
    cfg.parent.mkdir(parents=True)
    existing = {
        "theme": "dark",
        root_key: {
            "other-server": {
                "command": "node",
                "args": ["index.js"],
            }
        },
    }
    cfg.write_text(json.dumps(existing, indent=2), encoding="utf-8")

    client = "vscode-legacy" if root_key == "servers" else "cursor"
    entry = cli.build_client_config_entry(client, r"C:\Python313\python.exe")

    # Dry run makes no writes and no backup
    dry = cli.update_json_mcp_config(cfg, entry, root_key=root_key, dry_run=True)
    assert dry["status"] == "would_update"
    assert dry["written"] is False
    assert list(cfg.parent.glob("*.bak")) == []

    # First real update creates backup and preserves unrelated keys/servers
    res1 = cli.update_json_mcp_config(cfg, entry, root_key=root_key, backup_timestamp="20261222T010000Z")
    assert res1["status"] == "updated"
    assert res1["written"] is True
    assert res1["backup_path"] is not None
    bak = Path(res1["backup_path"])
    assert bak.is_file()
    assert bak.name.endswith(".bak")
    assert json.loads(bak.read_text(encoding="utf-8")) == existing

    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert data["theme"] == "dark"
    assert data[root_key]["other-server"] == existing[root_key]["other-server"]
    assert data[root_key]["swd-mcp"] == entry
    if root_key == "servers":
        assert data[root_key]["swd-mcp"]["type"] == "stdio"

    # Second call is idempotent (no rewrite, no extra backup)
    res2 = cli.update_json_mcp_config(cfg, entry, root_key=root_key, backup_timestamp="20261222T010005Z")
    assert res2["status"] == "unchanged"
    assert res2["written"] is False
    assert res2["backup_path"] is None
    assert len(list(cfg.parent.glob("*.bak"))) == 1


def test_update_json_mcp_config_create_and_invalid_json(tmp_path: Path) -> None:
    new_cfg = tmp_path / "new" / "settings.json"
    entry = cli.build_client_config_entry("gemini-cli", r"C:\Python313\python.exe")
    created = cli.update_json_mcp_config(new_cfg, entry)
    assert created["status"] == "created"
    assert created["backup_path"] is None
    assert json.loads(new_cfg.read_text(encoding="utf-8"))["mcpServers"]["swd-mcp"] == entry

    bad_cfg = tmp_path / "bad.json"
    bad_cfg.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid JSON"):
        cli.update_json_mcp_config(bad_cfg, entry)
    assert bad_cfg.read_text(encoding="utf-8") == "{not valid json"


def test_update_codex_toml_config_insert_replace_and_idempotency(tmp_path: Path) -> None:
    toml_path = tmp_path / ".codex" / "config.toml"
    entry1 = cli.build_client_config_entry(
        "codex",
        r"C:\Users\Test\swd-mcp\.venv\Scripts\python.exe",
        auto_start_dotnet=False,
    )

    # Dry run on missing file creates nothing
    dry = cli.update_codex_toml_config(toml_path, entry1, dry_run=True)
    assert dry["status"] == "would_create"
    assert not toml_path.exists()

    # Create fresh TOML
    res_create = cli.update_codex_toml_config(toml_path, entry1)
    assert res_create["status"] == "created"
    parsed_create = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    assert parsed_create["mcp_servers"]["swd-mcp"]["command"] == entry1["command"]

    # Overwrite with unrelated settings + old swd-mcp section + subtable
    seed = (
        'model = "o4-mini"\n'
        "# keep this comment\n"
        "\n"
        "[mcp_servers.other]\n"
        'command = "npx"\n'
        'args = ["-y", "other-mcp"]\n'
        "\n"
        "[mcp_servers.swd-mcp]\n"
        'command = "C:\\\\old\\\\python.exe"\n'
        'args = ["old.py"]\n'
        "\n"
        "[mcp_servers.swd-mcp.env]\n"
        'OLD_VAR = "remove-me"\n'
        "\n"
        "[features]\n"
        "experimental = true\n"
    )
    toml_path.write_text(seed, encoding="utf-8")

    entry2 = cli.build_client_config_entry(
        "codex",
        r"C:\Users\Test\swd-mcp\.venv\Scripts\python.exe",
        auto_start_dotnet=True,
    )
    res_upd = cli.update_codex_toml_config(toml_path, entry2, backup_timestamp="20261222T020000Z")
    assert res_upd["status"] == "updated"
    assert res_upd["backup_path"] is not None
    assert Path(res_upd["backup_path"]).read_text(encoding="utf-8") == seed

    text = toml_path.read_text(encoding="utf-8")
    assert "# keep this comment" in text
    assert "OLD_VAR" not in text
    parsed = tomllib.loads(text)
    assert parsed["model"] == "o4-mini"
    assert parsed["features"]["experimental"] is True
    assert parsed["mcp_servers"]["other"]["command"] == "npx"
    assert parsed["mcp_servers"]["swd-mcp"]["command"] == entry2["command"]
    assert parsed["mcp_servers"]["swd-mcp"]["args"] == entry2["args"]
    assert parsed["mcp_servers"]["swd-mcp"]["env"] == {"SW_CAD_AI_AUTO_START_DOTNET": "1"}

    # Second call is idempotent
    res_same = cli.update_codex_toml_config(toml_path, entry2, backup_timestamp="20261222T020005Z")
    assert res_same["status"] == "unchanged"
    assert res_same["backup_path"] is None


def test_run_setup_all_clients_and_install_skill(tmp_path: Path) -> None:
    repo = _make_fake_repo(tmp_path)
    home = tmp_path / "home"
    appdata = tmp_path / "roaming"
    localappdata = tmp_path / "local"
    workspace = tmp_path / "workspace"
    py_exe = repo / ".venv" / "Scripts" / "python.exe"

    # Dry run leaves filesystem completely untouched
    dry = cli.run_setup(
        clients="all",
        python_exe=py_exe,
        repo_dir=repo,
        workspace_dir=workspace,
        home_dir=home,
        appdata=appdata,
        localappdata=localappdata,
        auto_start_dotnet=True,
        dry_run=True,
        install_skill=True,
    )
    assert dry["dry_run"] is True
    assert len(dry["results"]) == 8
    assert dry["skill"]["status"] == "would_copy"
    assert not home.exists()
    assert not workspace.exists()

    # Real run writes all 8 targets + skill bundle
    real = cli.run_setup(
        clients="all",
        python_exe=py_exe,
        repo_dir=repo,
        workspace_dir=workspace,
        home_dir=home,
        appdata=appdata,
        localappdata=localappdata,
        auto_start_dotnet=True,
        install_skill=True,
    )
    assert len(real["results"]) == 8
    assert all(r["status"] == "created" for r in real["results"])
    assert real["skill"]["status"] == "installed"
    assert (home / ".gemini" / "config" / "skills" / "swd-engineering" / "SKILL.md").is_file()
    assert (home / ".gemini" / "config" / "skills" / "swd-engineering" / "references" / "modes.md").is_file()
    assert (workspace / ".mcp.json").is_file()
    assert (workspace / ".vscode" / "mcp.json").is_file()
    assert (home / ".codex" / "config.toml").is_file()


def test_run_doctor_checks_warnings_and_readonly_schema(tmp_path: Path) -> None:
    repo = _make_fake_repo(tmp_path)
    sidecar = repo / "sidecar" / "SwCadAi.DotNetBridge.exe"
    sidecar.parent.mkdir(parents=True)
    sidecar.write_bytes(b"")

    report = cli.run_doctor_checks(
        repo_dir=repo,
        workspace_dir=tmp_path / "ws",
        home_dir=tmp_path / "home",
        appdata=tmp_path / "roaming",
        localappdata=tmp_path / "local",
        shell_is_admin=False,
        sw_installs=[{"name": "SOLIDWORKS 2026", "version": "34.0.0", "install_dir": r"C:\SW", "exe_path": r"C:\SW\SLDWORKS.exe", "exe_exists": True, "source": "test"}],
        sw_processes=[{"pid": 1234, "elevated": True, "access_denied": False}],
        ram_info={"total_mb": 16384.0, "free_mb": 1024.0, "used_pct": 93.7},
        dotnet_info={
            "dotnet_cli_available": True,
            "dotnet_version": "8.0.400",
            "has_net8_sdk": True,
            "has_net8_runtime": True,
            "sdks": ["8.0.400"],
            "runtimes": ["Microsoft.NETCore.App 8.0.0"],
            "sidecar_exe": str(sidecar),
            "sidecar_candidates": [{"path": str(sidecar), "exists": True}],
        },
        health_probe={"reachable": False, "url": "http://127.0.0.1:8788/health", "status": "unavailable"},
        locale_info={"ui_language_id": 1031, "ui_locale": "de_DE", "is_english": False},
        dependencies=[
            {"module": "sw_cad_ai", "package": "swd-mcp", "tier": "core", "installed": True, "version": "0.5.0"},
            {"module": "trimesh", "package": "trimesh", "tier": "optional", "installed": True, "version": "4.0.0"},
        ],
    )
    assert report["read_only"] is True
    assert report["status"] == "warn"
    assert report["solidworks"]["elevation_mismatch"] is True
    assert report["memory"]["below_floor"] is True
    assert any("Elevation mismatch" in w for w in report["warnings"])
    assert any("RAM below safety floor" in w for w in report["warnings"])
    assert any("non-English" in w for w in report["warnings"])
    rendered = cli._format_doctor_report(report)
    assert "swd-doctor (read-only)" in rendered
    assert "PID 1234" in rendered


def test_run_selftest_offline_and_mock_commands_endpoint() -> None:
    report = cli.run_selftest(skip_sidecar=True)
    assert report["passed"] is True
    by_name = {c["name"]: c for c in report["checks"]}
    assert by_name["mcp_server_tools"]["status"] == "pass"
    assert by_name["mcp_server_tools"]["tool_count"] == 54
    assert by_name["action_catalog"]["status"] == "pass"
    assert by_name["action_catalog"]["catalog_count"] == 248
    assert by_name["numpy_overhang_box"]["status"] == "pass"
    assert by_name["dotnet_sidecar_commands"]["status"] == "skipped"

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path.startswith("/health"):
                body = {"status": "ok"}
            elif self.path.startswith("/commands"):
                body = {
                    "status": "ok",
                    "total_reflected_commands": 1234,
                    "match_count": 2,
                    "matches": [{"name": "swCommands_Save", "command_id": 1, "category": "File"}],
                }
            else:
                self.send_response(404)
                self.end_headers()
                return
            encoded = json.dumps(body).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        live_mock = cli.run_selftest(sidecar_url=f"http://127.0.0.1:{port}", probe_timeout=1.0)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)

    assert live_mock["passed"] is True
    sidecar_chk = {c["name"]: c for c in live_mock["checks"]}["dotnet_sidecar_commands"]
    assert sidecar_chk["status"] == "pass"
    assert sidecar_chk["mode"] == "existing"
    assert sidecar_chk["total_reflected_commands"] == 1234


def test_cli_main_dispatch_json_and_default_serve(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    called = {"serve": 0}
    import sw_cad_ai.mcp_server.server as srv_mod

    monkeypatch.setattr(srv_mod, "main", lambda: called.__setitem__("serve", called["serve"] + 1))
    assert cli.main([]) == 0
    assert called["serve"] == 1

    monkeypatch.setattr(
        cli,
        "run_doctor_checks",
        lambda: {"status": "ok", "read_only": True, "warnings": []},
    )
    assert cli.doctor_main(["--json"]) == 0
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["read_only"] is True

    monkeypatch.setattr(
        cli,
        "run_selftest",
        lambda: {"status": "ok", "passed": True, "checks": []},
    )
    assert cli.main(["selftest", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["passed"] is True


@pytest.mark.parametrize("rel_path", ["install.ps1", "scripts/publish_sidecar.ps1"])
def test_powershell_scripts_exist_and_parse_cleanly(rel_path: str) -> None:
    script_path = REPO_ROOT / rel_path
    assert script_path.is_file(), f"Missing {script_path}"
    shell = shutil.which("powershell") or shutil.which("pwsh")
    assert shell is not None, "PowerShell executable not found to validate script syntax."

    ps_check = (
        "$tokens = $null; $errors = $null; "
        f"[void][System.Management.Automation.Language.Parser]::ParseFile('{str(script_path).replace(chr(39), chr(39)*2)}', [ref]$tokens, [ref]$errors); "
        "if ($errors.Count -gt 0) { $errors | ForEach-Object { Write-Error $_.ToString() }; exit 1 }"
    )
    proc = subprocess.run(
        [shell, "-NoProfile", "-Command", ps_check],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert proc.returncode == 0, f"Parse errors in {rel_path}:\n{proc.stdout}\n{proc.stderr}"
