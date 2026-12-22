# Security Policy

## Scope and Default Threat Model

`swd-mcp` is a **local-first Windows desktop automation server** for a licensed SolidWorks installation. It is intentionally engineered for a single trusted user running an MCP client on the same machine as SolidWorks:

- **MCP Transport (`stdio` by default):** The Python MCP server (`swd-mcp` / `sw-cad-ai`) communicates exclusively over local standard input/output (`stdio`). It opens **zero** public network ports and sends **zero** telemetry.
- **Local `.NET 8` Sidecar (loopback only):** When enabled, `SwCadAi.DotNetBridge.exe` listens strictly on loopback (`http://127.0.0.1:8788/` by default, configurable via `SW_CAD_AI_DOTNET_URL`). Do **not** bind it to `0.0.0.0` or expose it via LAN forwarding.
- **No Cloud Tunneling Shipped:** `swd-mcp` does **not** ship a public HTTP/SSE server, ngrok wrapper, or remote connector.

## Why You Must Not Tunnel `swd-mcp` Over Public HTTP

SolidWorks COM automation, Windows UI Automation, Win32 GUI input, and the `run_sw_python` escape hatch execute with your Windows user privileges. Exposing a local desktop MCP server over an unauthenticated or weakly guarded HTTP tunnel turns indirect prompt injection (from a web page, PDF, email, or third-party CAD note) into **full workstation Remote Code Execution (RCE)**.

This is the same risk class highlighted by **CVE-2025-49596** (local MCP bridge exposure and DNS-rebinding-style attacks against localhost developer tools):

- **Never** forward `127.0.0.1:8788` or wrap `swd-mcp` in a public reverse proxy / tunnel without strong enterprise authentication and strict tool stripping.
- **Never** run `swd-mcp` or your MCP client elevated unless SolidWorks itself is deliberately running elevated (and note the risk of granting AI-driven tooling Administrator privileges).
- If you ever evaluate remote Streamable HTTP in a fork or custom deployment, require `127.0.0.1` binding behind TLS, strict `Host`/`Origin` validation, audience-bound OAuth 2.1, and disable `run_sw_python`, `gui_*`, and `uia_action` by default.

## Built-In Safety Rails

| Rail | Enforcement |
| --- | --- |
| **1 `SLDWORKS.exe` maximum** | Attaches only to an existing user-visible SolidWorks window (`GetActiveObject` / ROT). Refuses to spawn hidden duplicate background instances (`allow_spawn=False`). |
| **Blocked COM spawn & kill patterns** | `SwCadAi.DotNetBridge` (`Program.cs`) rejects `Dispatch("SldWorks`, `Dispatch('SldWorks`, `DispatchEx(`, `taskkill`, and `Stop-Process` inside `run_sw_python` payloads. |
| **Tab cap (`<= 2` visible tabs)** | Tracks visible document tabs separately from internally loaded references so helper documents do not silently exhaust memory or leave ghost assemblies open. |
| **RAM & hang guard** | `get_sw_health_and_memory` reports process/system RAM and window responsiveness (`IsHungAppWindow`), flagging free RAM `< 2048 MB` or usage `>= 85%`. |
| **PID-locked Win32 GUI & UIA** | `uia_action` (including `som_id` Set-of-Mark targeting), `gui_click_grounded`, `gui_drag_grounded`, `gui_send_keys`, and `gui_capture_window` resolve and lock strictly to the bound SolidWorks process HWND. |
| **Explicit dialog control** | `list_sw_dialogs` surfaces `#32770` popup text, buttons, and risk levels; `respond_sw_dialog` clicks only an explicitly chosen button instead of blindly dismissing warnings. |
| **Local redacted logging (`SWD_LOGGING`)** | Tool-call JSONL logs stay strictly on disk under `SWD_LOG_DIR` (default `~/.swd_mcp/logs`). Keys matching `token`, `secret`, `password`, `api_key`, `apikey`, or `authorization` are automatically replaced with `<redacted>`. Set `SWD_LOGGING=0` to disable logging completely. |
| **Read-only diagnostics** | `swd-doctor` / `swd-mcp doctor` is strictly read-only and never launches or modifies SolidWorks. |
| **Config backups** | `swd-mcp setup` creates timestamped `.bak` backups before editing existing MCP client config files. |

## Known Trust & Supply-Chain Boundaries

- **`run_sw_python` is an explicit escape hatch:** Although it blocks SolidWorks `Dispatch`/`DispatchEx` spawns and process-kill calls, it executes Python code on the local host. Review what your MCP client approves when calling it, and disable or gate tool approvals in your client if you only want typed actions.
- **Unsigned local `.NET 8` executable:** Self-built or release-published `SwCadAi.DotNetBridge.exe` binaries are not EV code-signed, so Windows SmartScreen may warn on first run. Prefer building locally from source with `dotnet build` or `scripts/publish_sidecar.ps1`.
- **Prompt injection & untrusted files:** Treat external STEP files, PDFs, web research snippets, and shared macros as untrusted input. Keep destructive file actions behind client confirmation prompts.
- **Engineering liability:** All solver outputs, DFM checks, and calculation receipts are decision support only and require licensed PE verification before safety-critical or production use.

## Supported Versions

| Version | Security Fixes |
| --- | --- |
| `3.2.x` | Supported |
| `< 3.2.0` | Upgrade to `3.2.x` |

## Reporting a Vulnerability

Please do **not** open a public GitHub issue for security vulnerabilities.

Report privately via **GitHub Security Advisories**:
- <https://github.com/abhishek-godara/sw-cad-ai/security/advisories/new>

Include:
1. Affected component (Python MCP server, `.NET 8` sidecar, `run_sw_python` filter, CLI, or `swd-engineering` skill).
2. Minimal reproduction steps (no proprietary CAD models or real credentials).
3. Impact assessment and suggested fix if available.

Because this is a community-maintained non-commercial project, response times are best-effort, with acknowledgement targeted within 7 days. Please allow time for a fix and release before public disclosure.
