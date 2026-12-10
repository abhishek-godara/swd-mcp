# Remote SolidWorks Lab Worker Kit — Setup Guide

This kit turns 1–3 high-spec Windows college lab PCs running **SolidWorks 2026** into headless/remote Streamable HTTP MCP workers you can drive from your personal laptop CLI or Gemini Web **without signing into any Google or Antigravity accounts on the lab PCs**.

## Architecture

| Component | Port | Auth | Purpose |
| :--- | :--- | :--- | :--- |
| `swd_http_supervisor.py` | `8765` | `LAB_WORKER_TOKEN` | Streamable HTTP MCP server wrapping `swd-mcp` + popup watchdog tools + `watchfiles` `py_compile` hot-reload + COM health/recovery watchdog (`SLDWORKS_COUNT=1`, 90s hung-COM recovery, `~$*` lock cleanup) |
| `control_plane_agent.py` | `8766` | `LAB_ADMIN_TOKEN` | Independent admin MCP server (`lab_shell_exec`, `lab_process_list`, `lab_process_kill`, `lab_launch_app`, `lab_screenshot`, `lab_ui_click`, `lab_git_pull`, `lab_restart_swd_mcp`, `lab_toggle_curtain`) with destructive/credential path blocking |
| `sw_popup_watchdog.py` | — | — | Polls every `1.5s` for Win32 `#32770` / SolidWorks popups, auto-dismisses safe allowlist dialogs, logs unknown dialogs + cropped JPEG to `logs/watchdog_alert.json` |
| `lab_screen_curtain.py` | — | `CURTAIN_PIN_HASH` | PIN-locked topmost black overlay covering all monitors while keeping Windows unlocked so `pywinauto` & screenshots work |

---

## 1. Lab PC Setup (Per Machine, No Google/Antigravity Sign-In)

1. Clone or sync `swd-mcp` to `D:\swd-mcp` on the lab PC.
2. Install [Tailscale](https://tailscale.com/download/windows) and join your personal tailnet (or use `cloudflared` quick tunnel for Gemini Web).
3. Open PowerShell in `D:\swd-mcp\lab_worker_kit` and run:

```powershell
.\setup_lab_pc.ps1 -WorkerName "sw-lab-1" -SwdPort 8765 -AdminPort 8766 -CurtainPin "123456"
```

This creates `.venv`, installs dependencies, writes `lab_worker_kit\.env` with fresh 256-bit Bearer tokens and salted PBKDF2 PIN hash, writes `.stignore`, and prints your ready-to-paste `mcp_config.json` snippet.

## 2. Lab PC Hardening (Administrator PowerShell — Lab PCs ONLY)

> **WARNING:** Do **NOT** run `harden_lab_pc.ps1` on your personal laptop.

On the college lab PC (as Administrator):

```powershell
.\harden_lab_pc.ps1 -SwdPort 8765 -AdminPort 8766
```

This configures:
- `powercfg`: Power button = Do nothing, Sleep & Hibernate = `0` (Never)
- Registry: `ShutdownWithoutLogon = 0`, `NoClose = 1`
- Task Scheduler: `SW_Lab_Worker_AutoBoot` at Startup/Logon with `RestartCount = 999`
- Windows Firewall: Allows ports `8765` and `8766` **only** from Tailscale (`100.64.0.0/10`) and `127.0.0.1`

To revert all hardening settings later:

```powershell
.\unharden_lab_pc.ps1
```

## 3. Starting, Stopping, and Screen Curtain

Start both servers in the background:

```powershell
.\start_lab_worker.ps1
```

Stop both servers and any active curtain:

```powershell
.\stop_lab_worker.ps1
```

Remotely lock/unlock the lab PC screen from your laptop MCP client:
- Lock: call `lab_toggle_curtain(locked=True)` on `sw-lab-1-admin`
- Unlock remotely: call `lab_toggle_curtain(locked=False)`
- Unlock locally at the lab desk: press `Ctrl+Alt+U` (or click), enter your `-CurtainPin`, and click **Unlock**.

## 4. Connecting from Laptop CLI or Gemini Web

### Laptop CLI (`mcp_config.json`)
Paste the JSON printed by `setup_lab_pc.ps1` into your laptop's `mcp_config.json`:

```json
{
  "mcpServers": {
    "sw-lab-1-swd": {
      "url": "http://<TAILSCALE_IP>:8765/mcp",
      "headers": {
        "Authorization": "Bearer <LAB_WORKER_TOKEN>"
      }
    },
    "sw-lab-1-admin": {
      "url": "http://<TAILSCALE_IP>:8766/mcp",
      "headers": {
        "Authorization": "Bearer <LAB_ADMIN_TOKEN>"
      }
    }
  }
}
```

### Gemini Web (HTTPS Quick Tunnel)
If connecting from a cloud/web client that requires public HTTPS:

```powershell
cloudflared tunnel --url http://127.0.0.1:8765
```

Use the generated `https://*.trycloudflare.com/mcp` URL with header `Authorization: Bearer <LAB_WORKER_TOKEN>`.

## 5. Logs & Troubleshooting

- `lab_worker_kit/logs/reload_error.log`: Syntax errors caught by the `py_compile` guard (previous worker stays alive).
- `lab_worker_kit/logs/watchdog_alert.json`: Unknown SolidWorks dialogs captured with cropped JPEG screenshots (no blind clicking).
- `lab_worker_kit/logs/swd_supervisor.err.log` & `control_plane.err.log`: Server stderr logs.
- Health check:
  - `curl -H "Authorization: Bearer <LAB_WORKER_TOKEN>" http://<TAILSCALE_IP>:8765/health`
  - `curl -H "Authorization: Bearer <LAB_ADMIN_TOKEN>" http://<TAILSCALE_IP>:8766/health`
