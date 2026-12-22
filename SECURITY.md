# Security Policy

## Scope and Default Threat Model

`swd-mcp` is a **local-first Windows desktop automation server** for a licensed SolidWorks installation. It is intentionally engineered for a single trusted user running an MCP client on the same machine as SolidWorks:

- **MCP Transport (`stdio` by default):** The Python MCP server (`swd-mcp`) communicates exclusively over local standard input/output (`stdio`). It opens **zero** public network ports and sends **zero** telemetry.
- **Local `.NET 8` Sidecar (loopback only):** When enabled, `SwdMcp.DotNetBridge.exe` listens strictly on loopback (`http://127.0.0.1:8788/` by default, configurable via `SW_CAD_AI_DOTNET_URL`). Do **not** bind it to `0.0.0.0` or expose it via LAN forwarding.
- **Opt-In Remote-Safe HTTP Mode (`v3.3`):** For web chatbots (ChatGPT / Claude.ai / mobile), `swd-mcp serve --transport http --remote-safe --allowed-dir <CAD_FOLDER>` runs a separate hardened Streamable HTTP server (`45` tools; strips `run_sw_python`, raw Win32 `gui_*`, `uia_action`, `respond_sw_dialog`, and telemetry dump tools; enforces constant-time Bearer token auth, `Host`/`Origin` allowlists, and folder sandboxing). Unguarded `--transport http` refuses to start (exit code `2`). See [`docs/REMOTE_WEB_CHATBOT_SETUP.md`](./docs/REMOTE_WEB_CHATBOT_SETUP.md).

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
| **Blocked COM spawn & kill patterns** | `SwdMcp.DotNetBridge` (`Program.cs`) rejects `Dispatch("SldWorks`, `Dispatch('SldWorks`, `DispatchEx(`, `taskkill`, and `Stop-Process` inside `run_sw_python` payloads. |
| **Tab cap (`<= 2` visible tabs)** | Tracks visible document tabs separately from internally loaded references so helper documents do not silently exhaust memory or leave ghost assemblies open. |
| **RAM & hang guard** | `get_sw_health_and_memory` reports process/system RAM and window responsiveness (`IsHungAppWindow`), flagging free RAM `< 2048 MB` or usage `>= 85%`. |
| **PID-locked Win32 GUI & UIA** | `uia_action` (including `som_id` Set-of-Mark targeting), `gui_click_grounded`, `gui_drag_grounded`, `gui_send_keys`, and `gui_capture_window` resolve and lock strictly to the bound SolidWorks process HWND. |
| **Explicit dialog control** | `list_sw_dialogs` surfaces `#32770` popup text, buttons, and risk levels; `respond_sw_dialog` clicks only an explicitly chosen button instead of blindly dismissing warnings. |
| **Local redacted logging (`SWD_LOGGING`)** | Tool-call JSONL logs stay strictly on disk under `SWD_LOG_DIR` (default `~/.swd_mcp/logs`). Keys matching `token`, `secret`, `password`, `api_key`, `apikey`, or `authorization` are automatically replaced with `<redacted>`. Set `SWD_LOGGING=0` to disable logging completely. |
| **Read-only diagnostics** | `swd-doctor` / `swd-mcp doctor` is strictly read-only and never launches or modifies SolidWorks. |
| **Config backups** | `swd-mcp setup` creates timestamped `.bak` backups before editing existing MCP client config files. |

## Known Trust & Supply-Chain Boundaries

- **`run_sw_python` is an explicit escape hatch:** Although it blocks SolidWorks `Dispatch`/`DispatchEx` spawns and process-kill calls, it executes Python code on the local host. Review what your MCP client approves when calling it, and disable or gate tool approvals in your client if you only want typed actions.
- **Unsigned local `.NET 8` executable:** Self-built or release-published `SwdMcp.DotNetBridge.exe` binaries are not EV code-signed, so Windows SmartScreen may warn on first run. Prefer building locally from source with `dotnet build` or `scripts/publish_sidecar.ps1`.
- **Prompt injection & untrusted files:** Treat external STEP files, PDFs, web research snippets, and shared macros as untrusted input. Keep destructive file actions behind client confirmation prompts.
- **Engineering liability:** All solver outputs, DFM checks, and calculation receipts are decision support only and require licensed PE verification before safety-critical or production use.

## Supported Versions

| Version | Security Fixes |
| --- | --- |
| `3.3.x` | Supported |
| `< 3.3.0` | Upgrade to `3.3.x` |

## Reporting a Vulnerability

Please do **not** open a public GitHub issue for security vulnerabilities.

Report privately via **GitHub Security Advisories**:
- <https://github.com/abhishek-godara/swd-mcp/security/advisories/new>

Include:
1. Affected component (Python MCP server, `.NET 8` sidecar, `run_sw_python` filter, CLI, or `swd-engineering` skill).
2. Minimal reproduction steps (no proprietary CAD models or real credentials).
3. Impact assessment and suggested fix if available.

Because this is a community-maintained non-commercial project, response times are best-effort, with acknowledgement targeted within 7 days. Please allow time for a fix and release before public disclosure.
