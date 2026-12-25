# Remote & Web Chatbot Edition (`OAuth 2.0` Relay + `--remote-safe`)

> **Recommended for ChatGPT (Free+), Claude.ai (Free+), and Gemini Web (Pro+):** All three now use **OAuth 2.0** (no static `Authorization: Bearer` header box). Use the built-in zero-port outbound relay at [**`swd-mcp.abhishek-godara.workers.dev/#/install?mode=web`**](https://swd-mcp.abhishek-godara.workers.dev/#/install?mode=web):
>
> 1. Sign in → create a revocable PC pairing token (or download `start-swd-mcp-remote.ps1`).
> 2. Run on Windows (requires `pip install "swd-mcp[remote]"`):
>    ```powershell
>    swd-mcp connect --relay https://swd-mcp.abhishek-godara.workers.dev --token <PAIRING_TOKEN> --allowed-dir "D:\CAD\AI_Workspace"
>    ```
> 3. Paste **`https://swd-mcp.abhishek-godara.workers.dev/mcp`** into **ChatGPT** (`Plugins → Add → Add custom MCP server → OAuth`), **Claude.ai** (`Plugins → Add → Add custom connector → Continue`), or **Gemini** (`Connectors → + → MCP Server URL` + generated `Client ID`/`Client secret`).
>
> All 9 high-risk tools and `--allowed-dir` sandboxing stay enforced **locally in-process on Windows** — zero open router ports, zero `cloudflared`, zero CAD files stored in the cloud.

---

## Self-Hosted Option (`--remote-safe` HTTP + Bearer Token)

`swd-mcp` ships **two separate editions** on GitHub Releases so users pick exactly what they need — **without altering the default local `stdio` workflow**:

| Edition | Best For | Download / Command |
| --- | --- | --- |
| **Local Desktop (`stdio` / `.mcpb`)** | Claude Desktop, Antigravity, Cursor, VS Code, Gemini CLI, Codex *(default — untouched)* | `swd-mcp-v3.3-desktop-win-x64.mcpb` or `install.ps1` |
| **Remote / Web Chatbot (`--remote-safe` HTTP)** | Web ChatGPT, Claude.ai, mobile, or another laptop connecting to your SolidWorks PC | `swd-mcp-v3.3-remote-web-win-x64.zip` or `swd-mcp serve --transport http --remote-safe` |

---

## Security Controls Built Into `--remote-safe`
- **No arbitrary code or raw desktop takeover:** Automatically removes `run_sw_python`, `gui_click_grounded`, `gui_drag_grounded`, `gui_send_keys`, `gui_capture_window`, `uia_action`, `respond_sw_dialog`, `get_session_telemetry`, and `export_feedback_bundle` (and blocks them inside `execute_solidworks_action` / `execute_solidworks_batch`).
- **Folder sandbox (`--allowed-dir`):** Remote calls can only open, save, or export CAD files inside one dedicated directory (traversal `..` and paths outside the folder are rejected).
- **Mandatory Bearer Token auth:** Constant-time token verification (`401` if missing or wrong). If you omit `--auth-token` / `SWD_REMOTE_TOKEN`, a random 256-bit token is generated once and printed at startup.
- **DNS-rebinding protection:** Loopback bind (`127.0.0.1`) + strict `Host` and `Origin` allowlists (`403` otherwise).
- **Minimal liveness probe:** `GET /healthz` returns `{"status":"ok","mode":"remote-safe"}` only.

> **Physical Windows Limit:** SolidWorks COM requires an active, logged-in Windows user session (screen may be off, sleep disabled). One SolidWorks PC serves one user/license at a time — public website visitors run their own copy on their own licensed PC.

---

## 3-Step Always-On Setup

1. **Register the auto-start task** (runs inside your logged-in Windows session, auto-restarts on failure):
   ```powershell
   .\scripts\setup_remote_task.ps1 -AllowedDir "D:\CAD\AI_Workspace" -Port 8765 -AllowedHost "cad.yourdomain.com"
   ```
   *(Preview first with `-DryRun`.)* Your generated bearer token is stored locally in `%USERPROFILE%\.swd_mcp\remote_token.txt`.

2. **Expose `127.0.0.1:8765` through an encrypted tunnel** (NO open router ports):
   - **Your own devices only (private):** `tailscale serve https / http://127.0.0.1:8765`
   - **Web ChatGPT / Claude.ai (HTTPS):** `cloudflared tunnel --url http://127.0.0.1:8765` *(pass that exact hostname via `-AllowedHost`)*

3. **Connect your remote MCP client:**
   - Endpoint URL: `https://<your-tunnel-host>/mcp`
   - Header: `Authorization: Bearer <token from remote_token.txt>`

To remove the auto-start task later:
```powershell
.\scripts\setup_remote_task.ps1 -AllowedDir "D:\CAD\AI_Workspace" -Unregister
```
